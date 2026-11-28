"""Collect and validate published U.S. Treasury par yields."""

import csv
import io
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from math import isfinite
from pathlib import Path
from typing import Literal

import requests
from pydantic import AwareDatetime, BaseModel, FiniteFloat, model_validator

from .sources import EASTERN, session
from .store import atomic_write

LOG = logging.getLogger(__name__)
TREASURY_ROOT = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates"
TREASURY_SOURCE = f"{TREASURY_ROOT}/TextView?type=daily_treasury_yield_curve"
TREASURY_NAME = "U.S. Department of the Treasury"
HISTORY_DAYS = 180
REQUIRED = {"2y", "10y", "30y"}


@dataclass(frozen=True)
class Maturity:
    id: str
    label: str
    months: int
    column: str


MATURITIES = (
    Maturity("1m", "1-month", 1, "1 Mo"),
    Maturity("2m", "2-month", 2, "2 Mo"),
    Maturity("3m", "3-month", 3, "3 Mo"),
    Maturity("4m", "4-month", 4, "4 Mo"),
    Maturity("6m", "6-month", 6, "6 Mo"),
    Maturity("1y", "1-year", 12, "1 Yr"),
    Maturity("2y", "2-year", 24, "2 Yr"),
    Maturity("3y", "3-year", 36, "3 Yr"),
    Maturity("5y", "5-year", 60, "5 Yr"),
    Maturity("7y", "7-year", 84, "7 Yr"),
    Maturity("10y", "10-year", 120, "10 Yr"),
    Maturity("20y", "20-year", 240, "20 Yr"),
    Maturity("30y", "30-year", 360, "30 Yr"),
)


def _basis_points(actual: float | None, previous: float | None) -> float | None:
    if actual is None or previous is None:
        return None
    return float((Decimal(str(actual)) - Decimal(str(previous))) * 100)


class YieldObservation(BaseModel):
    date: date
    yield_pct: FiniteFloat


class YieldSeries(BaseModel):
    id: str
    label: str
    months: int
    yield_pct: FiniteFloat | None = None
    previous_pct: FiniteFloat | None = None
    change_bp: FiniteFloat | None = None
    history: list[YieldObservation]


class MarketSnapshot(BaseModel):
    schema_version: Literal[1] = 1
    observed_date: date | None = None
    previous_date: date | None = None
    retrieved_at: AwareDatetime | None = None
    source_url: str = TREASURY_SOURCE
    source_name: str = TREASURY_NAME
    error: str | None = None
    series: list[YieldSeries]

    @model_validator(mode="after")
    def validate_curves(self):
        if self.source_url != TREASURY_SOURCE or self.source_name != TREASURY_NAME:
            raise ValueError("Unexpected market data source")
        expected = [(term.id, term.label, term.months) for term in MATURITIES]
        if [(item.id, item.label, item.months) for item in self.series] != expected:
            raise ValueError("Invalid Treasury maturities")

        if self.observed_date is None:
            if self.previous_date is not None or self.retrieved_at is not None:
                raise ValueError("An empty market snapshot cannot have observation dates")
        elif (self.previous_date is None or self.retrieved_at is None
              or not self.previous_date < self.observed_date <= self.retrieved_at.astimezone(EASTERN).date()):
            raise ValueError("Invalid Treasury observation dates")

        published_dates = set()
        for item in self.series:
            points = {point.date: point.yield_pct for point in item.history}
            if list(points) != sorted(points) or len(points) != len(item.history):
                raise ValueError(f"Unordered or duplicate Treasury history: {item.id}")
            published_dates.update(points)
            if (item.yield_pct != points.get(self.observed_date)
                    or item.previous_pct != points.get(self.previous_date)
                    or item.change_bp != _basis_points(item.yield_pct, item.previous_pct)):
                raise ValueError(f"Treasury quote disagrees with its observations: {item.id}")
            if self.observed_date is not None and item.id in REQUIRED and (
                    item.yield_pct is None or item.previous_pct is None):
                raise ValueError(f"Treasury quote is incomplete for {item.id}")

        latest = sorted(published_dates)[-2:]
        if self.observed_date is None and latest:
            raise ValueError("An empty market snapshot cannot have historical observations")
        if self.observed_date is not None and latest != [self.previous_date, self.observed_date]:
            raise ValueError("Treasury observation dates disagree with the published curve")
        return self


def read_markets(path: Path) -> MarketSnapshot:
    """Load a previously saved market snapshot and verify its dates and quote values."""
    if path.is_symlink():
        raise ValueError("The market snapshot must be a regular file")
    return MarketSnapshot.model_validate_json(path.read_bytes())


def _yield(text: str) -> float | None:
    text = text.strip()
    if text.upper() in {"", "N/A", "NA"}:
        return None
    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
        raise ValueError(f"Invalid Treasury yield: {text!r}")
    value = float(text)
    if not isfinite(value):
        raise ValueError("Treasury yields must be finite")
    return value


def parse_treasury_csv(data: bytes, *, year: int, as_of: date) -> dict[date, dict[str, float | None]]:
    """Read Treasury's year-specific CSV. Yield numbers are percent, with no scaling."""
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    fields = reader.fieldnames or []
    required = {"Date", *(term.column for term in MATURITIES if term.id in REQUIRED)}
    if not required.issubset(fields) or len(fields) != len(set(fields)):
        raise ValueError("Missing or duplicate Treasury CSV headers")
    rows = {}
    for row in reader:
        if None in row or any(cell is None for cell in row.values()):
            raise ValueError("Incomplete Treasury CSV row")
        day = datetime.strptime(row["Date"], "%m/%d/%Y").date()
        if day.year != year or day > as_of or day.weekday() >= 5 or day in rows:
            raise ValueError(f"Unexpected or duplicate Treasury observation date: {day}")
        rows[day] = {term.id: _yield(row.get(term.column, "")) for term in MATURITIES}
    return rows


def _fetch_treasury(now: datetime) -> MarketSnapshot:
    as_of = now.astimezone(EASTERN).date()
    earliest = as_of - timedelta(days=HISTORY_DAYS - 1)
    observations = {}
    with session() as client:
        for year in range(earliest.year, as_of.year + 1):
            url = f"{TREASURY_ROOT}/daily-treasury-rates.csv/{year}/all"
            response = client.get(
                url, params={"type": "daily_treasury_yield_curve", "field_tdr_date_value": year, "_format": "csv"},
                timeout=(10, 20),
            )
            response.raise_for_status()
            observations.update(parse_treasury_csv(response.content, year=year, as_of=as_of))

    published = sorted(day for day in observations if day >= earliest)
    if len(published) < 2:
        raise ValueError("Fewer than two Treasury observation dates are available")
    previous, latest = published[-2:]
    series = []
    for term in MATURITIES:
        current = observations[latest][term.id]
        prior = observations[previous][term.id]
        series.append(YieldSeries(
            id=term.id, label=term.label, months=term.months, yield_pct=current, previous_pct=prior,
            change_bp=_basis_points(current, prior),
            history=[YieldObservation(date=day, yield_pct=value) for day in published
                     if (value := observations[day][term.id]) is not None],
        ))
    return MarketSnapshot(
        observed_date=latest, previous_date=previous, retrieved_at=now.astimezone(UTC), series=series,
    )


def _empty(message: str) -> MarketSnapshot:
    return MarketSnapshot(
        error=message, series=[YieldSeries(id=term.id, label=term.label, months=term.months, history=[])
                              for term in MATURITIES],
    )


def refresh_markets(output: Path, now: datetime, *, offline: bool = False) -> MarketSnapshot:
    """Write a validated snapshot or retain the last valid yields with a source notice."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Treasury refresh requires a timezone-aware timestamp")

    path = output / "markets.json"
    retained = None
    if path.exists() or path.is_symlink():
        try:
            retained = read_markets(path)
        except (OSError, ValueError) as error:
            LOG.warning("Treasury cache is invalid: %s", error)

    if offline:
        if retained is not None:
            return retained
        candidate = _empty("No verified Treasury yields are available in this offline snapshot.")
    else:
        try:
            candidate = _fetch_treasury(now)
            if retained and retained.observed_date and candidate.observed_date < retained.observed_date:
                raise ValueError("Treasury feed is older than the verified snapshot")
        except (requests.RequestException, ValueError, csv.Error) as error:
            LOG.warning("Treasury curve refresh failed: %s", error)
            if retained and retained.observed_date:
                candidate = retained.model_copy(update={
                    "error": "The Treasury refresh failed. Showing the last verified observations.",
                })
            else:
                candidate = _empty("Verified Treasury yields are unavailable.")

    output.mkdir(parents=True, exist_ok=True)
    data = (candidate.model_dump_json(indent=2) + "\n").encode("utf-8")
    atomic_write(path, data)
    return candidate
