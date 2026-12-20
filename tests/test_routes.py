from datetime import datetime, timedelta, timezone

import pytest

from portpulse.models import LegRole, Shipment
from portpulse.places import EDGES, PLACES
from portpulse.routes import NoRouteError, expand, shortest_path


def ship(origin, dest, avoid=(), days=34):
    dep = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)
    return Shipment(id="T", origin=origin, destination=dest, departure=dep,
                    eta=dep + timedelta(days=days), avoid=list(avoid))


def codes(legs):
    return [leg.place.code for leg in legs]


def test_graph_edges_use_known_places():
    for a, b, nm in EDGES:
        assert a in PLACES and b in PLACES and nm > 0


def test_shanghai_rotterdam_goes_via_suez():
    assert codes(expand(ship("CNSHA", "NLRTM"))) == ["CNSHA", "SGSIN", "MALACCA", "LKCMB", "BAB", "SUEZ", "GIB", "NLRTM"]


def test_avoid_suez_goes_around_cape():
    c = codes(expand(ship("CNSHA", "NLRTM", avoid=["SUEZ"])))
    assert "CAPE" in c and "SUEZ" not in c and "BAB" not in c


def test_la_to_new_york_uses_panama():
    assert codes(expand(ship("USLAX", "USNYC", days=14))) == ["USLAX", "PANAMA", "USNYC"]


def test_windows_are_ordered_and_cover_eta():
    s = ship("CNSHA", "NLRTM")
    legs = expand(s)
    assert legs[0].role is LegRole.ORIGIN and legs[-1].role is LegRole.DESTINATION
    assert all(leg.role is LegRole.TRANSIT for leg in legs[1:-1])
    assert legs[0].window_end == s.departure
    assert legs[-1].window_start <= s.eta <= legs[-1].window_end
    centers = [leg.window_start + (leg.window_end - leg.window_start) / 2 for leg in legs[1:-1]]
    assert centers == sorted(centers)
    assert all(leg.window_start < leg.window_end for leg in legs)
    nms = [leg.nm_from_origin for leg in legs]
    assert nms == sorted(nms) and nms[0] == 0


def test_windows_widen_further_along():
    legs = expand(ship("CNSHA", "NLRTM"))
    widths = [leg.window_end - leg.window_start for leg in legs[1:-1]]
    assert widths == sorted(widths)


def test_unknown_code_and_no_route():
    with pytest.raises(KeyError):
        shortest_path("XXXXX", "NLRTM")
    with pytest.raises(NoRouteError):
        shortest_path("USLAX", "USNYC", avoid=["PANAMA", "JPYOK", "KRPUS", "CNSHA"])


def test_bad_dates_rejected():
    dep = datetime(2027, 1, 5, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        Shipment(id="B", origin="CNSHA", destination="NLRTM", departure=dep, eta=dep)
