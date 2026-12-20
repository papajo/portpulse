"""Route expander: shipment -> ordered ports/chokepoints with ETA windows."""

from __future__ import annotations

import heapq
from datetime import timedelta

from .models import LegRole, RouteLeg, Shipment
from .places import adjacency, get_place

# Timing uncertainty around each mid-route place:
#   half-width = BASE + FRACTION * time elapsed since departure
BASE_UNCERTAINTY = timedelta(hours=12)
ELAPSED_FRACTION = 0.05
ORIGIN_DWELL = timedelta(days=2)  # time at origin port before sailing
DEST_DWELL = timedelta(days=2)  # time at destination port after arrival


class NoRouteError(ValueError):
    pass


def shortest_path(origin: str, destination: str, avoid: list[str] | None = None) -> list[tuple[str, float]]:
    """Dijkstra over the sea graph. Returns [(code, cumulative_nm), ...]."""
    origin, destination = origin.upper(), destination.upper()
    get_place(origin), get_place(destination)  # validate codes
    blocked = {a.upper() for a in (avoid or [])} - {origin, destination}
    adj = adjacency()
    dist = {origin: 0.0}
    prev: dict[str, str] = {}
    heap = [(0.0, origin)]
    while heap:
        d, node = heapq.heappop(heap)
        if node == destination:
            break
        if d > dist.get(node, float("inf")):
            continue
        for nxt, nm in adj[node]:
            if nxt in blocked:
                continue
            nd = d + nm
            if nd < dist.get(nxt, float("inf")):
                dist[nxt], prev[nxt] = nd, node
                heapq.heappush(heap, (nd, nxt))
    if destination not in dist:
        raise NoRouteError(f"no route {origin} -> {destination} avoiding {sorted(blocked)}")
    path = [destination]
    while path[-1] != origin:
        path.append(prev[path[-1]])
    path.reverse()
    return [(code, dist[code]) for code in path]


def expand(shipment: Shipment) -> list[RouteLeg]:
    """Split a shipment's voyage into places with expected time windows.

    Time at each place is spread by distance between departure and ETA,
    so the shipment's own dates set the speed.
    """
    path = shortest_path(shipment.origin, shipment.destination, shipment.avoid)
    total_nm = path[-1][1]
    voyage = shipment.eta - shipment.departure
    legs: list[RouteLeg] = []
    last = len(path) - 1
    for seq, (code, nm) in enumerate(path):
        if seq == 0:
            start, end = shipment.departure - ORIGIN_DWELL, shipment.departure
        else:
            at = shipment.departure + voyage * (nm / total_nm)
            half = BASE_UNCERTAINTY + (at - shipment.departure) * ELAPSED_FRACTION
            start = at - half
            end = at + (DEST_DWELL if seq == last else half)
        legs.append(
            RouteLeg(
                shipment_id=shipment.id,
                seq=seq,
                role=LegRole.ORIGIN if seq == 0 else LegRole.DESTINATION if seq == last else LegRole.TRANSIT,
                place=get_place(code),
                nm_from_origin=nm,
                window_start=start,
                window_end=end,
            )
        )
    return legs
