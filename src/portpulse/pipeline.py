"""End-to-end run: shipments + events -> ranked plans (score, fixes, explanation, sources).

Events come from a file (offline demo) or from the live news + extract steps
(see cli.py `run`). Scoring and fixes are deterministic; the only model call
here is the optional explanation per risky shipment.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from .explain import Explainer
from .mitigate import plan
from .models import Event, MitigationPlan, Shipment
from .risk import score_all


@dataclass
class RunResult:
    plans: list[MitigationPlan] = field(default_factory=list)  # highest risk first
    quiet: list[str] = field(default_factory=list)  # shipment ids under min_score
    errors: list[str] = field(default_factory=list)  # shipments with no route, explanation problems


def run(shipments: Iterable[Shipment], events: Iterable[Event], explainer: Explainer | None = None,
        min_score: int = 1) -> RunResult:
    """Plans for every shipment scoring min_score+, highest risk first."""
    shipments = list(shipments)
    events = list(events)
    by_id = {s.id: s for s in shipments}
    scores, errors = score_all(shipments, events)
    plans, quiet = [], []
    for r in scores:
        if r.score < min_score:
            quiet.append(r.shipment_id)
            continue
        p = plan(by_id[r.shipment_id], r, events)
        if explainer is not None:
            p = explainer.explain(p)
        plans.append(p)
    if explainer is not None:
        errors.extend(explainer.errors)
    return RunResult(plans=plans, quiet=quiet, errors=errors)
