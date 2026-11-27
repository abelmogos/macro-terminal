from datetime import UTC, date, datetime
from pathlib import Path

import yaml
from icalendar import Calendar

from macro_terminal.models import Indicator, Source
from macro_terminal.sources import fed_times, parse_fed, parse_ics
from macro_terminal.store import Store

SOURCES = {key: Source.model_validate(value) for key, value in
           yaml.safe_load(Path("config/sources.yaml").read_text()).items()}
INDICATORS = {row["id"]: Indicator.model_validate(row) for row in
              yaml.safe_load(Path("config/indicators.yaml").read_text())}
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def feed(*events):
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//EN\r\n" +
            "".join("BEGIN:VEVENT\r\n" + "\r\n".join(entries) + "\r\nEND:VEVENT\r\n" for entries in events) +
            "END:VCALENDAR\r\n").encode()


def bls():
    return parse_ics(feed(
        ["UID:test-uid", "SEQUENCE:1", "SUMMARY:Employment Situation",
         "DTSTART;TZID=US-Eastern:20260306T083000"],
        ["UID:test-uid", "SEQUENCE:2", "SUMMARY:Employment Situation",
         "DTSTART;TZID=US-Eastern:20260313T083000"],
    ), [INDICATORS["payrolls"]], SOURCES["bls"])


def test_bls_keeps_latest_revision_and_uses_dst():
    row, = bls()
    assert row.scheduled_at == datetime(2026, 3, 13, 12, 30, tzinfo=UTC)
    assert row.period is None
    assert row.actual is None
    assert row.consensus is None


def test_bea_excludes_regional_gdp_and_uses_reporting_period():
    rows = parse_ics(feed(
        ["UID:national", r"SUMMARY:GDP (Second Estimate)\, 3rd Quarter 2026",
         "DTSTART:20261125T133000Z"],
        ["UID:regional", "SUMMARY:GDP by County", "DTSTART:20261125T133000Z"],
        ["UID:pce", r"SUMMARY:Personal Income and Outlays\, October 2026",
         "DTSTART:20261125T133000Z"],
    ), [INDICATORS["gdp"], INDICATORS["pce"]], SOURCES["bea"])
    assert [row.period for row in rows] == ["3rd Quarter 2026", "October 2026"]


def test_fed_cross_month_meeting_and_official_time():
    rows = parse_fed(b"""
        <div class="panel"><div class="panel-heading"><h4>2026 FOMC Meetings</h4></div>
        <div class="fomc-meeting"><div class="fomc-meeting__month">Apr/May</div>
        <div class="fomc-meeting__date">30-1*</div></div></div>
    """, [INDICATORS["fomc"]], SOURCES["fed"])
    assert rows[0].source_date == date(2026, 5, 1)
    assert rows[0].scheduled_at is None
    times = fed_times(b"""
        <div class="panel-unstyled"><div class="panel-body">
        <div class="col-xs-2"><p>2:00 p.m.</p></div>
        <div class="col-xs-7"><p>FOMC Meeting</p></div>
        <div class="col-xs-3"><p>1</p></div></div></div>
    """, 2026, 5)
    assert times == {date(2026, 5, 1): datetime(2026, 5, 1, 18, tzinfo=UTC)}


def test_snapshot_restore_and_reinstatement_preserve_identifier(tmp_path):
    row, = bls()
    with Store(tmp_path / "first.db") as db:
        db.merge("bls", [row], NOW)
        db.merge("bls", [row], NOW)
        assert len(db.read()) == 1
        db.merge("bls", [], NOW)
        assert db.read()[0].status == "postponed"
        db.export(tmp_path, NOW, [])
    with Store(tmp_path / "second.db") as db:
        db.restore(tmp_path / "events.json")
        assert db.read()[0].sequence == 1
        db.merge("bls", [row], NOW)
        db.export(tmp_path, NOW, [])
    item, = Calendar.from_ical((tmp_path / "macro-terminal.ics").read_bytes()).walk("VEVENT")
    assert str(item["uid"]) == f"{row.id}@macro-terminal"
    assert int(item["sequence"]) == 2


def test_older_event_stays_in_archive_and_time_does_not_confirm_release(tmp_path):
    row, = bls()
    after_release = datetime(2026, 3, 14, tzinfo=UTC)
    with Store(tmp_path / "calendar.db") as db:
        db.merge("bls", [row], NOW)
        db.merge("bls", [], after_release)
        db.export(tmp_path, after_release, [])
    with Store(tmp_path / "restored.db") as db:
        db.restore(tmp_path / "events.json")
        assert db.read()[0].status == "awaiting_release"


def test_bls_reporting_period_matches_official_date():
    from macro_terminal.sources import bls_periods

    raw = b"""
        <table><tr><th>Reference Month</th><th>Release Date</th><th>Release Time</th></tr>
        <tr><td>November 2026</td><td>Dec. 04, 2026</td><td>08:30 AM</td></tr></table>
    """
    assert bls_periods(raw) == {date(2026, 12, 4): "November 2026"}
