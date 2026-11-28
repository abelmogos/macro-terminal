import hashlib
import json
import shutil
from datetime import UTC, date, datetime

import pytest

from macro_terminal.analytics import export_history, summarize_history
from macro_terminal.models import Event, ReleaseData, ReleaseMetric
from macro_terminal.publication_validation import validate_publication
from macro_terminal.reports import build_reports
from macro_terminal.research import export_reports, fingerprint
from macro_terminal.store import ics

NOW = datetime(2026, 11, 28, 14, tzinfo=UTC)
PUBLICATION_DATE = date(2026, 11, 6)
PUBLISHER = "https://www.bls.gov/news.release/archives/empsit_11062026.htm"
STAMP = {"bls": NOW.isoformat()}


def write_bundle(root, actual=165.0):
    current = Event(
        id="payrolls:current", indicator="payrolls", name="Nonfarm Payrolls", title="Employment Situation",
        source="bls", agency="Bureau of Labor Statistics", category="Labor market",
        country="US", impact="high", units="Thousands of jobs", source_url=PUBLISHER,
        source_date=PUBLICATION_DATE, scheduled_at=datetime(2026, 11, 6, 13, 30, tzinfo=UTC),
        status="published", release_retrieved_at=NOW,
        release=ReleaseData(
            published_date=PUBLICATION_DATE, period="October 2026", url=PUBLISHER,
            metrics=[ReleaseMetric(label="Total nonfarm payrolls", units="Thousands of jobs", actual=actual)],
        ),
    )
    upcoming = current.model_copy(update={
        "id": "payrolls:future", "source_date": date(2026, 12, 4), "scheduled_at": None,
        "status": "scheduled", "release": None, "release_retrieved_at": None,
    })
    events = [current, upcoming]
    history = summarize_history(events, NOW)
    reports = build_reports(events, history)
    current.report_url = f"#research/{reports[0]['id']}"

    root.mkdir(exist_ok=True)
    (root / "events.json").write_text(json.dumps({
        "schema_version": 1, "sources": STAMP, "generated_at": NOW.isoformat(),
        "events": [row.model_dump(mode="json") for row in events],
    }), encoding="utf-8")
    (root / "macro-terminal.ics").write_bytes(ics(events, STAMP))
    export_history(root / "analytics", history)
    export_reports(reports, root / "research", root.parent / "private")
    return reports


@pytest.fixture
def stage(tmp_path):
    root = tmp_path / "stage"
    write_bundle(root)
    return root


def mutate_json(path, transform):
    value = json.loads(path.read_bytes())
    transform(value)
    path.write_text(json.dumps(value), encoding="utf-8")


def test_accepts_consistent_bundle_and_reports_exact_counts(stage):
    assert validate_publication(stage) == {
        "events": 2, "confirmed_releases": 1, "briefs": 1, "history_rows": 1, "markdown_versions": 1,
    }


def test_rejects_duplicate_calendar_event(stage):
    mutate_json(stage / "events.json", lambda snapshot: snapshot["events"].append(snapshot["events"][0]))
    with pytest.raises(ValueError, match="duplicate event"):
        validate_publication(stage)


def test_rejects_i_calendar_start_mismatch(stage):
    path = stage / "macro-terminal.ics"
    data = path.read_bytes().replace(b"DTSTART:20261106T133000Z", b"DTSTART:20261106T140000Z")
    path.write_bytes(data)
    with pytest.raises(ValueError, match="iCalendar event disagrees"):
        validate_publication(stage)


def test_rejects_unsourced_history_and_corrupted_download(stage):
    path = stage / "analytics/history.json"

    def change_figure(value):
        value["series"][0]["points"][0]["actual"] += 1

    mutate_json(path, change_figure)
    with pytest.raises(ValueError, match="History JSON disagrees"):
        validate_publication(stage)
    write_bundle(stage)
    csv_path = stage / "analytics/history.csv"
    csv_path.write_text(csv_path.read_text().replace("165.0", "166.0"))
    with pytest.raises(ValueError, match="History CSV disagrees"):
        validate_publication(stage)


def test_rejects_research_without_exact_index_and_calendar_link(stage):
    index = stage / "research/index.json"
    mutate_json(index, lambda value: value["links"].clear())
    with pytest.raises(ValueError, match="Research index"):
        validate_publication(stage)
    write_bundle(stage)
    mutate_json(stage / "events.json", lambda value: value["events"][0].update(report_url=None))
    with pytest.raises(ValueError, match="missing its published research link"):
        validate_publication(stage)


def test_rejects_markdown_path_escape_and_tampered_document(stage):
    path = stage / "research/reports.json"
    mutate_json(path, lambda value: value["reports"][0].update(markdown_path="../index.json"))
    with pytest.raises(ValueError, match="Markdown path"):
        validate_publication(stage)
    write_bundle(stage)
    [document] = (stage / "research/briefs").iterdir()
    document.write_bytes(document.read_bytes() + b"modified")
    with pytest.raises(ValueError, match="version hash"):
        validate_publication(stage)


def test_rejects_symlink_in_markdown_archive(stage):
    [document] = (stage / "research/briefs").iterdir()
    external = stage.parent / document.name
    document.rename(external)
    document.symlink_to(external)
    with pytest.raises(ValueError, match="Invalid Markdown archive entry"):
        validate_publication(stage)


def test_preserves_old_versions_and_immutable_confirmed_figures(stage, tmp_path):
    previous = tmp_path / "previous"
    shutil.copytree(stage, previous)
    archive = stage / "research/briefs"
    prior_version = b"Earlier approved release briefing."
    name = f"old-report-{hashlib.sha256(prior_version).hexdigest()[:16]}.md"
    (archive / name).write_bytes(prior_version)
    (previous / "research/briefs" / name).write_bytes(prior_version)
    assert validate_publication(stage, previous)["markdown_versions"] == 2
    (archive / name).unlink()
    with pytest.raises(ValueError, match="Previously published Markdown"):
        validate_publication(stage, previous)
    (archive / name).write_bytes(prior_version)

    write_bundle(stage, actual=166.0)
    with pytest.raises(ValueError, match="Previously verified bulletin"):
        validate_publication(stage, previous)


def test_accepts_calendar_only_prior_snapshot_but_requires_declared_archive(stage, tmp_path):
    previous = tmp_path / "previous"
    previous.mkdir()
    shutil.copy2(stage / "events.json", previous / "events.json")
    assert validate_publication(stage, previous)["briefs"] == 1

    (previous / "research").mkdir()
    shutil.copy2(stage / "research/index.json", previous / "research/index.json")
    with pytest.raises(ValueError, match="Missing or invalid publication path"):
        validate_publication(stage, previous)


def test_requires_exact_approval_for_public_ai_commentary(stage):
    reports = write_bundle(stage)
    report, = reports
    accepted = next(iter(report["ai_options"]))
    state = stage.parent / "private"
    (state / "approved").mkdir(parents=True)
    approval_path = state / "approved" / f'{report["id"]}.json'
    approval_path.write_text(json.dumps({
        "report_id": report["id"], "report_digest": fingerprint(report),
        "provider": "openai", "model": "test-model", "selected": [accepted],
    }), encoding="utf-8")
    export_reports(reports, stage / "research", state)
    assert validate_publication(stage)["markdown_versions"] == 2

    def change_choice(snapshot):
        snapshot["reports"][0]["approval"]["selected"] = ["unknown-key"]

    mutate_json(stage / "research/reports.json", change_choice)
    with pytest.raises(ValueError, match="unapproved commentary"):
        validate_publication(stage)


@pytest.mark.parametrize("retrieved", ["2026-11-06T13:29:59+00:00", "2026-11-29T00:00:00+00:00"])
def test_rejects_retrieval_outside_publication_window(stage, retrieved):
    mutate_json(stage / "events.json", lambda snapshot: snapshot["events"][0].update(release_retrieved_at=retrieved))
    with pytest.raises(ValueError, match="retrieval timestamp"):
        validate_publication(stage)
