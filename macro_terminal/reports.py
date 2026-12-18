"""Build publication-date research notes from validated bulletin and history data."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from math import isfinite

from .models import Event, ReleaseMetric
from .report_explanations import explain_release
from .sources import EASTERN
from .statistics import scalar_series_stats, surprise


@dataclass(frozen=True)
class Interpretation:
    analysis: str
    policy: str
    markets: str
    base: str
    upside: str
    downside: str
    catalysts: str
    risks: str
    focus: tuple[str, str, str, str]


CONTEXT = {
    "cpi": Interpretation(
        analysis="The headline index covers the full consumer basket. The core index excludes food and energy, so the two can diverge when those prices move sharply. Monthly changes and year-over-year changes answer different questions.",
        policy="Several months of persistent core inflation could make it harder for the Federal Reserve to ease policy. The Fed also considers PCE inflation, wage growth, employment and broader financial conditions.",
        markets="An inflation path that changes rate expectations could move Treasury yields and the dollar. Equity effects depend on earnings and discount rates. Commodity prices can reflect supply shocks that also affect inflation.",
        base="If the next releases are broadly similar, the balance between inflation and labor-market conditions remains central to the policy outlook.",
        upside="Broad-based disinflation alongside resilient hiring would support household purchasing power.",
        downside="Persistent price gains or a new supply shock could squeeze real incomes and delay policy easing.",
        catalysts="Watch the next PCE, employment and CPI releases for confirmation across measures.",
        risks="Energy and other volatile prices can move headline inflation independently of underlying demand.",
        focus=(
            "Check whether the direction in core inflation is sustained in later releases before treating the latest move as a trend.",
            "Annual inflation can change as earlier months drop out of the comparison. The monthly figures help assess current momentum.",
            "Compare the CPI signal with PCE inflation because the indexes use different weights and coverage.",
            "The labor market helps establish whether price pressures are moderating alongside stable demand.",
        ),
    ),
    "ppi": Interpretation(
        analysis="The final demand Producer Price Index measures prices received by domestic producers. Its goods and services components can move differently. The measure excluding food, energy and trade services removes several sources of short-term variation.",
        policy="Persistent producer price pressure can inform the inflation outlook. Pass-through to consumer prices depends on contracts, margins and final demand. CPI and PCE provide separate evidence on prices paid by consumers.",
        markets="Producer costs and selling prices can affect profit margins. If the release changes broader inflation expectations, Treasury yields and the dollar could respond.",
        base="If producer prices move unevenly, subsequent goods and services releases can clarify the underlying trend.",
        upside="Moderating producer prices with firm demand could allow inflation to ease without a sharp slowdown.",
        downside="Broad gains in producer prices alongside weaker demand could strain margins and slow disinflation.",
        catalysts="Watch the next CPI, PCE and producer price releases.",
        risks="Energy swings, trade margins and revisions can change the headline reading. Pass-through to final consumers can be incomplete or delayed.",
        focus=(
            "Compare the goods and services components before interpreting the aggregate as a broad price move.",
            "Producer prices and consumer prices use different coverage and can move in different directions.",
            "A consistent pattern across producer and consumer price measures would give more evidence on persistence.",
            "Trade margins can move differently from the prices producers receive for goods and services.",
        ),
    ),
    "jolts": Interpretation(
        analysis="Job openings are positions open on the last business day of the reference month. Hires, quits and layoffs measure flows over the month. Joint moves provide more context about hiring demand and worker turnover.",
        policy="The Fed can use vacancies and turnover alongside payrolls, unemployment and earnings to gauge labor-market balance. A single survey reading carries sampling and revision uncertainty.",
        markets="Sustained changes in hiring demand can affect growth and rate expectations. The implications for equities and Treasury yields also depend on earnings and inflation.",
        base="If vacancies and hiring remain close to recent readings, later payrolls and unemployment figures can clarify how labor demand is evolving.",
        upside="Stable hiring with lower vacancies and fewer layoffs could point to improving labor-market balance.",
        downside="Fewer openings and hires alongside more layoffs could raise the risk of weaker employment and consumption.",
        catalysts="Watch the next employment situation, jobless claims and JOLTS releases.",
        risks="The survey measures stocks and flows at different times. Response rates, seasonal adjustment and benchmarking can affect month-to-month comparisons.",
        focus=(
            "Use hiring as a separate check on changes in advertised openings.",
            "Watch quits and layoffs together for evidence on worker confidence and employer demand.",
            "Compare vacancy trends with payroll and unemployment releases before drawing a policy conclusion.",
            "Interpret small monthly changes in light of sampling uncertainty and later revisions.",
        ),
    ),
    "pce": Interpretation(
        analysis="PCE prices measure the cost of personal consumption using a broad expenditure basket. Core PCE excludes food and energy. Where spending figures are available, the inflation-adjusted measure is the direct signal for changes in consumption volume.",
        policy="PCE inflation is the Fed's preferred measure for assessing its inflation objective. Repeated firm readings could delay easing, while corroborated cooling would give policymakers more flexibility.",
        markets="Changes in the policy outlook can affect Treasury yields and the dollar. Equities also respond to the demand signal in real spending, and commodities remain sensitive to global supply and demand.",
        base="If underlying inflation settles gradually, the course of real spending and hiring will help determine how quickly policy can adjust.",
        upside="Easing inflation with sustained growth in real spending and income would improve the consumption outlook.",
        downside="Sticky prices or weaker real income could slow consumption and complicate policy decisions.",
        catalysts="Watch the next CPI, earnings and employment figures, followed by subsequent PCE readings.",
        risks="Changes in spending weights and price revisions can alter comparisons over time.",
        focus=(
            "Compare real spending with nominal spending to distinguish demand volume from higher prices.",
            "Core PCE removes some volatile prices, but several releases are needed to assess persistence.",
            "The policy signal is clearer when PCE and other inflation measures move in the same direction.",
            "Income and hiring data help judge whether consumption can persist.",
        ),
    ),
    "gdp": Interpretation(
        analysis="Real GDP measures inflation-adjusted output. The annualized quarterly rate expresses the pace of one quarter on an annual basis. Final sales to private domestic purchasers, where reported, combine consumption and private fixed investment and offer a separate view of private demand.",
        policy="Sustained demand can affect the outlook for employment and inflation. A single GDP estimate leaves the policy decision contingent on subsequent inflation, labor-market and demand data.",
        markets="A change in expected growth can affect Treasury yields and the dollar through policy expectations. Equities also reflect earnings prospects, while commodities respond to domestic and global demand and supply.",
        base="If the pace of demand persists, subsequent releases will help show whether output growth is broad-based.",
        upside="Stronger private demand alongside improving productivity and moderating prices would support sustainable growth.",
        downside="Weaker consumption or private investment would increase slowdown risks, particularly if employment softens.",
        catalysts="Watch the next GDP estimate, PCE spending and employment figures.",
        risks="Inventory changes, trade and data revisions can shift the headline without an equivalent change in private domestic demand.",
        focus=(
            "Separate the direction of aggregate output from the strength of private domestic demand.",
            "Treat any revision as a change in measured historical output, then check whether later evidence confirms the new pace.",
            "Demand, income and price measures together give a fuller picture of the quarter.",
            "Subsequent spending and hiring figures can reveal whether the GDP signal has persisted.",
        ),
    ),
    "payrolls": Interpretation(
        analysis="The establishment survey measures jobs and hourly earnings. Unemployment and participation come from the household survey and can give a different signal. Private, manufacturing and government payroll figures cover distinct groups.",
        policy="Persistent changes in hiring, labor participation, unemployment and wages inform the Fed's employment and inflation assessment. Revisions and survey differences make confirmation across releases valuable.",
        markets="A shift in labor-market expectations could affect Treasury yields and the dollar. Equities also weigh the effect on earnings and labor costs, while commodities respond to changes in expected demand and supply.",
        base="If hiring remains broadly similar, the next wage and unemployment readings will help determine whether demand is cooling.",
        upside="Steady hiring with easing wage pressure and higher participation would support a more balanced labor market.",
        downside="Slower hiring alongside rising unemployment could weaken household income and spending.",
        catalysts="Watch subsequent payroll revisions, wage data and inflation releases.",
        risks="Survey sampling, seasonal patterns and revisions can change the apparent strength of employment.",
        focus=(
            "Compare payrolls with participation and unemployment before drawing a conclusion about labor-market slack.",
            "Check whether revisions reinforce or soften the signal in the latest payroll figure.",
            "Hourly earnings are one piece of labor-cost evidence and can be affected by changes in the job mix.",
            "Track private hiring alongside government payrolls to understand which groups drove the change.",
        ),
    ),
    "fomc": Interpretation(
        analysis="The target range governs the stance for overnight federal funds rates. It records the policy setting at this meeting. Assessments of the next move require the statement, subsequent Fed communication and new economic data.",
        policy="Inflation, labor-market conditions, the balance of risks and the effects of past policy remain relevant for the Fed's next decision.",
        markets="Treasury yields and the dollar can respond to changes in the expected rate path. Equities weigh discount rates and earnings, while commodity prices also depend on global supply and demand.",
        base="Future decisions remain conditional on inflation, employment and financial conditions.",
        upside="Easing inflation alongside a stable labor market would give policymakers more flexibility.",
        downside="Persistent inflation or abrupt labor-market weakness would complicate the balance between policy objectives.",
        catalysts="Watch incoming CPI, PCE and labor-market releases and the next Fed statement.",
        risks="Policy works with a lag, and the expected rate path can change as the data change.",
        focus=(
            "Compare the current policy range with the earlier decision and assess the statement for guidance on the path ahead.",
            "The policy setting and the expected future rate path can move differently after a decision.",
            "Inflation and employment evidence will help put the meeting decision into context.",
            "Financial conditions can amplify or offset the effect of a change in the policy rate.",
        ),
    ),
}


DETAIL_METRICS = {
    "cpi": (
        ("Headline CPI (annual)", None), ("Core CPI (monthly)", None), ("Core CPI (annual)", None),
    ),
    "ppi": (
        ("Headline PPI (annual)", None),
        ("PPI less food, energy, and trade services (monthly)", None),
        ("Final demand goods PPI (monthly)", None),
        ("Final demand services PPI (monthly)", None),
    ),
    "jolts": (
        ("Job openings rate", None), ("Total nonfarm hires", None),
        ("Total nonfarm quits", None), ("Total nonfarm layoffs and discharges", None),
    ),
    "pce": (
        ("PCE price index", "% y/y"), ("Core PCE price index", "% m/m"), ("Core PCE price index", "% y/y"),
        ("Real personal spending", None), ("Personal income", None),
    ),
    "gdp": (
        ("Real final sales to private domestic purchasers", None), ("Real gross domestic income growth", None),
        ("Gross domestic purchases prices", None),
    ),
    "payrolls": (
        ("Unemployment rate", None), ("Private-sector average hourly earnings", None),
        ("Labor force participation rate", None),
    ),
    "fomc": (),
}


def _number(value) -> str:
    if isinstance(value, (list, tuple)):
        lo, hi = value
        return f"{lo:g}% to {hi:g}%"
    return f"{value:,.6g}"


def _value(value, units: str) -> str:
    if isinstance(value, (tuple, list)):
        return _number(value)
    if "%" in units or units.lower() == "percent":
        return f"{_number(value)}%"
    if units.startswith("Thousands of jobs"):
        return f"{_number(value)} thousand jobs"
    if units.startswith("Thousands of openings"):
        return f"{_number(value)} thousand openings"
    if units == "Thousands, seasonally adjusted":
        return f"{_number(value)} thousand (seasonally adjusted)"
    if units.startswith("USD per hour"):
        return f"${_number(value)} per hour"
    return f"{_number(value)} {units}"


def _change(value: float, units: str) -> str:
    if "%" in units or units.lower() == "percent":
        return f"{_number(value)} percentage points"
    return _value(value, units)


def _format_metric(figure: dict) -> str:
    actual, label, units = figure["actual"], figure["label"], figure["units"]
    if units.startswith("Thousands of jobs") and isinstance(actual, float):
        if actual == 0:
            return f"{label} were unchanged from the preceding month (seasonally adjusted)."
        direction = "increased" if actual > 0 else "decreased"
        return f"{label} {direction} by {_value(abs(actual), units)} from the preceding month (seasonally adjusted)."
    value = _value(actual, units)
    basis = units.removeprefix("% ").strip()
    if basis in {"q/q, annualized", "m/m", "y/y"} or "over year" in basis or "over month" in basis:
        return f"{label} came in at {value} ({basis})."
    return f"{label} came in at {value}."


def _history_index(history: dict) -> dict[tuple[str, str], list[tuple[dict, dict]]]:
    index = {}
    for series in history.get("series", []):
        for point in series["points"]:
            if not point.get("derived"):
                index.setdefault((point["event_id"], series["units"]), []).append((series, point))
    return index


def _match(event: Event, metric: ReleaseMetric, index: dict) -> tuple[dict, dict] | None:
    label = metric.label
    if event.indicator == "pce" and " and " in event.release.period:
        label = label.removesuffix(f' ({event.release.period.rsplit(" ", 2)[-2]})')
    actual = list(metric.actual) if isinstance(metric.actual, tuple) else metric.actual
    for series, point in index.get((event.id, metric.units), []):
        if (series["label"] == label and point["actual"] == actual
                and point["published_date"] == event.release.published_date.isoformat()):
            return series, point
    return None


def _historical(
    series: dict, current: dict, sources: dict[str, str],
) -> tuple[list[str], dict | None, dict | None]:
    units = series["units"]
    earlier = sorted(
        (point for point in series["points"] if point["published_date"] < current["published_date"]),
        key=lambda point: (point["observation_date"], point["published_date"], point["event_id"]),
    )
    recent = {}
    for point in earlier:
        if point["observation_date"] < current["observation_date"] and point["estimate"] == current["estimate"]:
            recent[point["observation_date"]] = point
    paragraphs = []
    previous = recent[max(recent)] if recent else None
    if previous is not None:
        paragraphs.append(f'The last comparable captured observation was {_value(previous["actual"], units)} '
                          f'for {previous["period"]}.')
        sources.setdefault(previous["url"], f'Prior comparable bulletin ({previous["published_date"]})')
        if isinstance(current["actual"], (float, int)):
            prior = [row["actual"] for row in recent.values()]
            figures = scalar_series_stats([*prior, current["actual"]])
            if len(prior) >= 2:
                paragraphs.append(
                    f'The trailing {figures["count"]}-observation average was '
                    f'{_value(round(figures["average"], 2), units)}, including this release. '
                    f'Its percentile rank was approximately {figures["percentile"]:.0f} '
                    f'against {len(prior)} earlier observations on this basis.'
                )
    else:
        paragraphs.append("The archive contains no earlier comparable observation for this reporting basis.")
    prior_vintages = [point for point in earlier if point["observation_date"] == current["observation_date"]]
    earlier_estimate = prior_vintages[-1] if prior_vintages else None
    if earlier_estimate is not None:
        sources.setdefault(earlier_estimate["url"], f'Earlier estimate for the same period ({earlier_estimate["published_date"]})')
        label = earlier_estimate["estimate"] or "Earlier bulletin"
        comparison = f'The {label.lower()} had this period at {_value(earlier_estimate["actual"], units)}.'
        delta = surprise(current["actual"], earlier_estimate["actual"])
        if delta is not None:
            if delta == 0:
                comparison += " The latest estimate is unchanged."
            else:
                direction = "higher" if delta > 0 else "lower"
                comparison += f" The latest estimate is {_change(abs(delta), units)} {direction}."
        paragraphs.append(comparison)
    return paragraphs, previous, earlier_estimate


def _forecast(event: Event, point: dict) -> tuple[float | None, str | None]:
    consensus = point.get("consensus")
    source = point.get("forecast_source")
    as_of = point.get("forecast_as_of")
    if (not isinstance(consensus, (int, float)) or isinstance(consensus, bool) or not isfinite(consensus)
            or not isinstance(source, str) or not source or not as_of or event.scheduled_at is None):
        return None, None
    try:
        observed = datetime.fromisoformat(as_of)
    except (TypeError, ValueError):
        return None, None
    if (observed.tzinfo is None or observed >= event.scheduled_at
            or observed.astimezone(EASTERN).date() > event.source_date):
        return None, None
    return consensus, source


def _highlights(event: Event, figures: list[dict]) -> list[str]:
    highlights = []
    for label, units in DETAIL_METRICS.get(event.indicator, ()):
        for figure in figures[1:]:
            if ((figure["label"] == label or figure["label"].startswith(f"{label} ("))
                    and (units is None or units == figure["units"])):
                highlights.append(_format_metric(figure))
                break
    return highlights


def _report(event: Event, history_index: dict) -> dict:
    release = event.release
    if release is None:
        raise ValueError(f"No verified bulletin for {event.id}")
    context = CONTEXT[event.indicator]
    sources = {str(release.url): "Official release bulletin"}
    figures = []
    head_match = None
    for metric in release.metrics:
        actual = list(metric.actual) if isinstance(metric.actual, tuple) else metric.actual
        previous = list(metric.previous) if isinstance(metric.previous, tuple) else metric.previous
        revised = list(metric.revised) if isinstance(metric.revised, tuple) else metric.revised
        match = _match(event, metric, history_index)
        consensus, source = _forecast(event, match[1]) if match and isinstance(actual, float) else (None, None)
        if source is not None:
            sources.setdefault(source, f"Attributed consensus for {metric.label}")
        if not figures:
            head_match = match
        figures.append({
            "label": metric.label, "units": metric.units, "actual": actual, "previous": previous,
            "revised": revised, "consensus": consensus, "surprise": surprise(actual, consensus),
            "forecast_source": source, "forecast_as_of": match[1]["forecast_as_of"] if source is not None else None,
        })

    headline = figures[0]
    summary = [_format_metric(headline)]
    lead_surprise = headline["surprise"]
    if lead_surprise == 0:
        summary.append("The reading matched the attributed forecast.")
    elif lead_surprise is not None:
        direction = "above" if lead_surprise > 0 else "below"
        distance = _change(abs(lead_surprise), headline["units"])
        summary.append(f"The reading was {distance} {direction} the attributed forecast.")
    highlights = _highlights(event, figures)
    if head_match is None:
        historical = ["A comparable archive series was unavailable for the headline figure."]
        previous_reading = earlier_estimate = None
    else:
        historical, previous, estimate = _historical(*head_match, sources)
        previous_reading = previous["actual"] if previous else None
        earlier_estimate = estimate["actual"] if estimate else None
    explanation = explain_release(
        event.indicator, release.metrics[0],
        earlier_estimate=earlier_estimate if isinstance(earlier_estimate, float) else None,
        previous_decision=previous_reading if isinstance(previous_reading, list) else None,
    )
    for figure in figures:
        if figure["revised"] is not None and figure["previous"] is not None and figure["revised"] != figure["previous"]:
            historical.append(
                f'The bulletin revised {figure["label"]} for the preceding period from '
                f'{_value(figure["previous"], figure["units"])} to {_value(figure["revised"], figure["units"])}.'
            )

    methodology = [
        "The figures reflect the linked bulletin as published. Prior-period revisions appear only when both "
        "values are available. Historical comparisons use earlier publication dates with matching units "
        "and, for GDP, the same estimate stage.",
        "The History tab contains the underlying series and interactive charts, including newer observations. "
        "This note was generated by deterministic rules from validated data.",
    ]
    if all(figure["consensus"] is None for figure in figures):
        methodology.append("No attributed forecast was available for an exact release and series match.")
    else:
        methodology.append("Surprise is the published actual minus the attributed forecast in matching units.")
    return {
        "id": f"{event.indicator}-{release.published_date.isoformat()}-{sha256(event.id.encode()).hexdigest()[:12]}",
        "event_id": event.id, "indicator": event.indicator, "name": event.name,
        "title": event.title if event.indicator == "gdp" else f"{event.name} · {release.period}",
        "period": release.period,
        "published_date": release.published_date.isoformat(), "source_url": str(release.url), "agency": event.agency,
        "scheduled_at": event.scheduled_at.isoformat() if event.scheduled_at is not None else None,
        "retrieved_at": event.release_retrieved_at.isoformat() if event.release_retrieved_at is not None else None,
        "history_url": f'#history/{head_match[0]["id"]}' if head_match else "#history",
        "figures": figures,
        "sections": [
            {"title": "Executive summary", "paragraphs": summary},
            {"title": "What this means", "paragraphs": explanation},
            {"title": "Historical analysis", "paragraphs": historical},
            {"title": "Detailed economic analysis", "paragraphs": [*highlights, context.analysis]},
            {"title": "Monetary policy implications", "paragraphs": [context.policy]},
            {"title": "Financial market reaction", "paragraphs": [
                "Verified market prices around the publication were unavailable for this note.", context.markets,
            ]},
            {"title": "Forward-looking scenarios", "paragraphs": [
                f"Base case. {context.base}", f"Upside. {context.upside}", f"Downside. {context.downside}",
                f"Key risks. {context.risks}", f"Upcoming catalysts. {context.catalysts}",
            ]},
            {"title": "Sources and methodology", "paragraphs": methodology},
        ],
        "sources": [{"label": label, "url": url} for url, label in sources.items()],
        "ai_options": dict(zip(("momentum", "comparison", "policy", "risks"), context.focus, strict=True)),
    }


def build_reports(events: list[Event], history: dict) -> list[dict]:
    """Build research notes in descending publication order."""
    index = _history_index(history)
    reports = [
        _report(event, index) for event in events
        if event.release is not None and event.source_date == event.release.published_date
        and event.indicator in CONTEXT and event.status != "postponed"
    ]
    return sorted(reports, key=lambda report: (report["published_date"], report["id"]), reverse=True)
