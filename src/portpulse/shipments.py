"""Load shipments from CSV."""

from __future__ import annotations

import csv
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
