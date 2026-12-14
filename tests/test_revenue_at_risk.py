"""The gap's dollar value is measured from comparable stores."""

import pandas as pd
import pytest

from app import pairs
from app.calculations import filter_auth, gap_value
from app.pdf import render_scorecard_html
from app.views.door_count import _fmt_usd_compact, method_text, spec_flag
from app.views.scorecard import _compute_scorecard_data

WEEKS = pd.date_range("2025-10-04", "2025-12-27", freq="7D")


def _frames(scans, auth_rows, stores):
    return {
        "stores": pd.DataFrame(
            stores, columns=["store_id", "retailer_id", "region", "volume_tier"]
        ),
        "auth": pd.DataFrame(
            auth_rows, columns=["sku", "store_id", "authorized_date", "deauthorized_date"]
        ),
        "products": pd.DataFrame(),
        "weeks": pd.DataFrame({"week_ending": WEEKS}),
        "scans": pd.DataFrame(
            scans, columns=["sku", "store_id", "quarter_start", "units", "dollars", "last_week"]
        ),
    }


def _world(n_same, last="2025-12-27", units=26.0):
    """One silent West/high store S0, n_same comparables there, 3 East/low stores."""
    stores = [("S0", "R", "West", "high")]
    stores += [(f"S{i}", "R", "West", "high") for i in range(1, n_same + 1)]
    stores += [(f"E{i}", "R", "East", "low") for i in range(3)]
    auth = [("CHP-AS-001", s[0], "2025-01-01", None) for s in stores]
    scans = [
        ("CHP-AS-001", s[0], "2025-10-01", units, 130.0 * (i + 1), last)
        for i, s in enumerate(stores[1:])
    ]
    return _frames(scans, auth, stores)


def _gap(frames):
    df, quarters, _ = pairs.build(frames)
    assert quarters == ["Q4 2025"]
    return df[~df["scanned"]].iloc[0]


def test_value_is_the_median_of_same_tier_and_region():
    # comparables sell 130, 260, 390 over 13 weeks: median 260 / 13 = 20 a week
    assert _gap(_world(3))["weekly_value"] == pytest.approx(20.0)


def test_too_few_comparables_widens_to_all_stores():
    # 2 in tier+region, tier and region alike: falls through to all 5 stores, median 390 / 13
    assert _gap(_world(2))["weekly_value"] == pytest.approx(30.0)


def test_a_store_going_silent_is_not_a_comparable():
    assert pd.isna(_gap(_world(3, last="2025-11-08"))["weekly_value"])


def test_slow_movers_get_no_value():
    assert pd.isna(_gap(_world(3, units=2.0))["weekly_value"])


def test_weeks_silent_counts_from_authorization_when_never_scanned():
    assert _gap(_world(3))["weeks_silent"] == 13


def test_ended_authorizations_are_not_in_the_gap():
    frames = _world(3)
    frames["auth"].loc[0, "deauthorized_date"] = "2025-12-01"
    df, _, _ = pairs.build(frames)
    assert df["scanned"].all()


def test_unknown_volume_tier_is_refused():
    frames = _world(3)
    frames["stores"].loc[0, "volume_tier"] = "mega"
    with pytest.raises(ValueError):
        pairs.build(frames)


def test_gap_value_adds_up():
    auth = filter_auth()
    v = gap_value(auth)
    assert v["annual"] == pytest.approx(auth.loc[~auth["scanned"], "weekly_value"].sum() * 52)
    assert v["pairs"] == (~auth["scanned"]).sum()


def test_retailer_values_sum_to_the_total():
    parts = [gap_value(g)["annual"] for _, g in filter_auth().groupby("retailer_id")]
    assert sum(parts) == pytest.approx(gap_value(filter_auth())["annual"])


@pytest.mark.parametrize("rate,flagged", [(22.0, False), (30.0, False), (30.5, True), (103, True)])
def test_spec_flag(rate, flagged):
    text = spec_flag(rate)
    assert bool(text) is flagged
    if flagged:
        assert "$23 to $30" in text and f"${rate:,.0f}" in text


def test_unvalued_pairs_are_disclosed():
    text = method_text({"pairs": 5, "valued": 3, "per_pair_week": 20.0})
    assert "2 pairs have no usable comparison" in text


@pytest.mark.parametrize(
    "value,expected", [(0, "$0"), (950, "$950"), (842_660, "$843K"), (2_527_980, "$2.5M")]
)
def test_compact_currency(value, expected):
    assert _fmt_usd_compact(value) == expected


def test_pdf_prints_figure_method_and_flag():
    data = _compute_scorecard_data({"end_quarter": "Q4 2025"})
    html = render_scorecard_html({**data, "revenue_flag": spec_flag(103)})
    assert data["revenue_at_risk"] in html
    assert "comparable scanning stores" in html
    assert "about $103 a week against a design target of $23 to $30" in html
    assert "due in early 2027" in html
    assert html.index("Product Line Summary") < html.index(data["revenue_at_risk"])
