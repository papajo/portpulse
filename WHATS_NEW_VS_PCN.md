# PortPulse vs Port Command Nexus (for the "significantly updated" rule)

Rule (Devpost): a project that existed before Dec 18, 2026, 10am PT must be significantly updated, and the entry must explain how.

Port Command Nexus (papajo/rork-port-command-hub-clone, last commit May 6, 2026), checked Dec 19:
- Expo / React Native app built in Rork. Tabs: dashboard, vessels, resources, simulation.
- One port's state from a seeded snapshot (lib/portData.ts) cached in SQLite; optional live endpoint env var, simulated "live" ticks.
- No AI, no news or weather ingestion, no multi-port routes, no risk scoring.

PortPulse (new repo, all code written after Dec 18, 2026, 10am PT):
- New problem: shipment-level disruption risk across a whole route, not one terminal's operations.
- New pipeline: route expander, Tavily signal agent, Token Factory event extractor, risk scorer, mitigation agent, Composio actions.
- New backend and data model (shipments, route legs, events, scores with sources).
- New dashboard: risk map + ranked shipments.

Recommendation: reuse NO code from Port Command Nexus. Then the entry is plainly new and needs only one line: "Inspired by my earlier Port Command Nexus UI; no code reused." If any UI piece is reused (e.g. color tokens), list the file and what changed.
