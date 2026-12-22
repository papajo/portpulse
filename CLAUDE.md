# CLAUDE.md: PortPulse

## Stack
Python 3.12, uv, FastAPI, Pydantic, SQLite. Dashboard: Next.js + MapLibre (web/). LLM: NVIDIA Nemotron 3.5 Super VL on Nebius Token Factory (model `nvidia/Nemotron-3.5-Super-VL`, base URL `https://api.tokenfactory.nebius.com/v1/`). Search: Tavily. Actions: Composio.

## Commands
- `uv sync`: install
- `uv run pytest`: tests
- `uv run portpulse demo data/sample_shipments.csv`: route legs + time windows
- `uv run portpulse news data/sample_shipments.csv`: Tavily news per route place (cached in .cache/portpulse.db)
- `uv run portpulse extract data/sample_shipments.csv`: news -> events (Nemotron on Token Factory)
- `uv run portpulse extract-image <PLACE> <image>`: image (weather/port map) -> events
- `uv run portpulse eval`: score extractor on eval/articles.jsonl (`--predictions` re-scores with no calls)
- `uv run portpulse calls`: Token Factory call log summary
- `uv run portpulse score data/sample_shipments.csv --events data/sample_events.jsonl`: risk 0-100 per shipment with sources (no API calls; without --events uses events saved by `extract`)
- `uv run portpulse load data/sample_shipments.csv --events data/sample_events.jsonl`: put shipments/events in the API database
- `uv run uvicorn portpulse.api:app --reload`: API (docs at /docs); POST /shipments, POST /events, GET /risks, GET /risks/{id}
- `cd web && npm run dev`: dashboard

## Conventions
- Risk scoring is deterministic code; LLM only extracts events.
- Scoring rules and constants live in risk.py (OPEN_END_DURATION, NEAR_MISS, MIN_OVERLAP_FACTOR, levels); change them there and in tests/test_risk.py together.
- Shipments and events are stored in SQLite (`store.py`, default `.cache/portpulse.db`, override with `PORTPULSE_DB`); the API scores on request and makes no LLM or Tavily calls.
- `data/sample_events.jsonl` is fictional (example.com links), for demos and tests only.
- Every score keeps its source URLs. The extractor sets source_url in code; the model never does.
- Every Token Factory call goes through TokenFactory.chat, which logs it. Tests use fake transports only.
- Keys only in .env; never commit it.
- No code copied from Port Command Nexus.
- Hackathon rules: Token Factory call at runtime; MIT LICENSE at root; demo video < 3 min.
- Sea graph distances in places.py are approximate nautical miles, not navigation data.
