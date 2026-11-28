from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from macro_terminal.models import Event, ReleaseData, ReleaseMetric
from macro_terminal.store import Store


def row() -> Event:
    return Event(
        id="fomc:2026-01-27", indicator="fomc", name="FOMC Decision", title="FOMC Decision",
        source="fed", agency="Federal Reserve", country="US", category="Monetary policy",
        impact="high", units="Percent target range", source_url="https://www.federalreserve.gov/",
        source_date=date(2026, 1, 28),
        scheduled_at=datetime(2026, 1, 28, 19, tzinfo=UTC),
    )


def bulletin(day: date) -> ReleaseData:
    return ReleaseData(
        published_date=day, period="January 27–28, 2026",
        url="https://www.federalreserve.gov/newsevents/pressreleases/monetary20260128a.htm",
        metrics=[ReleaseMetric(label="Target range", units="Percent", actual=(3.5, 3.75))],
    )


def test_release_must_match_event_date_and_cannot_be_added_before_its_time(tmp_path):
    event = row()
    before = datetime(2026, 1, 28, 18, tzinfo=UTC)
    after = datetime(2026, 1, 28, 20, tzinfo=UTC)
    with Store(tmp_path / "calendar.db") as db:
        db.merge("fed", [event], before)
        assert db.save_releases({event.id: bulletin(event.source_date)}, before) == 0
        assert db.save_releases({event.id: bulletin(date(2026, 1, 29))}, after) == 0
        assert db.read() == [event]


def test_confirmed_bulletin_survives_refresh_export_restore_and_reused_id(tmp_path):
    event = row()
    now = datetime(2026, 1, 28, 20, tzinfo=UTC)
    release = bulletin(event.source_date)
    with Store(tmp_path / "calendar.db") as db:
        db.merge("fed", [event], now)
        assert db.save_releases({event.id: release}, now) == 1
        assert db.save_releases({event.id: release}, now) == 0
        db.merge("fed", [event], now)
        new_date = date(2026, 3, 18)
        rescheduled = event.model_copy(update={"source_date": new_date, "scheduled_at": None})
        db.merge("fed", [rescheduled], now)
        db.merge("fed", [rescheduled], now)
        db.export(tmp_path, now, [])
    with Store(tmp_path / "restored.db") as db:
        db.restore(tmp_path / "events.json")
        rows = {entry.id: entry for entry in db.read()}
    saved = rows[event.id]
    new_listing = rows[f"{event.id}:{new_date}"]
    assert len(rows) == 2
    assert new_listing.source_date == new_date
    assert new_listing.release is None
    assert saved.release == release
    assert saved.release_retrieved_at == now
    assert saved.status == "data_received"
    assert saved.source_date == event.source_date
    assert saved.actual is None  # The typed metric preserves both range bounds.


def test_release_metric_rejects_inverted_ranges_and_non_finite_values():
    with pytest.raises(ValidationError):
        ReleaseMetric(label="Target range", units="Percent", actual=(4.0, 3.75))
    with pytest.raises(ValidationError):
        ReleaseMetric(label="CPI", units="Percent", actual=float("nan"))


def test_retimed_calendar_cannot_move_verified_bulletin_after_retrieval(tmp_path):
    event = row()
    now = datetime(2026, 1, 28, 20, tzinfo=UTC)
    later_time = datetime(2026, 1, 28, 21, tzinfo=UTC)
    with Store(tmp_path / "calendar.db") as db:
        db.merge("fed", [event], now)
        assert db.save_releases({event.id: bulletin(event.source_date)}, now) == 1
        db.merge("fed", [event.model_copy(update={"scheduled_at": later_time})], now)
        [confirmed] = db.read()
    assert confirmed.scheduled_at == event.scheduled_at
    assert confirmed.release_retrieved_at == now
    assert confirmed.release == bulletin(event.source_date)
