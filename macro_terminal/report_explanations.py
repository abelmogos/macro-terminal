"""Plain-language interpretations of verified headline figures."""

from math import isclose

from .models import ReleaseMetric


PRICE_MEASURES = {
    "cpi": ("Consumer prices", "CPI tracks the prices people pay for a basket of everyday goods and services."),
    "ppi": (
        "Prices received by producers",
        "Changes in what producers charge can affect consumer prices if businesses pass them through.",
    ),
    "pce": (
        "Prices for consumer spending",
        "The Federal Reserve follows this measure when assessing inflation.",
    ),
}


def _gdp_explanation(actual: float, prior: float | None, earlier_estimate: float | None) -> list[str]:
    if actual == 0:
        output = "U.S. economic output was about the same as in the previous quarter, after adjusting for inflation."
    else:
        direction = "more" if actual > 0 else "less"
        output = f"The U.S. produced {direction} than in the previous quarter, after adjusting for inflation."

    pace = "The annualized rate shows how much output would change over a year if this quarter’s pace continued."
    if prior is not None and prior > 0 and actual > 0:
        if actual != prior:
            comparison = "faster" if actual > prior else "more slowly"
            output += f" Output grew {comparison} than it did the quarter before."
        else:
            output += " Output grew at the same pace as it did the quarter before."
    if earlier_estimate is not None and earlier_estimate != actual:
        pace += f" The estimate for this same quarter was revised from {earlier_estimate:g}% to {actual:g}%."
    if actual > 0:
        output += " Sustained growth can support jobs and incomes."
    elif actual < 0:
        output += " A continued decline could weigh on jobs and incomes."

    return [output, pace]


def _price_explanation(indicator: str, actual: float, prior: float | None, units: str) -> list[str]:
    subject, context = PRICE_MEASURES[indicator]
    basis = "a year earlier" if "year over year" in units or "y/y" in units else "the previous month"
    if actual == 0:
        reading = f"{subject} were about the same as {basis}."
    else:
        direction = "higher" if actual > 0 else "lower"
        reading = f"{subject} were {direction} than {basis}."
    if prior is not None and prior > actual > 0:
        reading += " Prices rose at a slower pace than in the prior reading."
    return [reading, context]


def _jobs_explanation(actual: float) -> list[str]:
    if actual == 0:
        reading = "The number of payroll jobs was about the same as in the previous month."
    elif actual > 0:
        reading = "More payroll jobs were added than lost during the month."
    else:
        reading = "The economy lost payroll jobs on balance over the month."
    return [reading, "Payrolls count jobs. The unemployment rate and wage figures help fill in the picture for workers."]


def _openings_explanation(actual: float, prior: float | None) -> list[str]:
    if prior is None:
        reading = "This figure counts jobs employers had open at the end of the month."
    elif actual == prior:
        reading = "Employers reported about as many job openings at month-end as they did a month earlier."
    else:
        direction = "more" if actual > prior else "fewer"
        reading = f"Employers reported {direction} job openings at month-end than a month earlier."
    return [reading, "Job openings show hiring demand. Hires, quits and layoffs show how workers actually moved into and out of jobs."]


def _fed_explanation(current: tuple[float, float], prior: list[float] | None) -> list[str]:
    if prior is None:
        decision = "The Federal Reserve announced its target range for overnight interest rates."
    else:
        low, high = current
        prior_low, prior_high = prior
        if (low, high) == (prior_low, prior_high):
            change = "held"
        elif isclose(high - low, prior_high - prior_low):
            change = "raised" if low > prior_low else "lowered"
        else:
            change = "changed"
        decision = f"The Federal Reserve {change} its target range compared with the last decision in the archive."
    return [decision, "This range helps steer overnight rates. Changes can influence borrowing costs for households and businesses over time."]


def explain_release(
    indicator: str, metric: ReleaseMetric, *,
    earlier_estimate: float | None = None, previous_decision: list[float] | None = None,
) -> list[str]:
    """Explain the headline change using the same period and units as the bulletin."""
    actual = metric.actual
    if isinstance(actual, tuple):
        return _fed_explanation(actual, previous_decision)

    prior = metric.revised if metric.revised is not None else metric.previous
    if indicator == "gdp":
        return _gdp_explanation(actual, prior, earlier_estimate)
    if indicator in PRICE_MEASURES:
        return _price_explanation(indicator, actual, prior, metric.units)
    if indicator == "payrolls":
        return _jobs_explanation(actual)
    if indicator == "jolts":
        return _openings_explanation(actual, prior)
    raise ValueError(f"No plain-language explanation for {indicator}")
