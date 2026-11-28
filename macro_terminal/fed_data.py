"""Read the announced federal funds target range from FOMC statements."""

import logging
import re
from datetime import datetime
from fractions import Fraction

import requests
from bs4 import BeautifulSoup

from .models import Event, ReleaseData, ReleaseMetric

LOG = logging.getLogger(__name__)
STATEMENTS = "https://www.federalreserve.gov/newsevents/pressreleases"
DASHES = str.maketrans("‐‑–—−", "-----")
RATE = r"\d+(?:\.\d+|(?:-\d+)?/\d+)?"
DECISION = re.compile(
    r"\bthe committee decided to (?:keep|maintain|raise|lower|increase|reduce) "
    r"the target range for the federal funds rate "
    rf"(?:by {RATE} percentage points? )?(?:at|to) "
    rf"(?P<lower>{RATE})(?: percent)? to (?P<upper>{RATE}) percent\b",
    re.IGNORECASE,
)


def parse_rate(value: str) -> float:
    whole, separator, fraction = value.partition("-")
    try:
        return float(Fraction(whole) + (Fraction(fraction) if separator else 0))
    except ZeroDivisionError as exc:
        raise ValueError("Invalid fraction in the FOMC target range") from exc


def parse_fed_statement(raw: bytes, event: Event) -> ReleaseData:
    """Require the bulletin's own date and the committee's adopted range."""
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    article = soup.select_one("#article")
    if article is None:
        raise ValueError("Missing FOMC statement article")
    heading = article.select_one("h3.title")
    published = article.select_one(".article__time")
    if heading is None or heading.get_text(strip=True).casefold() != "federal reserve issues fomc statement":
        raise ValueError("Expected an official FOMC statement")
    if published is None:
        raise ValueError("Missing FOMC statement date")
    published_date = datetime.strptime(published.get_text(" ", strip=True), "%B %d, %Y").date()
    if published_date != event.source_date:
        raise ValueError(f"FOMC statement date {published_date} does not match {event.source_date}")

    ranges = set()
    for paragraph in article.select("p"):
        sentence = " ".join(paragraph.get_text().translate(DASHES).split())
        for match in DECISION.finditer(sentence):
            ranges.add((parse_rate(match["lower"]), parse_rate(match["upper"])))
    if len(ranges) != 1:
        raise ValueError("Expected one unambiguous FOMC target range")
    actual = ranges.pop()
    if actual[0] >= actual[1]:
        raise ValueError("FOMC target range lower bound must be below the upper bound")

    return ReleaseData(
        published_date=published_date,
        period=event.period or published_date.isoformat(),
        url=event.source_url,
        metrics=[ReleaseMetric(label="Federal funds rate target range", units="Percent", actual=actual)],
    )


def collect_fed(client: requests.Session, events: list[Event]) -> dict[str, ReleaseData]:
    """Only collect statements linked from the official FOMC calendar."""
    results = {}
    last_failure = None
    for event in events:
        if event.source != "fed" or event.indicator != "fomc":
            continue
        url = f"{STATEMENTS}/monetary{event.source_date:%Y%m%d}a.htm"
        if str(event.source_url) != url:
            continue
        try:
            response = client.get(url, timeout=(10, 20))
            if response.status_code in (404, 410):
                continue
            response.raise_for_status()
            if response.url != url:
                raise ValueError("FOMC statement redirected away from its official release URL")
            results[event.id] = parse_fed_statement(response.content, event)
        except (ValueError, requests.RequestException) as exc:
            last_failure = exc
            LOG.warning("Could not collect FOMC statement for %s: %s", event.source_date, exc)
    if not results and last_failure is not None:
        raise last_failure
    return results
