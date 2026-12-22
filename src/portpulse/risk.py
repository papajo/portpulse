"""Risk scorer: shipment route windows x disruption events -> 0-100 score.

Deterministic code, no LLM. For each place on a shipment's route:

    hit = place match x time factor x severity factor

- place match: the event's place_code is the leg's place (1 or 0).
- time factor: 1.0 when the event fully covers the ship's time window there,
  down to MIN_OVERLAP_FACTOR for a short touch. Inside NEAR_MISS of the window
  it falls from NEAR_MISS_FACTOR to 0 (tight schedules still feel it).
  An event with no end date is taken to last OPEN_END_DURATION.
- severity factor: severity / 5.

Several articles about the same disruption (same place and event type) count
once: the strongest one sets the hit, all their links are kept. Different
disruptions add up with a noisy-OR: score = 100 x (1 - prod(1 - hit)).

Every score keeps the source URLs of the events behind it.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from .models import Event, RiskHit, RiskLevel, RiskScore, RouteLeg, Shipment
from .routes import NoRouteError, expand

OPEN_END_DURATION = timedelta(days=3)
NEAR_MISS = timedelta(days=2)
NEAR_MISS_FACTOR = 0.5
MIN_OVERLAP_FACTOR = 0.6

# score -> level
LEVELS = ((70, RiskLevel.HIGH), (40, RiskLevel.MEDIUM), (1, RiskLevel.LOW))


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def event_span(ev: Event) -> tuple[datetime, datetime]:
    start = _utc(ev.start)
    end = _utc(ev.end) if ev.end else start + OPEN_END_DURATION
    return start, max(start, end)


def time_factor(win_start: datetime, win_end: datetime, ev_start: datetime, ev_end: datetime) -> float:
    """How much the event's time span touches the ship's window at a place (0-1)."""
    ws, we, es, ee = map(_utc, (win_start, win_end, ev_start, ev_end))
    overlap = min(we, ee) - max(ws, es)
    window = we - ws
    if overlap >= timedelta(0):
        if window <= timedelta(0):
            return 1.0
        covered = overlap / window
        return MIN_OVERLAP_FACTOR + (1 - MIN_OVERLAP_FACTOR) * min(1.0, covered)
    gap = max(ws - ee, es - we)
    if gap >= NEAR_MISS:
        return 0.0
    return NEAR_MISS_FACTOR * (1 - gap / NEAR_MISS)


def level_for(score: int) -> RiskLevel:
    for floor, lvl in LEVELS:
        if score >= floor:
            return lvl
    return RiskLevel.NONE


def leg_hits(leg: RouteLeg, events: Iterable[Event]) -> list[RiskHit]:
    """One hit per (event type) at this leg's place; strongest article wins, all links kept."""
    best: dict[str, RiskHit] = {}
    for ev in events:
        if ev.place_code.upper() != leg.place.code:
            continue
        es, ee = event_span(ev)
        tf = time_factor(leg.window_start, leg.window_end, es, ee)
        if tf <= 0:
            continue
        value = round(tf * ev.severity / 5, 4)
        key = ev.type.value
        prev = best.get(key)
        urls = ([] if prev is None else prev.source_urls) + [ev.source_url]
        urls = list(dict.fromkeys(urls))
        if prev is None or value > prev.value:
            best[key] = RiskHit(
                place_code=leg.place.code, place_name=leg.place.name, role=leg.role, event_type=ev.type,
                severity=ev.severity, time_factor=round(tf, 4), value=value, summary=ev.summary,
                event_start=es, event_end=ee, window_start=leg.window_start, window_end=leg.window_end,
                source_urls=urls,
            )
        else:
            prev.source_urls = urls
    return list(best.values())


def _reason(h: RiskHit) -> str:
    when = "during" if h.time_factor >= MIN_OVERLAP_FACTOR else "near"
    return (f"{h.event_type.value} at {h.place_name} (severity {h.severity}/5) {when} the ship's "
            f"{h.role.value} window {h.window_start:%b %d}-{h.window_end:%b %d}: {h.summary}")


def score_legs(shipment_id: str, legs: list[RouteLeg], events: list[Event]) -> RiskScore:
    hits = [h for leg in legs for h in leg_hits(leg, events)]
    hits.sort(key=lambda h: h.value, reverse=True)
    keep = 1.0
    for h in hits:
        keep *= 1 - h.value
    score = round(100 * (1 - keep))
    return RiskScore(
        shipment_id=shipment_id,
        score=score,
        level=level_for(score),
        reasons=[_reason(h) for h in hits],
        source_urls=list(dict.fromkeys(u for h in hits for u in h.source_urls)),
        hits=hits,
        route=[leg.place.code for leg in legs],
    )


def score_shipment(shipment: Shipment, events: list[Event]) -> RiskScore:
    return score_legs(shipment.id, expand(shipment), events)


def score_all(shipments: Iterable[Shipment], events: Iterable[Event]) -> tuple[list[RiskScore], list[str]]:
    """Score every shipment, highest risk first. Returns (scores, errors)."""
    events = list(events)
    scores: list[RiskScore] = []
    errors: list[str] = []
    for s in shipments:
        try:
            scores.append(score_shipment(s, events))
        except NoRouteError as e:
            errors.append(f"{s.id}: {e}")
    scores.sort(key=lambda r: (-r.score, r.shipment_id))
    return scores, errors
