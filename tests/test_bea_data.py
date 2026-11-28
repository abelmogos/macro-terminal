from datetime import date

import pytest
import requests
from bs4 import BeautifulSoup

from macro_terminal.bea_data import CURRENT, collect_bea, parse_bea_bulletin
from macro_terminal.models import Event

RELEASE_DAY = date(2026, 11, 25)
GDP_URL = "https://www.bea.gov/news/2026/gdp-second-estimate-and-corporate-profits-3rd-quarter-2026"
PCE_URL = "https://www.bea.gov/news/2026/personal-income-and-outlays-october-2026"
GDP_TITLE = "GDP (Second Estimate) and Corporate Profits, 3rd Quarter 2026"
PCE_TITLE = "Personal Income and Outlays, October 2026"


def event(indicator, title, period, day=RELEASE_DAY):
    return Event(
        id=indicator, indicator=indicator, name=indicator, title=title, source="bea",
        agency="Bureau of Economic Analysis", country="US", category="growth",
        units="percent", impact="high", source_url="https://www.bea.gov/news/schedule",
        source_date=day, period=period,
    )


def bulletin(title, body, day="November 25, 2026"):
    return BeautifulSoup(f"""
        <div id="home">
          <div class="field--name-field-release-date">EMBARGOED UNTIL RELEASE AT 8:30 a.m. EST, {day}</div>
          <h1>{title}</h1>
          <div class="field--name-body">{body}</div>
        </div>
    """, "html.parser")


GDP_BODY = """
    <p>Real gross domestic product (GDP) increased at an annual rate of 4.3 percent in the third quarter
       of 2026. In the second quarter, real GDP increased 2.2 percent.</p>
    <table>
      <tr><th>Real GDP and Related Measures [Percent change (SAAR) from 2026:Q2 to 2026:Q3]</th></tr>
      <tr><th></th><th>Advance Estimate</th><th>Second Estimate</th></tr>
      <tr><td>Real GDP</td><td>3.4</td><td>4.3</td></tr>
      <tr><td>Current-dollar GDP</td><td>5.6</td><td>6.2</td></tr>
    </table>
    <table>
      <tr><th>Second Quarter 2026</th></tr>
      <tr><th></th><th>Previous Estimate</th><th>Revised Estimate</th></tr>
      <tr><td>Real GDP</td><td>2.1</td><td>2.2</td></tr>
    </table>
"""
PCE_BODY = """
    <p>From the same month one year ago, the PCE price index for October increased 3.8 percent.
       Excluding food and energy, the PCE price index increased 3.3 percent from one year ago.</p>
    <table>
      <tr><th>Personal Income and Related Measures [Percent change from preceding month]</th></tr>
      <tr><td></td><td>September</td><td>October</td></tr>
      <tr><td>Current-dollar personal spending</td><td>0.6</td><td>0.3</td></tr>
      <tr><td>PCE price index</td><td>0.5</td><td>0.3</td></tr>
      <tr><td>PCE price index, excluding food and energy</td><td>0.3</td><td>0.3</td></tr>
    </table>
"""


def test_gdp_selects_requested_vintage_and_preceding_quarter_revision():
    row = event("gdp", GDP_TITLE, "3rd Quarter 2026")
    result = parse_bea_bulletin(bulletin(GDP_TITLE, GDP_BODY), row, GDP_URL)
    assert result.published_date == RELEASE_DAY
    assert result.period == "3rd Quarter 2026"
    assert str(result.url) == GDP_URL
    assert [(metric.actual, metric.previous, metric.revised) for metric in result.metrics] == [
        (4.3, 2.1, 2.2), (6.2, None, None),
    ]


@pytest.mark.parametrize("heading,day", [
    (GDP_TITLE.replace("Second", "Advance"), "November 25, 2026"),
    (GDP_TITLE.replace("3rd Quarter", "2nd Quarter"), "November 25, 2026"),
    (GDP_TITLE, "November 26, 2026"),
])
def test_gdp_rejects_wrong_vintage_period_and_date(heading, day):
    row = event("gdp", GDP_TITLE, "3rd Quarter 2026")
    with pytest.raises(ValueError, match="disagrees with calendar"):
        parse_bea_bulletin(bulletin(heading, GDP_BODY, day), row, GDP_URL)


def test_pce_uses_price_index_and_different_units_for_annual_change():
    row = event("pce", PCE_TITLE, "October 2026")
    result = parse_bea_bulletin(bulletin(PCE_TITLE, PCE_BODY), row, PCE_URL)
    assert [(m.label, m.units, m.actual, m.previous) for m in result.metrics] == [
        ("PCE price index", "% m/m", 0.3, 0.5),
        ("Core PCE price index", "% m/m", 0.3, 0.3),
        ("PCE price index", "% y/y", 3.8, None),
        ("Core PCE price index", "% y/y", 3.3, None),
    ]


def test_pce_preserves_rounded_zero_from_historical_table():
    title = "Personal Income and Outlays, March 2025"
    day = date(2025, 4, 30)
    body = """
        <p>From the preceding month, the PCE price index for March decreased less than 0.1 percent.</p>
        <table>
          <tr><th>Personal Income and Related Measures [Percent change from Feb. to Mar.]</th></tr>
          <tr><td>PCE price index</td><td>0.0</td></tr>
          <tr><td>PCE price index, excluding food and energy</td><td>0.0</td></tr>
        </table>
    """
    row = event("pce", title, "March 2025", day)
    url = "https://www.bea.gov/news/2025/personal-income-and-outlays-march-2025"
    result = parse_bea_bulletin(bulletin(title, body, "April 30, 2025"), row, url)
    assert len(result.metrics) == 2
    assert [m.actual for m in result.metrics] == [0.0, 0.0]


def test_bea_keeps_other_bulletins_when_one_is_unavailable():
    gdp = event("gdp", GDP_TITLE, "3rd Quarter 2026")
    pce = event("pce", PCE_TITLE, "October 2026")
    listing = '<div class="view-release-archive">' + "".join(
        f'<div class="release-row"><a href="{url.removeprefix("https://www.bea.gov")}">{title}</a>'
        '<time datetime="2026-11-25T08:30:00-05:00"></time></div>'
        for url, title in ((GDP_URL, GDP_TITLE), (PCE_URL, PCE_TITLE))
    ) + "</div>"

    class Client:
        def get(self, url, **kwargs):
            if url == PCE_URL:
                raise requests.Timeout("BEA unavailable")
            response = requests.Response()
            response.status_code = 200
            response._content = (listing if url == CURRENT else str(bulletin(GDP_TITLE, GDP_BODY))).encode()
            return response

    assert set(collect_bea(Client(), [gdp, pce])) == {gdp.id}
    with pytest.raises(ValueError, match="without any verified bulletins"):
        collect_bea(Client(), [pce])
