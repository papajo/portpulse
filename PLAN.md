# PortPulse plan (from "PortPulse plan" whiteboard, Dec 18; checked against Devpost rules Dec 19)

## Hard facts (Devpost rules)
- Submission window: Dec 18, 2026 10:00am PT to Mar 11, 2027 12:00pm PT.
- Must call Nebius Token Factory and/or AI Cloud at runtime.
- Public repo + OSI license at root + README with setup.
- Public YouTube demo, under 3 min, audio explaining Nebius use.
- Working demo: hosted URL or clear local run steps.
- Description: features + which Nebius products and how.
- Judging: technical implementation, presentation/docs, impact, idea quality (equal weight).
- Prizes: Grand $20k / 2nd $15k / 3rd $10k. Bonus: NVIDIA $5k, Tavily $5k credits, Composio Pro + $4k credits.

## Plan changes vs the whiteboard
1. **One bonus prize max.** Rules: one overall prize + up to one bonus. Board targets Tavily + Composio + NVIDIA. **Chosen Dec 20: NVIDIA.** Tavily and Composio are still used, not aimed at.
2. **NVIDIA bonus = Nemotron 3.5 Super VL.** Board planned a fine-tuned classifier on AI Cloud. That alone may not qualify. Plan: Nemotron 3.5 Super VL is the event extractor (the runtime Token Factory call), and also reads images (weather/port maps) for the VL part.
   - On Token Factory: yes (nebius.com/models/nvidia/Nemotron-3.5-Super-VL, read Dec 20). $0.30 / $0.90 per 1M input/output tokens, 1M context, text + image + video in, JSON output and tool calling listed. API model id `nvidia/Nemotron-3.5-Super-VL` (Nebius Nemotron inference page code example, read Dec 21).
3. **Credits** are not a separate application: Builder Program signup, then Discord for extra.

## Stack (default, change if you prefer)
- Python 3.12, uv, FastAPI, Pydantic, SQLite.
- Dashboard: Next.js + MapLibre on Vercel.
- LLM: Nemotron 3.5 Super VL on Token Factory (OpenAI-compatible client, base URL `https://api.tokenfactory.nebius.com/v1/`, key in `NEBIUS_API_KEY`, model `nvidia/Nemotron-3.5-Super-VL`).

## Milestones (board)
- Dec 18-Jan 21: setup, credits, routes + Tavily signals, extraction + risk score.
- Jan 22: MVP pipeline end to end.
- Jan 22-Feb 18: dashboard + map, Composio, backtest.
- Feb 19: backtest done.
- Feb 19-Mar 10: optional GPU model, polish, video, submit.
- Mar 11, 12pm PT: deadline. Target submit Mar 9.
