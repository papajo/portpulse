import json

import pytest

from portpulse.tokenfactory import CallLog, TokenFactory, TokenFactoryError, summarize_log

from fakes import ScriptedTransport, completion

MSG = [{"role": "user", "content": "hi"}]
SCHEMA = {"type": "object", "properties": {"events": {"type": "array"}}, "required": ["events"]}


def tf(transport, tmp_path, **kw):
    return TokenFactory(api_key="secret-key", transport=transport, log=CallLog(tmp_path / "calls.jsonl"),
                        sleep=lambda s: None, **kw)


def test_request_shape(tmp_path):
    t = ScriptedTransport('{"events": []}')
    out = tf(t, tmp_path).chat(MSG, schema=SCHEMA, name="disruption_events")
    assert out == '{"events": []}'
    url, headers, body = t.calls[0]
    assert url == "https://api.tokenfactory.nebius.com/v1/chat/completions"
    assert headers["Authorization"] == "Bearer secret-key"
    assert body["model"] == "nvidia/Nemotron-3.5-Super-VL"
    assert body["temperature"] == 0.0
    assert body["response_format"] == {
        "type": "json_schema", "json_schema": {"name": "disruption_events", "schema": SCHEMA, "strict": True}}


@pytest.mark.parametrize("mode,expected", [
    ("schema_raw", {"type": "json_schema", "json_schema": SCHEMA}),
    ("json_object", {"type": "json_object"}),
    ("none", None),
])
def test_response_format_modes(tmp_path, mode, expected):
    t = ScriptedTransport("{}")
    tf(t, tmp_path, response_format=mode).chat(MSG, schema=SCHEMA)
    assert t.calls[0][2].get("response_format") == expected


def test_every_call_logged_without_key_or_text(tmp_path):
    t = ScriptedTransport('{"events": []}')
    client = tf(t, tmp_path)
    client.chat(MSG, schema=SCHEMA, purpose="extract_article", meta={"place_code": "SUEZ"})
    client.chat(MSG, schema=SCHEMA, purpose="extract_article")
    raw = (tmp_path / "calls.jsonl").read_text()
    recs = [json.loads(line) for line in raw.splitlines()]
    assert len(recs) == 2 and client.calls == 2
    r = recs[0]
    assert r["status"] == "ok" and r["purpose"] == "extract_article" and r["place_code"] == "SUEZ"
    assert r["prompt_tokens"] == 900 and r["completion_tokens"] == 120 and r["response_id"] == "chatcmpl-fake"
    assert "secret-key" not in raw and '"hi"' not in raw


def test_retries_429_then_ok(tmp_path):
    t = ScriptedTransport(429, '{"events": []}')
    assert tf(t, tmp_path).chat(MSG) == '{"events": []}'
    recs = CallLog(tmp_path / "calls.jsonl").read()
    assert [r["status"] for r in recs] == ["http_error", "ok"]


def test_400_on_schema_falls_back_to_json_object(tmp_path):
    t = ScriptedTransport(400, '{"events": []}')
    tf(t, tmp_path).chat(MSG, schema=SCHEMA)
    assert t.calls[0][2]["response_format"]["type"] == "json_schema"
    assert t.calls[1][2]["response_format"] == {"type": "json_object"}


def test_401_raises_with_status(tmp_path):
    with pytest.raises(TokenFactoryError) as e:
        tf(ScriptedTransport(401), tmp_path).chat(MSG)
    assert e.value.status == 401


def test_no_key_raises(tmp_path, monkeypatch):
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    client = TokenFactory(transport=ScriptedTransport("{}"), log=CallLog(None))
    with pytest.raises(TokenFactoryError, match="NEBIUS_API_KEY"):
        client.chat(MSG)


def test_refusal_logged_and_raised(tmp_path):
    reply = completion("")
    reply["choices"][0]["message"]["refusal"] = "no"
    with pytest.raises(TokenFactoryError, match="refused"):
        tf(ScriptedTransport(reply), tmp_path).chat(MSG)
    assert CallLog(tmp_path / "calls.jsonl").read()[0]["status"] == "refusal"


def test_summary_cost(tmp_path):
    client = tf(ScriptedTransport('{"events": []}'), tmp_path)
    for _ in range(10):
        client.chat(MSG)
    s = summarize_log(CallLog(tmp_path / "calls.jsonl").read())
    assert s["calls"] == 10 and s["ok"] == 10 and s["prompt_tokens"] == 9000
    assert s["est_cost_usd"] == pytest.approx(9000 / 1e6 * 0.30 + 1200 / 1e6 * 0.90)
