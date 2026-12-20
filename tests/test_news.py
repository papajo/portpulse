from datetime import date, datetime, timedelta, timezone

import pytest

from portpulse.cli import main
from portpulse.models import Shipment
from portpulse.news import NewsError, SearchCache, TavilyNews, build_query, collect_signals
from portpulse.places import get_place
from portpulse.routes import expand

FAKE = {
    "query": "q",
    "results": [
        {"title": "Storm closes port", "url": "https://example.com/a", "content": "c", "score": 0.9,
         "published_date": "2027-01-02"},
        {"title": "no url"},
    ],
}


class FakeTransport:
    def __init__(self):
        self.calls = []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, body))
        return FAKE


def legs():
    dep = datetime(2027, 1, 5, tzinfo=timezone.utc)
    a = Shipment(id="A", origin="CNSHA", destination="NLRTM", departure=dep, eta=dep + timedelta(days=34))
    b = Shipment(id="B", origin="SGSIN", destination="NLRTM", departure=dep, eta=dep + timedelta(days=28))
    return expand(a) + expand(b)


def test_query_mentions_place():
    assert "Suez Canal" in build_query(get_place("SUEZ"))
    assert "Port of Rotterdam" in build_query(get_place("NLRTM"))


def test_request_shape():
    news = TavilyNews(api_key="k", transport=FakeTransport(), today=date(2027, 1, 4), lookback_days=7)
    body = news.request_body(get_place("SUEZ"))
    assert body["topic"] == "news" and body["search_depth"] == "basic"
    assert body["start_date"] == "2026-12-28" and body["end_date"] == "2027-01-04"


def test_one_call_per_unique_place_and_auth_header(tmp_path):
    t = FakeTransport()
    news = TavilyNews(api_key="k", transport=t, cache=SearchCache(tmp_path / "c.db"), today=date(2027, 1, 4))
    out = collect_signals(legs(), news)
    places = {leg.place.code for leg in legs()}
    assert set(out) == places
    assert len(t.calls) == len(places) == news.calls
    url, headers, _ = t.calls[0]
    assert url == "https://api.tavily.com/search" and headers["Authorization"] == "Bearer k"
    sig = out["SUEZ"][0]
    assert sig.url == "https://example.com/a" and sig.published == "2027-01-02"
    assert len(out["SUEZ"]) == 1  # result without url dropped


def test_cache_prevents_second_call(tmp_path):
    cache = SearchCache(tmp_path / "c.db")
    t = FakeTransport()
    TavilyNews(api_key="k", transport=t, cache=cache, today=date(2027, 1, 4)).search(get_place("SUEZ"))
    again = TavilyNews(api_key="", transport=t, cache=cache, today=date(2027, 1, 4))
    assert again.search(get_place("SUEZ"))[0].title == "Storm closes port"
    assert len(t.calls) == 1 and again.calls == 0


def test_no_key_no_cache_raises():
    with pytest.raises(NewsError, match="TAVILY_API_KEY"):
        TavilyNews(api_key="", transport=FakeTransport()).search(get_place("SUEZ"))


def test_cli_demo_runs(capsys):
    from pathlib import Path

    sample = Path(__file__).parent.parent / "data" / "sample_shipments.csv"
    assert main(["demo", str(sample)]) == 0
    out = capsys.readouterr().out
    assert "SHP-001" in out and "Suez Canal" in out and "Cape of Good Hope" in out


def test_cli_news_without_key_exits_cleanly(tmp_path, monkeypatch, capsys):
    from pathlib import Path

    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    sample = Path(__file__).parent.parent / "data" / "sample_shipments.csv"
    assert main(["news", str(sample), "--cache", str(tmp_path / "c.db")]) == 2
    assert "TAVILY_API_KEY" in capsys.readouterr().err
