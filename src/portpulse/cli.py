"""CLI.

- `portpulse demo <csv>`: route legs and time windows
- `portpulse news <csv>`: Tavily news per route place
- `portpulse extract <csv>`: news -> disruption events with Nemotron on Token Factory
- `portpulse extract-image <place> <image>`: one image (e.g. weather map) -> events
- `portpulse eval`: score the extractor on the 30-article eval set
- `portpulse calls`: summary of the Token Factory call log
- `portpulse score <csv>`: risk score 0-100 per shipment from stored (or given) events
- `portpulse load <csv>`: put shipments (and optional events) in the API's database
- `portpulse run <csv>`: end to end: events -> ranked risk, suggested fixes, explanation, sources
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from datetime import date

import json

from . import evaluate
from .explain import Explainer
from .pipeline import run as run_pipeline
from .extract import EventExtractor, ExtractionError
from .news import DEFAULT_CACHE, NewsError, SearchCache, TavilyNews, collect_signals
from .places import get_place
from .tokenfactory import DEFAULT_LOG, RESPONSE_FORMATS, CallLog, TokenFactory, TokenFactoryError, summarize_log
from .risk import score_all
from .routes import NoRouteError, expand
from .store import DEFAULT_DB, Store, load_events_jsonl
from .shipments import load_csv, shift_to_today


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


def _client(args) -> TokenFactory:
    return TokenFactory(model=args.model, log=CallLog(args.log), response_format=args.response_format)


def _print_events(events) -> None:
    for ev in sorted(events, key=lambda e: (e.place_code, e.start)):
        end = fmt(ev.end) if ev.end else "?"
        print(f"  [{ev.severity}] {ev.place_code:<8} {ev.type.value:<10} {fmt(ev.start)} -> {end}  {ev.summary}")
        print(f"      {ev.source_url}")


def cmd_extract(args) -> int:
    load_dotenv()
    shipments = load_csv(args.csv)
    legs = [leg for s in shipments for leg in expand(s)]
    cache = SearchCache(args.cache)
    news = TavilyNews(cache=cache, lookback_days=args.days, max_results=args.max_results)
    client = _client(args)
    try:
        signals = collect_signals(legs, news)
        events, errors = EventExtractor(client).from_signals(signals)
    except (NewsError, TokenFactoryError) as e:
        print(f"extract step stopped: {e}", file=sys.stderr)
        return 2
    finally:
        cache.close()
    print(f"{len(events)} event(s) from {sum(len(v) for v in signals.values())} article(s)")
    _print_events(events)
    if not args.no_save:
        new = Store(args.db).put_events(events)
        print(f"saved {new} new event(s) to {args.db} (used by `portpulse score` and the API)")
    for err in errors:
        print(f"  ! {err}", file=sys.stderr)
    print(f"\nToken Factory calls this run: {client.calls} (logged to {args.log})")
    return 0


def cmd_extract_image(args) -> int:
    load_dotenv()
    client = _client(args)
    try:
        place = get_place(args.place)
        source = args.source or (args.image if str(args.image).startswith("https://") else f"file:{args.image}")
        events = EventExtractor(client).from_image(place, args.image, source, observed=args.observed, note=args.note)
    except (KeyError, ValueError, OSError, ExtractionError, TokenFactoryError) as e:
        print(f"image step stopped: {e}", file=sys.stderr)
        return 2
    print(f"{len(events)} event(s) from image for {place.code}")
    _print_events(events)
    print(f"\nToken Factory calls this run: {client.calls} (logged to {args.log})")
    return 0


def cmd_eval(args) -> int:
    load_dotenv()
    articles = evaluate.load_set(args.set)
    if args.predictions:
        preds = evaluate.load_predictions(args.predictions)
    else:
        client = _client(args)
        ex = EventExtractor(client, today=date.fromisoformat(args.today))
        preds = {}
        for art in articles:
            try:
                preds[art.id] = ex.from_signal(art.signal())
            except ExtractionError as e:
                print(f"  ! {art.id}: {e}", file=sys.stderr)
                preds[art.id] = []
            except TokenFactoryError as e:
                print(f"eval stopped: {e}", file=sys.stderr)
                return 2
        evaluate.save_predictions(args.out, preds)
        print(f"predictions saved to {args.out}; Token Factory calls: {client.calls}, JSON retries: {ex.retries}")
    result = evaluate.score(articles, preds)
    for k, v in result.items():
        if k != "per_article":
            print(f"{k:>26}: {v}")
    misses = [r["id"] for r in result["per_article"] if r["fp"] or r["fn"]]
    print(f"{'articles with a miss':>26}: {', '.join(misses) or 'none'}")
    return 0


def cmd_score(args) -> int:
    shipments = load_csv(args.csv)
    try:
        events = load_events_jsonl(args.events) if args.events else Store(args.db).events()
    except (OSError, ValueError) as e:
        print(f"score step stopped: {e}", file=sys.stderr)
        return 2
    scores, errors = score_all(shipments, events)
    print(f"{len(shipments)} shipment(s), {len(events)} event(s)")
    for r in scores:
        print(f"\n{r.shipment_id}  {r.score:>3}/100  {r.level.value:<6}  {' > '.join(r.route)}")
        for h, reason in zip(r.hits, r.reasons):
            print(f"  +{h.value:.2f}  {reason}")
            for u in h.source_urls:
                print(f"         {u}")
    for e in errors:
        print(f"  ! {e}", file=sys.stderr)
    return 0


def cmd_load(args) -> int:
    store = Store(args.db)
    try:
        shipments = load_csv(args.csv)
        for s in shipments:
            expand(s)
        events = load_events_jsonl(args.events) if args.events else []
    except (OSError, ValueError, KeyError) as e:
        print(f"load stopped: {e}", file=sys.stderr)
        return 2
    print(f"stored {store.put_shipments(shipments)} shipment(s) in {args.db}")
    if args.events:
        print(f"stored {store.put_events(events)} new event(s) of {len(events)}")
    return 0


def _live_events(args, shipments) -> list:
    legs = [leg for s in shipments for leg in expand(s)]
    cache = SearchCache(args.cache)
    news = TavilyNews(cache=cache, lookback_days=args.days, max_results=args.max_results)
    client = _client(args)
    try:
        signals = collect_signals(legs, news)
        ex = EventExtractor(client)
        events, errors = ex.from_signals(signals)
    finally:
        cache.close()
    for err in errors:
        print(f"  ! {err}", file=sys.stderr)
    Store(args.db).put_events(events)
    if ex.skipped_old:
        print(f"skipped {ex.skipped_old} old article(s)/event(s)")
    print(f"live: {len(events)} event(s) from {sum(len(v) for v in signals.values())} article(s), "
          f"{news.calls} Tavily + {client.calls} Token Factory call(s)")
    return events


def print_plan(rank: int, p) -> None:
    print(f"\n#{rank} {p.shipment_id}  {p.score:>3}/100  {p.level.value:<6}  {' > '.join(p.route)}")
    cite = {u: i for i, u in enumerate(p.source_urls, 1)}
    print("  why:")
    for reason in p.reasons:
        print(f"    - {reason}")
    print("  fixes:")
    for i, s in enumerate(p.suggestions, 1):
        refs = "".join(f"[{cite[u]}]" for u in s.source_urls if u in cite)
        print(f"    {i}. [{s.kind.value}] {s.title} {refs}\n       {s.detail}")
    src = "Nemotron on Token Factory" if p.explanation_source == "model" else "rules"
    print(f"  in short ({src}): {p.explanation}")
    print("  sources:")
    for u, i in cite.items():
        print(f"    [{i}] {u}")


def cmd_run(args) -> int:
    load_dotenv()
    try:
        shipments = load_csv(args.csv)
        if args.shift_to_today:
            shipments = shift_to_today(shipments)
            print(f"dates shifted: first departure {min(s.departure for s in shipments):%b %d}")
        if args.events:
            events = load_events_jsonl(args.events)
        elif args.live:
            if args.fresh:
                print(f"cleared {Store(args.db).clear_events()} saved event(s)")
            events = _live_events(args, shipments)
        else:
            events = Store(args.db).events()
    except (OSError, ValueError, KeyError, NewsError, TokenFactoryError) as e:
        print(f"run stopped: {e}", file=sys.stderr)
        return 2
    explainer = None
    if not args.no_llm and os.environ.get("NEBIUS_API_KEY"):
        explainer = Explainer(_client(args))
    result = run_pipeline(shipments, events, explainer=explainer, min_score=args.min_score)
    plans = result.plans
    print(f"{len(shipments)} shipment(s), {len(events)} event(s), {len(plans)} at risk "
          f"(score {args.min_score}+), highest first")
    for rank, p in enumerate(plans, 1):
        print_plan(rank, p)
    if result.quiet:
        print(f"\nunder score {args.min_score}, no action needed: {', '.join(result.quiet)}")
    if explainer is None:
        why = "--no-llm" if args.no_llm else "no NEBIUS_API_KEY"
        print(f"\nexplanations: rules text ({why})")
    else:
        print(f"\nexplanations: Nemotron, {explainer.client.calls if explainer.client else 0} Token Factory "
              f"call(s) (logged to {args.log})")
    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps([p.model_dump(mode="json") for p in plans], indent=2))
        print(f"plans written to {args.json}")
    for e in result.errors:
        print(f"  ! {e}", file=sys.stderr)
    return 0


def cmd_calls(args) -> int:
    s = summarize_log(CallLog(args.log).read())
    for k, v in s.items():
        print(f"{k:>18}: {v}")
    return 0


def _tf_args(p) -> None:
    p.add_argument("--model", default=None, help="Token Factory model id (default nvidia/Nemotron-3.5-Super-VL)")
    p.add_argument("--log", default=str(DEFAULT_LOG), help="JSONL call log")
    p.add_argument("--response-format", default="schema", choices=RESPONSE_FORMATS)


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
    x = sub.add_parser("extract", help="news -> events with Nemotron (needs TAVILY_API_KEY + NEBIUS_API_KEY)")
    x.add_argument("csv")
    x.add_argument("--days", type=int, default=7)
    x.add_argument("--max-results", type=int, default=5)
    x.add_argument("--cache", default=str(DEFAULT_CACHE))
    x.add_argument("--db", default=os.environ.get("PORTPULSE_DB", str(DEFAULT_DB)), help="where extracted events are saved")
    x.add_argument("--no-save", action="store_true", help="print events only")
    _tf_args(x)
    x.set_defaults(func=cmd_extract)
    im = sub.add_parser("extract-image", help="one image (weather/port map) -> events (needs NEBIUS_API_KEY)")
    im.add_argument("place", help="place code, e.g. SUEZ")
    im.add_argument("image", help="local image file or https URL")
    im.add_argument("--source", default=None, help="source URL to keep with the events")
    im.add_argument("--observed", default=None, help="time the image shows (ISO 8601)")
    im.add_argument("--note", default="", help="what the image is, e.g. 'NOAA surface pressure map'")
    _tf_args(im)
    im.set_defaults(func=cmd_extract_image)
    ev = sub.add_parser("eval", help="score the extractor on eval/articles.jsonl")
    ev.add_argument("--set", default=str(evaluate.DEFAULT_SET))
    ev.add_argument("--predictions", default=None, help="score a saved predictions file (no API calls)")
    ev.add_argument("--out", default="eval/out/predictions.jsonl")
    ev.add_argument("--today", default="2027-01-15", help="'today' given to the model (eval articles are Jan 2027)")
    _tf_args(ev)
    ev.set_defaults(func=cmd_eval)
    sc = sub.add_parser("score", help="risk score 0-100 per shipment, with sources (no API calls)")
    sc.add_argument("csv")
    sc.add_argument("--events", default=None, help="events JSONL file (default: events saved by `extract`)")
    sc.add_argument("--db", default=os.environ.get("PORTPULSE_DB", str(DEFAULT_DB)))
    sc.set_defaults(func=cmd_score)
    ld = sub.add_parser("load", help="store shipments (and events) for the API")
    ld.add_argument("csv")
    ld.add_argument("--events", default=None, help="events JSONL file to store too")
    ld.add_argument("--db", default=os.environ.get("PORTPULSE_DB", str(DEFAULT_DB)))
    ld.set_defaults(func=cmd_load)
    r = sub.add_parser("run", help="end to end: ranked risk, suggested fixes, explanation, sources")
    r.add_argument("csv")
    r.add_argument("--events", default=None, help="events JSONL file (default: events saved by `extract`)")
    r.add_argument("--live", action="store_true", help="fetch news and extract events now (needs both keys)")
    r.add_argument("--fresh", action="store_true", help="with --live: forget saved events first (no Tavily cost; cached)")
    r.add_argument("--shift-to-today", action="store_true",
                   help="move all shipment dates so the first ship left 6 days ago (demo with live news)")
    r.add_argument("--no-llm", action="store_true", help="rules text only, no Token Factory call")
    r.add_argument("--min-score", type=int, default=1, help="only shipments with this score or more")
    r.add_argument("--json", default=None, help="also write the plans to this JSON file")
    r.add_argument("--days", type=int, default=7)
    r.add_argument("--max-results", type=int, default=5)
    r.add_argument("--cache", default=str(DEFAULT_CACHE))
    r.add_argument("--db", default=os.environ.get("PORTPULSE_DB", str(DEFAULT_DB)))
    _tf_args(r)
    r.set_defaults(func=cmd_run)
    c = sub.add_parser("calls", help="summary of logged Token Factory calls")
    c.add_argument("--log", default=str(DEFAULT_LOG))
    c.set_defaults(func=cmd_calls)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
