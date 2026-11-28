from datetime import date

import pytest

from macro_terminal.bls_data import parse_bls_release
from macro_terminal.models import Event


def _event(indicator, release_day, period=None):
    return Event(
        id="bls-example",
        indicator=indicator,
        name=indicator,
        title=indicator,
        source="bls",
        agency="Bureau of Labor Statistics",
        country="US",
        category="Inflation" if indicator == "cpi" else "Labour market",
        impact="high",
        units="Percent change" if indicator == "cpi" else "Thousands of jobs",
        source_url="https://www.bls.gov/schedule/",
        source_date=release_day,
        period=period,
    )


def _cpi_bulletin():
    # Important cells and release headings from the November 2025 CPI release.
    return b"""
    <pre>
    Transmission of material in this release is embargoed until
    8:30 a.m. (ET) Thursday, December 18, 2025    USDL-25-1584

    CONSUMER PRICE INDEX - NOVEMBER 2025

    The Consumer Price Index for All Urban Consumers (CPI-U) increased 0.2 percent
    on a seasonally adjusted basis over the 2 months from September 2025 to November 2025.
    </pre>
    <table id="cpi_pressa">
      <thead>
        <tr><th id="annual">Un- adjusted 12-mos. ended Nov. 2025</th></tr>
        <tr><th id="previous">Oct. 2025</th><th id="current">Nov. 2025</th></tr>
      </thead>
      <tbody>
        <tr><th>All items</th><td headers="previous">-</td>
          <td headers="current">-</td><td headers="annual">2.7</td></tr>
        <tr><th>All items less food and energy</th><td headers="previous">-</td>
          <td headers="current">-</td><td headers="annual">2.6</td></tr>
      </tbody>
    </table>
    """


def test_cpi_never_substitutes_two_month_change_for_monthly_inflation():
    result = parse_bls_release(
        _cpi_bulletin(), _event("cpi", date(2025, 12, 18)),
        "https://www.bls.gov/news.release/archives/cpi_12182025.htm",
    )
    assert result.period == "November 2025"
    assert [(m.label, m.actual) for m in result.metrics] == [
        ("Headline CPI (annual)", 2.7), ("Core CPI (annual)", 2.6),
    ]


@pytest.mark.parametrize(
    "day,period,message",
    [
        (date(2025, 12, 17), None, "publication date"),
        (date(2025, 12, 18), "October 2025", "reference period"),
    ],
)
def test_cpi_checks_the_bulletin_and_calendar_dates(day, period, message):
    with pytest.raises(ValueError, match=message):
        parse_bls_release(
            _cpi_bulletin(), _event("cpi", day, period),
            "https://www.bls.gov/news.release/archives/cpi_12182025.htm",
        )


def test_cpi_reads_month_by_header_and_keeps_missing_annual_value_empty():
    raw = _cpi_bulletin().replace(
        b'<td headers="current">-</td><td headers="annual">2.7</td>',
        b'<td headers="current">0.0</td><td headers="annual">-</td>',
    )
    result = parse_bls_release(
        raw, _event("cpi", date(2025, 12, 18), "November 2025"),
        "https://www.bls.gov/news.release/archives/cpi_12182025.htm",
    )
    actual = result.metrics[0]
    assert actual.label == "Headline CPI (monthly)"
    assert actual.actual == 0
    assert actual.previous is None


def test_payrolls_preserves_original_and_revised_previous_figures():
    # Heading, revisions and cells excerpted from the October 2026 archive.
    raw = b"""
    <pre>
    8:30 a.m. (ET) Friday, November 6, 2026

    THE EMPLOYMENT SITUATION - OCTOBER 2026

    The change in total nonfarm payroll employment for August was revised up by 53,000, from +133,000
    to +186,000, and the change for September was revised up by 31,000, from +29,000 to +60,000.
    </pre>
    <table id="ces_table10">
      <thead><tr><th id="prior">Sept. 2026 (p)</th><th id="oct">Oct. 2026 (p)</th></tr></thead>
      <tbody>
        <tr><th>Total nonfarm</th><td headers="prior">60</td><td headers="oct">165</td></tr>
        <tr><th>Average hourly earnings</th><td headers="prior">$37.86</td><td headers="oct">$38.00</td></tr>
      </tbody>
    </table>
    <table id="cps_empsit_sum">
      <thead><tr><th id="h-prior">Sept. 2026</th><th id="h-oct">Oct. 2026</th></tr></thead>
      <tbody><tr><th>Unemployment rate</th><td headers="h-prior">4.2</td>
        <td headers="h-oct">4.1</td></tr></tbody>
    </table>
    """
    result = parse_bls_release(
        raw, _event("payrolls", date(2026, 11, 6), "October 2026"),
        "https://www.bls.gov/news.release/archives/empsit_11062026.htm",
    )
    headline, wages, unemployment = result.metrics
    assert (headline.actual, headline.previous, headline.revised) == (165, 29, 60)
    assert (wages.actual, wages.previous) == (38, 37.86)
    assert (unemployment.actual, unemployment.previous) == (4.1, 4.2)
