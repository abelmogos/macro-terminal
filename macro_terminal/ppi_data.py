"""Read final-demand producer prices from BLS's dated PPI bulletins."""

import re
from calendar import month_name
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup, SoupStrainer, Tag

from .bls_data import DATE_LINE, _month, _number, _table
from .models import Event, ReleaseData, ReleaseMetric

HEADLINE = re.compile(
    r"^[ \t]*PRODUCER PRICE INDEX(?:ES)?[ \t]*[-–—]+[ \t]*([A-Za-z]+ \d{4})[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
MONTHLY_UNITS = "% month over month, seasonally adjusted"
ANNUAL_UNITS = "% year over year, unadjusted"
METRICS = (
    ("Headline PPI (monthly)", MONTHLY_UNITS, "Total final demand"),
    ("Headline PPI (annual)", ANNUAL_UNITS, "Change in final demand from 12 months ago (unadj.)"),
    ("PPI less food, energy, and trade services (monthly)", MONTHLY_UNITS, "Final demand less foods, energy, and trade"),
    ("PPI less food, energy, and trade services (annual)", ANNUAL_UNITS,
     "Change in final demand less foods, energy, and trade from 12 mo. ago (unadj.)"),
    ("Final demand goods PPI (monthly)", MONTHLY_UNITS, "Final demand goods Total"),
    ("Final demand services PPI (monthly)", MONTHLY_UNITS, "Final demand services Total"),
)


def _column_labels(table: Tag) -> dict[str, str]:
    headers = table.select("thead th[id]")
    names_by_id = {str(header["id"]): header.get_text(" ", strip=True) for header in headers}
    columns = {}
    for header in headers:
        key = str(header["id"])
        group = [names_by_id[parent] for parent in header.get("headers", []) if parent in names_by_id]
        label = " ".join([*group, names_by_id[key]])
        if label in columns:
            raise ValueError(f"Ambiguous column in BLS producer-price Table A: {label}")
        columns[label] = key
    return columns


def _period_rows(table: Tag) -> dict[date, Tag]:
    rows = {}
    year = None
    for row in table.select("tbody tr"):
        stub = row.find("th", recursive=False)
        if stub is None:
            continue
        label = stub.get_text(" ", strip=True)
        if re.fullmatch(r"\d{4}", label):
            year = int(label)
            continue
        if year is None:
            continue
        month_label = re.sub(r"\s*\([^)]*\)\s*$", "", label)
        period = _month(f"{month_label} {year}")
        if period is None:
            continue
        if period in rows:
            raise ValueError(f"Duplicate reference month in BLS producer-price Table A: {period}")
        rows[period] = row
    return rows


def _reading(row: Tag | None, column: str) -> float | None:
    if row is None:
        return None
    cells = [cell for cell in row.find_all("td", recursive=False) if column in cell.get("headers", [])]
    if len(cells) > 1:
        raise ValueError(f"Duplicate figure in BLS producer-price Table A: {column}")
    if not cells:
        return None
    field = cells[0].select_one(".datavalue") or cells[0]
    return _number(field.get_text(" ", strip=True))


def parse_ppi_release(raw: bytes, event: Event, url: str) -> ReleaseData:
    """Match the embargo date and reference period before reading Table A figures."""
    if event.indicator != "ppi":
        raise ValueError("Producer-price bulletin requires a PPI event")

    document = BeautifulSoup(raw, "html.parser", parse_only=SoupStrainer(["pre", "table"]))
    for box in document.find_all("pre"):
        bulletin = box.get_text()
        headline = HEADLINE.search(bulletin)
        if headline:
            break
    else:
        raise ValueError("BLS producer-price bulletin has no release headline")

    published = DATE_LINE.search(bulletin)
    if not published or datetime.strptime(published[1], "%B %d, %Y").date() != event.source_date:
        raise ValueError("BLS producer-price bulletin publication date does not match calendar event")
    period = _month(headline[1])
    if period is None or period >= event.source_date.replace(day=1):
        raise ValueError("BLS producer-price bulletin has an invalid reference period")
    if event.period and _month(event.period.strip()) != period:
        raise ValueError("BLS producer-price bulletin reference period does not match calendar event")

    table = _table(document, "ppi_nrtablea")
    columns = _column_labels(table)
    rows = _period_rows(table)
    if period not in rows:
        raise ValueError("BLS producer-price Table A lacks the verified reference period")
    preceding_month = (period - timedelta(days=1)).replace(day=1)
    metrics = []
    for label, units, column_label in METRICS:
        if column := columns.get(column_label):
            if (actual := _reading(rows[period], column)) is not None:
                metrics.append(ReleaseMetric(
                    label=label, units=units, actual=actual, previous=_reading(rows.get(preceding_month), column),
                ))
    if not metrics or not metrics[0].label.startswith("Headline PPI "):
        raise ValueError("BLS producer-price bulletin has no headline PPI change")
    return ReleaseData(
        published_date=event.source_date, period=f"{month_name[period.month]} {period.year}", url=url, metrics=metrics,
    )
