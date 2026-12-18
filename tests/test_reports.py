import re
from datetime import UTC, date, datetime

from macro_terminal.analytics import Forecast, summarize_history
from macro_terminal.models import Event, ReleaseData, ReleaseMetric
from macro_terminal.reports import build_reports

GDP_LABEL = "Real GDP growth"
GDP_UNITS = "% q/q, annualized"
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def _event(
    indicator, day, period, label, units, actual, *, previous=None, revised=None,
    title=None, other_metrics=(), forecast=None,
):
    instant = datetime.fromisoformat(f"{day}T13:30:00+00:00")
    data = ReleaseData(
        published_date=date.fromisoformat(day), period=period, url=f"https://example.gov/bulletins/{indicator}-{day}",
        metrics=[ReleaseMetric(label=label, units=units, actual=actual, previous=previous, revised=revised),
                 *other_metrics],
    )
    return Event(
        id=f"{indicator}:{day}", indicator=indicator, name=indicator.upper(), title=title or indicator,
        source="example", agency="Example", country="US", category="Economy", impact="high",
        units=units, source_url=data.url, source_date=data.published_date, scheduled_at=instant,
        period=period, release=data, release_retrieved_at=NOW, consensus=forecast,
        actual=actual if isinstance(actual, float) else None,
    )


def _gdp(day, period, stage, actual, **kwargs):
    return _event(
        "gdp", day, period, GDP_LABEL, GDP_UNITS, actual,
        title=f"GDP ({stage} Estimate), {period}", **kwargs,
    )


def _paragraphs(report, section):
    return " ".join(next(section_["paragraphs"] for section_ in report["sections"] if section_["title"] == section))


def test_report_preserves_vintage_and_compares_only_available_data():
    previous_stage = _gdp("2026-10-29", "3rd Quarter 2026", "Advance", 3.4)
    previous_quarter = _gdp("2026-08-26", "2nd Quarter 2026", "Second", 2.2)
    release = _gdp("2026-11-25", "3rd Quarter 2026", "Second", 4.3, previous=2.2, revised=2.4)
    future = _gdp("2026-12-23", "3rd Quarter 2026", "Third", 999.9)
    future_revision = _gdp("2026-12-31", "2nd Quarter 2026", "Second", 1000.1)
    events = [release, future, previous_stage, previous_quarter, future_revision]
    report = next(row for row in build_reports(events, summarize_history(events, NOW)) if row["event_id"] == release.id)

    assert re.fullmatch(r"gdp-2026-11-25-[a-f0-9]{12}", report["id"])
    assert "Second Estimate" in report["title"]
    assert report["history_url"] == "#history/gdp-real-gdp-growth-q-q-annualized"
    narrative = _paragraphs(report, "Historical analysis")
    assert "2.2% for 2nd Quarter 2026" in narrative
    assert "revised Real GDP growth for the preceding period from 2.2% to 2.4%" in narrative
    assert "advance estimate had this period at 3.4%" in narrative
    assert "0.9 percentage points higher" in narrative
    explanation = _paragraphs(report, "What this means")
    assert "produced more" in explanation and "grew faster" in explanation
    assert "same quarter was revised from 3.4% to 4.3%" in explanation
    assert "999.9" not in narrative and "1,000.1" not in narrative
    assert {entry["url"] for entry in report["sources"]} == {
        str(row.release.url) for row in (release, previous_stage, previous_quarter)
    }
    assert set(report["ai_options"]) == {"momentum", "comparison", "policy", "risks"}


def test_report_only_uses_attributed_exact_series_forecast():
    release = _gdp("2026-11-25", "3rd Quarter 2026", "Second", 4.3, forecast=99.0)
    history = summarize_history([release], NOW)
    report, = build_reports([release], history)
    assert report["figures"][0]["consensus"] is None

    series = next(row for row in history["series"] if row["units"] == GDP_UNITS)
    forecast = Forecast(
        event_id=release.id, series_id=series["id"], consensus=4.0, source_url="https://example.org/forecast",
        as_of=datetime(2026, 11, 24, tzinfo=UTC),
    )
    report, = build_reports([release], summarize_history([release], NOW, [forecast]))
    headline = report["figures"][0]
    assert headline["consensus"] == 4.0 and headline["surprise"] == 0.3
    assert headline["forecast_source"] == str(forecast.source_url)
    assert headline["forecast_as_of"] == forecast.as_of.isoformat()
    assert "0.3 percentage points above the attributed forecast" in _paragraphs(report, "Executive summary")


def test_report_handles_fed_range_and_factual_market_limits():
    label = "Federal funds rate target range"
    prior = _event("fomc", "2026-09-16", "September 15–16, 2026", label, "Percent", (4.0, 4.25))
    current = _event("fomc", "2026-10-28", "October 27–28, 2026", label, "Percent", (3.75, 4.0))
    reports = build_reports([prior, current], summarize_history([prior, current], NOW))
    latest = reports[0]
    assert latest["figures"][0]["actual"] == [3.75, 4.0]
    assert "3.75% to 4%" in _paragraphs(latest, "Executive summary")
    assert "4% to 4.25%" in _paragraphs(latest, "Historical analysis")
    assert "lowered its target range" in _paragraphs(latest, "What this means")
    assert "Verified market prices" in _paragraphs(latest, "Financial market reaction")
    assert "Key risks" in _paragraphs(latest, "Forward-looking scenarios")


def test_report_omits_unverified_events_and_keeps_cpi_basis():
    cpi = _event(
        "cpi", "2026-11-10", "October 2026", "Headline CPI (monthly)",
        "% month over month, seasonally adjusted", 0.4,
        other_metrics=[ReleaseMetric(label="Core CPI (annual)", units="% year over year, unadjusted", actual=2.7)],
    )
    unsupported = cpi.model_copy(update={"indicator": "unsupported"})
    postponed = cpi.model_copy(update={"status": "postponed"})
    missing = cpi.model_copy(update={"release": None})
    report, = build_reports([cpi, unsupported, postponed, missing], summarize_history([cpi], NOW))
    assert "0.4% (month over month, seasonally adjusted)" in _paragraphs(report, "Executive summary")
    assert "2.7% (year over year, unadjusted)" in _paragraphs(report, "Detailed economic analysis")
    assert report["scheduled_at"] == cpi.scheduled_at.isoformat()
    assert report["retrieved_at"] == NOW.isoformat()


def test_expansion_briefs_use_new_exact_series_and_secondary_figures():
    monthly = "% month over month, seasonally adjusted"
    ppi = _event(
        "ppi", "2026-11-13", "October 2026", "Headline PPI (monthly)", monthly, 0.3,
        other_metrics=[ReleaseMetric(label="Final demand goods PPI (monthly)", units=monthly, actual=0.5)],
    )
    jolts = _event(
        "jolts", "2026-11-03", "September 2026", "Total nonfarm job openings",
        "Thousands of openings, seasonally adjusted", 7523,
        other_metrics=[ReleaseMetric(label="Total nonfarm hires", units="Thousands, seasonally adjusted", actual=5200)],
    )
    reports = {row["indicator"]: row for row in build_reports([ppi, jolts], summarize_history([ppi, jolts], NOW))}
    assert reports["ppi"]["history_url"].startswith("#history/ppi-headline-ppi-monthly")
    assert "0.5%" in _paragraphs(reports["ppi"], "Detailed economic analysis")
    assert reports["jolts"]["history_url"].startswith("#history/jolts-total-nonfarm-job-openings")
    assert "7,523 thousand openings" in _paragraphs(reports["jolts"], "Executive summary")
    assert "5,200 thousand" in _paragraphs(reports["jolts"], "Detailed economic analysis")


def test_meaning_distinguishes_slower_positive_growth_from_a_decline():
    slowing = _gdp("2026-11-25", "3rd Quarter 2026", "Second", 2.3, previous=2.1, revised=2.4)
    contraction = _gdp("2026-10-29", "3rd Quarter 2026", "Advance", -0.5, previous=2.4)
    release_reports = {
        report["event_id"]: report
        for report in build_reports([slowing, contraction], summarize_history([slowing, contraction], NOW))
    }
    slowing_meaning = _paragraphs(release_reports[slowing.id], "What this means")
    assert "produced more" in slowing_meaning and "grew more slowly" in slowing_meaning
    assert "produced less" in _paragraphs(release_reports[contraction.id], "What this means")


def test_meaning_uses_the_published_price_comparison_period():
    monthly = _event(
        "cpi", "2026-11-10", "October 2026", "Headline CPI (monthly)",
        "% month over month, seasonally adjusted", 0.4, previous=0.6,
    )
    annual = _event(
        "cpi", "2026-10-14", "September 2026", "Headline CPI (annual)",
        "% year over year, unadjusted", -0.1, previous=0.2,
    )
    newest, older = build_reports([monthly, annual], summarize_history([monthly, annual], NOW))
    monthly_meaning = _paragraphs(newest, "What this means")
    assert "higher than the previous month" in monthly_meaning and "rose at a slower pace" in monthly_meaning
    assert "lower than a year earlier" in _paragraphs(older, "What this means")
