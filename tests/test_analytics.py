import csv
import json
from datetime import UTC, date, datetime

import pyarrow.parquet as pq
import pytest

from macro_terminal.analytics import Forecast, export_history, summarize_history
from macro_terminal.models import Event, ReleaseData, ReleaseMetric

NOW = datetime(2026, 11, 28, tzinfo=UTC)
GDP_SERIES = "gdp-real-gdp-growth-q-q-annualized"


def make_event(uid, indicator, published, period, title, metric):
    return Event(
        id=uid, indicator=indicator, name=indicator.upper(), title=title,
        source="bea" if indicator == "gdp" else "fed", agency="Publisher", country="US",
        category="Economy", impact="high", units=metric.units,
        source_url="https://example.org/bulletin", source_date=published,
        scheduled_at=datetime(published.year, published.month, published.day, 15, tzinfo=UTC),
        status="data_received",
        release=ReleaseData(
            published_date=published, period=period, url="https://example.org/bulletin", metrics=[metric],
        ),
    )


def test_historical_exports_preserve_gdp_vintages_and_rate_bounds(tmp_path):
    events = [
        make_event("advance", "gdp", date(2026, 10, 29), "3rd Quarter 2026", "GDP (Advance Estimate)",
                   ReleaseMetric(label="Real GDP growth", units="% q/q, annualized", actual=3.4)),
        make_event("second", "gdp", date(2026, 11, 25), "3rd Quarter 2026", "GDP (Second Estimate)",
                   ReleaseMetric(label="Real GDP growth", units="% q/q, annualized",
                                 actual=4.3, previous=2.0, revised=2.2)),
        make_event("meeting", "fomc", date(2026, 10, 28), "October 27-28, 2026", "FOMC Decision",
                   ReleaseMetric(label="Federal funds rate target range", units="Percent", actual=(3.75, 4))),
    ]
    snapshot = summarize_history(events, NOW)
    assert snapshot["schema_version"] == 1
    series = {row["id"]: row for row in snapshot["series"]}
    gdp = series[GDP_SERIES]
    assert [point["actual"] for point in gdp["points"]] == [3.4, 4.3]
    assert gdp["points"][-1]["revision"] == 0.2
    assert gdp["points"][-1]["vintage_change"] == 0.9
    assert gdp["points"][-1]["surprise"] is None
    assert gdp["stats"]["scalar"]["count"] == 1
    assert gdp["stats"]["scalar"]["change"] is None
    assert series["fomc-federal-funds-rate-target-range-percent"]["stats"]["lower"]["average"] == 3.75

    export_history(tmp_path, snapshot)
    regenerated = json.loads((tmp_path / "history.json").read_text())
    assert regenerated == snapshot
    rows = pq.read_table(tmp_path / "history.parquet").to_pylist()
    with (tmp_path / "history.csv").open(newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    assert len(csv_rows) == len(rows) == 5
    fed = next(row for row in rows if row["indicator"] == "fomc")
    assert (fed["actual"], fed["actual_lower"], fed["actual_upper"]) == (None, 3.75, 4.0)
    assert next(row for row in csv_rows if row["indicator"] == "fomc")["actual_lower"] == "3.75"


def test_consensus_must_match_series_and_precede_scheduled_release():
    event = make_event(
        "second", "gdp", date(2026, 11, 25), "3rd Quarter 2026", "GDP (Second Estimate)",
        ReleaseMetric(label="Real GDP growth", units="% q/q, annualized", actual=4.3),
    )
    forecast = Forecast(
        event_id=event.id, series_id=GDP_SERIES, consensus=4.0,
        source_url="https://example.org/survey", as_of=datetime(2026, 11, 25, 14, tzinfo=UTC),
    )
    snapshot = summarize_history([event], NOW, [forecast])
    point = next(series for series in snapshot["series"] if series["id"] == GDP_SERIES)["points"][0]
    assert point["surprise"] == 0.3
    assert point["surprise_z"] is None
    assert point["forecast_source"] == "https://example.org/survey"
    with pytest.raises(ValueError, match="pre-release"):
        summarize_history([event], NOW, [forecast.model_copy(update={"as_of": NOW})])
    with pytest.raises(ValueError, match="does not match"):
        summarize_history([event], NOW, [forecast.model_copy(update={"series_id": "wrong-series"})])
