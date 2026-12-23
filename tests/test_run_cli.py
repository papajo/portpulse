import json
from pathlib import Path

from portpulse.cli import main
from portpulse.explain import Explainer
from portpulse.pipeline import run
from portpulse.shipments import load_csv
from portpulse.store import load_events_jsonl
from portpulse.tokenfactory import CallLog, TokenFactory

from fakes import ScriptedTransport

DATA = Path(__file__).parent.parent / "data"
CSV = str(DATA / "sample_shipments.csv")
EVENTS = str(DATA / "sample_events.jsonl")


def test_pipeline_ranked_and_quiet():
    r = run(load_csv(CSV), load_events_jsonl(EVENTS))
    scores = [p.score for p in r.plans]
    assert scores == sorted(scores, reverse=True) and len(r.plans) == 8
    assert sorted(r.quiet) == ["SHP-005", "SHP-010"] and r.errors == []


def test_pipeline_with_fake_model(tmp_path):
    t = ScriptedTransport("Plain explanation from the model for this shipment.")
    c = TokenFactory(api_key="k", transport=t, log=CallLog(tmp_path / "c.jsonl"))
    r = run(load_csv(CSV), load_events_jsonl(EVENTS), explainer=Explainer(c), min_score=70)
    assert [p.shipment_id for p in r.plans] == ["SHP-001", "SHP-006", "SHP-009"]
    assert all(p.explanation_source == "model" for p in r.plans) and len(t.calls) == 3


def test_run_cli_offline(capsys, tmp_path, monkeypatch):
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    out_json = tmp_path / "plans.json"
    assert main(["run", CSV, "--events", EVENTS, "--db", str(tmp_path / "x.db"), "--json", str(out_json)]) == 0
    out = capsys.readouterr().out
    assert "8 at risk" in out and out.index("#1 SHP-001") < out.index("#3 SHP-009")
    assert "[reroute] Reroute around Bab el-Mandeb [1]" in out
    assert "[1] https://example.com/fictional/red-sea-attacks" in out
    assert "no action needed: SHP-005, SHP-010" in out
    assert "rules text (no NEBIUS_API_KEY)" in out
    plans = json.loads(out_json.read_text())
    assert plans[0]["suggestions"][0]["kind"] == "reroute"


def test_run_cli_from_store(capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = str(tmp_path / "x.db")
    assert main(["load", CSV, "--events", EVENTS, "--db", db]) == 0
    capsys.readouterr()
    assert main(["run", CSV, "--db", db, "--no-llm", "--min-score", "70"]) == 0
    out = capsys.readouterr().out
    assert "3 at risk (score 70+)" in out and "rules text (--no-llm)" in out
