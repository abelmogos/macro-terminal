"""Convert official schedule documents to normalized events."""

import re
from calendar import month_name
from datetime import UTC, date, datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from icalendar import Calendar
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import Event, Indicator, Source

EASTERN = ZoneInfo("America/New_York")
MONTHS = {name[:3].lower(): i for i, name in enumerate(month_name) if i}


def session() -> requests.Session:
    client = requests.Session()
    retry = Retry(total=3, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
    client.mount("https://", HTTPAdapter(max_retries=retry))
    client.headers["User-Agent"] = "MacroTerminal/0.1 (economic calendar)"
    return client


def event(indicator: Indicator, source: Source, uid: str, title: str, day: date, **extra) -> Event:
    return Event(
        id=f"{indicator.id}:{uid}", indicator=indicator.id, name=indicator.name,
        title=title, source=indicator.source, agency=source.agency,
        country=indicator.country, category=indicator.category,
        impact=indicator.impact, units=indicator.units, source_date=day,
        **{"source_url": indicator.url, **extra},
    )


def parse_ics(raw: bytes, indicators: list[Indicator], source: Source) -> list[Event]:
    results = {}
    for item in Calendar.from_ical(raw).walk("VEVENT"):
        title = str(item["SUMMARY"]).strip()
        for indicator in indicators:
            if not re.search(indicator.pattern, title, re.I):
                continue
            start = item.decoded("DTSTART")
            if isinstance(start, datetime):
                if item["DTSTART"].params.get("TZID") == "US-Eastern":
                    start = start.replace(tzinfo=EASTERN)
                if start.tzinfo is None:
                    raise ValueError(f"Missing time zone for {title}")
                day = start.astimezone(EASTERN).date()
                instant = start.astimezone(UTC)
            else:
                day, instant = start, None
            period = None
            if indicator.id == "gdp":
                match = re.search(r"\b[1-4](?:st|nd|rd|th) Quarter(?: and Year)? \d{4}\b", title)
                period = match.group() if match else None
            elif indicator.id == "pce":
                period = title.partition(",")[2].strip() or None
            status = "postponed" if str(item.get("STATUS", "")).upper() == "CANCELLED" else "scheduled"
            row = event(indicator, source, str(item["UID"]), title, day,
                        scheduled_at=instant, period=period, status=status)
            sequence = int(item.get("SEQUENCE", 0))
            if row.id in results and results[row.id][0] == sequence and results[row.id][1] != row:
                raise ValueError(f"Conflicting schedule entries for {row.id}")
            if row.id not in results or sequence >= results[row.id][0]:
                results[row.id] = sequence, row
    return [row for _, row in results.values()]


def bls_periods(raw: bytes) -> dict[date, str]:
    soup = BeautifulSoup(raw, "html.parser")
    for table in soup.select("table"):
        headers = [cell.get_text(" ", strip=True) for cell in table.select("th")]
        if headers[:2] != ["Reference Month", "Release Date"]:
            continue
        periods = {}
        for line in table.select("tr"):
            cells = [cell.get_text(" ", strip=True) for cell in line.select("td")]
            if len(cells) < 2 or not cells[1]:
                continue
            match = re.fullmatch(r"([A-Za-z]+)\.? (\d{1,2}), (\d{4})", cells[1])
            if match and cells[0]:
                day = date(int(match[3]), MONTHS[match[1][:3].lower()], int(match[2]))
                periods[day] = cells[0]
        return periods
    raise ValueError("BLS reference month table not found")


def parse_fed(raw: bytes, indicators: list[Indicator], source: Source) -> list[Event]:
    soup = BeautifulSoup(raw, "html.parser")
    results = []
    for panel in soup.select(".panel"):
        heading = panel.select_one(":scope > .panel-heading")
        if heading is None:
            continue
        match = re.fullmatch(r"(\d{4}) FOMC Meetings", heading.get_text(" ", strip=True))
        if match is None:
            continue
        year = int(match.group(1))
        for meeting in panel.select(".fomc-meeting"):
            month = meeting.select_one(".fomc-meeting__month").get_text(strip=True)
            dates = meeting.select_one(".fomc-meeting__date").get_text(strip=True)
            if "notation vote" in dates.lower():
                continue
            days = re.fullmatch(r"(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?\*?", dates)
            if days is None:
                raise ValueError(f"Unrecognized FOMC schedule entry: {month} {dates}")
            first_month = MONTHS[month.split("/")[0][:3].lower()]
            last_month = MONTHS[month.split("/")[-1][:3].lower()]
            end = date(year + (last_month < first_month), last_month, int(days[2] or days[1]))
            statement = meeting.select_one('a[href^="/newsevents/pressreleases/monetary"][href$="a.htm"]')
            url = urljoin(str(source.feed), statement["href"]) if statement else source.feed
            for indicator in indicators:
                if re.search(indicator.pattern, "FOMC Decision"):
                    results.append(event(indicator, source, f"{year}-{first_month:02}-{int(days[1]):02}",
                                         "FOMC Decision", end, period=f"{month} {dates}, {year}",
                                         source_url=url))
    return results


def fed_times(raw: bytes, year: int, month: int) -> dict[date, datetime]:
    """Read decision times from the Fed's monthly calendar, excluding minutes and press conferences."""
    soup = BeautifulSoup(raw, "html.parser")
    times = {}
    for panel in soup.select(".panel-unstyled .panel-body"):
        title = panel.select_one(".col-xs-7 > p")
        if title is None or title.get_text(" ", strip=True) != "FOMC Meeting":
            continue
        day = int(panel.select_one(".col-xs-3 > p").get_text(strip=True))
        time = panel.select_one(".col-xs-2 > p").get_text(strip=True).upper().replace(".", "")
        instant = datetime.strptime(time, "%I:%M %p").time()
        release_day = date(year, month, day)
        times[release_day] = datetime.combine(release_day, instant, EASTERN).astimezone(UTC)
    return times


def enrich_fed_times(client: requests.Session, rows: list[Event], today: date) -> list[Event]:
    available = {}
    for day in sorted({row.source_date for row in rows if abs((row.source_date - today).days) <= 92}):
        key = (day.year, day.month)
        if key in available:
            continue
        url = f"https://www.federalreserve.gov/newsevents/{day.year}-{month_name[day.month].lower()}.htm"
        response = client.get(url, timeout=(10, 20))
        if response.status_code == 404:
            available[key] = {}, url
            continue
        response.raise_for_status()
        available[key] = fed_times(response.content, *key), url
    for index, row in enumerate(rows):
        times, url = available.get((row.source_date.year, row.source_date.month), ({}, None))
        if row.source_date in times:
            values = {"scheduled_at": times[row.source_date]}
            if str(row.source_url).endswith("/fomccalendars.htm"):
                values["source_url"] = url
            rows[index] = Event.model_validate({**row.model_dump(), **values})
    return rows


PARSERS = {"bls": parse_ics, "bea": parse_ics, "fed": parse_fed}
