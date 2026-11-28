import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from macro_terminal import publish
from macro_terminal.analytics import export_history, summarize_history
from macro_terminal.markets import refresh_markets
from macro_terminal.models import Event, ReleaseData, ReleaseMetric
from macro_terminal.store import Store

NOW = datetime(2026, 11, 27, 17, tzinfo=UTC)


def payroll(day, uid):
    return Event(
        id=uid, indicator="payrolls", name="Nonfarm Payrolls", title="Employment Situation",
        source="bls", agency="Bureau of Labor Statistics", country="US", category="Labor market",
        impact="high", units="Thousands of jobs", source_url="https://www.bls.gov/schedule/news_release/empsit.htm",
        source_date=day, scheduled_at=datetime(day.year, day.month, day.day, 13, 30, tzinfo=UTC),
    )


def bulletin(event, period, actual):
    return ReleaseData(
        published_date=event.source_date, period=period,
        url=f"https://www.bls.gov/news.release/archives/empsit_{event.source_date:%m%d%Y}.htm",
        metrics=[ReleaseMetric(
            label="Total nonfarm payrolls",
            units="Thousands of jobs, month over month, seasonally adjusted", actual=actual,
        )],
    )


def files(root):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


@pytest.fixture
def calendar(tmp_path, monkeypatch):
    def cached_markets(output, now, *, offline=False):
        return refresh_markets(output, now, offline=True)

    monkeypatch.setattr(publish, "refresh_markets", cached_markets)
    root = tmp_path / "calendar"
    confirmed = payroll(date(2026, 10, 2), "payrolls:september")
    due = payroll(date(2026, 11, 6), "payrolls:october")
    with Store(tmp_path / "seed.sqlite") as db:
        db.merge("bls", [confirmed, due], NOW)
        db.save_releases({confirmed.id: bulletin(confirmed, "September 2026", 29)}, NOW)
        db.export(root, NOW, [])
    return root, tmp_path / "private", due


def test_checked_stage_keeps_output_unchanged_and_replay_is_idempotent(calendar):
    root, state, _ = calendar
    before = files(root)
    assert publish.prepare_publication(root, state, [], 0, offline=True, check_only=True)["briefs"] == 1
    assert files(root) == before
    first = publish.prepare_publication(root, state, [], 0, offline=True)
    bundle = files(root)
    assert first["confirmed_releases"] == first["briefs"] == 1
    assert publish.prepare_publication(root, state, [], 0, offline=True) == first
    assert files(root) == bundle
    snapshot = json.loads((root / "events.json").read_bytes())
    rows = {row["id"]: row for row in snapshot["events"]}
    assert rows["payrolls:september"]["status"] == "published"
    assert rows["payrolls:september"]["report_url"].startswith("#research/")
    assert rows["payrolls:october"]["status"] == "awaiting_release"
    assert rows["payrolls:october"]["report_url"] is None


def test_confirmed_new_bulletin_adds_one_report_and_keeps_earlier_markdown(calendar, monkeypatch):
    root, state, due = calendar
    publish.prepare_publication(root, state, [], 0, offline=True)
    original = files(root / "research" / "briefs")

    def confirmed_refresh(database, staged, release_days, forecasts):
        assert release_days == 45
        with Store(database) as db:
            db.restore(staged / "events.json")
            seed = json.loads((staged / "events.json").read_bytes())
            now = datetime.fromisoformat(seed["generated_at"]) + timedelta(minutes=1)
            db.merge("bls", db.read(), now)
            db.save_releases({due.id: bulletin(due, "October 2026", 165)}, now)
            db.export(staged, now, [])
            export_history(staged / "analytics", summarize_history(db.read(), now, forecasts))
        return [], []

    monkeypatch.setattr(publish, "refresh_calendar", confirmed_refresh)
    after = publish.prepare_publication(root, state, [], 45)
    assert after["briefs"] == after["confirmed_releases"] == 2
    new = files(root / "research" / "briefs")
    assert original.items() <= new.items()
    assert len(new) == 2
    repeat = publish.prepare_publication(root, state, [], 45)
    assert repeat["briefs"] == after["briefs"]
    assert repeat["markdown_versions"] == after["markdown_versions"]
    assert files(root / "research" / "briefs") == new


def test_failed_sync_and_invalid_candidate_do_not_replace_public_files(calendar, monkeypatch):
    root, state, _ = calendar
    publish.prepare_publication(root, state, [], 0, offline=True)
    before = files(root)
    monkeypatch.setattr(publish, "refresh_calendar", lambda *_: (["bls"], []))
    with pytest.raises(ValueError, match="No official schedule source refreshed"):
        publish.prepare_publication(root, state, [], 45)
    assert files(root) == before

    def reject(*_, **__):
        raise ValueError("Invalid candidate")

    monkeypatch.setattr(publish, "validate_publication", reject)
    with pytest.raises(ValueError, match="Invalid candidate"):
        publish.prepare_publication(root, state, [], 0, offline=True)
    assert files(root) == before


def test_interrupted_install_restores_previous_tree(tmp_path, monkeypatch):
    output = tmp_path / "calendar"
    output.mkdir()
    (output / "events.json").write_text("prior")
    staged = tmp_path / "staged"
    staged.mkdir()
    backup = tmp_path / "backup"
    real_replace = publish.os.replace

    def replace(source: Path, dest: Path):
        if source == staged:
            raise OSError("Interrupted")
        real_replace(source, dest)

    monkeypatch.setattr(publish.os, "replace", replace)
    with pytest.raises(OSError, match="Interrupted"):
        publish.promote(staged, output, backup)
    assert (output / "events.json").read_text() == "prior"
    assert not backup.exists()


def test_verification_reads_actual_public_files_and_exact_manifest(calendar):
    root, state, _ = calendar
    expected = publish.prepare_publication(root, state, [], 0, offline=True)
    assert publish.verify_publication(root, []) == expected
    manifest = root / "publication.json"
    original = manifest.read_bytes()
    manifest.write_text(json.dumps({**expected, "briefs": 999}))
    with pytest.raises(ValueError, match="manifest disagrees"):
        publish.verify_publication(root, [])
    manifest.write_bytes(original)
    (root / "analytics" / "history.csv").write_text("corrupt")
    assert publish.prepare_publication(root, state, [], 0, offline=True, check_only=True)["briefs"] == 1
    with pytest.raises(ValueError, match="History CSV disagrees"):
        publish.verify_publication(root, [])
