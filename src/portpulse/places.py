"""Ports, chokepoints and an approximate sea-lane graph.

Distances are rough nautical miles between nodes, good enough to split a
voyage into time windows. They are not navigation data.
"""

from __future__ import annotations

from .models import Place, PlaceKind

P, C = PlaceKind.PORT, PlaceKind.CHOKEPOINT

PLACES: dict[str, Place] = {
    p.code: p
    for p in [
        # Ports (UN/LOCODE)
        Place(code="CNSHA", name="Shanghai", kind=P, lat=31.23, lon=121.47, aliases=["Port of Shanghai", "Yangshan"]),
        Place(code="KRPUS", name="Busan", kind=P, lat=35.10, lon=129.04, aliases=["Port of Busan"]),
        Place(code="JPYOK", name="Yokohama", kind=P, lat=35.44, lon=139.64, aliases=["Port of Yokohama", "Tokyo Bay"]),
        Place(code="SGSIN", name="Singapore", kind=P, lat=1.26, lon=103.84, aliases=["Port of Singapore", "Tanjong Pagar", "Tuas"]),
        Place(code="LKCMB", name="Colombo", kind=P, lat=6.95, lon=79.85, aliases=["Port of Colombo"]),
        Place(code="INNSA", name="Nhava Sheva", kind=P, lat=18.95, lon=72.95, aliases=["JNPT", "Jawaharlal Nehru Port", "Mumbai port"]),
        Place(code="AEJEA", name="Jebel Ali", kind=P, lat=25.01, lon=55.06, aliases=["Port of Jebel Ali", "Dubai port"]),
        Place(code="NLRTM", name="Rotterdam", kind=P, lat=51.95, lon=4.14, aliases=["Port of Rotterdam", "Maasvlakte"]),
        Place(code="DEHAM", name="Hamburg", kind=P, lat=53.54, lon=9.97, aliases=["Port of Hamburg"]),
        Place(code="USNYC", name="New York", kind=P, lat=40.67, lon=-74.04, aliases=["Port of New York and New Jersey", "Port Newark", "Elizabeth NJ port"]),
        Place(code="USHOU", name="Houston", kind=P, lat=29.73, lon=-95.27, aliases=["Port of Houston", "Houston Ship Channel"]),
        Place(code="USLAX", name="Los Angeles", kind=P, lat=33.74, lon=-118.27, aliases=["Port of Los Angeles", "Port of Long Beach", "San Pedro Bay"]),
        Place(code="BRSSZ", name="Santos", kind=P, lat=-23.98, lon=-46.30, aliases=["Port of Santos"]),
        # Chokepoints
        Place(code="MALACCA", name="Strait of Malacca", kind=C, lat=2.50, lon=101.20, aliases=["Malacca Strait"]),
        Place(code="BAB", name="Bab el-Mandeb", kind=C, lat=12.58, lon=43.33, aliases=["Red Sea", "Gulf of Aden"]),
        Place(code="SUEZ", name="Suez Canal", kind=C, lat=30.50, lon=32.35, aliases=["Suez"]),
        Place(code="HORMUZ", name="Strait of Hormuz", kind=C, lat=26.57, lon=56.25, aliases=["Hormuz", "Persian Gulf"]),
        Place(code="GIB", name="Strait of Gibraltar", kind=C, lat=35.97, lon=-5.50, aliases=["Gibraltar"]),
        Place(code="PANAMA", name="Panama Canal", kind=C, lat=9.08, lon=-79.68, aliases=["Panama"]),
        Place(code="CAPE", name="Cape of Good Hope", kind=C, lat=-34.36, lon=18.47, aliases=["Cape Town", "South Africa coast"]),
    ]
}

# Undirected edges: (a, b, nautical miles), approximate.
EDGES: list[tuple[str, str, float]] = [
    ("CNSHA", "KRPUS", 500),
    ("CNSHA", "JPYOK", 1050),
    ("KRPUS", "JPYOK", 650),
    ("CNSHA", "SGSIN", 2200),
    ("SGSIN", "MALACCA", 250),
    ("MALACCA", "LKCMB", 1250),
    ("LKCMB", "INNSA", 900),
    ("LKCMB", "BAB", 2100),
    ("INNSA", "BAB", 1650),
    ("INNSA", "HORMUZ", 900),
    ("HORMUZ", "AEJEA", 80),
    ("HORMUZ", "BAB", 1450),
    ("LKCMB", "HORMUZ", 1750),
    ("BAB", "SUEZ", 1200),
    ("SUEZ", "GIB", 1900),
    ("GIB", "NLRTM", 1450),
    ("NLRTM", "DEHAM", 300),
    ("GIB", "USNYC", 3200),
    ("LKCMB", "CAPE", 4400),
    ("CAPE", "GIB", 4900),
    ("CAPE", "BRSSZ", 3300),
    ("BRSSZ", "USNYC", 4800),
    ("BRSSZ", "GIB", 4300),
    ("USNYC", "PANAMA", 2000),
    ("USHOU", "PANAMA", 1500),
    ("USHOU", "USNYC", 1900),
    ("PANAMA", "USLAX", 2900),
    ("JPYOK", "USLAX", 4850),
    ("KRPUS", "USLAX", 5200),
    ("CNSHA", "USLAX", 5700),
    ("JPYOK", "PANAMA", 7700),
    ("CNSHA", "PANAMA", 8500),
]


def get_place(code: str) -> Place:
    try:
        return PLACES[code.upper()]
    except KeyError:
        raise KeyError(f"unknown place code {code!r}; known: {', '.join(sorted(PLACES))}") from None


def adjacency() -> dict[str, list[tuple[str, float]]]:
    adj: dict[str, list[tuple[str, float]]] = {c: [] for c in PLACES}
    for a, b, nm in EDGES:
        adj[a].append((b, nm))
        adj[b].append((a, nm))
    return adj
