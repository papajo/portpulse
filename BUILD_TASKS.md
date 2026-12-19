# First build tasks (Dec 19 - Jan 22 MVP)

## Week 0 (now)
- [ ] Jopa: join Nebius Builder Program (draft in CREDITS_REQUEST.md); wait up to 2 business days.
- [ ] Jopa: get Tavily + Composio API keys.
- [ ] Create public repo `portpulse` (MIT LICENSE, README, CLAUDE.md, .env.example).
- [ ] Decide primary bonus: NVIDIA (Nemotron 3.5 Super VL) vs Tavily vs Composio.

## Week 1: skeleton
- [ ] Data model: Shipment, RouteLeg, Signal, Event, RiskScore (Pydantic).
- [ ] `data/sample_shipments.csv` (10 shipments, real lanes: e.g. Shanghai-Rotterdam via Suez, LA-Yokohama).
- [ ] Route Expander: port + chokepoint table (Suez, Panama, Malacca, Hormuz, Bab el-Mandeb, Gibraltar) with ETA windows.
- [ ] CLI `portpulse demo <csv>` printing legs.

## Week 2: signals + extraction
- [ ] Tavily client: query per place x window, cache results to SQLite.
- [ ] NOAA weather fetch (optional).
- [ ] Token Factory client; prompt + JSON schema for events; validate with Pydantic; retry on bad JSON.
- [ ] Eval set: 30 hand-labeled articles -> expected events.

## Week 3: scoring
- [ ] Overlap scorer (place match x time overlap x severity) -> 0-100 + source list.
- [ ] Unit tests on scorer.
- [ ] FastAPI: POST /shipments, GET /risks.

## Week 4: MVP (Jan 22)
- [ ] End-to-end run on sample CSV, ranked output with cited sources.
- [ ] Mitigation agent v0: rule-based suggestions + LLM explanation.
- [ ] Log every Token Factory call (proof of runtime use for judges).
