from datetime import date

import pytest

from macro_terminal.models import Event
from macro_terminal.ppi_data import ANNUAL_UNITS, MONTHLY_UNITS, parse_ppi_release

ARCHIVE = "https://www.bls.gov/news.release/archives/ppi_11132026.htm"
PUBLICATION = date(2026, 11, 13)
TABLE_START = b"""
    <pre>
    Transmission of material in this release is embargoed until
    8:30 a.m. (ET) Friday, November 13, 2026

    PRODUCER PRICE INDEXES - OCTOBER 2026
    </pre>
    <table id="ppi_nrtablea">
      <thead>
        <tr><th id="month">Month</th>
          <th id="headline">Total<br>final demand</th>
          <th id="underlying">Final demand less foods, energy, and trade</th>
          <th id="goods">Final demand goods</th>
          <th id="services">Final demand services</th>
          <th id="annual">Change in final demand from 12 months ago (unadj.)</th>
          <th id="underlying-annual">Change in final demand less foods, energy, and trade from 12 mo. ago (unadj.)</th></tr>
        <tr><th id="goods-total" headers="goods">Total</th>
          <th id="services-total" headers="services">Total</th></tr>
      </thead>
      <tbody>
"""
PRIOR_YEAR = b"""
        <tr><th>2025</th></tr>
        <tr><th>Oct.</th><td headers="headline">0.1</td><td headers="annual">2.8</td></tr>
"""
PREVIOUS_MONTH = b"""
        <tr><th>Sept.<span class="footnoteRefs">( p )</span></th>
          <td headers="headline">1.4</td>
          <td headers="underlying">0.5</td>
          <td headers="goods goods-total">2.5</td>
          <td headers="services services-total">1.0</td>
          <td headers="annual">6.3</td>
          <td headers="underlying-annual">5.0</td></tr>
"""
CURRENT_MONTH = b"""
        <tr><th>Oct.<span class="footnoteRefs">( p )</span></th>
          <td headers="headline"><span class="datavalue">0.3</span></td>
          <td headers="underlying">0.5</td>
          <td headers="goods goods-total">0.5</td>
          <td headers="services services-total">0.2</td>
          <td headers="annual">6.5</td>
          <td headers="underlying-annual">4.9</td></tr>
"""


def _archive(*months):
    # Publication metadata and figures from the October 2026 BLS bulletin.
    return TABLE_START + PRIOR_YEAR + b"<tr><th>2026</th></tr>" + b"".join(months) + b"</tbody></table>"


def _event(published=PUBLICATION, period=None):
    return Event(
        id="ppi-fixture", indicator="ppi", name="Producer Price Index", title="Producer Price Index",
        source="bls", agency="Bureau of Labor Statistics", country="US", category="Inflation",
        impact="medium", units=MONTHLY_UNITS, source_url=ARCHIVE, source_date=published, period=period,
    )


def test_ppi_reads_the_verified_month_and_keeps_monthly_and_annual_units_distinct():
    release = parse_ppi_release(_archive(PREVIOUS_MONTH, CURRENT_MONTH), _event(), ARCHIVE)

    assert release.published_date == PUBLICATION
    assert release.period == "October 2026"
    assert str(release.url) == ARCHIVE
    assert [(metric.label, metric.actual, metric.previous) for metric in release.metrics] == [
        ("Headline PPI (monthly)", 0.3, 1.4),
        ("Headline PPI (annual)", 6.5, 6.3),
        ("PPI less food, energy, and trade services (monthly)", 0.5, 0.5),
        ("PPI less food, energy, and trade services (annual)", 4.9, 5.0),
        ("Final demand goods PPI (monthly)", 0.5, 2.5),
        ("Final demand services PPI (monthly)", 0.2, 1.0),
    ]
    assert release.metrics[0].units == MONTHLY_UNITS
    assert release.metrics[1].units == ANNUAL_UNITS
    assert all(metric.revised is None for metric in release.metrics)


def test_ppi_checks_publication_and_reporting_period():
    archive = _archive(CURRENT_MONTH)
    with pytest.raises(ValueError, match="publication date"):
        parse_ppi_release(archive, _event(date(2026, 11, 12)), ARCHIVE)
    with pytest.raises(ValueError, match="reference period"):
        parse_ppi_release(archive, _event(period="October 2025"), ARCHIVE)
    with pytest.raises(ValueError, match="Table A lacks the verified reference period"):
        parse_ppi_release(_archive(PREVIOUS_MONTH), _event(period="October 2026"), ARCHIVE)


def test_ppi_leaves_the_prior_value_empty_across_a_missing_month():
    archive = _archive(PREVIOUS_MONTH.replace(b"Sept.", b"Aug."), CURRENT_MONTH)
    release = parse_ppi_release(archive, _event(), ARCHIVE)
    assert all(metric.previous is None for metric in release.metrics)


def test_ppi_rejects_two_rows_for_the_same_month():
    with pytest.raises(ValueError, match="Duplicate reference month"):
        parse_ppi_release(_archive(CURRENT_MONTH, CURRENT_MONTH), _event(), ARCHIVE)
