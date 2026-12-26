# PortPulse

Shipping-disruption early warning. Give it your shipments; it tells you which ones are at risk, why (with sources), and what to do.

Built for the Nebius AI Builder Hackathon (Dec 18, 2026 to Mar 11, 2027).

## How it works

```
Shipments (CSV/form) -> Route Expander -> Signal Agent -> Event Extractor -> Risk Scorer -> Mitigation Agent
                                        (Tavily news,    (Nebius Token     (overlap in     (reroute, buffer,
                                         NOAA weather)    Factory LLM ->    code, 0-100,    early gate-in ->
                                                          JSON events)      cited sources)  Composio actions)
                                                                                  |
                                                                             Dashboard (map + ranked list)
```

1. **Route Expander**: shipment -> ports, chokepoints, time windows.
2. **Signal Agent**: Tavily search (+ NOAA weather) per place and window.
3. **Event Extractor**: Nebius Token Factory LLM turns articles into JSON events (type, place, start/end, severity, source URL).
4. **Risk Scorer**: deterministic code checks event/window overlap, scores 0-100, keeps sources.
5. **Mitigation Agent**: rule-based fixes (reroute around a hit chokepoint, buffer days, early gate-in, watch), each with risk/days cost and sources; Nemotron explains the plan in plain words. Sending via Composio (Slack, Gmail, Sheets, Calendar) comes later.

## Nebius products used
- **Token Factory**: runtime inference calls (required by rules), using NVIDIA Nemotron 3.5 Super VL: event extraction from articles and images, and a short plain-language explanation of each risky shipment's plan (`src/portpulse/explain.py`). Code: `src/portpulse/tokenfactory.py` (OpenAI-compatible `/v1/chat/completions`, JSON schema output) and `src/portpulse/extract.py` (prompt, validation, retry on bad JSON, image input). Every call is logged to `.cache/tokenfactory_calls.jsonl` (time, model, status, tokens; never the key or text); `portpulse calls` prints the totals.
- **AI Cloud** (optional): GPU-hosted classifier.

## Setup

```bash
git clone https://github.com/papajo/portpulse
cd portpulse
cp .env.example .env   # NEBIUS_API_KEY, TAVILY_API_KEY, COMPOSIO_API_KEY
uv sync
uv run portpulse demo data/sample_shipments.csv
uv run portpulse news data/sample_shipments.csv   # Tavily news per route place (needs TAVILY_API_KEY)
uv run portpulse extract data/sample_shipments.csv   # news -> events with Nemotron (needs NEBIUS_API_KEY too)
uv run portpulse extract-image GIB weather_map.png --note "surface pressure map"   # image -> events
uv run portpulse eval    # score the extractor on 30 fictional test articles (eval/)
uv run portpulse calls   # how many Token Factory calls were made, tokens and cost
uv run portpulse score data/sample_shipments.csv --events data/sample_events.jsonl   # risk 0-100 per shipment, with sources
uv run portpulse run data/sample_shipments.csv --events data/sample_events.jsonl     # end to end: ranked risk + fixes + sources
uv run portpulse run data/sample_shipments.csv --live --shift-to-today   # same, from live news (needs NEBIUS_API_KEY + TAVILY_API_KEY); --shift-to-today moves the sample dates so ships sail tomorrow, --fresh forgets saved events
uv run pytest
```

## API

```bash
uv run portpulse load data/sample_shipments.csv --events data/sample_events.jsonl   # fictional demo events
uv run uvicorn portpulse.api:app --reload    # docs at http://127.0.0.1:8000/docs
curl -s http://127.0.0.1:8000/risks?level=high
```

- `POST /shipments`: add shipments (JSON list, same fields as the CSV).
- `POST /events`: add disruption events (normally saved by `portpulse extract`).
- `GET /risks`: every shipment's score, highest first, with reasons and source links (`min_score`, `level` filters). `GET /risks/{id}` for one.
- `GET /plans`: suggested fixes for every at-risk shipment, highest risk first (`min_score`, default 1). `GET /plans/{id}` for one. Rules text only (the API makes no model calls).

How a score is made (`src/portpulse/risk.py`): for each place on the route, hit = time overlap with the ship's window there (1.0 full, 0.6 a short touch, down to 0 for a miss of 2+ days) x severity/5. Several articles on one disruption count once; separate disruptions combine as 100 x (1 - product of (1 - hit)). Levels: 70+ high, 40+ medium, 1+ low.

How fixes are made (`src/portpulse/mitigate.py`), strongest hit first:
- Chokepoint on the route hit 0.5+: try a route around it, re-score it with the same events at the same speed, and offer it if risk drops 10+ points and the way is at most 2x as long. Example on the sample data: Shanghai -> Rotterdam via the Cape, risk 100 -> 24, about +13.5 days.
- Origin port: if the event starts after the cargo window opens, gate in 12 hours before it; otherwise plan a late departure.
- Other places: plan buffer days (strike or closure: days left + 1; weather or congestion: severity x 0.5; half for a near miss) and tell the consignee.
- Hits under 0.2: watch only.

## Try it
Hosted demo: MISSING

## License
MIT (see LICENSE). Required: OSI license file at repo root.

## Prior work
Inspired by my earlier Port Command Nexus app. No code reused. See WHATS_NEW_VS_PCN.md.
