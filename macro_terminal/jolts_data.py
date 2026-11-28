"""Read U.S. JOLTS observations from the date-matched BLS bulletin."""

import re
from calendar import month_name
from datetime import date, datetime, timedelta
from decimal import Decimal, DecimalException, ROUND_HALF_UP
from math import isfinite

from bs4 import BeautifulSoup, SoupStrainer, Tag

from .bls_data import DATE_LINE, _month, _number, _value
from .models import Event, ReleaseData, ReleaseMetric

HEADLINE = re.compile(
    r"^\s*JOB OPENINGS AND LABOR TURNOVER\s*[-–—]+\s*([A-Za-z]+ \d{4})\s*$",
    re.IGNORECASE | re.MULTILINE,
)
REVISION = re.compile(
    r"\bthe number of job openings for ([A-Za-z]+) was revised (up|down) by "
    r"([\d,]+) to (\d+(?:\.\d+)?) million\b",
    re.IGNORECASE,
)
OPENINGS = "Thousands of openings, seasonally adjusted"
FLOWS = "Thousands, seasonally adjusted"
RATES = "%, seasonally adjusted"
LEVELS = "Levels (in thousands)"


def _column(table: Tag, period: date, group: str) -> str | None:
    caption = table.find("caption")
    if caption is None or ", seasonally adjusted" not in caption.get_text(" ", strip=True).lower():
        return None
    headers = table.select("thead th[id]")
    group_id = next((str(tag["id"]) for tag in headers if tag.get_text(" ", strip=True).startswith(group)), None)
    if group_id is None:
        return None
    for tag in headers:
        if (
            group_id in tag.get("headers", [])
            and _month(tag.get_text(" ", strip=True)) == period
        ):
            return str(tag["id"])
    return None


def _reported_revision(bulletin: str, prior: date, revised: float | None) -> tuple[float | None, float | None]:
    """Use the exact change and the revised table level when the rounded text agrees."""
    if revised is None:
        return None, None
    for match in REVISION.finditer(" ".join(bulletin.split())):
        month, direction, magnitude, rounded = match.groups()
        if month.lower() != month_name[prior.month].lower():
            continue
        jobs = _number(magnitude)
        if jobs is None or not isfinite(jobs) or jobs <= 0 or jobs % 1000:
            continue
        try:
            rounded_level = Decimal(rounded)
            reported_level = (Decimal(str(revised)) / 1000).quantize(rounded_level, rounding=ROUND_HALF_UP)
        except DecimalException:
            continue
        if reported_level != rounded_level:
            continue
        change = jobs / 1000 if direction.lower() == "up" else -jobs / 1000
        previous = revised - change
        if previous >= 0:
            return previous, revised
    return revised, None


def parse_jolts_release(raw: bytes, event: Event, url: str) -> ReleaseData:
    if event.indicator != "jolts":
        raise ValueError("The archive event is not a national JOLTS release")
    document = BeautifulSoup(raw, "html.parser", parse_only=SoupStrainer(["pre", "table"]))
    for pre in document.find_all("pre"):
        bulletin = pre.get_text()
        reference = HEADLINE.search(bulletin)
        if reference:
            break
    else:
        raise ValueError("BLS bulletin has no national JOLTS headline")

    normalized = re.sub(r"^[ \t]*For release(?: at)?[ \t]+", "", bulletin, flags=re.IGNORECASE | re.MULTILINE)
    published = DATE_LINE.search(normalized)
    if not published or datetime.strptime(published[1], "%B %d, %Y").date() != event.source_date:
        raise ValueError("JOLTS bulletin publication date does not match the calendar event")
    period = _month(reference[1])
    if period is None or period >= event.source_date.replace(day=1):
        raise ValueError("JOLTS bulletin has an invalid reference month")
    if event.period and _month(event.period.strip()) != period:
        raise ValueError("JOLTS bulletin reference month does not match the calendar event")
    prior = (period - timedelta(days=1)).replace(day=1)

    metrics = []
    for table_id, group, label, units in (
        ("jolts_table1", LEVELS, "Total nonfarm job openings", OPENINGS),
        ("jolts_table1", "Rates", "Job openings rate", RATES),
        ("jolts_table2", LEVELS, "Total nonfarm hires", FLOWS),
        ("jolts_table3", LEVELS, "Total nonfarm separations", FLOWS),
        ("jolts_table4", LEVELS, "Total nonfarm quits", FLOWS),
        ("jolts_table5", LEVELS, "Total nonfarm layoffs and discharges", FLOWS),
    ):
        table = document.find("table", id=table_id)
        actual = _value(table, "Total", _column(table, period, group)) if isinstance(table, Tag) else None
        if actual is None or not isfinite(actual) or actual < 0 or (units == RATES and actual > 100):
            if not metrics:
                raise ValueError("JOLTS bulletin has no comparable total nonfarm openings level")
            continue
        previous = _value(table, "Total", _column(table, prior, group))
        revised = None
        if previous is not None and (not isfinite(previous) or previous < 0 or (units == RATES and previous > 100)):
            previous = None
        if not metrics:
            previous, revised = _reported_revision(bulletin, prior, previous)
        metrics.append(ReleaseMetric(
            label=label, units=units, actual=actual, previous=previous, revised=revised,
        ))
    return ReleaseData(
        published_date=event.source_date, period=f"{month_name[period.month]} {period.year}",
        url=url, metrics=metrics,
    )
