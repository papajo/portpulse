"""News step: Tavily search per route place, cached in SQLite.

One query per unique place (not per shipment), so ten shipments through
Suez cost one search, not ten. Each search is 1 Tavily credit (basic depth).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from pathlib import Path

from .models import Place, PlaceKind, RouteLeg, Signal

TAVILY_URL = "https://api.tavily.com/search"
DEFAULT_CACHE = Path(".cache/portpulse.db")

# transport(url, headers, body) -> parsed JSON. Swappable for tests.
Transport = Callable[[str, dict[str, str], dict], dict]


class NewsError(RuntimeError):
    pass


def build_query(place: Place) -> str:
    if place.kind is PlaceKind.CHOKEPOINT:
        return f"{place.name} shipping disruption: closure, attack, weather, transit delays"
    return f"Port of {place.name} shipping disruption: strike, congestion, closure, storm"


def urllib_transport(url: str, headers: dict[str, str], body: dict, timeout: float = 30) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


class SearchCache:
    def __init__(self, path: str | Path = DEFAULT_CACHE):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS search_cache (key TEXT PRIMARY KEY, body TEXT, response TEXT, fetched_at REAL)"
        )

    @staticmethod
    def key(body: dict) -> str:
        return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()

    def get(self, body: dict) -> dict | None:
        row = self.db.execute("SELECT response FROM search_cache WHERE key = ?", (self.key(body),)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, body: dict, response: dict) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO search_cache VALUES (?, ?, ?, ?)",
            (self.key(body), json.dumps(body, sort_keys=True), json.dumps(response), time.time()),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()


class TavilyNews:
    def __init__(
        self,
        api_key: str | None = None,
        cache: SearchCache | None = None,
        transport: Transport = urllib_transport,
        lookback_days: int = 7,
        max_results: int = 5,
        today: date | None = None,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get("TAVILY_API_KEY", "")
        self.cache = cache
        self.transport = transport
        self.lookback_days = lookback_days
        self.max_results = max_results
        self.today = today or date.today()
        self.calls = 0  # live API calls made (credits used at basic depth)

    def request_body(self, place: Place) -> dict:
        # Dates are in the body so the cache key changes each day.
        return {
            "query": build_query(place),
            "topic": "news",
            "search_depth": "basic",
            "max_results": self.max_results,
            "start_date": (self.today - timedelta(days=self.lookback_days)).isoformat(),
            "end_date": self.today.isoformat(),
            "include_answer": False,
        }

    def search(self, place: Place) -> list[Signal]:
        body = self.request_body(place)
        data = self.cache.get(body) if self.cache else None
        if data is None:
            if not self.api_key:
                raise NewsError("TAVILY_API_KEY is not set (add it to .env), and no cached result exists")
            headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
            try:
                data = self.transport(TAVILY_URL, headers, body)
            except urllib.error.HTTPError as e:
                raise NewsError(f"Tavily returned HTTP {e.code} for {place.code}") from e
            except urllib.error.URLError as e:
                raise NewsError(f"Tavily unreachable: {e.reason}") from e
            self.calls += 1
            if self.cache:
                self.cache.put(body, data)
        return [
            Signal(
                place_code=place.code,
                query=body["query"],
                title=r.get("title", ""),
                url=r["url"],
                content=r.get("content", ""),
                published=r.get("published_date"),
                score=r.get("score"),
            )
            for r in data.get("results", [])
            if r.get("url")
        ]


def unique_places(legs: Iterable[RouteLeg]) -> list[Place]:
    seen: dict[str, Place] = {}
    for leg in legs:
        seen.setdefault(leg.place.code, leg.place)
    return list(seen.values())


def collect_signals(legs: Iterable[RouteLeg], news: TavilyNews) -> dict[str, list[Signal]]:
    """Return {place_code: [signals]} for every place on the given legs."""
    return {p.code: news.search(p) for p in unique_places(legs)}
