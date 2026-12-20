"""CLI: `portpulse demo <csv>` prints route legs; `portpulse news <csv>` fetches signals."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from .news import DEFAULT_CACHE, NewsError, SearchCache, TavilyNews, collect_signals
from .routes import NoRouteError, expand
from .shipments import load_csv


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env reader (KEY=VALUE lines); real env vars win."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def fmt(dt) -> str:
    return dt.strftime("%b %d %H:%M")


def cmd_demo(args) -> int:
    shipments = load_csv(args.csv)
    for s in shipments:
        try:
            legs = expand(s)
        except NoRouteError as e:
            print(f"{s.id}: {e}")
            continue
        print(f"\n{s.id}  {s.origin} -> {s.destination}  ({s.cargo or 'cargo n/a'}), {legs[-1].nm_from_origin:,.0f} nm")
        for leg in legs:
            print(
                f"  {leg.seq:>2}. {leg.place.name:<22} {leg.place.kind.value:<10} {leg.role.value:<11} "
                f"{fmt(leg.window_start)} -> {fmt(leg.window_end)}"
            )
    return 0


def cmd_news(args) -> int:
    load_dotenv()
    shipments = load_csv(args.csv)
    legs = [leg for s in shipments for leg in expand(s)]
    cache = SearchCache(args.cache)
    news = TavilyNews(cache=cache, lookback_days=args.days, max_results=args.max_results)
    try:
        signals = collect_signals(legs, news)
    except NewsError as e:
        print(f"news step stopped: {e}", file=sys.stderr)
        return 2
    finally:
        cache.close()
    for code, items in signals.items():
        print(f"\n{code}: {len(items)} result(s)")
        for sig in items:
            print(f"  - {sig.title[:90]}  ({sig.published or 'no date'})\n    {sig.url}")
    print(f"\nlive Tavily calls this run: {news.calls} (rest from cache)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="portpulse")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="print route legs and time windows")
    d.add_argument("csv")
    d.set_defaults(func=cmd_demo)
    n = sub.add_parser("news", help="fetch Tavily news per route place (needs TAVILY_API_KEY)")
    n.add_argument("csv")
    n.add_argument("--days", type=int, default=7, help="look back this many days")
    n.add_argument("--max-results", type=int, default=5)
    n.add_argument("--cache", default=str(DEFAULT_CACHE))
    n.set_defaults(func=cmd_news)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
