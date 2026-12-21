"""Eval set for the event extractor.

eval/articles.jsonl holds 30 hand-written, fictional articles. Each has the
events a careful reader would pull out ("expected"). Seven expect no event at
all (good news, history, talks with no action, a strike that is over).

Matching is by (place_code, type). A predicted event matches an expected one if
the place is the same and the type is the expected type or one of its
"also_ok" types. For matched pairs we also check severity (within 1) and start
date (within 2 days).
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from .models import Event, EventType, Signal

DEFAULT_SET = Path("eval/articles.jsonl")


class Expected(BaseModel):
    type: EventType
    place_code: str
    start: date
    severity: int = Field(ge=1, le=5)
    also_ok: list[EventType] = Field(default_factory=list)


class Article(BaseModel):
    id: str
    place_code: str  # the place the news search was for
    published: str
    title: str
    url: str
    content: str
    expected: list[Expected]
    note: str = ""

    def signal(self) -> Signal:
        return Signal(place_code=self.place_code, query="eval", title=self.title, url=self.url,
                      content=self.content, published=self.published, source="eval")


def load_set(path: str | Path = DEFAULT_SET) -> list[Article]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [Article.model_validate_json(line) for line in lines if line.strip()]


def _start_date(ev: Event) -> date:
    return ev.start.date() if isinstance(ev.start, datetime) else ev.start


def match(expected: list[Expected], predicted: list[Event]) -> list[tuple[Expected, Event]]:
    pairs = []
    free = list(predicted)
    for exp in expected:
        ok_types = {exp.type, *exp.also_ok}
        for ev in free:
            if ev.place_code == exp.place_code and ev.type in ok_types:
                pairs.append((exp, ev))
                free.remove(ev)
                break
    return pairs


def score(articles: list[Article], predictions: dict[str, list[Event]]) -> dict:
    tp = fp = fn = 0
    sev_ok = date_ok = 0
    neg_total = neg_ok = 0
    per_article = []
    for art in articles:
        pred = predictions.get(art.id, [])
        pairs = match(art.expected, pred)
        a_tp = len(pairs)
        a_fp = len(pred) - a_tp
        a_fn = len(art.expected) - a_tp
        tp, fp, fn = tp + a_tp, fp + a_fp, fn + a_fn
        for exp, ev in pairs:
            sev_ok += abs(ev.severity - exp.severity) <= 1
            date_ok += abs((_start_date(ev) - exp.start).days) <= 2
        if not art.expected:
            neg_total += 1
            neg_ok += not pred
        per_article.append({"id": art.id, "tp": a_tp, "fp": a_fp, "fn": a_fn})
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "articles": len(articles),
        "expected_events": tp + fn,
        "predicted_events": tp + fp,
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(f1, 3),
        "severity_within_1": round(sev_ok / tp, 3) if tp else None,
        "start_within_2_days": round(date_ok / tp, 3) if tp else None,
        "no_event_articles_correct": f"{neg_ok}/{neg_total}",
        "per_article": per_article,
    }


def save_predictions(path: str | Path, predictions: dict[str, list[Event]]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for aid, evs in predictions.items():
            f.write(json.dumps({"id": aid, "events": [e.model_dump(mode="json") for e in evs]}) + "\n")


def load_predictions(path: str | Path) -> dict[str, list[Event]]:
    out: dict[str, list[Event]] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            out[row["id"]] = [Event(**e) for e in row["events"]]
    return out
