import json
from datetime import UTC, date, datetime

import pytest

from macro_terminal.analytics import Forecast, summarize_history
from macro_terminal.models import Event, ReleaseData, ReleaseMetric
from macro_terminal.reports import build_reports
from macro_terminal.research import (
    approve_draft, export_reports, fingerprint, request_drafts, validate_reports,
)
from macro_terminal.research_ai import AIConfig, AIError


@pytest.fixture
def official_report():
    day = date(2026, 11, 6)
    now = datetime(2026, 11, 7, tzinfo=UTC)
    url = "https://www.bls.gov/news.release/archives/empsit_11062026.htm"
    event = Event(
        id="payrolls:one", indicator="payrolls", name="Nonfarm Payrolls", title="Employment Situation",
        source="bls", agency="Bureau of Labor Statistics", category="Labor market", country="US",
        impact="high", units="Thousands of jobs", source_url=url, source_date=day,
        scheduled_at=datetime(2026, 11, 6, 13, 30, tzinfo=UTC),
        release_retrieved_at=now,
        release=ReleaseData(published_date=day, period="October 2026", url=url, metrics=[
            ReleaseMetric(label="Total nonfarm payrolls", units="Thousands of jobs", actual=165, previous=29, revised=60),
        ]),
    )
    events = [event]
    history = summarize_history(events, now)
    [report] = build_reports(events, history)
    return event, history, report


def test_independent_validator_rejects_figure_and_citation_tampering(official_report):
    event, history, report = official_report
    validate_reports([report], [event], history)
    report["figures"][0]["actual"] += 1
    with pytest.raises(ValueError, match="figures disagree"):
        validate_reports([report], [event], history)
    report["figures"][0]["actual"] -= 1
    report["sources"] = []
    with pytest.raises(ValueError, match="citation disagrees"):
        validate_reports([report], [event], history)


def test_optional_forecast_requires_exact_evidence(official_report):
    event, history, _ = official_report
    forecast = Forecast(
        event_id=event.id, series_id=history["series"][0]["id"], consensus=150,
        source_url="https://example.org/survey", as_of=datetime(2026, 11, 6, 13, tzinfo=UTC),
    )
    history = summarize_history([event], datetime(2026, 11, 7, tzinfo=UTC), [forecast])
    [report] = build_reports([event], history)
    validate_reports([report], [event], history)
    assert report["figures"][0]["surprise"] == 15
    report["figures"][0]["consensus"] = 151
    with pytest.raises(ValueError, match="unsupported"):
        validate_reports([report], [event], history)


def test_deterministic_report_is_stable_and_approval_creates_new_version(tmp_path, official_report, monkeypatch):
    _, _, report = official_report
    output, state = tmp_path / "archive", tmp_path / "private"
    reports_json = output / "reports.json"
    export_reports([report], output, state)
    original = reports_json.read_bytes()
    [base] = json.loads(original)["reports"]
    document = output / "briefs" / base["markdown_path"].split("/")[-1]
    assert "165" in document.read_text() and "29" in document.read_text() and "60" in document.read_text()
    assert "ai_options" not in base
    option = next(iter(report["ai_options"]))
    monkeypatch.setattr("macro_terminal.research.select_commentary", lambda *_: [option])
    config = AIConfig("openai", "test-model", "nonsecret")
    assert request_drafts(config, [report], state, 1) == 1
    [draft] = (state / "drafts").glob("*.json")
    assert draft.stem == fingerprint(json.loads(draft.read_bytes()))
    export_reports([report], output, state)
    assert reports_json.read_bytes() == original

    approve_draft(state, draft.stem, {report["id"]: report})
    export_reports([report], output, state)
    [reviewed] = json.loads(reports_json.read_bytes())["reports"]
    assert reviewed["ai"] == {"provider": "openai", "model": "test-model"}
    assert reviewed["version"] != base["version"]
    assert reviewed["approval"]["selected"] == [option]
    # A fresh scheduled runner can carry the reviewed version forward from public data.
    export_reports([report], output, tmp_path / "unconfigured-runner")
    assert json.loads(reports_json.read_bytes())["reports"] == [reviewed]
    assert document.exists()  # Keeping the original immutable makes old Markdown links work.
    assert reviewed["sections"][-1]["paragraphs"] == [report["ai_options"][option]]
    report["title"] += " updated"
    with pytest.raises(ValueError, match="different report version"):
        approve_draft(state, draft.stem, {report["id"]: report})


def test_provider_failure_leaves_deterministic_version(tmp_path, official_report, monkeypatch):
    _, _, report = official_report

    def fail(*_):
        raise AIError("Provider unavailable")

    monkeypatch.setattr("macro_terminal.research.select_commentary", fail)
    output, state = tmp_path / "archive", tmp_path / "private"
    export_reports([report], output, state)
    old = (output / "reports.json").read_bytes()
    assert request_drafts(AIConfig("anthropic", "test-model", "nonsecret"), [report], state, 1) == 0
    assert list((state / "drafts").iterdir()) == []
    export_reports([report], output, state)
    assert (output / "reports.json").read_bytes() == old
