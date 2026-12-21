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
5. **Mitigation Agent**: suggests reroute, buffer or early gate-in; sends via Composio (Slack, Gmail, Sheets, Calendar).

## Nebius products used
- **Token Factory**: runtime inference call for event extraction (required by rules), using NVIDIA Nemotron 3.5 Super VL (text + images). Code: `src/portpulse/tokenfactory.py` (OpenAI-compatible `/v1/chat/completions`, JSON schema output) and `src/portpulse/extract.py` (prompt, validation, retry on bad JSON, image input). Every call is logged to `.cache/tokenfactory_calls.jsonl` (time, model, status, tokens; never the key or text); `portpulse calls` prints the totals.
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
uv run pytest
# coming in week 3: uv run uvicorn portpulse.api:app --reload
```

## Try it
Hosted demo: MISSING

## License
MIT (see LICENSE). Required: OSI license file at repo root.

## Prior work
Inspired by my earlier Port Command Nexus app. No code reused. See WHATS_NEW_VS_PCN.md.
