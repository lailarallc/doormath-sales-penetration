"""Centralized metric calculations for Door Math.

Everything reads the pair-per-quarter frame in app.data, never wall-clock time.
"""

import logging

from app.data import PAIRS, QUARTERS, SCAN_QUARTERLY, STORE_INFO

logger = logging.getLogger(__name__)

WEEKS_PER_YEAR = 52


def quarters_in_range(start_quarter, end_quarter):
    """Return the quarters from start to end inclusive."""
    try:
        start_idx = QUARTERS.index(start_quarter)
        end_idx = QUARTERS.index(end_quarter)
    except ValueError:
        logger.warning(
            "quarters_in_range: %r or %r not in known quarters, returning empty list",
            start_quarter,
            end_quarter,
        )
        return []
    return QUARTERS[start_idx : end_idx + 1]


def prior_quarter(quarter_str):
    """Return the quarter before the given one, or None."""
    if quarter_str not in QUARTERS[1:]:
        return None
    return QUARTERS[QUARTERS.index(quarter_str) - 1]


def filter_auth(retailers=None, product_lines=None, sku=None, quarter=None):
    """Pairs authorized in one quarter (default: the latest), filtered.

    Authorizations start and end over time, so every rate divides by the pairs in
    force in its own quarter.
    """
    auth = PAIRS[PAIRS["quarter"] == (quarter or QUARTERS[-1])]
    if retailers:
        auth = auth[auth["retailer_id"].isin(retailers)]
    if product_lines:
        auth = auth[auth["product_line"].isin(product_lines)]
    if sku:
        auth = auth[auth["sku_id"] == sku]
    return auth


def carrying_in_quarter(quarter, auth_store_ids, auth_sku_ids=None):
    """Return scanning authorized pairs in the given quarter."""
    mask = (SCAN_QUARTERLY["quarter"] == quarter) & SCAN_QUARTERLY["store_id"].isin(auth_store_ids)
    if auth_sku_ids is not None:
        mask = mask & SCAN_QUARTERLY["sku_id"].isin(auth_sku_ids)
    return SCAN_QUARTERLY[mask]


def gap_value(auth):
    """Dollar value of the gap in a filter_auth() frame.

    Returns pairs, valued (pairs with a comparable-store benchmark), weekly dollars,
    annual dollars and average dollars per valued pair per week.
    """
    gaps = auth[~auth["scanned"]]
    values = gaps["weekly_value"].dropna()
    weekly = float(values.sum())
    return {
        "pairs": len(gaps),
        "valued": len(values),
        "weekly": weekly,
        "annual": weekly * WEEKS_PER_YEAR,
        "per_pair_week": weekly / len(values) if len(values) else 0.0,
    }


def calc_penetration_rate(quarter, retailers=None, product_lines=None, sku=None):
    """Calculate penetration rate at the pair level for a quarter.

    Addressable = unique (sku_id, store_id) authorized pairs matching filters.
    Carrying = authorized pairs that scanned at least once in the quarter.
    Returns float between 0 and 1.
    """
    auth = filter_auth(retailers, product_lines, sku, quarter)
    auth_pairs = auth[["sku_id", "store_id"]].drop_duplicates()
    addressable = len(auth_pairs)
    if addressable == 0:
        return 0.0

    sq = carrying_in_quarter(quarter, set(auth["store_id"].unique()), set(auth["sku_id"].unique()))
    carrying = len(sq[["sku_id", "store_id"]].drop_duplicates())
    return carrying / addressable


def calc_acv_pct(quarter, retailers=None, product_lines=None, sku=None):
    """Calculate ACV% at the pair level, weighted by store volume tier.

    Each authorized (sku_id, store_id) pair contributes its store's weight
    to the denominator.  Scanning pairs contribute to the numerator.
    A store with 50 authorized items but only 30 scanning contributes 60%
    of its potential weight, not 100%.
    Volume tier weights: A=3, B=2, C=1 (proxy for actual ACV dollars).
    Returns float between 0 and 1.
    """
    auth = filter_auth(retailers, product_lines, sku, quarter)
    if auth.empty:
        return 0.0

    auth_pairs = auth[["sku_id", "store_id"]].drop_duplicates()
    store_weights = STORE_INFO[["store_id", "weight"]].drop_duplicates()

    pairs_per_store = auth_pairs.groupby("store_id").size().reset_index(name="n_auth")
    pairs_per_store = pairs_per_store.merge(store_weights, on="store_id", how="left")
    total_weight = (pairs_per_store["n_auth"] * pairs_per_store["weight"]).sum()
    if total_weight == 0:
        return 0.0

    addressable_ids = set(auth["store_id"].unique())
    auth_sku_ids = set(auth["sku_id"].unique())
    sq = carrying_in_quarter(quarter, addressable_ids, auth_sku_ids)
    scanning_pairs = sq[["sku_id", "store_id"]].drop_duplicates()

    scan_per_store = scanning_pairs.groupby("store_id").size().reset_index(name="n_scan")
    scan_per_store = scan_per_store.merge(store_weights, on="store_id", how="left")
    carrying_weight = (scan_per_store["n_scan"] * scan_per_store["weight"]).sum()

    return carrying_weight / total_weight


def calc_tdp(quarter, retailers=None, product_lines=None, sku=None):
    """Calculate TDP (Total Distribution Points) -- sum of ACV% across items.

    Vectorized: computes per-SKU ACV% in a single groupby instead of looping.
    Takes ``sku`` so it stays signature-compatible with batch_tdp_by_retailer,
    which it is the reference implementation for.
    Returns a float (total points, not bounded by 1).
    """
    auth = filter_auth(retailers, product_lines, sku, quarter)
    addressable_ids = set(auth["store_id"].unique())
    if not addressable_ids:
        return 0.0

    total_weight = STORE_INFO.loc[STORE_INFO["store_id"].isin(addressable_ids), "weight"].sum()
    if total_weight == 0:
        return 0.0

    auth_sku_ids = set(auth["sku_id"].unique())
    sq = carrying_in_quarter(quarter, addressable_ids, auth_sku_ids)

    per_sku = sq.drop_duplicates(subset=["sku_id", "store_id"]).groupby("sku_id")["weight"].sum()
    return per_sku.sum() / total_weight


def _pairs_in(quarters, retailers=None, product_lines=None, sku=None):
    df = PAIRS[PAIRS["quarter"].isin(quarters)]
    if retailers:
        df = df[df["retailer_id"].isin(retailers)]
    if product_lines:
        df = df[df["product_line"].isin(product_lines)]
    if sku:
        df = df[df["sku_id"] == sku]
    return df


def _nested(ids, quarters, numer, denom):
    out = {}
    for i in ids:
        out[i] = {}
        for q in quarters:
            d = denom.get((i, q), 0)
            out[i][q] = numer.get((i, q), 0) / d if d > 0 else 0.0
    return out


def batch_acv_by_retailer(quarters, retailers, product_lines=None, sku=None):
    """Tier-weighted ACV% for every retailer and quarter: {retailer: {quarter: float}}."""
    df = _pairs_in(quarters, retailers, product_lines, sku)
    keys = ["retailer_id", "quarter"]
    return _nested(
        retailers,
        quarters,
        df[df["scanned"]].groupby(keys)["weight"].sum(),
        df.groupby(keys)["weight"].sum(),
    )


def batch_tdp_by_retailer(quarters, retailers, product_lines=None, sku=None):
    """TDP for every retailer and quarter: {retailer: {quarter: float}}."""
    df = _pairs_in(quarters, retailers, product_lines, sku)
    keys = ["retailer_id", "quarter"]
    return _nested(
        retailers,
        quarters,
        df[df["scanned"]].groupby(keys)["weight"].sum(),
        df.drop_duplicates(["store_id", "quarter"]).groupby(keys)["weight"].sum(),
    )


def batch_acv_by_product_line(quarters, product_lines, retailers=None, sku=None):
    """Tier-weighted ACV% for every product line and quarter."""
    df = _pairs_in(quarters, retailers, product_lines, sku)
    keys = ["product_line", "quarter"]
    return _nested(
        product_lines,
        quarters,
        df[df["scanned"]].groupby(keys)["weight"].sum(),
        df.groupby(keys)["weight"].sum(),
    )


def calc_period_delta(current_value, prior_value):
    """Calculate period-over-period change.

    Returns the difference (current - prior).
    """
    if prior_value is None or current_value is None:
        return 0.0
    return current_value - prior_value
