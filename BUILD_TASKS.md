# First build tasks (Dec 19 - Jan 22 MVP)

## Week 0 (now)
- [ ] Jopa: join Nebius Builder Program (draft in CREDITS_REQUEST.md); wait up to 2 business days.
- [ ] Jopa: get Tavily + Composio API keys.
- [x] Create public repo `portpulse` (Dec 19).
- [x] Decide primary bonus: NVIDIA (Nemotron 3.5 Super VL), chosen Dec 20. Confirmed on Token Factory.

## Week 1: skeleton
- [x] Data model: Shipment, RouteLeg, Signal, Event, RiskScore (Pydantic).
- [x] `data/sample_shipments.csv` (10 shipments, real lanes: e.g. Shanghai-Rotterdam via Suez, LA-Yokohama).
- [x] Route Expander: port + chokepoint table (Suez, Panama, Malacca, Hormuz, Bab el-Mandeb, Gibraltar) with ETA windows.
- [x] CLI `portpulse demo <csv>` printing legs.

## Week 2: signals + extraction
- [x] Tavily client: one news query per place (deduped across shipments), cached in SQLite. `portpulse news <csv>`. Not yet run against the live API (needs key).
- [ ] NOAA weather fetch (optional).
- [x] Token Factory client with Nemotron 3.5 Super VL (`nvidia/Nemotron-3.5-Super-VL`); prompt + JSON schema for events; validate with Pydantic; retry on bad JSON. `portpulse extract`. Tested with fake responses only (needs key).
- [x] Nemotron VL: read one image signal per place (e.g. weather map) into events. `portpulse extract-image`. Fake-tested only.
- [x] Eval set: 30 hand-written fictional articles -> expected events (`eval/articles.jsonl`, `portpulse eval`).
- [ ] First live run: `portpulse eval` with a real key; check which `--response-format` the model accepts; record scores.

## Week 3: scoring
- [x] Overlap scorer (place match x time overlap x severity) -> 0-100 + source list. `src/portpulse/risk.py`, `portpulse score`. Same disruption from several articles counts once (all links kept); different disruptions combine by noisy-OR; near misses within 2 days count partly.
- [x] Unit tests on scorer (`tests/test_risk.py`), with fictional events in `data/sample_events.jsonl`.
- [x] FastAPI: POST /shipments, GET /risks (+ GET /risks/{id}, POST/GET /events, GET/DELETE /shipments, /health). SQLite store shared with the CLI (`portpulse load`); `extract` now saves events there. Tested with TestClient only.

## Week 4: MVP (Jan 22)
- [ ] First live run: `portpulse run data/sample_shipments.csv --live` with real keys.
- [x] End-to-end run on sample CSV, ranked output with cited sources. `portpulse run` (`--events` file, saved events, or `--live` news + extract), `--json` report; API `GET /plans`, `GET /plans/{id}`.
- [x] Mitigation agent v0: rule-based suggestions + LLM explanation. `src/portpulse/mitigate.py` (reroute around hit chokepoints with re-score and extra days, buffer days, early gate-in, watch) and `src/portpulse/explain.py` (Nemotron writes 2-3 plain sentences from the plan's facts; rules text with no key). Explanation fake-tested only (needs key).
- [x] Log every Token Factory call (proof of runtime use for judges). Done in week 2: `.cache/tokenfactory_calls.jsonl`, `portpulse calls`.
