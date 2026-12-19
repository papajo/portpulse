# CLAUDE.md: PortPulse

## Stack
Python 3.12, uv, FastAPI, Pydantic, SQLite. Dashboard: Next.js + MapLibre (web/). LLM: Nebius Token Factory. Search: Tavily. Actions: Composio.

## Commands
- `uv sync`: install
- `uv run pytest`: tests
- `uv run portpulse demo data/sample_shipments.csv`: pipeline on sample data
- `uv run uvicorn portpulse.api:app --reload`: API
- `cd web && npm run dev`: dashboard

## Conventions
- Risk scoring is deterministic code; LLM only extracts events.
- Every score keeps its source URLs.
- Keys only in .env; never commit it.
- No code copied from Port Command Nexus.
- Hackathon rules: Token Factory call at runtime; MIT LICENSE at root; demo video < 3 min.
