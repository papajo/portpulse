import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from portpulse.api import create_app
from portpulse.shipments import load_csv
from portpulse.store import Store, load_events_jsonl

DATA = Path(__file__).parent.parent / "data"


def _jsonable(models):
    return [json.loads(m.model_dump_json()) for m in models]


@pytest.fixture
def client(tmp_path):
    return TestClient(create_app(tmp_path / "api.db"))


@pytest.fixture
def loaded(client):
    r1 = client.post("/shipments", json=_jsonable(load_csv(DATA / "sample_shipments.csv")))
    r2 = client.post("/events", json=_jsonable(load_events_jsonl(DATA / "sample_events.jsonl")))
    assert r1.status_code == 201 and r2.status_code == 201
    return client


def test_health_empty(client):
    assert client.get("/health").json() == {"status": "ok", "shipments": 0, "events": 0}


def test_post_and_list_shipments(client):
    body = [{"id": "A1", "origin": "cnsha", "destination": "NLRTM",
             "departure": "2027-01-05T08:00:00Z", "eta": "2027-02-08T08:00:00Z", "cargo": "test"}]
    r = client.post("/shipments", json=body)
    assert r.status_code == 201 and r.json() == {"added": 1, "ids": ["A1"]}
    listed = client.get("/shipments").json()
    assert [s["id"] for s in listed] == ["A1"]
    # same id again replaces, not duplicates
    client.post("/shipments", json=body)
    assert len(client.get("/shipments").json()) == 1


def test_bad_shipments_rejected(client):
    unknown = [{"id": "B1", "origin": "XXXXX", "destination": "NLRTM",
                "departure": "2027-01-05T08:00:00Z", "eta": "2027-02-08T08:00:00Z"}]
    r = client.post("/shipments", json=unknown)
    assert r.status_code == 422 and "B1" in r.json()["detail"][0]
    bad_dates = [{"id": "B2", "origin": "CNSHA", "destination": "NLRTM",
                  "departure": "2027-02-05T08:00:00Z", "eta": "2027-01-08T08:00:00Z"}]
    assert client.post("/shipments", json=bad_dates).status_code == 422
    assert client.get("/shipments").json() == []


def test_unknown_event_place_rejected(client):
    ev = [{"type": "strike", "place_code": "MARS", "start": "2027-01-05T00:00:00Z", "end": None,
           "severity": 3, "summary": "x", "source_url": "https://example.com/x"}]
    assert client.post("/events", json=ev).status_code == 422


def test_events_dedupe(loaded):
    again = loaded.post("/events", json=_jsonable(load_events_jsonl(DATA / "sample_events.jsonl")))
    assert again.json()["added"] == 0
    assert len(loaded.get("/events").json()) == 7


def test_get_risks_ranked_with_sources(loaded):
    risks = loaded.get("/risks").json()
    assert len(risks) == 10
    scores = [r["score"] for r in risks]
    assert scores == sorted(scores, reverse=True)
    top = risks[0]
    assert top["level"] == "high" and top["source_urls"] and top["hits"][0]["source_urls"]
    for r in risks:
        for h in r["hits"]:
            assert set(h["source_urls"]) <= set(r["source_urls"])


def test_risk_filters(loaded):
    high = loaded.get("/risks", params={"level": "high"}).json()
    assert high and all(r["level"] == "high" for r in high)
    some = loaded.get("/risks", params={"min_score": 50}).json()
    assert some and all(r["score"] >= 50 for r in some)
    assert loaded.get("/risks", params={"min_score": 101}).status_code == 422


def test_one_risk_and_404(loaded):
    r = loaded.get("/risks/SHP-002").json()
    assert r["shipment_id"] == "SHP-002" and "CAPE" in r["route"]
    assert loaded.get("/risks/NOPE").status_code == 404


def test_delete_shipment(loaded):
    assert loaded.delete("/shipments/SHP-010").status_code == 204
    assert loaded.delete("/shipments/SHP-010").status_code == 404
    assert len(loaded.get("/risks").json()) == 9


def test_api_and_cli_share_the_store(tmp_path):
    db = tmp_path / "shared.db"
    Store(db).put_shipments(load_csv(DATA / "sample_shipments.csv"))
    Store(db).put_events(load_events_jsonl(DATA / "sample_events.jsonl"))
    risks = TestClient(create_app(db)).get("/risks").json()
    assert risks[0]["shipment_id"] in {"SHP-001", "SHP-006"}


def test_import_does_not_create_default_db(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import importlib

    import portpulse.api as api

    importlib.reload(api)
    assert not (tmp_path / ".cache").exists()


def test_plans_ranked_with_fixes(loaded):
    plans = loaded.get("/plans").json()
    assert [p["shipment_id"] for p in plans][:2] == ["SHP-001", "SHP-006"]
    assert len(plans) == 8
    top = plans[0]
    assert top["suggestions"][0]["kind"] == "reroute" and top["explanation_source"] == "rules"
    assert "https://example.com/fictional/red-sea-attacks" in top["source_urls"]
    assert len(loaded.get("/plans?min_score=70").json()) == 3


def test_one_plan_and_missing(loaded):
    p = loaded.get("/plans/SHP-009").json()
    assert p["suggestions"][0]["kind"] == "buffer"
    assert loaded.get("/plans/NOPE").status_code == 404
    assert loaded.get("/plans/SHP-005").json()["suggestions"] == []
