"""Statistics for ordered, comparable observations available at publication."""

from collections.abc import Mapping, Sequence
from decimal import Decimal
from math import isfinite
from statistics import StatisticsError, correlation, mean, stdev
from typing import Literal, TypedDict

from .models import Figure


class SeriesStatistics(TypedDict):
    change: float | None
    average: float | None
    stdev: float | None
    percentile: float | None
    min: float | None
    max: float | None
    count: int
    trend: Literal["rising", "falling", "flat"] | None


def scalar_series_stats(values: Sequence[float], window: int = 12) -> SeriesStatistics:
    """Summarize effective observations ordered from oldest to latest.

    The average, sample standard deviation and bounds include the latest value
    in the trailing window. Percentile uses every prior value and gives ties
    half weight. Callers must pass comparable periods available at the cutoff.
    """
    if window < 1:
        raise ValueError("window must contain at least one observation")
    if any(not isfinite(value) for value in values):
        raise ValueError("series observations must be finite")
    result: SeriesStatistics = {
        "change": None,
        "average": None,
        "stdev": None,
        "percentile": None,
        "min": None,
        "max": None,
        "count": 0,
        "trend": None,
    }
    if not values:
        return result

    trailing = values[-window:]
    result.update(
        average=mean(trailing),
        stdev=stdev(trailing) if len(trailing) > 1 else None,
        min=min(trailing),
        max=max(trailing),
        count=len(trailing),
    )
    if len(values) > 1:
        latest = values[-1]
        previous = values[-2]
        prior = values[:-1]
        result["change"] = surprise(latest, previous)
        result["trend"] = "rising" if latest > previous else "falling" if latest < previous else "flat"
        result["percentile"] = 100 * (
            sum(value < latest for value in prior) + 0.5 * sum(value == latest for value in prior)
        ) / len(prior)
    return result


def _finite_scalar(value: Figure | None) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def surprise(actual: Figure | None, consensus: Figure | None) -> float | None:
    """Subtract a verified same-units consensus from a scalar actual."""
    if not _finite_scalar(actual) or not _finite_scalar(consensus):
        return None
    result = float(Decimal(str(actual)) - Decimal(str(consensus)))
    return result if isfinite(result) else None


def standardized_surprise(
    actual_surprise: float | None,
    past_surprises: Sequence[float | None],
    min_samples: int = 3,
) -> float | None:
    """Compute a surprise z-score using only previous published surprises."""
    if min_samples < 2:
        raise ValueError("at least two samples are needed for a sample standard deviation")
    if actual_surprise is None or not _finite_scalar(actual_surprise):
        return None
    history = [value for value in past_surprises if value is not None and _finite_scalar(value)]
    if len(history) < min_samples:
        return None
    deviation = stdev(history)
    if deviation == 0:
        return None
    result = (actual_surprise - mean(history)) / deviation
    return result if isfinite(result) else None


def pearson_correlation(
    left: Mapping[str, float | None],
    right: Mapping[str, float | None],
    min_samples: int = 3,
) -> float | None:
    """Compare finite values with matching reference periods in both series."""
    if min_samples < 2:
        raise ValueError("at least two paired observations are needed for correlation")
    paired = []
    for period in sorted(left.keys() & right.keys()):
        x, y = left[period], right[period]
        if x is not None and y is not None and _finite_scalar(x) and _finite_scalar(y):
            paired.append((x, y))
    if len(paired) < min_samples:
        return None
    try:
        result = correlation(*zip(*paired))
    except StatisticsError:
        return None
    return result if isfinite(result) else None
