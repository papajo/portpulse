"""Core data model. Risk scoring stays deterministic; the LLM only fills Event."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, model_validator


class PlaceKind(str, Enum):
    PORT = "port"
    CHOKEPOINT = "chokepoint"


class Place(BaseModel):
    code: str  # UN/LOCODE for ports, short name for chokepoints
    name: str
    kind: PlaceKind
    lat: float
    lon: float
    aliases: list[str] = Field(default_factory=list)  # extra search / match terms


class Shipment(BaseModel):
    id: str
    origin: str  # place code
    destination: str  # place code
    departure: datetime
    eta: datetime
    cargo: str = ""
    avoid: list[str] = Field(default_factory=list)  # place codes to route around

    @model_validator(mode="after")
    def _eta_after_departure(self) -> "Shipment":
        if self.eta <= self.departure:
            raise ValueError(f"shipment {self.id}: eta must be after departure")
        if self.origin == self.destination:
            raise ValueError(f"shipment {self.id}: origin and destination are the same")
        return self


class LegRole(str, Enum):
    ORIGIN = "origin"
    TRANSIT = "transit"  # passes through or near; not always a port call
    DESTINATION = "destination"


class RouteLeg(BaseModel):
    """One place on a shipment's route and when the ship is expected there."""

    shipment_id: str
    seq: int
    role: LegRole
    place: Place
    nm_from_origin: float
    window_start: datetime
    window_end: datetime


class Signal(BaseModel):
    """A raw news item found for a place (Tavily result)."""

    place_code: str
    query: str
    title: str
    url: str
    content: str
    published: str | None = None
    score: float | None = None
    source: str = "tavily"


class EventType(str, Enum):
    WEATHER = "weather"
    STRIKE = "strike"
    CONGESTION = "congestion"
    CLOSURE = "closure"
    SECURITY = "security"
    ACCIDENT = "accident"
    OTHER = "other"


class Event(BaseModel):
    """A structured disruption event (filled by the Token Factory extractor, week 2)."""

    type: EventType
    place_code: str
    start: datetime
    end: datetime | None = None
    severity: int = Field(ge=1, le=5)
    summary: str
    source_url: str


class RiskLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RiskHit(BaseModel):
    """One disruption touching one place on a shipment's route."""

    place_code: str
    place_name: str
    role: LegRole
    event_type: EventType
    severity: int = Field(ge=1, le=5)
    time_factor: float = Field(ge=0, le=1)
    value: float = Field(ge=0, le=1)  # time_factor x severity / 5
    summary: str
    event_start: datetime
    event_end: datetime
    window_start: datetime
    window_end: datetime
    source_urls: list[str] = Field(default_factory=list)


class RiskScore(BaseModel):
    """Deterministic overlap score (risk.py)."""

    shipment_id: str
    score: int = Field(ge=0, le=100)
    level: RiskLevel = RiskLevel.NONE
    reasons: list[str] = Field(default_factory=list)
    source_urls: list[str] = Field(default_factory=list)
    hits: list[RiskHit] = Field(default_factory=list)
    route: list[str] = Field(default_factory=list)  # place codes in order


class SuggestionKind(str, Enum):
    REROUTE = "reroute"  # sail around a hit chokepoint
    BUFFER = "buffer"  # plan extra days, tell the people waiting
    EARLY_GATE_IN = "early_gate_in"  # get cargo to the origin terminal before the event starts
    MONITOR = "monitor"  # small risk: watch, no action yet


class Suggestion(BaseModel):
    """One rule-based fix for a risky shipment (mitigate.py). No LLM involved."""

    kind: SuggestionKind
    title: str
    detail: str
    place_codes: list[str] = Field(default_factory=list)  # places the fix is about
    extra_days: float | None = None  # expected delay, or days a reroute adds
    new_route: list[str] | None = None  # reroute only
    new_eta: datetime | None = None  # reroute only
    new_score: int | None = Field(default=None, ge=0, le=100)  # reroute only: risk on the new route
    risk_cut: int = 0  # points the fix takes off the score (reroute only; 0 if unknown)
    source_urls: list[str] = Field(default_factory=list)


class MitigationPlan(BaseModel):
    """Risk score + suggested fixes + a short plain-language explanation."""

    shipment_id: str
    score: int = Field(ge=0, le=100)
    level: RiskLevel
    route: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    suggestions: list[Suggestion] = Field(default_factory=list)
    explanation: str = ""
    explanation_source: str = "rules"  # "model" (Nemotron on Token Factory) or "rules"
    source_urls: list[str] = Field(default_factory=list)
