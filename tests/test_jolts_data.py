from datetime import date

import pytest

from macro_terminal.jolts_data import FLOWS, OPENINGS, RATES, parse_jolts_release
from macro_terminal.models import Event

SOURCE = "https://www.bls.gov/news.release/archives/jolts_11032026.htm"


def bulletin():
    return """
    <html><head><meta charset="utf-8"></head><body>
    <pre>
    For release 10:00 a.m. (ET) Tuesday, November 3, 2026 USDL-26-1630

              JOB OPENINGS AND LABOR TURNOVER – SEPTEMBER 2026

    The number of job openings for August was revised up by 111,000 to 7.2 million.
    </pre>
    <table id="jolts_table1">
      <caption>Table 1. Job openings levels and rates by industry and region, seasonally adjusted</caption>
      <thead>
        <tr><th>Industry and region</th>
          <th id="levels">Levels (in thousands)</th><th id="rates">Rates</th></tr>
        <tr><th id="levels-prior" headers="levels">Aug. 2026</th>
          <th id="levels-current" headers="levels">Sept. 2026 (p)</th>
          <th id="rates-prior" headers="rates">Aug. 2026</th>
          <th id="rates-current" headers="rates">Sept. 2026 (p)</th></tr>
      </thead>
      <tbody>
        <tr><th>Total</th>
          <td headers="levels-prior"><span class="datavalue">7,190</span></td>
          <td headers="levels-current"><span class="datavalue">7,523</span></td>
          <td headers="rates-prior">4.3</td><td headers="rates-current">4.5</td></tr>
        <tr><th>Total private</th><td headers="levels-current">6,830</td></tr>
      </tbody>
    </table>
    <table id="jolts_table2">
      <caption>Table 2. Hires levels and rates by industry and region, seasonally adjusted</caption>
      <thead><tr><th id="hires-levels">Levels (in thousands)</th></tr>
        <tr><th id="hires-prior" headers="hires-levels">Aug. 2026</th>
          <th id="hires-current" headers="hires-levels">Sept. 2026 (p)</th></tr></thead>
      <tbody><tr><th>Total</th><td headers="hires-prior">5,295</td>
        <td headers="hires-current">5,370</td></tr></tbody>
    </table>
    </body></html>
    """


def event(*, indicator="jolts", day=date(2026, 11, 3), period="September 2026"):
    return Event(
        id="jolts:test", indicator=indicator, source="bls", name="JOLTS Job Openings",
        title="Job Openings and Labor Turnover Survey", source_url=SOURCE,
        agency="Bureau of Labor Statistics", category="Labor market", country="US", impact="high",
        units=OPENINGS, source_date=day, period=period,
    )


def test_jolts_preserves_openings_rates_flows_and_exact_revision_pair():
    release = parse_jolts_release(bulletin().encode(), event(), SOURCE)
    assert release.period == "September 2026"
    assert release.published_date == date(2026, 11, 3)
    assert str(release.url) == SOURCE
    assert [(x.label, x.units, x.actual, x.previous, x.revised) for x in release.metrics] == [
        ("Total nonfarm job openings", OPENINGS, 7523.0, 7079.0, 7190.0),
        ("Job openings rate", RATES, 4.5, 4.3, None),
        ("Total nonfarm hires", FLOWS, 5370.0, 5295.0, None),
    ]


@pytest.mark.parametrize("row,reason", [
    (event(day=date(2026, 11, 4)), "publication date"),
    (event(period="October 2026"), "reference month"),
    (event(indicator="payrolls"), "not a national JOLTS release"),
])
def test_rejects_other_publication_dates_periods_and_indicators(row, reason):
    with pytest.raises(ValueError, match=reason):
        parse_jolts_release(bulletin().encode(), row, SOURCE)


def test_prior_is_the_table_value_when_revision_evidence_is_inconsistent():
    source = bulletin().replace("to 7.2 million", "to 9.2 million")
    release = parse_jolts_release(source.encode(), event(period=None), SOURCE)
    assert release.period == "September 2026"
    assert release.metrics[0].previous == 7190.0
    assert release.metrics[0].revised is None


@pytest.mark.parametrize("source", [
    bulletin().replace("7,523", "N/A"),
    bulletin().replace("Levels (in thousands)", "Levels (in millions)"),
    bulletin().replace(", seasonally adjusted", ", not seasonally adjusted"),
    bulletin().replace("Sept. 2026 (p)", "Oct. 2026 (p)"),
])
def test_no_headline_value_when_bulletin_basis_or_column_is_wrong(source):
    with pytest.raises(ValueError, match="no comparable total nonfarm openings"):
        parse_jolts_release(source.encode(), event(), SOURCE)


def test_previous_month_can_be_displayed_without_inventing_separate_vintage():
    source = (bulletin().replace("November 3, 2026", "December 9, 2025")
              .replace("SEPTEMBER 2026", "OCTOBER 2025")
              .replace("Sept. 2026", "Oct. 2025").replace("Aug. 2026", "Sept. 2025")
              .replace("The number of job openings for August was revised up by 111,000 to 7.2 million.",
                       "Publication of the September 2025 JOLTS release was canceled."))
    release = parse_jolts_release(source.encode(), event(day=date(2025, 12, 9), period=None), SOURCE)
    assert release.period == "October 2025"
    assert release.metrics[0].previous == 7190.0
    assert release.metrics[0].revised is None
