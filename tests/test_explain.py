from pathlib import Path

from portpulse.explain import Explainer, clean, facts, rules_explanation
from portpulse.mitigate import plan
from portpulse.risk import score_shipment
from portpulse.shipments import load_csv
from portpulse.store import load_events_jsonl
from portpulse.tokenfactory import CallLog, TokenFactory

from fakes import ScriptedTransport

DATA = Path(__file__).parent.parent / "data"


def sample_plan(sid="SHP-001"):
    s = {x.id: x for x in load_csv(DATA / "sample_shipments.csv")}[sid]
    events = load_events_jsonl(DATA / "sample_events.jsonl")
    return plan(s, score_shipment(s, events), events)


def client(tmp_path, *replies, key="k"):
    t = ScriptedTransport(*replies)
    return TokenFactory(api_key=key, transport=t, log=CallLog(tmp_path / "calls.jsonl"), sleep=lambda s: None), t


def test_rules_text_names_best_fix():
    p = sample_plan()
    assert p.explanation_source == "rules"
    assert "reroute around Bab el-Mandeb" in p.explanation and "/100" in p.explanation


def test_facts_have_no_links():
    f = facts(sample_plan())
    assert "http" not in str(f)
    assert f["suggested_fixes"][0]["kind"] == "reroute"


def test_model_explanation_used_and_logged(tmp_path):
    c, t = client(tmp_path, "Red Sea attacks hit the route. Going via the Cape cuts risk to 24 for about 13 days more.")
    p = Explainer(c).explain(sample_plan())
    assert p.explanation_source == "model" and p.explanation.startswith("Red Sea")
    body = t.calls[0][2]
    assert "response_format" not in body and body["max_tokens"] == 300
    assert "example.com" not in body["messages"][1]["content"]
    (rec,) = CallLog(tmp_path / "calls.jsonl").read()
    assert rec["purpose"] == "explain_plan" and rec["shipment_id"] == "SHP-001"


def test_model_links_and_markdown_removed():
    assert clean("**Risky.** See https://evil.example/x now.") == "Risky. See now."


def test_long_reply_cut_at_sentence():
    text = clean("Short sentence. " * 100)
    assert len(text) <= 700 and text.endswith(".")


def test_no_key_keeps_rules(tmp_path):
    c, t = client(tmp_path, "x", key="")
    p = Explainer(c).explain(sample_plan())
    assert p.explanation_source == "rules" and t.calls == []


def test_http_error_keeps_rules_and_bad_key_stops(tmp_path):
    c, t = client(tmp_path, 401)
    ex = Explainer(c)
    ex.explain(sample_plan("SHP-001"))
    p2 = ex.explain(sample_plan("SHP-006"))
    assert p2.explanation_source == "rules"
    assert len(t.calls) == 1 and any("refused the key" in e for e in ex.errors)


def test_empty_reply_keeps_rules(tmp_path):
    c, _ = client(tmp_path, "   ")
    ex = Explainer(c)
    assert ex.explain(sample_plan()).explanation_source == "rules" and ex.errors


def test_no_call_for_no_risk(tmp_path):
    c, t = client(tmp_path, "x")
    p = Explainer(c).explain(sample_plan("SHP-005"))
    assert p.suggestions == [] and t.calls == []
