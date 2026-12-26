"""Mitigation agent v0: rule-based fixes for risky shipments.

Deterministic code, no LLM (the LLM only explains the result, see explain.py).
Input is a shipment, its RiskScore and the same events the scorer used.

Rules, per risk hit (strongest first):

- Transit chokepoint, hit >= REROUTE_MIN_HIT: try a route that avoids every
  such chokepoint. The new route is re-scored with the same events and keeps
  the ship's average speed, so the fix shows both sides: risk before/after and
  the extra days. Offered only if it lowers the score by REROUTE_MIN_CUT+
  and is at most REROUTE_MAX_STRETCH times as long.
- Origin port: if the event starts after the cargo window opens, get the cargo
  to the terminal early (early gate-in); otherwise plan for a late departure.
- Any other place (destination, transit port, chokepoint with no better route):
  plan a buffer of estimated delay days and warn the people waiting.
- Hits under MONITOR_MAX_HIT only get "monitor": watch, no action yet.

Every suggestion keeps the source links of the hits behind it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .explain import rules_explanation
from .models import (
    Event, EventType, LegRole, MitigationPlan, PlaceKind, RiskHit, RiskScore, Shipment, Suggestion,
    SuggestionKind,
)
from .places import get_place
from .risk import MIN_OVERLAP_FACTOR, score_legs
from .routes import NoRouteError, expand

REROUTE_MIN_HIT = 0.5  # chokepoint hit this strong or more: look for a way around
REROUTE_MIN_CUT = 10  # a reroute must take at least this many points off the score
REROUTE_MAX_STRETCH = 2.0  # skip a way around that is more than this many times as long
MONITOR_MAX_HIT = 0.2  # hits under this only get "monitor"
DAYS_PER_SEVERITY = 0.5  # weather/congestion/security delay guess: severity x this
BACKLOG_DAYS = 1.0  # extra day after a strike or closure ends, to clear the queue
EARLY_GATE_IN_LEAD = timedelta(hours=12)  # be at the terminal this long before the event starts


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _days(td: timedelta) -> float:
    return round(td.total_seconds() / 86400, 1)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def estimate_delay_days(hit: RiskHit) -> float:
    """Rough days of delay a hit could cause. Simple on purpose; shown to the user as an estimate."""
    if hit.event_type in (EventType.STRIKE, EventType.CLOSURE):
        start = max(_utc(hit.window_start), _utc(hit.event_start))
        days = max(0.0, (_utc(hit.event_end) - start).total_seconds() / 86400) + BACKLOG_DAYS
    else:
        days = hit.severity * DAYS_PER_SEVERITY
    if hit.time_factor < MIN_OVERLAP_FACTOR:  # near miss: half
        days /= 2
    return round(max(0.5, days), 1)


def reroute(shipment: Shipment, score: RiskScore, events: list[Event]) -> Suggestion | None:
    """Route around strongly hit transit chokepoints, if that lowers the risk enough."""
    hits = [h for h in score.hits
            if h.role == LegRole.TRANSIT and h.value >= REROUTE_MIN_HIT
            and get_place(h.place_code).kind == PlaceKind.CHOKEPOINT]
    if not hits:
        return None
    avoid = list(dict.fromkeys([*shipment.avoid, *(h.place_code for h in hits)]))
    old_legs = expand(shipment)
    try:
        trial = shipment.model_copy(update={"avoid": avoid})
        new_legs = expand(trial)
    except NoRouteError:
        return None
    old_nm, new_nm = old_legs[-1].nm_from_origin, new_legs[-1].nm_from_origin
    if new_nm > old_nm * REROUTE_MAX_STRETCH:  # e.g. Houston -> LA around the world
        return None
    voyage = shipment.eta - shipment.departure
    new_eta = shipment.departure + voyage * (new_nm / old_nm)  # same average speed
    moved = shipment.model_copy(update={"avoid": avoid, "eta": new_eta})
    new_score = score_legs(shipment.id, expand(moved), events)
    cut = score.score - new_score.score
    if cut < REROUTE_MIN_CUT:
        return None
    names = ", ".join(get_place(c).name for c in dict.fromkeys(h.place_code for h in hits))
    extra = _days(new_eta - shipment.eta)
    via = " > ".join(new_score.route)
    return Suggestion(
        kind=SuggestionKind.REROUTE,
        title=f"Reroute around {names}",
        detail=(f"Sail {via} ({new_nm:,.0f} nm vs {old_nm:,.0f} nm). Risk {score.score} -> {new_score.score}; "
                f"about {extra:+.1f} days at the same speed (new ETA {new_eta:%b %d})."),
        place_codes=[h.place_code for h in hits],
        extra_days=extra,
        new_route=new_score.route,
        new_eta=new_eta,
        new_score=new_score.score,
        risk_cut=cut,
        source_urls=list(dict.fromkeys(u for h in hits for u in h.source_urls)),
    )


def _what(hits: list[RiskHit]) -> str:
    kinds = list(dict.fromkeys(h.event_type.value for h in hits))
    joined = kinds[0] if len(kinds) == 1 else ", ".join(kinds[:-1]) + " and " + kinds[-1]
    return f"{joined} at {hits[0].place_name}"


def _for_hits(hits: list[RiskHit], now: datetime) -> Suggestion:
    """One fix for all hits at the same place and route role (strongest first)."""
    hit = hits[0]
    urls = list(dict.fromkeys(u for h in hits for u in h.source_urls))
    what = _what(hits)
    verb = "is" if len({h.event_type for h in hits}) == 1 else "are"
    if hit.value < MONITOR_MAX_HIT:
        ws = _utc(hit.window_start)
        when = "today" if ws <= now else f"before {ws:%b %d}"
        return Suggestion(
            kind=SuggestionKind.MONITOR, title=f"Watch {what}",
            detail=f"Small effect on this shipment for now (hit {hit.value:.2f}). Re-check {when}.",
            place_codes=[hit.place_code], source_urls=urls,
        )
    if hit.role == LegRole.ORIGIN:
        ev_start = min(_utc(h.event_start) for h in hits)
        gate_by = ev_start - EARLY_GATE_IN_LEAD
        if ev_start > _utc(hit.window_start) and gate_by > now:
            return Suggestion(
                kind=SuggestionKind.EARLY_GATE_IN, title=f"Gate in early at {hit.place_name}",
                detail=f"{_cap(what)} starts {ev_start:%b %d %H:%M} UTC. Get the cargo to the terminal "
                       f"by {gate_by:%b %d %H:%M} UTC so it can load before it.",
                place_codes=[hit.place_code], source_urls=urls,
            )
        days = max(estimate_delay_days(h) for h in hits)
        return Suggestion(
            kind=SuggestionKind.BUFFER, title=f"Expect a late departure from {hit.place_name}",
            detail=f"{_cap(what)} {verb} on around the cargo's time at the terminal. Plan about {days:g} extra "
                   f"day(s) before sailing and tell the consignee.",
            place_codes=[hit.place_code], extra_days=days, source_urls=urls,
        )
    days = max(estimate_delay_days(h) for h in hits)
    who = "the consignee and book trucks/rail for the later date" if hit.role == LegRole.DESTINATION \
        else "the consignee"
    near = any(h.time_factor >= MIN_OVERLAP_FACTOR for h in hits)
    return Suggestion(
        kind=SuggestionKind.BUFFER, title=f"Add {days:g} day(s) of buffer for {hit.place_name}",
        detail=f"{_cap(what)} {'overlaps' if near else 'falls close to'} the ship's {hit.role.value} window "
               f"{hit.window_start:%b %d}-{hit.window_end:%b %d}. Plan about {days:g} extra day(s) and tell {who}.",
        place_codes=[hit.place_code], extra_days=days, source_urls=urls,
    )


def suggest(shipment: Shipment, score: RiskScore, events: list[Event],
            now: datetime | None = None) -> list[Suggestion]:
    """Rule-based fixes, most useful first. Empty when there is no risk.

    Hits at the same place and route role become one fix (e.g. congestion and weather at Shanghai).
    Dates already past (gate-in times, re-check dates) are not suggested.
    """
    if not score.hits:
        return []
    now = _utc(now) if now else datetime.now(timezone.utc)
    out: list[Suggestion] = []
    rr = reroute(shipment, score, events)
    covered = set(rr.place_codes) if rr else set()
    if rr:
        out.append(rr)
    groups: dict[tuple, list[RiskHit]] = {}
    for hit in score.hits:  # already strongest first
        if hit.place_code in covered:
            continue
        groups.setdefault((hit.place_code, hit.role), []).append(hit)
    for hits in groups.values():
        strong = [h for h in hits if h.value >= MONITOR_MAX_HIT]
        weak = [h for h in hits if h.value < MONITOR_MAX_HIT]
        if strong:
            out.append(_for_hits(strong, now))
        if weak and not strong:
            out.append(_for_hits(weak, now))
    order = {SuggestionKind.REROUTE: 0, SuggestionKind.EARLY_GATE_IN: 1, SuggestionKind.BUFFER: 2,
             SuggestionKind.MONITOR: 3}
    out.sort(key=lambda s: order[s.kind])  # stable: hit strength order kept inside a kind
    return out


def plan(shipment: Shipment, score: RiskScore, events: list[Event],
         now: datetime | None = None) -> MitigationPlan:
    """Score + suggestions + a rules-written explanation (explain.py can swap in the model's)."""
    sugg = suggest(shipment, score, events, now)
    p = MitigationPlan(
        shipment_id=shipment.id, score=score.score, level=score.level, route=score.route,
        reasons=score.reasons, suggestions=sugg,
        source_urls=list(dict.fromkeys([*score.source_urls, *(u for s in sugg for u in s.source_urls)])),
    )
    p.explanation = rules_explanation(p)
    return p
