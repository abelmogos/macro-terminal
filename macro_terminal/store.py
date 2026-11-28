"""Persist event identity across syncs and export static calendar assets."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from icalendar import Calendar, Event as CalendarEvent

from .models import Event, ReleaseData
from .sources import EASTERN


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sources (id TEXT PRIMARY KEY, synced_at TEXT NOT NULL);
        """)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def write_event(self, row: Event):
        self.db.execute("INSERT OR REPLACE INTO events VALUES (?, ?)", (row.id, row.model_dump_json()))

    def read(self) -> list[Event]:
        return [Event.model_validate_json(payload) for (payload,) in self.db.execute("SELECT payload FROM events")]

    def restore(self, path: Path):
        if not path.exists():
            return
        snapshot = json.loads(path.read_text())
        with self.db:
            if self.db.execute("SELECT 1 FROM sources LIMIT 1").fetchone():
                return
            for payload in snapshot["events"]:
                self.write_event(Event.model_validate(payload))
            self.db.executemany("INSERT INTO sources VALUES (?, ?)", snapshot["sources"].items())

    def merge(self, source: str, events: list[Event], now: datetime):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = {row.id: row for row in self.read() if row.source == source}
            incoming = set()
            for row in events:
                existing = old.get(row.id)
                if existing and existing.release and row.source_date != existing.release.published_date:
                    # A reused schedule UID cannot displace the confirmed release.
                    row = row.model_copy(update={"id": f"{row.id}:{row.source_date}"})
                    existing = old.get(row.id)
                if row.id in incoming:
                    raise ValueError(f"Duplicate event identity in {source}")
                incoming.add(row.id)
                if existing and row.source_date == existing.source_date:
                    row = row.model_copy(update={
                        "scheduled_at": row.scheduled_at or existing.scheduled_at,
                        "period": row.period or existing.period,
                        "source_url": existing.source_url if row.scheduled_at is None and existing.scheduled_at else row.source_url,
                    })
                if existing and (existing.release or existing.status not in {"scheduled", "awaiting_release", "postponed"}):
                    if existing.release:
                        row = row.model_copy(update={"period": existing.release.period, "units": existing.units})
                        if (row.scheduled_at and existing.release_retrieved_at
                                and row.scheduled_at > existing.release_retrieved_at):
                            row = row.model_copy(update={"scheduled_at": existing.scheduled_at})
                    row = row.model_copy(update={
                        field: getattr(existing, field)
                        for field in (
                            "status", "previous", "revised", "consensus", "actual", "surprise", "report_url",
                            "release", "release_retrieved_at",
                        )
                    })
                if existing:
                    schedule_fields = ("source_date", "scheduled_at", "title", "source_url")
                    changed = any(getattr(existing, field) != getattr(row, field) for field in schedule_fields)
                    reinstated = (existing.status == "postponed") != (row.status == "postponed")
                    row = row.model_copy(update={"sequence": existing.sequence + int(changed or reinstated)})
                self.write_event(row)
            for uid, row in old.items():
                if uid not in incoming and row.status in {"scheduled", "awaiting_release"} and not elapsed(row, now):
                    self.write_event(row.model_copy(update={"status": "postponed", "sequence": row.sequence + 1}))
            self.db.execute("INSERT OR REPLACE INTO sources VALUES (?, ?)", (source, now.isoformat()))

    def save_releases(self, releases: dict[str, ReleaseData], now: datetime) -> int:
        saved = 0
        with self.db:
            # Reserve the writer before reading so two refreshers cannot overwrite a confirmed release.
            self.db.execute("BEGIN IMMEDIATE")
            for uid, release in releases.items():
                record = self.db.execute("SELECT payload FROM events WHERE id = ?", (uid,)).fetchone()
                if record is None:
                    continue
                row = Event.model_validate_json(record[0])
                if (row.release or row.status == "postponed"
                        or release.published_date != row.source_date
                        or not release_due(row, now)):
                    continue
                headline = release.metrics[0]
                values = {
                    field: value if isinstance(value, float) else None
                    for field, value in (
                        ("actual", headline.actual), ("previous", headline.previous), ("revised", headline.revised)
                    )
                }
                self.write_event(row.model_copy(update={
                    **values,
                    "status": "data_received" if row.status in {"scheduled", "awaiting_release", "failed", "unavailable"} else row.status,
                    "period": release.period,
                    "units": headline.units,
                    "release": release,
                    "release_retrieved_at": now,
                }))
                saved += 1
        return saved

    def export(self, output: Path, now: datetime, errors: list[str], release_errors: list[str] | None = None):
        stamp = dict(self.db.execute("SELECT id, synced_at FROM sources ORDER BY id"))
        events = []
        for row in self.read():
            if row.status == "scheduled" and elapsed(row, now):
                row = row.model_copy(update={"status": "awaiting_release"})
            events.append(row)
        events.sort(key=lambda row: (row.source_date, row.scheduled_at or datetime.min.replace(tzinfo=UTC), row.id))
        output.mkdir(parents=True, exist_ok=True)
        snapshot = {
            "schema_version": 1, "generated_at": now.isoformat(), "sources": stamp,
            "errors": errors, "release_errors": release_errors or [],
            "events": [row.model_dump(mode="json") for row in events],
        }
        atomic_write(output / "events.json", (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode())
        atomic_write(output / "macro-terminal.ics", ics(events, stamp))


def release_due(row: Event, now: datetime) -> bool:
    # Date-only entries can be checked on the date if the publisher has a bulletin.
    if row.scheduled_at:
        return row.scheduled_at <= now
    return row.source_date <= now.astimezone(EASTERN).date()


def elapsed(row: Event, now: datetime) -> bool:
    if row.scheduled_at:
        return row.scheduled_at <= now
    return row.source_date < now.astimezone(EASTERN).date()


def atomic_write(path: Path, content: bytes):
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def ics(events: list[Event], stamps: dict[str, str]) -> bytes:
    calendar = Calendar()
    calendar.add("prodid", "-//Macro Terminal//Economic Calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", "Macro Terminal Economic Calendar")
    for row in events:
        item = CalendarEvent()
        item.add("uid", f"{row.id}@macro-terminal")
        item.add("summary", row.name)
        item.add("sequence", row.sequence)
        item.add("dtstamp", datetime.fromisoformat(stamps[row.source]).astimezone(UTC))
        item.add("dtstart", row.scheduled_at or row.source_date)
        item.add("url", str(row.source_url))
        item.add("description", f"{row.title}\n{row.agency}\n{row.source_url}")
        item.add("status", "CANCELLED" if row.status == "postponed" else "CONFIRMED")
        calendar.add_component(item)
    return calendar.to_ical()
