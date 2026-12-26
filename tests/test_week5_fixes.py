"""Fixes after the first live run (Dec 26, 2026): old/off-topic news, merged fixes, past dates, shifted demo dates."""

import json
from datetime import date, datetime, timedelta, timezone

from portpulse.extract import EventExtractor, parse_events, published_date
from portpulse.mitigate import suggest
from portpulse.models import Event, EventType, Shipment, Signal, SuggestionKind
from portpulse.risk import score_shipment
from portpulse.shipments import shift_to_today
from portpulse.tokenfactory import CallLog, TokenFactory

from fakes import ScriptedTransport

D = timedelta(days=1)
DEP = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)


def ev(place, typ, start, sev=3, url="https://example.com/x"):
    return Event(type=typ, place_code=place, start=start, end=None, severity=sev, summary=f"{typ.value}",
                 source_url=url)


def ship():
    return Shipment(id="T", origin="CNSHA", destination="NLRTM", departure=DEP, eta=DEP + 34 * D)


def test_parse_drops_events_without_port_impact():
    reply = json.dumps({"events": [
        {"type": "accident", "place_code": "KRPUS", "start": "2027-01-06", "end": None, "severity": 2,
         "summary": "Fishing boats collide.", "port_ops_impact": False},
        {"type": "strike", "place_code": "KRPUS", "start": "2027-01-06", "end": None, "severity": 3,
         "summary": "Dock strike.", "port_ops_impact": True},
    ]})
    out = parse_events(reply, "https://example.com/a")
    assert [e.type for e in out] == [EventType.STRIKE]


def test_published_date_formats():
    assert published_date("Wed, 23 Dec 2026 10:00:00 GMT") == date(2026, 12, 23)
    assert published_date("2026-12-23T10:00:00Z") == date(2026, 12, 23)
    assert published_date(None) is None and published_date("soon") is None


def test_old_articles_and_old_events_skipped(tmp_path):
    old_sig = Signal(place_code="USLAX", query="q", title="old", url="https://example.com/old", content="x",
                     published="2021-08-01")
    new_sig = Signal(place_code="USLAX", query="q", title="new", url="https://example.com/new", content="x",
                     published="2027-01-06")
    old_event = json.dumps({"events": [{"type": "weather", "place_code": "USLAX", "start": "2026-08-01",
                                        "end": None, "severity": 3, "summary": "Old storm.",
                                        "port_ops_impact": True}]})
    t = ScriptedTransport(old_event)
    client = TokenFactory(api_key="k", transport=t, log=CallLog(tmp_path / "c.jsonl"), sleep=lambda s: None)
    ex = EventExtractor(client, today=date(2027, 1, 7))
    events, errors = ex.from_signals({"USLAX": [old_sig, new_sig]})
    assert events == [] and errors == []
    assert len(t.calls) == 1  # the old article never reached the model
    assert ex.skipped_old == 2


def test_same_place_hits_merge_into_one_fix():
    s = ship()
    events = [ev("CNSHA", EventType.CONGESTION, DEP - 2 * D, url="https://example.com/c"),
              ev("CNSHA", EventType.WEATHER, DEP - 2 * D, url="https://example.com/w")]
    sc = score_shipment(s, events)
    out = suggest(s, sc, events, now=DEP - 10 * D)
    origin = [x for x in out if "Shanghai" in x.title]
    assert len(origin) == 1
    assert " and " in origin[0].detail and set(origin[0].source_urls) == {"https://example.com/c",
                                                                          "https://example.com/w"}


def test_no_gate_in_time_in_the_past():
    s = ship()
    events = [ev("CNSHA", EventType.STRIKE, DEP - 0.5 * D)]
    sc = score_shipment(s, events)
    before = suggest(s, sc, events, now=DEP - 10 * D)
    after = suggest(s, sc, events, now=DEP)
    assert any(x.kind == SuggestionKind.EARLY_GATE_IN for x in before)
    assert not any(x.kind == SuggestionKind.EARLY_GATE_IN for x in after)


def test_shift_to_today_keeps_gaps():
    a = Shipment(id="A", origin="CNSHA", destination="NLRTM", departure=DEP, eta=DEP + 34 * D)
    b = Shipment(id="B", origin="KRPUS", destination="USLAX", departure=DEP + 3 * D, eta=DEP + 16 * D)
    out = shift_to_today([a, b], today=date(2026, 12, 26))
    assert out[0].departure == datetime(2026, 12, 20, tzinfo=timezone.utc)
    assert out[1].departure - out[0].departure == 3 * D
    assert out[0].eta - out[0].departure == 34 * D
