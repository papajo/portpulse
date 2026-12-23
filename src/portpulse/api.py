"""HTTP API (FastAPI).

Run:  uv run uvicorn portpulse.api:app --reload
Docs: http://127.0.0.1:8000/docs

- POST /shipments      add or replace shipments (JSON list)
- GET  /shipments      list shipments
- DELETE /shipments/{id}
- POST /events         add disruption events (JSON list; normally from `portpulse extract`)
- GET  /events         list events
- GET  /risks          risk score for every shipment, highest first (min_score, level filters)
- GET  /risks/{id}     one shipment's score with hits and source links
- GET  /plans          suggested fixes for every at-risk shipment, highest risk first
- GET  /plans/{id}     one shipment's score, fixes and sources
- GET  /health

Scores are computed on request from stored shipments and events, by the
deterministic scorer in risk.py; fixes by the rules in mitigate.py. The API
makes no LLM or Tavily calls, so plan explanations here are the rules text
(`portpulse run` adds the Nemotron explanation).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from . import __version__
from .mitigate import plan
from .models import Event, MitigationPlan, RiskLevel, RiskScore, Shipment
from .pipeline import run
from .places import PLACES
from .risk import score_all, score_shipment
from .routes import NoRouteError, expand
from .store import DEFAULT_DB, Store

LEVEL_ORDER = [RiskLevel.NONE, RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.HIGH]


class Added(BaseModel):
    added: int
    ids: list[str] = []


def create_app(db_path: str | Path | None = None) -> FastAPI:
    store = Store(db_path or os.environ.get("PORTPULSE_DB", DEFAULT_DB))
    app = FastAPI(title="PortPulse", version=__version__,
                  description="Shipping-disruption risk scores with cited sources.")
    app.state.store = store

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "shipments": len(store.shipments()), "events": len(store.events())}

    @app.post("/shipments", response_model=Added, status_code=201)
    def add_shipments(shipments: list[Shipment]) -> Added:
        problems = []
        for s in shipments:
            unknown = [c for c in [s.origin, s.destination, *s.avoid] if c.upper() not in PLACES]
            if unknown:
                problems.append(f"{s.id}: unknown place code(s) {unknown}")
                continue
            try:
                expand(s)
            except NoRouteError as e:
                problems.append(f"{s.id}: {e}")
        if problems:
            raise HTTPException(status_code=422, detail=problems)
        n = store.put_shipments(shipments)
        return Added(added=n, ids=[s.id for s in shipments])

    @app.get("/shipments", response_model=list[Shipment])
    def list_shipments() -> list[Shipment]:
        return store.shipments()

    @app.delete("/shipments/{shipment_id}", status_code=204)
    def delete_shipment(shipment_id: str) -> None:
        if not store.delete_shipment(shipment_id):
            raise HTTPException(status_code=404, detail=f"no shipment {shipment_id}")

    @app.post("/events", response_model=Added, status_code=201)
    def add_events(events: list[Event]) -> Added:
        unknown = sorted({e.place_code for e in events if e.place_code.upper() not in PLACES})
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown place code(s) {unknown}")
        return Added(added=store.put_events(events))

    @app.get("/events", response_model=list[Event])
    def list_events() -> list[Event]:
        return store.events()

    @app.get("/risks", response_model=list[RiskScore])
    def risks(
        min_score: int = Query(0, ge=0, le=100),
        level: RiskLevel | None = Query(None, description="only this level or higher"),
    ) -> list[RiskScore]:
        scores, _ = score_all(store.shipments(), store.events())
        out = [r for r in scores if r.score >= min_score]
        if level is not None:
            floor = LEVEL_ORDER.index(level)
            out = [r for r in out if LEVEL_ORDER.index(r.level) >= floor]
        return out

    @app.get("/risks/{shipment_id}", response_model=RiskScore)
    def risk(shipment_id: str) -> RiskScore:
        s = store.get_shipment(shipment_id)
        if s is None:
            raise HTTPException(status_code=404, detail=f"no shipment {shipment_id}")
        return score_shipment(s, store.events())

    @app.get("/plans", response_model=list[MitigationPlan])
    def plans(min_score: int = Query(1, ge=0, le=100)) -> list[MitigationPlan]:
        return run(store.shipments(), store.events(), min_score=min_score).plans

    @app.get("/plans/{shipment_id}", response_model=MitigationPlan)
    def one_plan(shipment_id: str) -> MitigationPlan:
        s = store.get_shipment(shipment_id)
        if s is None:
            raise HTTPException(status_code=404, detail=f"no shipment {shipment_id}")
        events = store.events()
        return plan(s, score_shipment(s, events), events)

    return app



_app: FastAPI | None = None


def __getattr__(name: str):
    # `portpulse.api:app` is built on first use, so importing this module
    # (e.g. in tests) does not create the default database.
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)
