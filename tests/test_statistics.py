import pytest

from macro_terminal.statistics import (
    pearson_correlation,
    scalar_series_stats,
    standardized_surprise,
    surprise,
)


def test_series_statistics_distinguish_rolling_window_from_prior_percentile():
    result = scalar_series_stats([100.0, -10.0, 0.0, 4.0, 4.0], window=2)
    assert result == {
        "change": 0.0,
        "average": 4.0,
        "stdev": 0.0,
        "percentile": 62.5,
        "min": 4.0,
        "max": 4.0,
        "count": 2,
        "trend": "flat",
    }


def test_series_statistics_measure_sample_deviation_and_direction():
    result = scalar_series_stats([4.0, 6.0, 2.0])
    assert result["change"] == -4.0
    assert result["average"] == 4.0
    assert result["stdev"] == 2.0
    assert result["percentile"] == 0.0
    assert result["trend"] == "falling"
    assert scalar_series_stats([1.0, 2.0], window=1)["trend"] == "rising"


def test_series_statistics_handle_short_history_and_reject_invalid_input():
    assert scalar_series_stats([])["count"] == 0
    assert scalar_series_stats([])["min"] is None
    result = scalar_series_stats([0.0])
    assert result["average"] == 0.0
    assert result["stdev"] is None
    assert result["percentile"] is None
    assert result["trend"] is None
    with pytest.raises(ValueError, match="finite"):
        scalar_series_stats([float("nan")])
    with pytest.raises(ValueError, match="window"):
        scalar_series_stats([1.0], window=0)


def test_surprise_requires_two_finite_scalar_figures():
    assert surprise(0.4, 0.3) == 0.1
    assert surprise(0.0, 1.0) == -1.0
    assert surprise(0.3, None) is None
    assert surprise(None, 0.3) is None
    assert surprise((3.75, 4.0), (3.5, 3.75)) is None
    assert surprise(0.3, float("inf")) is None


def test_standardized_surprise_drops_missing_prior_forecasts():
    assert standardized_surprise(2.0, [-1.0, None, 0.0, 1.0]) == 2.0
    assert standardized_surprise(2.0, [None, -1.0, 1.0]) is None
    assert standardized_surprise(2.0, [0.0, 0.0, 0.0]) is None
    assert standardized_surprise(None, [-1.0, 0.0, 1.0]) is None


def test_pearson_uses_only_overlapping_nonmissing_periods():
    left = {"2026-01": 1.0, "2026-02": 2.0, "2026-03": 3.0, "2026-04": 9.0}
    right = {"2026-02": 8.0, "2026-03": 7.0, "2026-01": 9.0, "2026-04": None, "2026-05": 20.0}
    assert pearson_correlation(left, right) == pytest.approx(-1.0)
    assert pearson_correlation(left, {"2026-01": 1.0, "2026-02": 1.0, "2026-03": 1.0}) is None
    assert pearson_correlation(left, {"2026-01": 1.0, "2026-02": 2.0}) is None
