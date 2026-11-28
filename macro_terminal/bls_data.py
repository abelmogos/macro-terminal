"""Read BLS figures from the dated CPI and Employment Situation archives."""

import logging
import re
from calendar import month_name
from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime, timedelta

import requests
from bs4 import BeautifulSoup, SoupStrainer, Tag

from .models import Event, ReleaseData, ReleaseMetric

LOG = logging.getLogger(__name__)
ARCHIVES = {"cpi": "cpi", "payrolls": "empsit"}
TITLES = {"cpi": "CONSUMER PRICE INDEX", "payrolls": "THE EMPLOYMENT SITUATION"}
MONTHS = {
    alias.lower(): i for i, name in enumerate(month_name) if i
    for alias in (name, name[:3])
} | {"sept": 9}
DATE_LINE = re.compile(
    r"^\s*\d{1,2}:\d{2}\s+[ap]\.m\.\s+\(ET\)\s+[A-Za-z]+,\s+"
    r"([A-Za-z]+ \d{1,2}, \d{4})",
    re.IGNORECASE | re.MULTILINE,
)
PAYROLL_REVISIONS = re.compile(
    r"\b(?:the change in total nonfarm payroll employment|the change) for ([A-Za-z]+)"
    r" was revised (?:up|down) by [0-9,]+, from ([+\-−]?[0-9,]+) to ([+\-−]?[0-9,]+)",
    re.IGNORECASE,
)
MONTHLY_PAYROLL_UNITS = "Thousands of jobs, month over month, seasonally adjusted"


def _month(value: str) -> date | None:
    match = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{4})(?:\s*\(\s*p\s*\))?", value)
    if match and (month := MONTHS.get(match[1].lower())):
        return date(int(match[2]), month, 1)
    return None


def _number(value: str) -> float | None:
    normalized = value.strip().replace("−", "-").replace(",", "").removeprefix("$")
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", normalized):
        return float(normalized)
    return None


def _column(table: Tag, period: date, year_over_year: bool = False) -> str | None:
    for header in table.select("thead th[id]"):
        label = header.get_text(" ", strip=True)
        if year_over_year:
            match = re.search(r"12-mos\. ended\s+(.+)$", label, re.IGNORECASE)
            if not match:
                continue
            label = match[1]
        if _month(label) == period:
            return str(header["id"])
    return None


def _value(table: Tag, row: str, column: str | None) -> float | None:
    if not column:
        return None
    for tag in table.select("tbody tr"):
        stub = tag.find("th", recursive=False)
        if stub is None or row != stub.get_text(" ", strip=True):
            continue
        for field in tag.find_all("td", recursive=False):
            if column in field.get("headers", []):
                digits = field.select_one(".datavalue") or field
                return _number(digits.get_text(" ", strip=True))
    return None


def _table(document: BeautifulSoup, table_id: str) -> Tag:
    table = document.find("table", id=table_id)
    if not isinstance(table, Tag):
        raise ValueError(f"Missing BLS table: {table_id}")
    return table


def _cpi(document: BeautifulSoup, period: date, prior: date) -> list[ReleaseMetric]:
    table = _table(document, "cpi_pressa")
    month = _column(table, period)
    previous_month = _column(table, prior)
    year = _column(table, period, year_over_year=True)
    metrics = []
    for row, label in (
        ("All items", "Headline CPI"),
        ("All items less food and energy", "Core CPI"),
    ):
        if (actual := _value(table, row, month)) is not None:
            metrics.append(ReleaseMetric(
                label=f"{label} (monthly)", units="% month over month, seasonally adjusted", actual=actual,
                previous=_value(table, row, previous_month),
            ))
        if (actual := _value(table, row, year)) is not None:
            metrics.append(ReleaseMetric(
                label=f"{label} (annual)", units="% year over year, unadjusted", actual=actual,
            ))
        if not metrics:
            raise ValueError("No headline CPI change in BLS release")
    return metrics


def _payrolls(document: BeautifulSoup, bulletin: str, period: date, prior: date) -> list[ReleaseMetric]:
    table = _table(document, "ces_table10")
    column, prev_column = _column(table, period), _column(table, prior)
    actual = _value(table, "Total nonfarm", column)
    if actual is None:
        raise ValueError("No monthly payroll change in BLS release")
    previous = _value(table, "Total nonfarm", prev_column)
    revised = None
    for revision in PAYROLL_REVISIONS.finditer(" ".join(bulletin.split())):
        if revision[1].lower() != month_name[prior.month].lower():
            continue
        old, new = (_number(item) for item in revision.group(2, 3))
        if new is not None and new / 1000 == previous and old is not None and old != new:
            previous, revised = old / 1000, new / 1000
        break

    metrics = [ReleaseMetric(
        label="Total nonfarm payrolls", units=MONTHLY_PAYROLL_UNITS,
        actual=actual, previous=previous, revised=revised,
    )]
    for row, label, units in (
        ("Total private", "Private payrolls", MONTHLY_PAYROLL_UNITS),
        ("Manufacturing", "Manufacturing payrolls", MONTHLY_PAYROLL_UNITS),
        ("Government", "Government payrolls", MONTHLY_PAYROLL_UNITS),
        ("Average hourly earnings", "Private-sector average hourly earnings",
         "USD per hour, seasonally adjusted"),
    ):
        if (value := _value(table, row, column)) is not None:
            metrics.append(ReleaseMetric(
                label=label, units=units,
                actual=value, previous=_value(table, row, prev_column),
            ))

    households = document.find("table", id="cps_empsit_sum")
    if isinstance(households, Tag):
        current = _column(households, period)
        previous_column = _column(households, prior)
        for row, label in (
            ("Unemployment rate", "Unemployment rate"),
            ("Participation rate", "Labor force participation rate"),
        ):
            if (value := _value(households, row, current)) is not None:
                metrics.append(ReleaseMetric(
                    label=label, units="%, seasonally adjusted", actual=value,
                    previous=_value(households, row, previous_column),
                ))
    return metrics


def parse_bls_release(raw: bytes, event: Event, url: str) -> ReleaseData:
    document = BeautifulSoup(raw, "html.parser", parse_only=SoupStrainer(["pre", "table"]))
    headline = re.compile(
        rf"^\s*{TITLES[event.indicator]}\s*[-–—]+\s*([A-Za-z]+ \d{{4}})\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    for tag in document.find_all("pre"):
        bulletin = tag.get_text()
        reference = headline.search(bulletin)
        if reference:
            break
    else:
        raise ValueError("BLS bulletin has no release headline")

    published = DATE_LINE.search(bulletin)
    if not published or datetime.strptime(published[1], "%B %d, %Y").date() != event.source_date:
        raise ValueError("BLS bulletin publication date does not match calendar event")
    period = _month(reference[1])
    if period is None or period >= event.source_date.replace(day=1):
        raise ValueError("BLS bulletin has an invalid reference period")
    if event.period and _month(event.period.strip()) != period:
        raise ValueError("BLS bulletin reference period does not match calendar event")

    prior = (period - timedelta(days=1)).replace(day=1)
    if event.indicator == "cpi":
        metrics = _cpi(document, period, prior)
    else:
        metrics = _payrolls(document, bulletin, period, prior)
    return ReleaseData(
        published_date=event.source_date, period=f"{month_name[period.month]} {period.year}",
        url=url, metrics=metrics,
    )


BulletinParser = Callable[[bytes, Event, str], ReleaseData]


def collect_bls(
    client: requests.Session, events: Iterable[Event],
    *, extra_parsers: Mapping[str, tuple[str, BulletinParser]] | None = None,
) -> dict[str, ReleaseData]:
    parsers = {
        **{key: (archive, parse_bls_release) for key, archive in ARCHIVES.items()},
        **(extra_parsers or {}),
    }
    results = {}
    last_failure = None
    for event in events:
        adapter = parsers.get(event.indicator)
        if adapter is None:
            continue
        archive, parse = adapter
        url = f"https://www.bls.gov/news.release/archives/{archive}_{event.source_date:%m%d%Y}.htm"
        try:
            response = client.get(url, timeout=20)
            if response.status_code in {404, 410}:
                continue
            response.raise_for_status()
            results[event.id] = parse(response.content, event, url)
        except (requests.RequestException, ValueError) as exc:
            last_failure = exc
            LOG.warning("Could not read BLS release at %s: %s", url, exc)
    if not results and last_failure is not None:
        raise last_failure
    return results
