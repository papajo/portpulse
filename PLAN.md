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
1. **One bonus prize max.** Rules: one overall prize + up to one bonus. Board targets Tavily + Composio + NVIDIA. Pick one primary bonus; still use the others.
2. **NVIDIA bonus = Nemotron 3.5 Super VL.** Board planned a fine-tuned classifier on AI Cloud. That alone may not qualify. To aim for NVIDIA, use Nemotron 3.5 Super VL meaningfully (e.g. event extraction, or reading weather/port maps). Availability on Token Factory: not confirmed.
3. **Credits** are not a separate application: Builder Program signup, then Discord for extra.

## Stack (default, change if you prefer)
- Python 3.12, uv, FastAPI, Pydantic, SQLite.
- Dashboard: Next.js + MapLibre on Vercel.
- LLM: Token Factory (OpenAI-compatible client; base URL: confirm in docs).

## Milestones (board)
- Dec 18-Jan 21: setup, credits, routes + Tavily signals, extraction + risk score.
- Jan 22: MVP pipeline end to end.
- Jan 22-Feb 18: dashboard + map, Composio, backtest.
- Feb 19: backtest done.
- Feb 19-Mar 10: optional GPU model, polish, video, submit.
- Mar 11, 12pm PT: deadline. Target submit Mar 9.
