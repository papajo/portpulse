from pathlib import Path

import pytest

from portpulse.routes import expand
from portpulse.shipments import load_csv

SAMPLE = Path(__file__).parent.parent / "data" / "sample_shipments.csv"


def test_sample_loads_and_every_shipment_routes():
    ships = load_csv(SAMPLE)
    assert len(ships) == 10
    for s in ships:
        assert len(expand(s)) >= 2
    assert ships[1].avoid == ["SUEZ", "BAB"]


def test_missing_column(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("id,origin\nX,CNSHA\n")
    with pytest.raises(ValueError, match="missing columns"):
        load_csv(p)
