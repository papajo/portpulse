import json
from datetime import date, datetime, timezone

import pytest

from portpulse.extract import (
    EventExtractor, ExtractionError, article_messages, event_schema, image_url_for, parse_events,
)
from portpulse.models import EventType, Signal
from portpulse.places import PLACES, get_place
from portpulse.tokenfactory import CallLog, TokenFactory

from fakes import ScriptedTransport

SIG = Signal(place_code="SUEZ", query="q", title="Ship aground in Suez", url="https://example.com/real",
             content="A ship ran aground in the Suez Canal on January 6.", published="2027-01-06")
GOOD = json.dumps({"events": [{"type": "accident", "place_code": "SUEZ", "start": "2027-01-06", "end": None,
                               "severity": 4, "summary": "Ship aground blocks southbound convoys."}]})


def extractor(t, tmp_path, **kw):
    client = TokenFactory(api_key="k", transport=t, log=CallLog(tmp_path / "calls.jsonl"), sleep=lambda s: None)
    return EventExtractor(client, today=date(2027, 1, 7), **kw)


def test_schema_lists_all_places_and_types():
    s = event_schema()
    item = s["properties"]["events"]["items"]
    assert set(item["properties"]["place_code"]["enum"]) == set(PLACES)
    assert set(item["properties"]["type"]["enum"]) == {t.value for t in EventType}
    assert "source_url" not in item["properties"]  # code sets it, not the model


def test_prompt_has_schema_places_and_article():
    msgs = article_messages(SIG, date(2027, 1, 7), event_schema())
    assert msgs[0]["role"] == "system" and '"events"' in msgs[0]["content"]
    assert "severity" in msgs[0]["content"] and "5 = severe" in msgs[0]["content"]
    user = msgs[1]["content"]
    assert "Today: 2027-01-07" in user and "Published: 2027-01-06" in user
    assert "BAB: Bab el-Mandeb" in user and "Red Sea" in user
    assert SIG.content in user


def test_parse_good_reply_sets_source_and_utc():
    evs = parse_events(GOOD, "https://example.com/real")
    assert len(evs) == 1
    ev = evs[0]
    assert ev.type is EventType.ACCIDENT and ev.severity == 4 and ev.end is None
    assert ev.start == datetime(2027, 1, 6, tzinfo=timezone.utc)
    assert ev.source_url == "https://example.com/real"


def test_parse_ignores_model_source_url_and_strips_fences():
    reply = "```json\n" + json.dumps({"events": [{"type": "Strike", "place_code": "nlrtm",
                                                   "start": "2027-01-12T06:00:00+01:00", "end": "2027-01-14T06:00:00+01:00",
                                                   "severity": 3, "summary": "s", "source_url": "https://evil.example"}]}) + "\n```"
    ev = parse_events(reply, "https://example.com/real")[0]
    assert ev.source_url == "https://example.com/real" and ev.place_code == "NLRTM"
    assert ev.start == datetime(2027, 1, 12, 5, tzinfo=timezone.utc)


@pytest.mark.parametrize("reply,msg", [
    ("not json", "not valid JSON"),
    ('{"items": []}', '"events" list'),
    ('{"events": [{"type": "strike", "place_code": "MARS", "start": "2027-01-01", "severity": 3, "summary": "s"}]}', "MARS"),
    ('{"events": [{"type": "strike", "place_code": "SUEZ", "start": "2027-01-01", "severity": 9, "summary": "s"}]}', "severity"),
    ('{"events": [{"type": "riot", "place_code": "SUEZ", "start": "2027-01-01", "severity": 3, "summary": "s"}]}', "type"),
    ('{"events": [{"type": "strike", "place_code": "SUEZ", "start": "2027-01-05", "end": "2027-01-01", "severity": 3, "summary": "s"}]}', "before start"),
])
def test_parse_rejects_bad_replies(reply, msg):
    with pytest.raises(ValueError, match=msg):
        parse_events(reply, "u")


def test_empty_events_ok():
    assert parse_events('{"events": []}', "u") == []


def test_retry_on_bad_json_then_success(tmp_path):
    t = ScriptedTransport("Sure! Here are the events:", GOOD)
    ex = extractor(t, tmp_path)
    evs = ex.from_signal(SIG)
    assert len(evs) == 1 and ex.retries == 1 and len(t.calls) == 2
    second = t.calls[1][2]["messages"]
    assert second[-2]["role"] == "assistant" and "not valid" in second[-1]["content"]
    log = CallLog(tmp_path / "calls.jsonl").read()
    assert [r["attempt"] for r in log] == [1, 2] and log[0]["source_url"] == SIG.url


def test_gives_up_after_max_attempts(tmp_path):
    t = ScriptedTransport("nope")
    with pytest.raises(ExtractionError, match="3 tries"):
        extractor(t, tmp_path).from_signal(SIG)
    assert len(t.calls) == 3


def test_from_signals_dedupes_urls_and_keeps_going(tmp_path):
    other = SIG.model_copy(update={"place_code": "BAB"})  # same URL found for a second place
    bad = SIG.model_copy(update={"url": "https://example.com/bad"})
    t = ScriptedTransport(GOOD, "x", "x", "x")
    events, errors = extractor(t, tmp_path).from_signals({"SUEZ": [SIG, bad], "BAB": [other]})
    assert len(events) == 1 and len(errors) == 1 and "bad" in errors[0]
    assert len(t.calls) == 4  # 1 good + 3 tries for the bad one; duplicate URL skipped


def test_from_signals_stops_on_bad_key(tmp_path):
    t = ScriptedTransport(401)
    sigs = {"SUEZ": [SIG, SIG.model_copy(update={"url": "https://example.com/2"})]}
    events, errors = extractor(t, tmp_path).from_signals(sigs)
    assert events == [] and len(t.calls) == 1 and "refused the key" in errors[-1]


def test_image_local_file_becomes_data_url(tmp_path):
    png = tmp_path / "map.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    assert image_url_for(png).startswith("data:image/png;base64,")
    assert image_url_for("https://example.com/map.png") == "https://example.com/map.png"
    txt = tmp_path / "x.txt"
    txt.write_text("hi")
    with pytest.raises(ValueError):
        image_url_for(txt)


def test_from_image_sends_vision_message(tmp_path):
    png = tmp_path / "gib.png"
    png.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    reply = json.dumps({"events": [{"type": "weather", "place_code": "GIB", "start": "2027-01-06T00:00:00Z",
                                    "end": "2027-01-07T12:00:00Z", "severity": 3, "summary": "Gale over the strait."}]})
    t = ScriptedTransport(reply)
    evs = extractor(t, tmp_path).from_image(get_place("GIB"), png, "https://example.com/noaa-map",
                                            observed="2027-01-06T00:00:00Z", note="surface pressure map")
    assert evs[0].source_url == "https://example.com/noaa-map" and evs[0].type is EventType.WEATHER
    parts = t.calls[0][2]["messages"][1]["content"]
    assert parts[0]["type"] == "text" and "GIB" in parts[0]["text"] and "surface pressure map" in parts[0]["text"]
    assert parts[1]["type"] == "image_url" and parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
    log = CallLog(tmp_path / "calls.jsonl").read()[0]
    assert log["purpose"] == "extract_image" and log["has_image"] is True
