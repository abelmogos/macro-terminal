"""Match GDP and PCE calendar events to their official BEA release vintages."""

import logging
import re
from calendar import month_abbr, month_name
from collections.abc import Iterator
from datetime import date, datetime
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup, Tag

from .models import Event, ReleaseData, ReleaseMetric
from .sources import EASTERN

ORIGIN = "https://www.bea.gov"
CURRENT = f"{ORIGIN}/news/current-releases"
ARCHIVE = f"{ORIGIN}/news/archive"
LOG = logging.getLogger(__name__)
GDP_STAGE = r"(advance|second|third|initial|updated) estimate"
GDP_PERIOD = r"\b([1-4])(?:st|nd|rd|th) quarter(?: and year)? (\d{4})\b"
ORDINAL = ("first", "second", "third", "fourth")
MONTH = "|".join(month_name[1:])
PCE_PERIOD = rf"(({MONTH}) and )?({MONTH}) (\d{{4}})"
MAGNITUDE = r"\d+(?:\.\d+)?"
NUMBER = rf"[+-]?{MAGNITUDE}"


def _text(tag: Tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).split())


def _gdp_identity(title: str) -> tuple[int, int, str] | None:
    if not re.match(r"^(?:GDP\s*\(|Gross Domestic Product(?:,|\s*\())", title, re.I):
        return None
    period = re.search(GDP_PERIOD, title, re.I)
    stage = re.search(GDP_STAGE, title, re.I)
    if period and stage:
        return int(period[1]), int(period[2]), stage[1].lower()
    return None


def _pce_identity(title: str) -> tuple[str | None, str, int] | None:
    match = re.fullmatch(rf"Personal Income and Outlays, {PCE_PERIOD}", title, re.I)
    if match:
        return match[2].title() if match[2] else None, match[3].title(), int(match[4])
    return None


def _identity(indicator: str, title: str):
    return _gdp_identity(title) if indicator == "gdp" else _pce_identity(title)


def _official_url(url: str) -> str:
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != "www.bea.gov" or
        not re.fullmatch(r"/news/\d{4}/[a-z\d-]+", parsed.path)):
        raise ValueError(f"Unexpected BEA bulletin URL: {url}")
    return url


def _listing(soup: BeautifulSoup) -> dict[tuple, set[str]]:
    if not soup.select_one(".view-release-archive"):
        raise ValueError("BEA release listing not found")
    releases = {}
    for row in soup.select(".release-row"):
        link = row.select_one('a[href^="/news/"]')
        published = row.select_one("time[datetime]")
        if link is None or published is None:
            continue
        title = _text(link)
        identity = _gdp_identity(title) or _pce_identity(title)
        if identity is None:
            continue
        stamp = datetime.fromisoformat(published["datetime"])
        if stamp.tzinfo is None:
            continue
        day = stamp.astimezone(EASTERN).date()
        url = _official_url(urljoin(ORIGIN, link["href"]))
        releases.setdefault((day, identity), set()).add(url)
    return releases


def _soup(client: requests.Session, url: str, *, params: dict | None = None) -> BeautifulSoup:
    response = client.get(url, params=params, timeout=(10, 20))
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser")


def _release_date(soup: BeautifulSoup) -> date:
    stamp = soup.select_one("#home .field--name-field-release-date")
    if stamp is not None:
        match = re.search(rf"\b({MONTH}) (\d{{1,2}}), (\d{{4}})\b", _text(stamp), re.I)
        if match:
            month = list(month_name).index(match[1].title())
            return date(int(match[3]), month, int(match[2]))
    raise ValueError("BEA bulletin release date not found")


def _tables(body: Tag) -> Iterator[list[list[str]]]:
    for table in body.select("table"):
        rows = [
            [_text(cell) for cell in row.find_all(["th", "td"], recursive=False)]
            for row in table.select("tr")
        ]
        if rows and rows[0]:
            yield rows


def _numeric(row: list[str], index: int) -> float | None:
    if index < 1 or index >= len(row):
        return None
    value = row[index].replace("−", "-")
    return float(value) if re.fullmatch(NUMBER, value) else None


def _signed(direction: str | None, number: str | None) -> float:
    if number is None:
        return 0.0
    return -float(number) if direction.lower() == "decreased" else float(number)


GDP_LABELS = {
    "real gdp": "Real GDP growth",
    "current-dollar gdp": "Nominal GDP growth",
    "real final sales to private domestic purchasers": "Real final sales to private domestic purchasers",
    "real gdi": "Real gross domestic income growth",
    "gross domestic purchases price index": "Gross domestic purchases prices",
    "pce price index": "PCE prices",
    "pce price index excluding food and energy": "Core PCE prices",
}


def _gdp_metrics(body: Tag, identity: tuple[int, int, str]) -> list[ReleaseMetric]:
    quarter, year, stage = identity
    previous_quarter = ORDINAL[(quarter - 2) % 4]
    previous_year = year - (quarter == 1)
    units = "% q/q, annualized"
    previous_growth = None
    actual_growth = None
    lead = body.find("p")
    if lead is not None:
        lead_text = _text(lead)
        headline = re.search(
            rf"\breal gross domestic product\s*\(\s*GDP\s*\)\s+"
            rf"(?:(increased|decreased) at an annual rate of ({MAGNITUDE}) percent|was unchanged)"
            rf" in the {ORDINAL[quarter - 1]} quarter of {year}\b",
            lead_text, re.I,
        )
        if headline:
            actual_growth = _signed(headline[1], headline[2])
        previous = re.search(
            rf"\bIn the {previous_quarter} quarter(?: of {previous_year})?, real GDP "
            rf"(?:(increased|decreased) ({MAGNITUDE}) percent|was unchanged)",
            lead_text, re.I,
        )
        if previous:
            previous_growth = _signed(previous[1], previous[2])

    metrics = []
    revisions = {}
    for rows in _tables(body):
        heading = rows[0][0].lower()
        if heading.startswith("real gdp and related measures"):
            header = f"{stage} estimate"
            index = next((i for row in rows[:4] for i, cell in enumerate(row) if cell.lower() == header), -1)
            for row in rows:
                if not row:
                    continue
                label = GDP_LABELS.get(row[0].lower().replace(",", ""))
                value = _numeric(row, index)
                if label and value is not None:
                    metrics.append(ReleaseMetric(label=label, units=units, actual=value))
        elif heading == f"{previous_quarter} quarter {previous_year}":
            if not any([cell.lower() for cell in row[1:]] == ["previous estimate", "revised estimate"]
                       for row in rows[:3]):
                continue
            for row in rows:
                if not row:
                    continue
                label = GDP_LABELS.get(row[0].lower().replace(",", ""))
                previous = _numeric(row, 1)
                revised = _numeric(row, 2)
                if label and previous is not None and revised is not None:
                    revisions[label] = previous, revised

    headline_label = GDP_LABELS["real gdp"]
    table_headline = next((metric for metric in metrics if metric.label == headline_label), None)
    if table_headline is None:
        if actual_growth is None:
            raise ValueError("Real GDP growth not found in BEA bulletin")
        table_headline = ReleaseMetric(label=headline_label, units=units, actual=actual_growth)
    elif actual_growth is not None and actual_growth != table_headline.actual:
        raise ValueError("BEA GDP headline disagrees with the table")
    ordered = [table_headline, *(metric for metric in metrics if metric.label != headline_label)]
    result = []
    for metric in ordered:
        previous, revised = revisions.get(metric.label, (None, None))
        if previous is None and metric.label == headline_label:
            previous = previous_growth
        result.append(metric.model_copy(update={"previous": previous, "revised": revised}))
    return result


PCE_LABELS = {
    "pce price index": "PCE price index",
    "pce price index excluding food and energy": "Core PCE price index",
    "current-dollar personal income": "Personal income",
    "current-dollar pce": "Personal spending",
    "current-dollar personal consumption expenditures (pce)": "Personal spending",
    "real pce": "Real personal spending",
}


def _pce_prose(body: Tag, month: str, comparison: str, units: str) -> list[ReleaseMetric]:
    for paragraph in body.find_all("p", recursive=False):
        text = _text(paragraph)
        match = re.match(
            rf"From {comparison}, the PCE price index (?:for )?{month} "
            rf"(?:(increased|decreased) ({MAGNITUDE}) percent|was unchanged)",
            text, re.I,
        )
        if match is None:
            continue
        metrics = [ReleaseMetric(label="PCE price index", units=units, actual=_signed(*match.groups()))]
        core = re.search(
            rf"Excluding food and energy, the PCE price index (?:also )?"
            rf"(?:(increased|decreased) ({MAGNITUDE}) percent|was unchanged)",
            text, re.I,
        )
        if core:
            metrics.append(ReleaseMetric(label="Core PCE price index", units=units, actual=_signed(*core.groups())))
        return metrics
    return []


def _pce_metrics(body: Tag, identity: tuple[str | None, str, int]) -> list[ReleaseMetric]:
    first, month, _ = identity
    month_number = list(month_name).index(month)
    previous_number = (month_number - 2) % 12 + 1
    preceding = month_name[previous_number].lower()
    previous_month_pattern = rf"(?:{preceding}|{month_abbr[previous_number].lower()}\.?)"
    current_month_pattern = rf"(?:{month.lower()}|{month_abbr[month_number].lower()}\.?)"
    annual = [] if first else _pce_prose(body, month, "the same month one year ago", "% y/y")
    for rows in _tables(body):
        header = rows[0][0].lower()
        if not header.startswith("personal income and related measures"):
            continue
        if "percent change from preceding month" in header:
            headers = [[cell.lower() for cell in row] for row in rows[:4]]
            date_row = next((row for row in headers if month.lower() in row), [])
            if not date_row:
                continue
            index = date_row.index(month.lower())
            previous_index = date_row.index(preceding) if preceding in date_row else -1
        elif first is None and re.search(
            rf"percent change from {previous_month_pattern} to {current_month_pattern}(?:[^a-z]|$)", header,
        ):
            index, previous_index = 1, -1
        else:
            continue

        values = {}
        for row in rows:
            if not row:
                continue
            label = PCE_LABELS.get(row[0].lower().replace(",", ""))
            actual = _numeric(row, index)
            if label and actual is not None:
                values[label] = ReleaseMetric(
                    label=f"{label} ({month})" if first else label,
                    units="% m/m", actual=actual, previous=_numeric(row, previous_index),
                )
        if values.get("PCE price index") is not None:
            metrics = [values.pop(label) for label in ("PCE price index", "Core PCE price index") if label in values]
            return metrics + annual + list(values.values())
    if first is None and (monthly := _pce_prose(body, month, "the preceding month", "% m/m")):
        return monthly + annual
    raise ValueError("Monthly PCE price index not found in BEA bulletin")


def parse_bea_bulletin(soup: BeautifulSoup, row: Event, url: str) -> ReleaseData:
    day = _release_date(soup)
    if day != row.source_date:
        raise ValueError("BEA bulletin date disagrees with calendar")
    heading = soup.select_one("#home h1")
    body = soup.select_one("#home .field--name-body")
    identity = _identity(row.indicator, row.title)
    if heading is None or body is None or identity is None or _identity(row.indicator, _text(heading)) != identity:
        raise ValueError("BEA bulletin title disagrees with calendar period or estimate")
    if row.indicator == "gdp":
        period = re.search(GDP_PERIOD, row.title, re.I)
        expected_period = period[0] if period is not None else ""
        metrics = _gdp_metrics(body, identity)
    else:
        expected_period = row.title.partition(",")[2].strip()
        metrics = _pce_metrics(body, identity)
    if row.period is None or row.period.casefold() != expected_period.casefold():
        raise ValueError("BEA bulletin reporting period disagrees with calendar")
    return ReleaseData(published_date=day, period=row.period, url=_official_url(url), metrics=metrics)


def collect_bea(client: requests.Session, events: list[Event]) -> dict[str, ReleaseData]:
    """Use current and archived release listings, validating each bulletin independently."""
    pending = {}
    for row in events:
        if (row.source == "bea" and row.indicator in {"gdp", "pce"} and
            (identity := _identity(row.indicator, row.title)) is not None):
            pending[row.id] = row, (row.source_date, identity)
    if not pending:
        return {}
    releases = {}
    failures = []
    try:
        releases = _listing(_soup(client, CURRENT))
    except (requests.RequestException, ValueError) as error:
        failures.append(error)
        LOG.warning("BEA current listing unavailable: %s", error)

    searches = {(row.source_date.year, row.indicator) for row, key in pending.values() if key not in releases}
    if searches:
        try:
            archive = _soup(client, ARCHIVE)
            codes = {_text(option): option["value"] for option in archive.select("#edit-created-1 option[value]")}
            products = {_text(option): option["value"] for option in
                        archive.select("#edit-field-related-product-target-id option[value]")}
            for year, indicator in sorted(searches):
                if str(year) not in codes:
                    continue
                params = {
                    "created_1": codes[str(year)],
                    "field_related_product_target_id": products.get("Gross Domestic Product", "All") if indicator == "gdp" else "All",
                    "title": "Personal Income and Outlays" if indicator == "pce" else "",
                }
                try:
                    listing = _listing(_soup(client, ARCHIVE, params=params))
                    for key, urls in listing.items():
                        releases.setdefault(key, set()).update(urls)
                except (requests.RequestException, ValueError) as error:
                    failures.append(error)
                    LOG.warning("BEA %s archive unavailable for %s: %s", indicator, year, error)
        except (requests.RequestException, KeyError, ValueError) as error:
            failures.append(error)
            LOG.warning("BEA archive filters unavailable: %s", error)

    results = {}
    for row, key in pending.values():
        urls = releases.get(key, set())
        if not urls and row.indicator == "pce":
            first, month, year = key[1]
            slug = f"{first}-and-{month}" if first else month
            urls = {f"{ORIGIN}/news/{row.source_date.year}/personal-income-and-outlays-{slug.lower()}-{year}"}
        if len(urls) != 1:
            if urls:
                LOG.warning("Multiple BEA bulletins match %s", row.id)
            continue
        url, = urls
        try:
            results[row.id] = parse_bea_bulletin(_soup(client, url), row, url)
        except requests.HTTPError as error:
            if error.response is None or error.response.status_code not in (404, 410):
                failures.append(error)
                LOG.warning("BEA bulletin %s unavailable: %s", row.id, error)
        except (requests.RequestException, ValueError) as error:
            failures.append(error)
            LOG.warning("BEA bulletin %s rejected: %s", row.id, error)
    if not results and failures:
        raise ValueError("BEA release collection failed without any verified bulletins") from failures[0]
    return results
