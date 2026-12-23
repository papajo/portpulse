from datetime import datetime, timedelta, timezone
from pathlib import Path

from portpulse.mitigate import (
    BACKLOG_DAYS, REROUTE_MIN_CUT, estimate_delay_days, plan, reroute, suggest,
)
from portpulse.models import Event, EventType, LegRole, RiskLevel, Shipment, SuggestionKind
from portpulse.risk import score_shipment
from portpulse.shipments import load_csv
from portpulse.store import load_events_jsonl

DATA = Path(__file__).parent.parent / "data"
D = timedelta(days=1)
DEP = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)


def ship(origin="CNSHA", dest="NLRTM", avoid=(), sid="T", days=34):
    return Shipment(id=sid, origin=origin, destination=dest, departure=DEP, eta=DEP + days * D, avoid=list(avoid))


def ev(place, typ=EventType.SECURITY, start=DEP, end=None, sev=5, url="https://example.com/x"):
    return Event(type=typ, place_code=place, start=start, end=end, severity=sev, summary=f"{typ.value} at {place}",
                 source_url=url)


def run(s, events):
    sc = score_shipment(s, events)
    return sc, suggest(s, sc, events)


def test_no_risk_no_suggestions():
    s = ship()
    sc, out = run(s, [])
    assert sc.score == 0 and out == []
    p = plan(s, sc, [])
    assert p.suggestions == [] and "No action needed" in p.explanation


def test_chokepoint_hit_reroutes_via_cape_and_rescores():
    s = ship()
    events = [ev("BAB", start=DEP, end=DEP + 60 * D, url="https://example.com/bab")]
    sc, out = run(s, events)
    rr = out[0]
    assert rr.kind == SuggestionKind.REROUTE
    assert "BAB" not in rr.new_route and "SUEZ" not in rr.new_route and "CAPE" in rr.new_route
    assert rr.new_score == 0 and rr.risk_cut == sc.score
    assert rr.extra_days > 10  # Cape is much longer at the same speed
    assert rr.new_eta > s.eta
    assert rr.source_urls == ["https://example.com/bab"]
    assert not any(x.kind == SuggestionKind.BUFFER and "BAB" in x.place_codes for x in out)


def test_reroute_rescore_counts_hits_on_new_route():
    s = ship()
    events = [ev("BAB", end=DEP + 60 * D), ev("CAPE", typ=EventType.WEATHER, end=DEP + 60 * D, sev=3)]
    sc, out = run(s, events)
    rr = out[0]
    assert rr.kind == SuggestionKind.REROUTE and 0 < rr.new_score < sc.score


def test_no_reroute_when_new_route_is_as_bad():
    s = ship()
    events = [ev("BAB", end=DEP + 60 * D), ev("CAPE", end=DEP + 60 * D)]
    sc, out = run(s, events)
    assert reroute(s, sc, events) is None
    assert all(x.kind != SuggestionKind.REROUTE for x in out)
    assert REROUTE_MIN_CUT > 0


def test_no_reroute_when_way_around_too_long():
    s = ship("USHOU", "USLAX")
    events = [ev("PANAMA", typ=EventType.CLOSURE, end=DEP + 30 * D)]
    sc, out = run(s, events)
    assert sc.score > 0
    assert [x.kind for x in out] == [SuggestionKind.BUFFER]


def test_destination_strike_buffer_counts_days_left_plus_backlog():
    s = ship("JPYOK", "USLAX", days=12)
    arrive = s.eta
    events = [ev("USLAX", typ=EventType.STRIKE, start=arrive - 1 * D, end=arrive + 3 * D, sev=4)]
    sc, out = run(s, events)
    (b,) = out
    assert b.kind == SuggestionKind.BUFFER
    hit = sc.hits[0]
    expected = round((hit.event_end - max(hit.window_start, hit.event_start)) / D + BACKLOG_DAYS, 1)
    assert b.extra_days == expected
    assert "trucks/rail" in b.detail


def test_origin_event_later_gives_early_gate_in():
    s = ship()
    events = [ev("CNSHA", typ=EventType.STRIKE, start=DEP - 12 * timedelta(hours=1), end=DEP + 2 * D)]
    sc, out = run(s, events)
    assert sc.hits[0].role == LegRole.ORIGIN
    assert out[0].kind == SuggestionKind.EARLY_GATE_IN
    assert "by Jan 04 08:00 UTC" in out[0].detail  # 12h before the event starts


def test_origin_event_already_on_gives_late_departure_buffer():
    s = ship()
    events = [ev("CNSHA", typ=EventType.CONGESTION, start=DEP - 5 * D, end=DEP + 2 * D, sev=3)]
    _, out = run(s, events)
    assert out[0].kind == SuggestionKind.BUFFER and "late departure" in out[0].title


def test_small_hit_only_monitor():
    s = ship("USLAX", "USNYC", days=14)
    events = load_events_jsonl(DATA / "sample_events.jsonl")
    sc, out = run(s.model_copy(update={"departure": datetime(2027, 1, 12, tzinfo=timezone.utc),
                                       "eta": datetime(2027, 1, 26, tzinfo=timezone.utc)}), events)
    assert [x.kind for x in out] == [SuggestionKind.MONITOR]


def test_near_miss_halves_delay():
    s = ship()
    sc = score_shipment(s, [ev("GIB", typ=EventType.WEATHER, sev=4, end=DEP + 30 * D)])
    hit = sc.hits[0]
    full = estimate_delay_days(hit)
    near = estimate_delay_days(hit.model_copy(update={"time_factor": 0.3}))
    assert near == round(full / 2, 1)


def test_every_suggestion_cites_sources_on_sample_data():
    shipments = load_csv(DATA / "sample_shipments.csv")
    events = load_events_jsonl(DATA / "sample_events.jsonl")
    for s in shipments:
        sc = score_shipment(s, events)
        p = plan(s, sc, events)
        assert (p.suggestions == []) == (sc.score == 0)
        for x in p.suggestions:
            assert x.source_urls and set(x.source_urls) <= set(p.source_urls)
        if sc.level == RiskLevel.HIGH:
            assert p.suggestions[0].kind in (SuggestionKind.REROUTE, SuggestionKind.BUFFER)


def test_sample_red_sea_shipments_reroute():
    shipments = {s.id: s for s in load_csv(DATA / "sample_shipments.csv")}
    events = load_events_jsonl(DATA / "sample_events.jsonl")
    for sid in ("SHP-001", "SHP-006"):
        s = shipments[sid]
        p = plan(s, score_shipment(s, events), events)
        assert p.suggestions[0].kind == SuggestionKind.REROUTE
        assert p.suggestions[0].new_score < p.score
