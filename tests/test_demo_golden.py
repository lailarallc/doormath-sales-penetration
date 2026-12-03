"""Golden lock for the calculation engine, on the stand-in data in conftest.py.

These figures belong to the stand-in, not to Cinderhaven. If one moves, the engine moved.
"""

from app.calculations import calc_penetration_rate
from app.views.exceptions import compute_exceptions


def test_never_scanned_use_weeks_since_auth_not_a_flat_sentinel():
    rows, _ = compute_exceptions({})
    never = [r["weeks_silent"] for r in rows if r["last_scan_date"] == "Never"]
    assert len(set(never)) > 1


def test_demo_exception_counts_are_pinned():
    rows, total_authorized = compute_exceptions({})
    assert total_authorized == 21195
    assert len(rows) == 3241
    assert min(r["weeks_silent"] for r in rows) >= 13


def test_demo_penetration_rates_are_pinned():
    assert round(calc_penetration_rate("Q4 2025"), 6) == 0.847087
    assert round(calc_penetration_rate("Q3 2025"), 6) == 0.855532
