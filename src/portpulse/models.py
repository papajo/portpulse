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
