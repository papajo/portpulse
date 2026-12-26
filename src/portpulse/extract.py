"""Event extractor: news articles and images -> structured disruption Events.

Nemotron 3.5 Super VL on Token Factory reads the text (or a weather / port
map image) and returns JSON. The JSON is checked with the Pydantic Event
model. If the reply is not valid JSON, or does not fit the model, the
extractor tells the model what was wrong and asks again (up to max_attempts).

The source URL is always set by this code, never by the model, so every event
keeps the link it really came from.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from pydantic import ValidationError

from .models import Event, EventType, Place, Signal
from .places import PLACES
from .tokenfactory import TokenFactory, TokenFactoryError

MAX_ARTICLE_CHARS = 6000

SEVERITY_SCALE = """\
1 = advisory or minor: little or no delay expected
2 = limited: delays under 1 day, or a small part of operations affected
3 = moderate: delays of 1-3 days, or a partial stoppage
4 = major: full stop of a port or chokepoint for days, or ships diverting
5 = severe: stoppage longer than a week, or attacks causing wide diversions"""


def event_schema(place_codes: Iterable[str] | None = None) -> dict:
    """JSON Schema the model must fill. source_url is left out on purpose."""
    codes = sorted(place_codes or PLACES)
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["events"],
        "properties": {
            "events": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["type", "place_code", "start", "end", "severity", "summary", "port_ops_impact"],
                    "properties": {
                        "type": {"type": "string", "enum": [t.value for t in EventType]},
                        "place_code": {"type": "string", "enum": codes},
                        "start": {"type": "string", "description": "ISO 8601 date or date-time, UTC"},
                        "end": {"type": ["string", "null"], "description": "ISO 8601, or null if unknown"},
                        "severity": {"type": "integer", "minimum": 1, "maximum": 5},
                        "summary": {"type": "string", "description": "25 words or fewer"},
                        "port_ops_impact": {"type": "boolean",
                                            "description": "true only if it delays ships, cargo or terminals at that place"},
                    },
                },
            }
        },
    }


SYSTEM_PROMPT = """\
You extract shipping disruption events for PortPulse, a cargo early-warning tool.
Read the input and return ONLY a JSON object: {{"events": [...]}}. No prose, no markdown.

Rules:
- Only include disruptions that are happening now or are planned/forecast with a date.
- Do NOT include: events that are over, history, opinion, rumors, talks with no action
  planned, or good news (new terminals, record volumes, fee discounts).
- Old news: if the article describes events more than 30 days before Today, skip them,
  even if it was published recently.
- port_ops_impact: true only if the disruption delays ships, cargo handling, terminals or
  the waterway at that place. false for road traffic, fishing or leisure boats, events
  inland that do not touch the port, or a problem at a different port that only mentions
  this place.
- place_code is where the disruption happens, not where a ship is going.
- place_code must be one of the codes listed. Match aliases (e.g. "Red Sea" or
  "Gulf of Aden" -> BAB, "Long Beach" -> USLAX). If no listed place is affected, skip it.
- One event per place per disruption. An article can give zero, one or several events.
- type is one of: weather, strike, congestion, closure, security, accident, other.
- start and end are ISO 8601 in UTC. If the start is not given, use the published date.
  If the end is not given, use null. end must not be before start.
- summary: 25 words or fewer, plain facts from the input.
- severity (integer):
{severity}

JSON Schema:
{schema}

If nothing qualifies, return {{"events": []}}."""


def place_list(codes: Iterable[str] | None = None) -> str:
    lines = []
    for code in sorted(codes or PLACES):
        p = PLACES[code]
        alias = f" (also: {', '.join(p.aliases)})" if p.aliases else ""
        lines.append(f"- {code}: {p.name}, {p.kind.value}{alias}")
    return "\n".join(lines)


def system_message(schema: dict) -> dict:
    return {
        "role": "system",
        "content": SYSTEM_PROMPT.format(severity=SEVERITY_SCALE, schema=json.dumps(schema)),
    }


def article_messages(signal: Signal, today: date, schema: dict) -> list[dict]:
    focus = PLACES.get(signal.place_code)
    text = signal.content[:MAX_ARTICLE_CHARS]
    user = (
        f"Today: {today.isoformat()}\n"
        f"Searched place: {signal.place_code}" + (f" ({focus.name})" if focus else "") + "\n"
        f"Published: {signal.published or 'unknown'}\n\n"
        f"Places you may use:\n{place_list()}\n\n"
        f"Article title: {signal.title}\n"
        f"Article text:\n{text}"
    )
    return [system_message(schema), {"role": "user", "content": user}]


def image_url_for(image: str | Path) -> str:
    """https URL is passed as is; a local file becomes a base64 data URL."""
    s = str(image)
    if s.startswith(("https://", "http://", "data:")):
        return s
    path = Path(image)
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    if not mime.startswith("image/"):
        raise ValueError(f"{path}: not an image file")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def image_messages(place: Place, image: str | Path, today: date, observed: str | None,
                   note: str, schema: dict) -> list[dict]:
    text = (
        f"Today: {today.isoformat()}\n"
        f"This image is for place {place.code} ({place.name}, lat {place.lat}, lon {place.lon}).\n"
        f"Image time: {observed or 'unknown'}\n"
        f"What it shows: {note or 'a weather or port map'}\n\n"
        f"Places you may use:\n{place_list()}\n\n"
        "Read the image. Report only disruptions it clearly shows near the listed places "
        "(for example a storm, high waves, ice or a queue of ships). Use the image time as start."
    )
    return [
        system_message(schema),
        {
            "role": "user",
            "content": [
                {"type": "text", "text": text},
                {"type": "image_url", "image_url": {"url": image_url_for(image)}},
            ],
        },
    ]


class ExtractionError(RuntimeError):
    pass


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def parse_events(text: str, source_url: str, allowed: set[str] | None = None) -> list[Event]:
    """Parse the model reply into Events. Raises ValueError with a short reason if it does not fit."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise ValueError(f"reply is not valid JSON ({e.msg} at char {e.pos})") from None
    if isinstance(data, list):  # tolerate a bare list
        data = {"events": data}
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        raise ValueError('reply must be an object with an "events" list')
    allowed = allowed or set(PLACES)
    events: list[Event] = []
    for i, raw in enumerate(data["events"]):
        if not isinstance(raw, dict):
            raise ValueError(f"events[{i}] is not an object")
        item = {k: v for k, v in raw.items() if k not in ("source_url", "port_ops_impact")}
        if raw.get("port_ops_impact") is False:  # not about ships, cargo or terminals: drop
            continue
        code = str(item.get("place_code", "")).upper()
        if code not in allowed:
            raise ValueError(f"events[{i}].place_code {code!r} is not one of the listed codes")
        item["place_code"] = code
        if isinstance(item.get("type"), str):
            item["type"] = item["type"].lower()
        try:
            ev = Event(**item, source_url=source_url)
        except ValidationError as e:
            err = e.errors()[0]
            where = ".".join(str(x) for x in err["loc"])
            raise ValueError(f"events[{i}].{where}: {err['msg']}") from None
        ev.start = _utc(ev.start)
        if ev.end is not None:
            ev.end = _utc(ev.end)
            if ev.end < ev.start:
                raise ValueError(f"events[{i}]: end is before start")
        events.append(ev)
    return events


def published_date(value: str | None) -> date | None:
    """Tavily gives RFC 2822 or ISO dates; None if missing or unreadable."""
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).date()
    except (TypeError, ValueError, IndexError):
        pass
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


class EventExtractor:
    def __init__(self, client: TokenFactory, today: date | None = None, max_attempts: int = 3,
                 max_age_days: int = 14):
        self.client = client
        self.today = today or date.today()
        self.max_attempts = max_attempts
        self.max_age_days = max_age_days  # skip articles, and events, older than this
        self.skipped_old = 0
        self.schema = event_schema()
        self.retries = 0  # extra attempts caused by bad replies

    def _run(self, messages: list[dict], source_url: str, purpose: str, meta: dict) -> list[Event]:
        last_err = ""
        for attempt in range(1, self.max_attempts + 1):
            reply = self.client.chat(
                messages, schema=self.schema, name="disruption_events", purpose=purpose,
                meta={**meta, "attempt": attempt},
            )
            try:
                return parse_events(reply, source_url)
            except ValueError as e:
                last_err = str(e)
                if attempt == self.max_attempts:
                    break
                self.retries += 1
                messages = messages + [
                    {"role": "assistant", "content": reply[:4000]},
                    {"role": "user", "content": f"That reply was not valid: {last_err}. "
                                                'Reply again with ONLY the JSON object {"events": [...]} '
                                                "that follows the schema."},
                ]
        raise ExtractionError(f"no valid JSON after {self.max_attempts} tries: {last_err}")

    def from_signal(self, signal: Signal) -> list[Event]:
        msgs = article_messages(signal, self.today, self.schema)
        meta = {"place_code": signal.place_code, "source_url": signal.url}
        return self._run(msgs, signal.url, "extract_article", meta)

    def from_image(self, place: Place, image: str | Path, source_url: str,
                   observed: str | None = None, note: str = "") -> list[Event]:
        """One image signal per place, e.g. a weather map, into events."""
        msgs = image_messages(place, image, self.today, observed, note, self.schema)
        meta = {"place_code": place.code, "source_url": source_url}
        return self._run(msgs, source_url, "extract_image", meta)

    def from_signals(self, signals: dict[str, list[Signal]]) -> tuple[list[Event], list[str]]:
        """Run over {place_code: [signals]}. Returns (events, errors); one bad article doesn't stop the run."""
        if not self.client.api_key:
            raise TokenFactoryError("NEBIUS_API_KEY is not set (add it to .env)")
        events: list[Event] = []
        errors: list[str] = []
        seen_urls: set[str] = set()
        queue = [sig for items in signals.values() for sig in items]
        for sig in queue:
            if sig.url in seen_urls:  # same article found for two places: read it once
                continue
            seen_urls.add(sig.url)
            cutoff = self.today - timedelta(days=self.max_age_days)
            pub = published_date(sig.published)
            if pub is not None and pub < cutoff:  # old article: no model call
                self.skipped_old += 1
                continue
            try:
                for ev in self.from_signal(sig):
                    last = (ev.end or ev.start).date()
                    if last < cutoff:  # the event itself is old news
                        self.skipped_old += 1
                        continue
                    events.append(ev)
            except (ExtractionError, TokenFactoryError) as e:
                errors.append(f"{sig.place_code} {sig.url}: {e}")
                if isinstance(e, TokenFactoryError) and e.status in (401, 403):
                    errors.append("stopped: Token Factory refused the key")
                    break  # bad key: stop instead of failing every article
        return events, errors
