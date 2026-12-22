from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from portpulse.models import Event, EventType, RiskLevel, Shipment
from portpulse.risk import (
    MIN_OVERLAP_FACTOR,
    NEAR_MISS,
    NEAR_MISS_FACTOR,
    OPEN_END_DURATION,
    event_span,
    level_for,
    score_all,
    score_shipment,
    time_factor,
)
from portpulse.routes import expand
from portpulse.shipments import load_csv
from portpulse.store import load_events_jsonl

DATA = Path(__file__).parent.parent / "data"
T0 = datetime(2027, 1, 10, tzinfo=timezone.utc)
D = timedelta(days=1)


def ship(origin="CNSHA", dest="NLRTM", avoid=(), sid="T"):
    dep = datetime(2027, 1, 5, 8, tzinfo=timezone.utc)
    return Shipment(id=sid, origin=origin, destination=dest, departure=dep, eta=dep + 34 * D, avoid=list(avoid))


def leg(s, code):
    return next(lg for lg in expand(s) if lg.place.code == code)


def event(code, start, end, sev=4, typ=EventType.STRIKE, url=None):
    return Event(type=typ, place_code=code, start=start, end=end, severity=sev,
                 summary=f"{typ.value} at {code}", source_url=url or f"https://example.com/{code}/{start:%m%d}/{sev}")


# time factor

def test_full_cover_is_one():
    assert time_factor(T0, T0 + 2 * D, T0 - D, T0 + 3 * D) == 1.0


def test_partial_overlap_between_min_and_one():
    tf = time_factor(T0, T0 + 2 * D, T0 + D, T0 + 5 * D)  # covers half the window
    assert tf == pytest.approx(MIN_OVERLAP_FACTOR + (1 - MIN_OVERLAP_FACTOR) * 0.5)


def test_touching_edge_counts_as_overlap():
    assert time_factor(T0, T0 + 2 * D, T0 + 2 * D, T0 + 4 * D) == pytest.approx(MIN_OVERLAP_FACTOR)


def test_near_miss_decays_to_zero():
    just_after = time_factor(T0, T0 + 2 * D, T0 + 2 * D + timedelta(minutes=1), T0 + 4 * D)
    halfway = time_factor(T0, T0 + 2 * D, T0 + 2 * D + NEAR_MISS / 2, T0 + 5 * D)
    assert just_after == pytest.approx(NEAR_MISS_FACTOR, abs=0.01)
    assert halfway == pytest.approx(NEAR_MISS_FACTOR / 2)
    assert time_factor(T0, T0 + 2 * D, T0 + 2 * D + NEAR_MISS, T0 + 9 * D) == 0.0
    assert time_factor(T0, T0 + 2 * D, T0 - 9 * D, T0 - NEAR_MISS) == 0.0  # long over before the ship arrives


def test_naive_times_are_utc():
    naive = datetime(2027, 1, 10)
    assert time_factor(naive, naive + 2 * D, T0 - D, T0 + 3 * D) == 1.0


def test_open_end_event_uses_default_duration():
    ev = event("SUEZ", T0, None)
    assert event_span(ev) == (T0, T0 + OPEN_END_DURATION)


# scoring

def test_no_events_scores_zero():
    r = score_shipment(ship(), [])
    assert r.score == 0 and r.level is RiskLevel.NONE and r.hits == [] and r.source_urls == []


def test_event_off_route_or_off_time_is_ignored():
    s = ship()
    bab = leg(s, "BAB")
    off_place = event("PANAMA", bab.window_start, bab.window_end, sev=5)
    off_time = event("BAB", bab.window_end + 10 * D, bab.window_end + 12 * D, sev=5)
    assert score_shipment(s, [off_place, off_time]).score == 0


def test_severity_and_overlap_set_the_score():
    s = ship()
    bab = leg(s, "BAB")
    cover = (bab.window_start - D, bab.window_end + D)
    assert score_shipment(s, [event("BAB", *cover, sev=5)]).score == 100
    assert score_shipment(s, [event("BAB", *cover, sev=3)]).score == 60
    assert score_shipment(s, [event("BAB", *cover, sev=1)]).score == 20


def test_score_rises_with_severity():
    s = ship()
    bab = leg(s, "BAB")
    scores = [score_shipment(s, [event("BAB", bab.window_start, bab.window_end, sev=v)]).score for v in range(1, 6)]
    assert scores == sorted(scores) and len(set(scores)) == 5


def test_two_disruptions_combine_noisy_or():
    s = ship()
    bab, gib = leg(s, "BAB"), leg(s, "GIB")
    a = event("BAB", bab.window_start - D, bab.window_end + D, sev=2, typ=EventType.SECURITY)  # 0.4
    b = event("GIB", gib.window_start - D, gib.window_end + D, sev=2, typ=EventType.WEATHER)  # 0.4
    r = score_shipment(s, [a, b])
    assert r.score == round(100 * (1 - 0.6 * 0.6))  # 64
    assert len(r.hits) == 2 and set(r.source_urls) == {a.source_url, b.source_url}
    assert r.level is RiskLevel.MEDIUM


def test_same_disruption_from_two_articles_counts_once_keeps_both_links():
    s = ship()
    bab = leg(s, "BAB")
    span = (bab.window_start - D, bab.window_end + D)
    a = event("BAB", *span, sev=3, typ=EventType.SECURITY, url="https://example.com/a")
    b = event("BAB", *span, sev=2, typ=EventType.SECURITY, url="https://example.com/b")
    r = score_shipment(s, [a, b])
    assert r.score == 60  # the stronger article only, not 1 - 0.4 * 0.6
    assert len(r.hits) == 1 and r.hits[0].source_urls == ["https://example.com/a", "https://example.com/b"]
    # order of articles does not matter
    r2 = score_shipment(s, [b, a])
    assert r2.score == 60 and set(r2.hits[0].source_urls) == set(r.hits[0].source_urls)


def test_every_hit_has_sources_and_reason():
    s = ship()
    bab = leg(s, "BAB")
    r = score_shipment(s, [event("BAB", bab.window_start, bab.window_end, sev=4, typ=EventType.SECURITY)])
    assert r.reasons and "Bab el-Mandeb" in r.reasons[0] and "4/5" in r.reasons[0]
    assert all(h.source_urls for h in r.hits)
    assert r.route[0] == "CNSHA" and r.route[-1] == "NLRTM"


def test_cape_reroute_avoids_red_sea_risk():
    direct, cape = ship(sid="DIRECT"), ship(avoid=["SUEZ"], sid="CAPE")
    bab = leg(direct, "BAB")
    red_sea = event("BAB", bab.window_start - 5 * D, bab.window_end + 5 * D, sev=5, typ=EventType.SECURITY)
    scores, errors = score_all([direct, cape], [red_sea])
    assert errors == []
    assert [r.shipment_id for r in scores] == ["DIRECT", "CAPE"]
    assert scores[0].score == 100 and scores[1].score == 0


def test_score_all_reports_unroutable_shipments():
    s = Shipment(id="X", origin="USLAX", destination="USNYC", departure=T0, eta=T0 + 14 * D,
                 avoid=["PANAMA", "JPYOK", "KRPUS", "CNSHA"])
    scores, errors = score_all([s], [])
    assert scores == [] and errors and errors[0].startswith("X:")


def test_levels():
    assert [level_for(v) for v in (0, 1, 39, 40, 69, 70, 100)] == [
        RiskLevel.NONE, RiskLevel.LOW, RiskLevel.LOW, RiskLevel.MEDIUM, RiskLevel.MEDIUM, RiskLevel.HIGH, RiskLevel.HIGH]


def test_sample_data_ranking():
    scores, errors = score_all(load_csv(DATA / "sample_shipments.csv"), load_events_jsonl(DATA / "sample_events.jsonl"))
    assert errors == []
    by_id = {r.shipment_id: r for r in scores}
    # Red Sea attack hits the two Suez routes hardest; the Cape route avoids it.
    assert by_id["SHP-001"].level is RiskLevel.HIGH and by_id["SHP-006"].level is RiskLevel.HIGH
    assert "BAB" not in by_id["SHP-002"].route and by_id["SHP-002"].score < by_id["SHP-001"].score
    assert by_id["SHP-005"].score == 0
    assert [r.score for r in scores] == sorted((r.score for r in scores), reverse=True)
    for r in scores:
        assert all(u.startswith("https://example.com/fictional/") for u in r.source_urls)
