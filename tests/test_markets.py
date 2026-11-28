from datetime import UTC, date, datetime

import pytest
import requests

from macro_terminal.markets import parse_treasury_csv, read_markets, refresh_markets

NOW = datetime(2026, 11, 28, 21, tzinfo=UTC)
HEADERS = b"Date,3 Mo,2 Yr,10 Yr,30 Yr\n"
LATEST = HEADERS + b"11/27/2026,4.35,4.69,4.94,5.33\n11/25/2026,4.34,4.61,4.85,5.24\n"


def fake_source(monkeypatch, datasets):
    requests_made = []

    class Source:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url, *, params, timeout):
            year = params["field_tdr_date_value"]
            requests_made.append(year)
            assert url.endswith(f"daily-treasury-rates.csv/{year}/all")
            content = datasets[year]
            if isinstance(content, Exception):
                raise content
            response = requests.Response()
            response.status_code = 200
            response._content = content
            return response

    monkeypatch.setattr("macro_terminal.markets.session", Source)
    return requests_made


def test_latest_uses_the_previous_published_date_across_holidays(tmp_path, monkeypatch):
    requests_made = fake_source(monkeypatch, {2026: LATEST})
    markets = refresh_markets(tmp_path, NOW)
    assert requests_made == [2026]
    assert markets.observed_date == date(2026, 11, 27)
    assert markets.previous_date == date(2026, 11, 25)
    assert markets.retrieved_at == NOW
    assert markets.error is None
    curve = {term.id: term for term in markets.series}
    assert [curve[key].change_bp for key in ("2y", "10y", "30y")] == [8, 9, 9]
    assert [point.yield_pct for point in curve["10y"].history] == [4.85, 4.94]
    assert curve["6m"].yield_pct is None and curve["6m"].history == []
    assert read_markets(tmp_path / "markets.json") == markets


def test_window_combines_years_across_new_year(tmp_path, monkeypatch):
    requests_made = fake_source(monkeypatch, {
        2025: HEADERS + b"12/31/2025,3.56,3.47,4.18,4.84\n",
        2026: HEADERS + b"01/02/2026,3.69,3.47,4.19,4.86\n",
    })
    markets = refresh_markets(tmp_path, datetime(2026, 1, 2, 23, tzinfo=UTC))
    assert requests_made == [2025, 2026]
    assert markets.observed_date == date(2026, 1, 2)
    assert markets.previous_date == date(2025, 12, 31)


@pytest.mark.parametrize("broken", [
    LATEST.replace(b"4.94", b"NaN"),
    LATEST.replace(b"11/25/2026", b"11/27/2026"),
    LATEST.replace(b"11/27/2026", b"11/30/2026"),
    LATEST.replace(b",5.33", b""),
    b"<!doctype html><title>Upstream outage</title>",
])
def test_rejects_malformed_future_and_duplicate_csv_records(broken):
    with pytest.raises(ValueError):
        parse_treasury_csv(broken, year=2026, as_of=NOW.date())


@pytest.mark.parametrize("failure", [
    requests.ConnectionError("Treasury unavailable"),
    LATEST.replace(b",5.33", b",N/A"),
    LATEST.replace(b"11/27/2026", b"11/24/2026"),
])
def test_failed_partial_or_retreating_feed_does_not_replace_curves(tmp_path, monkeypatch, failure):
    datasets = {2026: LATEST}
    fake_source(monkeypatch, datasets)
    initial = refresh_markets(tmp_path, NOW)
    datasets[2026] = failure
    cached = refresh_markets(tmp_path, NOW)
    assert cached.observed_date == initial.observed_date
    assert cached.retrieved_at == initial.retrieved_at
    assert cached.series == initial.series
    assert "last verified" in cached.error


def test_offline_does_not_request_data_or_rewrite_the_cache(tmp_path, monkeypatch):
    calls = fake_source(monkeypatch, {2026: LATEST})
    empty = refresh_markets(tmp_path, NOW, offline=True)
    assert empty.observed_date is None and empty.error
    populated = refresh_markets(tmp_path, NOW)
    path = tmp_path / "markets.json"
    old = path.read_bytes()
    assert refresh_markets(tmp_path, NOW, offline=True) == populated
    assert path.read_bytes() == old and calls == [2026]


def test_read_rejects_quotes_which_disagree_with_observations(tmp_path, monkeypatch):
    fake_source(monkeypatch, {2026: LATEST})
    refresh_markets(tmp_path, NOW)
    path = tmp_path / "markets.json"
    path.write_bytes(path.read_bytes().replace(b'"change_bp": 8.0', b'"change_bp": 10.0', 1))
    with pytest.raises(ValueError, match="disagrees with"):
        read_markets(path)
