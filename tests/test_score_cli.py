from pathlib import Path

import pytest

from portpulse.cli import main
from portpulse.store import Store, load_events_jsonl

DATA = Path(__file__).parent.parent / "data"
CSV = str(DATA / "sample_shipments.csv")
EVENTS = str(DATA / "sample_events.jsonl")


def test_score_from_file(capsys, tmp_path):
    assert main(["score", CSV, "--events", EVENTS, "--db", str(tmp_path / "x.db")]) == 0
    out = capsys.readouterr().out
    assert "10 shipment(s), 7 event(s)" in out
    assert "SHP-001  100/100  high" in out
    assert "https://example.com/fictional/red-sea-attacks" in out


def test_load_then_score_from_store(capsys, tmp_path):
    db = str(tmp_path / "x.db")
    assert main(["load", CSV, "--events", EVENTS, "--db", db]) == 0
    assert len(Store(db).shipments()) == 10 and len(Store(db).events()) == 7
    capsys.readouterr()
    assert main(["score", CSV, "--db", db]) == 0
    assert "7 event(s)" in capsys.readouterr().out


def test_bad_events_file(capsys, tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"type": "strike"}\n')
    assert main(["score", CSV, "--events", str(bad), "--db", str(tmp_path / "x.db")]) == 2
    assert "bad.jsonl:1" in capsys.readouterr().err


def test_events_file_skips_comments():
    assert len(load_events_jsonl(EVENTS)) == 7


def test_store_event_dedupe(tmp_path):
    s = Store(tmp_path / "s.db")
    evs = load_events_jsonl(EVENTS)
    assert s.put_events(evs) == 7 and s.put_events(evs) == 0
    assert s.clear_events() == 7 and s.events() == []


@pytest.mark.parametrize("missing", ["nope.jsonl"])
def test_load_missing_events_file(capsys, tmp_path, missing):
    assert main(["load", CSV, "--events", str(tmp_path / missing), "--db", str(tmp_path / "x.db")]) == 2
