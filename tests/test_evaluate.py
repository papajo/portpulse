import json
from pathlib import Path

from portpulse import evaluate
from portpulse.cli import main
from portpulse.models import Event
from portpulse.places import PLACES

from fakes import completion

SET = Path(__file__).parent.parent / "eval" / "articles.jsonl"


def perfect(articles):
    return {a.id: [Event(type=e.type, place_code=e.place_code, start=e.start.isoformat(), severity=e.severity,
                         summary="s", source_url=a.url) for e in a.expected] for a in articles}


def test_eval_set_is_valid():
    arts = evaluate.load_set(SET)
    assert len(arts) == 30
    assert len({a.id for a in arts}) == 30 and len({a.url for a in arts}) == 30
    assert sum(1 for a in arts if not a.expected) == 7
    for a in arts:
        assert a.place_code in PLACES and all(e.place_code in PLACES for e in a.expected)
        assert a.url.startswith("https://example.com/")


def test_perfect_predictions_score_one():
    arts = evaluate.load_set(SET)
    r = evaluate.score(arts, perfect(arts))
    assert r["precision"] == r["recall"] == r["f1"] == 1.0
    assert r["severity_within_1"] == 1.0 and r["no_event_articles_correct"] == "7/7"


def test_missing_and_extra_events_lower_scores():
    arts = evaluate.load_set(SET)
    preds = perfect(arts)
    preds["ev01"] = []  # miss one
    preds["ev05"] = [Event(type="congestion", place_code="SGSIN", start="2027-01-03", severity=2, summary="s",
                           source_url="u")]  # false alarm on good news
    r = evaluate.score(arts, preds)
    assert r["fn"] == 1 and r["fp"] == 1 and r["recall"] < 1 and r["precision"] < 1
    assert r["no_event_articles_correct"] == "6/7"


def test_also_ok_type_counts():
    arts = [a for a in evaluate.load_set(SET) if a.id == "ev01"]  # accident, also_ok closure
    preds = {"ev01": [Event(type="closure", place_code="SUEZ", start="2027-01-07", severity=5, summary="s",
                            source_url="u")]}
    r = evaluate.score(arts, preds)
    assert r["tp"] == 1 and r["severity_within_1"] == 1.0 and r["start_within_2_days"] == 1.0


def test_cli_eval_end_to_end_with_fake_model(tmp_path, monkeypatch, capsys):
    """Fake Nemotron answers each article with its expected events: proves the whole loop runs offline."""
    arts = {a.url: a for a in evaluate.load_set(SET)}

    def fake(url, headers, body):
        user = body["messages"][1]["content"]
        art = next(a for u, a in arts.items() if a.content in user)
        events = [{"type": e.type.value, "place_code": e.place_code, "start": e.start.isoformat(), "end": None,
                   "severity": e.severity, "summary": "s"} for e in art.expected]
        return completion(json.dumps({"events": events}))

    from portpulse.tokenfactory import CallLog, TokenFactory

    monkeypatch.setattr("portpulse.cli._client",
                        lambda args: TokenFactory(api_key="k", transport=fake, log=CallLog(args.log)))
    monkeypatch.chdir(tmp_path)
    out = tmp_path / "pred.jsonl"
    log = tmp_path / "calls.jsonl"
    assert main(["eval", "--set", str(SET), "--out", str(out), "--log", str(log)]) == 0
    text = capsys.readouterr().out
    assert "f1: 1.0" in text and "Token Factory calls: 30" in text
    assert len(log.read_text().splitlines()) == 30
    # re-score saved predictions with no API calls
    assert main(["eval", "--set", str(SET), "--predictions", str(out)]) == 0
    assert "f1: 1.0" in capsys.readouterr().out
    assert main(["calls", "--log", str(log)]) == 0
    assert "calls: 30" in capsys.readouterr().out


def test_cli_extract_without_nebius_key_exits_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.delenv("NEBIUS_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    sample = Path(__file__).parent.parent / "data" / "sample_shipments.csv"
    assert main(["extract", str(sample), "--cache", str(tmp_path / "c.db"), "--log", str(tmp_path / "l")]) == 2
    assert "extract step stopped" in capsys.readouterr().err
