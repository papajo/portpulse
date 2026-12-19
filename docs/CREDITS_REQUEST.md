# Nebius credits: DRAFT (not submitted)

How credits work (Devpost rules, read Dec 19, 2026):
- Step 1: join the free Nebius Builder Program (dev.nebius.com/builders). New members get $25 Token Factory + $25 AI Cloud credit (Builder page also lists $25 Tavily, $50 Toloka). Approval up to 2 business days.
- Step 2: ask for more in the Nebius Discord (channel name not confirmed). Granted at Nebius's discretion.
- Credits must be applied to the Nebius account before Mar 11, 2027, 12:00pm PT.
- Form fields could not be read (page needs JavaScript). It asks "what you're building" + email verification.

## A. Builder Program form: "What are you building?"

PortPulse is a shipping-disruption early-warning agent for the Nebius AI Builder Hackathon. For each shipment (ports, ETA, cargo), it expands the route into ports, chokepoints and time windows, pulls news and weather for each place and window (Tavily), extracts structured disruption events with an LLM on Nebius Token Factory, scores overlap risk 0-100 with cited sources, and proposes fixes (reroute, buffer, early gate-in) pushed to Slack/Sheets/Calendar via Composio. Token Factory is called at runtime for event extraction; Nebius AI Cloud is for an optional GPU-hosted classifier.

## B. Discord message: additional credits (send after approval)

Hi Nebius team, I'm entering the AI Builder Hackathon with PortPulse, a shipping-disruption early-warning agent. It calls Token Factory at runtime to turn news and weather into structured port and chokepoint events, then scores risk per shipment. The starter credits cover development; I'd like to ask for additional Token Factory and AI Cloud credits for a 90-day backtest over historical disruptions and an optional GPU-hosted classifier. Repo: https://github.com/papajo/portpulse. Thanks!
Jopa

Open: credit amount to ask for (MISSING: Token Factory pricing not checked yet).
