"""Load shipments from CSV."""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from .models import Shipment

REQUIRED = {"id", "origin", "destination", "departure", "eta"}


def load_csv(path: str | Path) -> list[Shipment]:
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        out = []
        for row in reader:
            avoid = [a.strip() for a in (row.get("avoid") or "").split(";") if a.strip()]
            out.append(
                Shipment(
                    id=row["id"].strip(),
                    origin=row["origin"].strip().upper(),
                    destination=row["destination"].strip().upper(),
                    departure=row["departure"].strip(),
                    eta=row["eta"].strip(),
                    cargo=(row.get("cargo") or "").strip(),
                    avoid=avoid,
                )
            )
        return out


def shift_to_today(shipments: list[Shipment], today: date | None = None, lead_days: int = -6) -> list[Shipment]:
    """Move all dates by the same amount so the first ship sails lead_days from today.

    Default -6: the first ship left 6 days ago, so the fleet is at sea or loading now and
    this week's news overlaps their port windows.

    For demos with live news: the sample file keeps fixed dates, this lines them up with now.
    Voyage lengths and the gaps between shipments stay the same.
    """
    if not shipments:
        return []
    today = today or date.today()
    target = datetime.combine(today + timedelta(days=lead_days), time(0, 0), tzinfo=timezone.utc)
    first = min(_aware(s.departure) for s in shipments)
    delta = target - first
    return [s.model_copy(update={"departure": _aware(s.departure) + delta, "eta": _aware(s.eta) + delta})
            for s in shipments]


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
