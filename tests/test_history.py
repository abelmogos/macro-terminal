from datetime import date

import pytest

from macro_terminal.history import GDP_LABEL, GDP_UNITS, WAGE_LABEL, WAGE_UNITS, build_history
from macro_terminal.models import Event, ReleaseData, ReleaseMetric


def bulletin(
    indicator, period, day, actual, label, units, *, previous=None, revised=None, estimate=None,
    extra_metrics=(), consensus=None,
):
    source_date = date.fromisoformat(day)
    metric = ReleaseMetric(label=label, units=units, actual=actual, previous=previous, revised=revised)
    release = ReleaseData(
        published_date=source_date, period=period, url="https://example.gov/release",
        metrics=[metric, *extra_metrics],
    )
    title = f"GDP ({estimate}), {period}" if estimate else label
    return Event(
        id=f"{indicator}:{day}", indicator=indicator, name=indicator, title=title, source="example",
        agency="Example authority", category="Economy", impact="high", units=units, country="US",
        source_url=release.url, source_date=source_date, period=period, release=release,
        actual=actual if isinstance(actual, (int, float)) else None, consensus=consensus,
    )


def gdp(quarter, year, day, actual, **kwargs):
    suffix = ("st", "nd", "rd", "th")[quarter - 1]
    estimate = kwargs.pop("estimate", "Advance Estimate")
    return bulletin("gdp", f"{quarter}{suffix} Quarter {year}", day, actual, GDP_LABEL, GDP_UNITS,
                    estimate=estimate, **kwargs)


def test_keeps_distinct_inflation_units_and_normalizes_combined_bulletin():
    october = bulletin(
        "pce", "October 2025", "2025-11-26", 0.3, "PCE price index", "% m/m", consensus=0.2,
        extra_metrics=[ReleaseMetric(label="PCE price index", units="% y/y", actual=2.8)],
    )
    combined = bulletin(
        "pce", "December and January 2026", "2026-02-25", 0.2, "PCE price index (January)", "% m/m",
        previous=0.4,
    )
    series = build_history([combined, october])
    monthly, annual = series
    assert monthly["id"] != annual["id"]
    assert [point["observation_date"] for point in monthly["points"]] == ["2025-10-01", "2026-01-01"]
    assert monthly["points"][0]["consensus"] is None
    assert monthly["points"][1]["period"] == "January 2026"
    assert monthly["points"][1]["previous"] == 0.4
    assert annual["points"][0]["consensus"] is None
    assert monthly["cadence"] == annual["cadence"] == "monthly"


def test_gdp_keeps_vintages_and_converts_annualized_growth_and_prior_pairs():
    advance = gdp(4, 2025, "2026-01-27", 4.1)
    second = gdp(4, 2025, "2026-02-27", -4.0, estimate="Second Estimate", previous=1.3, revised=1.5)
    series = {item["units"]: item for item in build_history([second, advance])}
    raw = series[GDP_UNITS]["points"]
    assert [point["observation_date"] for point in raw] == ["2025-10-01", "2025-10-01"]
    assert [point["estimate"] for point in raw] == ["Advance Estimate", "Second Estimate"]
    assert raw[1]["previous"] == 1.3 and raw[1]["revised"] == 1.5
    converted = series["% q/q"]["points"][1]
    assert converted["actual"] == pytest.approx(100 * (0.96 ** 0.25 - 1))
    assert converted["previous"] == pytest.approx(100 * (1.013 ** 0.25 - 1))
    assert converted["revised"] == pytest.approx(100 * (1.015 ** 0.25 - 1))
    assert converted["derived"]
    assert "% y/y" not in series


def test_gdp_annual_growth_respects_gaps_and_availability_by_release_date():
    first = gdp(1, 2025, "2025-04-27", 4.0)
    second = gdp(2, 2025, "2025-07-27", 3.0, previous=4.0, revised=4.1)
    third = gdp(3, 2025, "2025-10-27", 2.0)
    fourth = gdp(4, 2025, "2026-01-27", 1.0, previous=2.0, revised=1.6)
    later_third = gdp(3, 2025, "2026-02-15", 2.4, estimate="Updated Estimate")
    later_fourth = gdp(4, 2025, "2026-02-27", 1.1, estimate="Second Estimate")
    all_releases = [later_fourth, later_third, fourth, third, second, first]
    annual = next(item for item in build_history(all_releases) if item["units"] == "% y/y")
    assert annual["label"] == "Estimated real GDP growth"
    assert [point["published_date"] for point in annual["points"]] == ["2026-01-27", "2026-02-27"]
    assert annual["points"][0]["actual"] == pytest.approx(100 * ((1.041 * 1.03 * 1.016 * 1.01) ** 0.25 - 1))
    assert annual["points"][1]["actual"] == pytest.approx(100 * ((1.041 * 1.03 * 1.024 * 1.011) ** 0.25 - 1))
    assert "% y/y" not in {item["units"] for item in build_history([first, third, fourth])}


def test_earnings_use_comparable_levels_and_leave_missing_periods_out():
    previous_year = bulletin("payrolls", "March 2025", "2025-04-05", 30, WAGE_LABEL, WAGE_UNITS)
    current = bulletin("payrolls", "March 2026", "2026-04-05", 33, WAGE_LABEL, WAGE_UNITS, previous=32)
    intervening = bulletin("payrolls", "April 2026", "2026-05-05", 35, WAGE_LABEL, WAGE_UNITS, previous=33)
    series = {item["units"]: item for item in build_history([current, previous_year, intervening])}
    monthly = series["% m/m, seasonally adjusted"]["points"]
    annual = series["% y/y, seasonally adjusted"]["points"]
    assert len(monthly) == 2
    assert monthly[0]["actual"] == pytest.approx(100 * (33 / 32 - 1))
    assert len(annual) == 1 and annual[0]["actual"] == pytest.approx(10)


def test_fomc_range_keeps_both_bounds_and_meeting_day():
    row = bulletin("fomc", "March 17–18, 2026", "2026-03-18", (3.5, 3.75),
                   "Federal funds rate target range", "Percent")
    series, = build_history([row])
    assert series["cadence"] == "meeting"
    assert series["points"][0]["observation_date"] == "2026-03-18"
    assert series["points"][0]["actual"] == [3.5, 3.75]
