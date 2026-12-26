"""Plain-language explanation of a MitigationPlan.

The model (Nemotron 3.5 Super VL on Token Factory) only rewrites facts that
code already worked out: score, reasons, suggestions. It does not pick the
fixes, change numbers or add links; links stay in the plan's source list.
With no API key, or if the reply is unusable, a rules-written text is used.
"""

from __future__ import annotations

import json
import re

from .models import MitigationPlan, SuggestionKind
from .tokenfactory import TokenFactory, TokenFactoryError

MAX_CHARS = 700
_URL = re.compile(r"https?://\S+")

SYSTEM = (
    "You explain shipping risk to a logistics planner in plain, simple English. "
    "Use ONLY the facts in the JSON you are given. Do not add numbers, dates, places or links that are "
    "not in it. Write 2 or 3 short sentences: why the shipment is at risk, then the best fix and what it "
    "costs (days). If a fix has no extra_days, or extra_days is 0, do not mention days for it. "
    "Plain text only, no lists, no markdown, no URLs."
)


def _low(text: str) -> str:
    return text[:1].lower() + text[1:]


def rules_explanation(p: MitigationPlan) -> str:
    if not p.suggestions:
        return f"{p.shipment_id}: no disruption found on its route ({p.score}/100). No action needed."
    first = p.reasons[0].split(":")[0] if p.reasons else "a disruption on the route"
    best = p.suggestions[0]
    text = f"{p.shipment_id} is {p.level.value} risk ({p.score}/100) mainly because of {first}. "
    if best.kind == SuggestionKind.REROUTE:
        text += (f"Best fix: {_low(best.title)}, which lowers risk to {best.new_score}/100 "
                 f"for about {best.extra_days:+.1f} days.")
    elif best.kind == SuggestionKind.MONITOR:
        text += "The effect is small for now; keep watching it."
    else:
        text += f"Best fix: {_low(best.title)}."
    return text


def facts(p: MitigationPlan) -> dict:
    """What the model is allowed to know. No source URLs (the code keeps those)."""
    return {
        "shipment": p.shipment_id,
        "risk_score": p.score,
        "risk_level": p.level.value,
        "route": p.route,
        "reasons": p.reasons,
        "suggested_fixes": [
            {k: v for k, v in {
                "kind": s.kind.value, "title": s.title, "detail": s.detail, "extra_days": s.extra_days or None,
                "risk_after": s.new_score,
            }.items() if v is not None}
            for s in p.suggestions
        ],
    }


def clean(text: str) -> str:
    text = _URL.sub("", text or "")
    text = re.sub(r"[*_#`>]+", "", text)  # drop markdown marks
    text = " ".join(text.split())
    if len(text) > MAX_CHARS:
        cut = text[:MAX_CHARS]
        text = cut[: cut.rfind(". ") + 1] or cut
    return text.strip()


class Explainer:
    def __init__(self, client: TokenFactory | None):
        self.client = client
        self.errors: list[str] = []

    def explain(self, p: MitigationPlan) -> MitigationPlan:
        """Fill p.explanation from the model when possible; keep the rules text otherwise."""
        if not p.suggestions or self.client is None or not self.client.api_key:
            return p
        messages = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": json.dumps(facts(p), default=str)},
        ]
        try:
            reply = self.client.chat(messages, purpose="explain_plan", meta={"shipment_id": p.shipment_id},
                                     temperature=0.2, max_tokens=300)
        except TokenFactoryError as e:
            self.errors.append(f"{p.shipment_id}: {e}")
            if e.status in (401, 403):  # bad key: stop asking for the rest
                self.errors.append("stopped: Token Factory refused the key")
                self.client = None
            return p
        text = clean(reply)
        if len(text) < 20:
            self.errors.append(f"{p.shipment_id}: empty explanation, kept the rules text")
            return p
        p.explanation, p.explanation_source = text, "model"
        return p
