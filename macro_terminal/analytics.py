"""Compute quantitative history and emit downloadable datasets."""

import csv
import io
import json
from collections import defaultdict
from collections.abc import Iterable
from datetime import datetime
from itertools import combinations
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import AwareDatetime, BaseModel, Field, FiniteFloat, HttpUrl, TypeAdapter

from .history import build_history
from .models import Event
from .sources import EASTERN
from .statistics import pearson_correlation, scalar_series_stats, standardized_surprise, surprise
from .store import atomic_write


class Forecast(BaseModel):
    event_id: str = Field(min_length=1)
    series_id: str = Field(min_length=1)
    consensus: FiniteFloat
    source_url: HttpUrl
    as_of: AwareDatetime


def read_forecasts(path: Path) -> list[Forecast]:
    return TypeAdapter(list[Forecast]).validate_json(path.read_bytes())


def _forecast_index(forecasts: Iterable[Forecast], events: dict[str, Event]) -> dict[tuple[str, str], Forecast]:
    index = {}
    for forecast in forecasts:
        key = forecast.event_id, forecast.series_id
        if key in index:
            raise ValueError(f"Duplicate forecast for {key}")
        event = events.get(forecast.event_id)
        if event is None or event.scheduled_at is None or forecast.as_of >= event.scheduled_at:
            raise ValueError(f"Forecast requires a matching event and a pre-release timestamp: {key}")
        index[key] = forecast
    return index


def summarize_history(events: list[Event], now: datetime, forecasts: Iterable[Forecast] = ()) -> dict:
    event_index = {row.id: row for row in events}
    forecast_index = _forecast_index(forecasts, event_index)
    used_forecasts = set()
    series_list = build_history(events)
    comparable = defaultdict(list)
    for series in series_list:
        points = series["points"]
        vintages = {}
        past_surprises = defaultdict(list)
        for point in sorted(points, key=lambda row: (row["published_date"], row["observation_date"])):
            period = point["observation_date"]
            actual, previous, revised = point["actual"], point["previous"], point["revised"]
            point.setdefault("derived", None)
            point["revision"] = surprise(revised, previous)
            older_vintage = vintages.get(period)
            point["vintage_change"] = surprise(actual, older_vintage["actual"]) if older_vintage else None
            vintages[period] = point

            forecast_key = point["event_id"], series["id"]
            forecast = forecast_index.get(forecast_key)
            point["forecast_source"] = None
            point["forecast_as_of"] = None
            point["consensus"] = None
            if forecast and not isinstance(actual, (tuple, list)):
                event = event_index[forecast.event_id]
                # Without an exact publication time, the scheduled timestamp is an upper bound.
                if forecast.as_of.astimezone(EASTERN).date() > event.release.published_date:
                    raise ValueError(f"Forecast timestamp is later than the bulletin date: {forecast_key}")
                used_forecasts.add(forecast_key)
                point["consensus"] = forecast.consensus
                point["forecast_source"] = str(forecast.source_url)
                point["forecast_as_of"] = forecast.as_of.isoformat()
            point["surprise"] = surprise(actual, point["consensus"])
            past = past_surprises[point["estimate"]]
            point["surprise_z"] = standardized_surprise(
                point["surprise"], [value for day, value in past if day < point["published_date"]]
            )
            if point["surprise"] is not None:
                past.append((point["published_date"], point["surprise"]))

        latest = [vintages[period]["actual"] for period in sorted(vintages)]
        if latest and isinstance(latest[-1], (tuple, list)):
            series["stats"] = {
                "scalar": None,
                "lower": scalar_series_stats([value[0] for value in latest]),
                "upper": scalar_series_stats([value[1] for value in latest]),
            }
        else:
            series["stats"] = {"scalar": scalar_series_stats(latest), "lower": None, "upper": None}
            comparable[series["cadence"]].append(
                (series["id"], {day: row["actual"] for day, row in vintages.items()})
            )

    for key in forecast_index.keys() - used_forecasts:
        if event_index[key[0]].release:
            raise ValueError(f"Forecast does not match a historical scalar series: {key}")
    correlations = []
    for cohort in comparable.values():
        for (left_id, left), (right_id, right) in combinations(cohort, 2):
            value = pearson_correlation(left, right, min_samples=6)
            if value is not None:
                correlations.append({
                    "left": left_id, "right": right_id, "value": value,
                    "count": len(left.keys() & right.keys()),
                })
    return {
        "schema_version": 1, "generated_at": now.isoformat(),
        "series": series_list, "correlations": correlations,
    }


TEXT_FIELDS = (
    "series_id", "indicator", "indicator_name", "metric", "units", "cadence", "observation_date",
    "period", "published_date", "event_id", "url", "estimate", "derived", "forecast_source", "forecast_as_of",
)
NUMBER_FIELDS = (
    "actual", "actual_lower", "actual_upper", "previous", "previous_lower", "previous_upper",
    "revised", "revised_lower", "revised_upper", "revision", "vintage_change", "consensus", "surprise", "surprise_z",
)
SCHEMA = pa.schema(
    [(name, pa.string()) for name in TEXT_FIELDS] + [(name, pa.float64()) for name in NUMBER_FIELDS]
)


def _export_rows(snapshot: dict):
    for series in snapshot["series"]:
        for point in series["points"]:
            row = {
                **point,
                "series_id": series["id"],
                "indicator": series["indicator"],
                "indicator_name": series["name"],
                "metric": series["label"],
                "units": series["units"],
                "cadence": series["cadence"],
            }
            for field in ("actual", "previous", "revised"):
                value = row[field]
                if isinstance(value, (tuple, list)):
                    row[f"{field}_lower"], row[f"{field}_upper"] = value
                    row[field] = None
            yield {name: row.get(name) for name in SCHEMA.names}


def export_history(output: Path, snapshot: dict):
    """Write the same observations to JSON, CSV and a typed Parquet table."""
    rows = list(_export_rows(snapshot))
    csv_data = io.StringIO(newline="")
    writer = csv.DictWriter(csv_data, fieldnames=SCHEMA.names, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    parquet = pa.BufferOutputStream()
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), parquet)
    json_data = (json.dumps(snapshot, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()

    output.mkdir(parents=True, exist_ok=True)
    atomic_write(output / "history.csv", csv_data.getvalue().encode())
    atomic_write(output / "history.parquet", parquet.getvalue().to_pybytes())
    atomic_write(output / "history.json", json_data)
