"""Independently verify a staged calendar and research publication before promotion."""

import csv
import hashlib
import json
import re
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import pyarrow.parquet as pq
from icalendar import Calendar

from .analytics import SCHEMA, Forecast, _export_rows, summarize_history
from .markets import read_markets
from .models import Event
from .reports import build_reports
from .research import DISCLAIMER, FORMAT_VERSION, Draft, render_markdown, validate_reports, verify_draft
from .research_ai import AIError
from .sources import EASTERN


VERSION_NAME = re.compile(r"[A-Za-z0-9_-]{1,100}-([0-9a-f]{16})\.md")


def _inside(root: Path, relative: str, *, directory=False) -> Path:
    path = root
    for part in relative.split("/"):
        path = path / part
        if path.is_symlink():
            raise ValueError(f"Publication path must not be a symbolic link: {relative}")
    if not path.resolve().is_relative_to(root) or not (path.is_dir() if directory else path.is_file()):
        raise ValueError(f"Missing or invalid publication path: {relative}")
    return path


def _unique_pairs(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError(f"Duplicate JSON key: {key}")
        values[key] = value
    return values


def _reject_constant(token: str):
    raise ValueError(f"Non-finite JSON value: {token}")


def _json(root: Path, relative: str) -> dict:
    path = _inside(root, relative)
    result = json.loads(path.read_bytes(), object_pairs_hook=_unique_pairs, parse_constant=_reject_constant)
    if not isinstance(result, dict) or type(result.get("schema_version")) is not int or result["schema_version"] != 1:
        raise ValueError(f"Invalid publication schema for {relative}")
    return result


def _instant(text: str) -> datetime:
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None:
        raise ValueError("A publication timestamp must include its time zone")
    return stamp


def _events(snapshot: dict) -> dict[str, Event]:
    records = snapshot["events"]
    if not isinstance(records, list):
        raise ValueError("Calendar snapshot must contain an event list")
    rows = [Event.model_validate(record) for record in records]
    by_id = {row.id: row for row in rows}
    if len(by_id) != len(rows) or "" in by_id:
        raise ValueError("Calendar contains a missing or duplicate event ID")
    return by_id


def _check_calendar(root: Path, snapshot: dict, events: dict[str, Event]):
    seen = set()
    stamps = {key: _instant(value).astimezone(UTC).replace(microsecond=0)
              for key, value in snapshot["sources"].items()}
    calendar = Calendar.from_ical(_inside(root, "macro-terminal.ics").read_bytes())
    if str(calendar.get("version")) != "2.0":
        raise ValueError("Unsupported iCalendar version")
    for component in calendar.walk("VEVENT"):
        key = str(component["uid"])
        row = events.get(key.removesuffix("@macro-terminal"))
        if row is None or key != f"{row.id}@macro-terminal" or key in seen:
            raise ValueError(f"iCalendar contains an unexpected or duplicate event UID: {key}")
        seen.add(key)
        expected_status = "CANCELLED" if row.status == "postponed" else "CONFIRMED"
        if (
            component.decoded("dtstart") != (row.scheduled_at or row.source_date)
            or component.decoded("dtstamp") != stamps[row.source]
            or str(component["summary"]) != row.name
            or int(component["sequence"]) != row.sequence
            or str(component["url"]) != str(row.source_url)
            or str(component["status"]) != expected_status
        ):
            raise ValueError(f"iCalendar event disagrees with schedule snapshot: {row.id}")
    if len(seen) != len(events):
        raise ValueError("iCalendar must contain exactly one entry for each event")


def _attributed_history_forecasts(history: dict) -> list[Forecast]:
    return [
        Forecast(
            event_id=point["event_id"], series_id=series["id"], consensus=point["consensus"],
            source_url=point["forecast_source"], as_of=point["forecast_as_of"],
        )
        for series in history["series"] for point in series["points"]
        if point["consensus"] is not None
    ]


def _check_history(
    root: Path, events: list[Event], forecasts: Iterable[Forecast] | None, snapshot_at: datetime,
) -> tuple[dict, int]:
    history = _json(root, "analytics/history.json")
    if _instant(history["generated_at"]) != snapshot_at:
        raise ValueError("History generation timestamp disagrees with calendar snapshot")
    attributed = forecasts if forecasts is not None else _attributed_history_forecasts(history)
    expected = summarize_history(events, _instant(history["generated_at"]), attributed)
    if history != expected:
        raise ValueError("History JSON disagrees with the staged events or forecasts")

    expected_rows = list(_export_rows(history))
    with _inside(root, "analytics/history.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        csv_rows = [{name: "" if field is None else str(field) for name, field in row.items()}
                    for row in expected_rows]
        if reader.fieldnames != SCHEMA.names or list(reader) != csv_rows:
            raise ValueError("History CSV disagrees with history JSON")
    arrow = pq.read_table(_inside(root, "analytics/history.parquet"))
    if arrow.schema != SCHEMA or arrow.to_pylist() != expected_rows:
        raise ValueError("History Parquet disagrees with history JSON")
    return history, len(expected_rows)


def _briefs(root: Path) -> dict[str, bytes]:
    directory = _inside(root, "research/briefs", directory=True)
    files = {}
    for entry in directory.iterdir():
        match = VERSION_NAME.fullmatch(entry.name)
        if match is None or not entry.is_file() or entry.is_symlink():
            raise ValueError(f"Invalid Markdown archive entry: {entry.name}")
        document = entry.read_bytes()
        if hashlib.sha256(document).hexdigest()[:16] != match[1]:
            raise ValueError(f"Markdown version hash disagrees with contents: {entry.name}")
        files[entry.name] = document
    return files


def _check_report_content(report: dict, expected: dict):
    excludes = {"sections", "ai_options"}
    if any(report.get(key) != value for key, value in expected.items() if key not in excludes):
        raise ValueError(f"Report contents disagree with source-derived brief: {report['id']}")
    sections = expected["sections"]
    approval = report.get("approval")
    if report.get("ai") is not None:
        draft = Draft.model_validate(approval)
        verify_draft(draft, expected)
        if report["ai"] != {"provider": draft.provider, "model": draft.model}:
            raise ValueError(f"Report AI disclosure disagrees with approval: {report['id']}")
        sections = [
            *sections,
            {"title": "Reviewed AI-assisted commentary",
             "paragraphs": [expected["ai_options"][option] for option in draft.selected]},
        ]
    elif approval is not None:
        raise ValueError(f"Approval is present without an AI disclosure: {report['id']}")
    if (report["sections"] != sections or "ai_options" in report
            or report["format_version"] != FORMAT_VERSION or report["disclaimer"] != DISCLAIMER):
        raise ValueError(f"Report sections or disclosures are invalid: {report['id']}")


def _check_research(root: Path, events: dict[str, Event], history: dict, briefs: dict[str, bytes]) -> int:
    reports = _json(root, "research/reports.json")["reports"]
    links = _json(root, "research/index.json")["links"]
    event_list = list(events.values())
    validate_reports(reports, event_list, history)
    if links != {report["event_id"]: report["id"] for report in reports}:
        raise ValueError("Research index must map each confirmed event to its brief")

    for row in event_list:
        if row.release is not None:
            if row.release.published_date != row.source_date:
                raise ValueError(f"Bulletin publication date disagrees with calendar: {row.id}")
            if row.status != "published" or row.report_url != f"#research/{links[row.id]}":
                raise ValueError(f"Calendar event is missing its published research link: {row.id}")
        elif row.status == "published" or row.report_url is not None:
            raise ValueError(f"Calendar event links to research before it has a verified bulletin: {row.id}")

    expected = {report["id"]: report for report in build_reports(event_list, history)}
    by_source = {report["source_url"]: report for report in reports}
    for report in reports:
        key = report["id"]
        if key not in expected:
            raise ValueError(f"Brief ID does not match its confirmed event: {key}")
        _check_report_content(report, expected[key])
        related = [
            {field: earlier[field] for field in ("id", "title", "period")}
            for citation in report["sources"]
            if (earlier := by_source.get(citation["url"])) and earlier["published_date"] < report["published_date"]
        ]
        if report["related"] != related:
            raise ValueError(f"Report conflicts with its linked earlier research: {key}")
        version = report["version"]
        filename = f"{key}-{version}.md"
        if filename not in briefs or report["markdown_path"] != f"calendar/research/briefs/{filename}":
            raise ValueError(f"Report Markdown path is missing or invalid: {key}")
        if briefs[filename] != render_markdown(report):
            raise ValueError(f"Report Markdown disagrees with its public brief: {key}")
    return len(reports)


def _check_previous(previous: Path, events: dict[str, Event], briefs: dict[str, bytes]):
    archive = previous / "research"
    expected_paths = (archive / "briefs", archive / "index.json", archive / "reports.json")
    if any(path.exists() or path.is_symlink() for path in expected_paths):
        for name, document in _briefs(previous).items():
            if briefs.get(name) != document:
                raise ValueError(f"Previously published Markdown is missing or changed: {name}")
    for key, row in _events(_json(previous, "events.json")).items():
        if row.release is None:
            continue
        candidate = events.get(key)
        if candidate is None or candidate.release != row.release or candidate.release_retrieved_at != row.release_retrieved_at:
            raise ValueError(f"Previously verified bulletin is missing or changed: {key}")


def validate_publication(
    staged: Path, previous: Path | None = None, *, forecasts: Iterable[Forecast] | None = None,
) -> dict[str, int]:
    """Read the generated files again and reject inconsistent or rewritten publications."""
    try:
        root = staged.resolve()
        snapshot = _json(root, "events.json")
        events = _events(snapshot)
        snapshot_at = _instant(snapshot["generated_at"])
        publication_day = snapshot_at.astimezone(EASTERN).date()
        for row in events.values():
            if row.release is None:
                continue
            if row.release.published_date > publication_day:
                raise ValueError("Calendar snapshot contains a verified bulletin dated after generation")
            retrieved = row.release_retrieved_at
            if retrieved and (retrieved > snapshot_at
                              or retrieved.astimezone(EASTERN).date() < row.release.published_date
                              or (row.scheduled_at and retrieved < row.scheduled_at)):
                raise ValueError(f"Bulletin retrieval timestamp is outside the publication window: {row.id}")
        _check_calendar(root, snapshot, events)
        if (root / "markets.json").exists():
            markets = read_markets(_inside(root, "markets.json"))
            if markets.observed_date and markets.observed_date > publication_day:
                raise ValueError("Treasury snapshot contains a future observation")
            if markets.retrieved_at and markets.retrieved_at > snapshot_at:
                raise ValueError("Treasury retrieval timestamp is later than publication")
        history, history_count = _check_history(root, list(events.values()), forecasts, snapshot_at)
        briefs = _briefs(root)
        report_count = _check_research(root, events, history, briefs)
        if previous is not None and previous.exists():
            _check_previous(previous.resolve(), events, briefs)
    except (OSError, KeyError, TypeError, AttributeError, AIError) as error:
        raise ValueError(f"Invalid publication bundle: {error}") from error

    return {
        "events": len(events), "confirmed_releases": report_count, "briefs": report_count,
        "history_rows": history_count, "markdown_versions": len(briefs),
    }
