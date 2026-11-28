"""Normalize release vintages and derive growth from comparable published observations."""

import re
from calendar import month_name
from collections.abc import Iterable, Iterator
from datetime import date
from itertools import groupby
from math import expm1, fsum, isfinite, log1p
from typing import Literal, NotRequired, TypedDict

from .bea_data import GDP_PERIOD, GDP_STAGE
from .models import Event, Figure, ReleaseMetric

Cadence = Literal["monthly", "quarterly", "meeting"]
Value = float | list[float]

MONTHS = {label.lower(): month for month, label in enumerate(month_name) if month}
MONTH_PATTERN = "|".join(MONTHS)
MONTHLY_PERIOD = re.compile(rf"(?:(?:{MONTH_PATTERN}) and )?({MONTH_PATTERN}) (\d{{4}})", re.I)
CADENCES: dict[str, Cadence] = {
    "cpi": "monthly", "payrolls": "monthly", "pce": "monthly", "ppi": "monthly",
    "jolts": "monthly", "gdp": "quarterly", "fomc": "meeting",
}
GDP_LABEL = "Real GDP growth"
GDP_UNITS = "% q/q, annualized"
WAGE_LABEL = "Private-sector average hourly earnings"
WAGE_UNITS = "USD per hour, seasonally adjusted"


class Point(TypedDict):
    observation_date: str
    period: str
    published_date: str
    event_id: str
    url: str
    actual: Value
    previous: Value | None
    revised: Value | None
    estimate: str | None
    consensus: float | None
    derived: NotRequired[str]


class Series(TypedDict):
    id: str
    indicator: str
    name: str
    label: str
    units: str
    cadence: Cadence
    points: list[Point]


def _observation(event: Event) -> tuple[date, str, Cadence] | None:
    release = event.release
    cadence = CADENCES.get(event.indicator)
    if release is None or cadence is None or release.published_date != event.source_date:
        return None
    if cadence == "meeting":
        return release.published_date, release.period, cadence
    if cadence == "quarterly":
        if match := re.fullmatch(GDP_PERIOD, release.period, re.I):
            quarter, year = int(match[1]), int(match[2])
            suffix = ("st", "nd", "rd", "th")[quarter - 1]
            return date(year, 3 * quarter - 2, 1), f"{quarter}{suffix} Quarter {year}", cadence
    if cadence == "monthly":
        if match := MONTHLY_PERIOD.fullmatch(release.period):
            month, year = MONTHS[match[1].lower()], int(match[2])
            return date(year, month, 1), f"{month_name[month]} {year}", cadence
    return None


def _observed_figure(value: Figure | None) -> Value | None:
    return list(value) if isinstance(value, tuple) else value


def _point(event: Event, metric: ReleaseMetric, observation: date, period: str) -> Point:
    # _observation() checks the release before this helper is called.
    release = event.release
    if release is None:
        raise ValueError(f"No bulletin attached to {event.id}")
    estimate = re.search(GDP_STAGE, event.title, re.I) if event.indicator == "gdp" else None
    return {
        "observation_date": observation.isoformat(),
        "period": period,
        "published_date": release.published_date.isoformat(),
        "event_id": event.id,
        "url": str(release.url),
        "actual": list(metric.actual) if isinstance(metric.actual, tuple) else metric.actual,
        "previous": _observed_figure(metric.previous),
        "revised": _observed_figure(metric.revised),
        "estimate": estimate[0].title() if estimate else None,
        "consensus": None,
    }


def _offset_month(day: date, offset: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, month + 1, 1)


def _prior(point: Point) -> float | None:
    value = point["revised"] if point["revised"] is not None else point["previous"]
    return value if isinstance(value, float) else None


def _quarter_rate(value: Value | None) -> float | None:
    if isinstance(value, float) and value > -100:
        return expm1(log1p(value / 100) / 4) * 100
    return None


def _level_growth(current: float, prior: float | None) -> float | None:
    if prior is not None and prior > 0 and current > 0:
        ratio = (current / prior - 1) * 100
        if isfinite(ratio):
            return ratio
    return None


def _derived(source: Point, actual: float, formula: str, *,
             previous: float | None = None, revised: float | None = None) -> Point:
    return {
        **source, "actual": actual, "previous": previous, "revised": revised,
        "consensus": None, "derived": formula,
    }


def _published_groups(points: list[Point]) -> Iterator[list[Point]]:
    ordered = sorted(points, key=lambda point: (point["published_date"], point["observation_date"], point["event_id"]))
    for _, group in groupby(ordered, key=lambda point: point["published_date"]):
        yield list(group)


def _gdp_growth(points: list[Point]) -> tuple[list[Point], list[Point]]:
    quarter_growth = []
    annual_growth = []
    known_quarters: dict[str, float] = {}
    for group in _published_groups(points):
        reported = {}
        updated_previous = {}
        for point in group:
            value = point["actual"]
            quarterly = _quarter_rate(value)
            if not isinstance(value, float) or quarterly is None:
                continue
            quarter_growth.append(_derived(
                point, quarterly, "100 × ((1 + annualized rate / 100)^(1/4) − 1)",
                previous=_quarter_rate(point["previous"]), revised=_quarter_rate(point["revised"]),
            ))
            day = date.fromisoformat(point["observation_date"])
            quarter_dates = [_offset_month(day, offset).isoformat() for offset in (-3, -6, -9)]
            earlier = [known_quarters.get(quarter) for quarter in quarter_dates]
            previous = _prior(point)
            if previous is not None:
                earlier[0] = previous
                updated_previous[quarter_dates[0]] = previous
            rates = [value, *earlier]
            if all(rate is not None and rate > -100 for rate in rates):
                annual = expm1(fsum(log1p(rate / 100) for rate in rates if rate is not None) / 4) * 100
                annual_growth.append(_derived(
                    point, annual,
                    "Estimate from four rounded quarterly growth rates using the vintages available at publication.",
                ))
            reported[point["observation_date"]] = value
        # Other bulletins published the same day become known only for later releases.
        known_quarters.update(updated_previous)
        known_quarters.update(reported)
    return quarter_growth, annual_growth


def _wage_growth(points: list[Point]) -> tuple[list[Point], list[Point]]:
    monthly_growth = []
    annual_growth = []
    known_levels: dict[str, float] = {}
    for group in _published_groups(points):
        reported = {}
        updated_previous = {}
        for point in group:
            current = point["actual"]
            if not isinstance(current, float) or current <= 0:
                continue
            day = date.fromisoformat(point["observation_date"])
            previous = _prior(point)
            if previous is not None and previous > 0:
                updated_previous[_offset_month(day, -1).isoformat()] = previous
                if (monthly := _level_growth(current, previous)) is not None:
                    monthly_growth.append(_derived(
                        point, monthly, "100 × (current level / preceding month level from the same bulletin − 1)",
                    ))
            base = known_levels.get(_offset_month(day, -12).isoformat())
            if (annual := _level_growth(current, base)) is not None:
                annual_growth.append(_derived(
                    point, annual, "100 × (current level / year-ago level available by this release date − 1)",
                ))
            reported[point["observation_date"]] = current
        known_levels.update(updated_previous)
        known_levels.update(reported)
    return monthly_growth, annual_growth


def _series_id(indicator: str, label: str, units: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{indicator}-{label}-{units}".lower()).strip("-")


def build_history(events: Iterable[Event]) -> list[Series]:
    """Keep available observation dates, bulletin provenance, basis and estimate stage."""
    series: dict[tuple[str, str, str], Series] = {}
    for event in events:
        observed = _observation(event)
        if observed is None or event.release is None:
            continue
        day, period, cadence = observed
        for metric in event.release.metrics:
            label = metric.label
            if event.indicator == "pce" and " and " in event.release.period:
                label = label.removesuffix(f" ({month_name[day.month]})")
            key = event.indicator, label, metric.units
            if key not in series:
                series[key] = {
                    "id": _series_id(*key), "indicator": event.indicator, "name": event.name,
                    "label": label, "units": metric.units, "cadence": cadence, "points": [],
                }
            series[key]["points"].append(_point(event, metric, day, period))

    for key, derivatives, transform in (
        (("gdp", GDP_LABEL, GDP_UNITS), (
            (GDP_LABEL, "% q/q"), ("Estimated real GDP growth", "% y/y"),
        ), _gdp_growth),
        (("payrolls", WAGE_LABEL, WAGE_UNITS), (
            (WAGE_LABEL, "% m/m, seasonally adjusted"), (WAGE_LABEL, "% y/y, seasonally adjusted"),
        ), _wage_growth),
    ):
        original = series.get(key)
        if original is None:
            continue
        for (label, units), points in zip(derivatives, transform(original["points"]), strict=True):
            if points:
                derived_key = original["indicator"], label, units
                series[derived_key] = {
                    **original, "id": _series_id(*derived_key), "label": label, "units": units, "points": points,
                }

    for item in series.values():
        item["points"].sort(key=lambda point: (point["observation_date"], point["published_date"], point["event_id"]))
    return [series[key] for key in sorted(series)]
