from datetime import date
from unittest.mock import Mock

import pytest
import requests

from macro_terminal.fed_data import STATEMENTS, collect_fed, parse_fed_statement
from macro_terminal.models import Event


def meeting(day: date, url: str | None = None) -> Event:
    return Event(
        id=f"fomc:{day}",
        indicator="fomc",
        name="FOMC Decision",
        title="FOMC Decision",
        source="fed",
        agency="Federal Reserve",
        country="US",
        category="Monetary policy",
        impact="high",
        units="Percent target range",
        source_date=day,
        source_url=url or f"{STATEMENTS}/monetary{day:%Y%m%d}a.htm",
    )


def bulletin(day: str, body: str, heading: str = "Federal Reserve issues FOMC statement") -> bytes:
    return f"""
        <div id="article"><p class="article__time">{day}</p><h3 class="title">{heading}</h3>
        <p>{body}</p></div>
    """.encode()


def test_fed_statement_reads_mixed_fractions_and_ignores_dissent():
    event = meeting(date(2024, 9, 18))
    raw = bulletin(
        "September 18, 2024",
        "The Committee decided to lower the target range for the federal funds rate "
        "by 1/2 percentage point<strong> </strong>to 4‑3/4 to 5 percent. "
        "A dissenting member preferred to lower the target range for the federal funds rate to 5 to 5.25 percent.",
    )
    result = parse_fed_statement(raw, event)
    assert result.published_date == event.source_date
    assert result.url == event.source_url
    assert result.metrics[0].actual == (4.75, 5)
    assert result.metrics[0].previous is None


def test_fed_statement_preserves_zero_lower_bound():
    event = meeting(date(2021, 1, 27))
    raw = bulletin(
        "January 27, 2021",
        "The Committee decided to keep the target range for the federal funds rate at 0 to 1/4 percent.",
    )
    assert parse_fed_statement(raw, event).metrics[0].actual == (0, 0.25)


@pytest.mark.parametrize("day, heading, error", [
    ("June 12, 2024", "Federal Reserve issues FOMC statement", "does not match"),
    ("September 18, 2024", "Implementation Note", "official FOMC statement"),
    ("September 18, 2024", "Federal Reserve issues FOMC statement", "unambiguous"),
])
def test_fed_statement_requires_document_identity_and_adopted_range(day, heading, error):
    event = meeting(date(2024, 9, 18))
    raw = bulletin(day, "A member preferred to raise the target range for the federal funds rate to 4.75 to 5 percent.", heading)
    with pytest.raises(ValueError, match=error):
        parse_fed_statement(raw, event)


def test_fed_collector_keeps_other_results_after_a_missing_or_malformed_bulletin(caplog):
    first = meeting(date(2021, 1, 27))
    missing = meeting(date(2021, 3, 17))
    malformed = meeting(date(2021, 4, 28))
    unlinked = meeting(
        date(2021, 6, 16), "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
    )
    valid = bulletin(
        "January 27, 2021",
        "The Committee decided to keep the target range for the federal funds rate at 0 to 1/4 percent.",
    )
    client = Mock(spec=requests.Session)
    client.get.side_effect = [
        Mock(url=str(first.source_url), status_code=200, content=valid),
        Mock(status_code=404),
        Mock(url=str(malformed.source_url), status_code=200, content=b"<html></html>"),
    ]
    assert set(collect_fed(client, [first, missing, malformed, unlinked])) == {first.id}
    assert client.get.call_count == 3
    assert "Missing FOMC statement article" in caplog.text


def test_fed_collector_surfaces_total_request_failure():
    client = Mock(spec=requests.Session)
    client.get.side_effect = requests.ConnectionError("Fed unreachable")
    with pytest.raises(requests.ConnectionError, match="Fed unreachable"):
        collect_fed(client, [meeting(date(2026, 1, 28))])
