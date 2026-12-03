"""Build one row per authorized item-store pair per quarter. Pure pandas, no database.

A pair is authorized in a quarter when its authorization is in force at the quarter's
last week, and scanning when it sold at least one unit in the quarter.

Dollar rule, the same as Void Finder's app/calculations.py: a gap is worth the MEDIAN
weekly sales of the same item in comparable stores (same volume tier and region) over
the quarter. Too few comparables widens the basis: tier+region, tier, region, all.
A comparable must have scanned in the last COMPARABLE_RECENCY_WEEKS weeks. Items whose
comparables sell under MIN_WEEKLY_UNITS get no value.
"""

import numpy as np
import pandas as pd

TIER_WEIGHTS = {"high": 3, "medium": 2, "low": 1}
COMPARABLE_RECENCY_WEEKS = 6
MIN_COMPARABLE_STORES = 3
MIN_WEEKLY_UNITS = 0.5

_LADDER = [
    ["sku_id", "volume_tier", "region"],
    ["sku_id", "volume_tier"],
    ["sku_id", "region"],
    ["sku_id"],
]


def quarter_label(start):
    start = pd.Timestamp(start)
    return f"Q{start.quarter} {start.year}"


def _value_gaps(gaps, scans, stores, weeks, n_weeks):
    """Weekly dollar value for each gap row; NaN when there is no usable benchmark."""
    cutoff = weeks[max(len(weeks) - COMPARABLE_RECENCY_WEEKS, 0)]
    vel = scans[scans["last_week"] >= cutoff].merge(
        stores[["store_id", "region", "volume_tier"]], on="store_id", how="left"
    )
    vel = vel.assign(wu=vel["units"] / n_weeks, wd=vel["dollars"] / n_weeks)

    units = pd.Series(np.nan, index=gaps.index)
    dollars = pd.Series(np.nan, index=gaps.index)
    todo = gaps.index
    for level, keys in enumerate(_LADDER):
        if len(todo) == 0:
            break
        med = vel.groupby(keys, as_index=False).agg(
            wu=("wu", "median"), wd=("wd", "median"), n=("store_id", "nunique")
        )
        hit = gaps.loc[todo, keys].merge(med, on=keys, how="left")
        hit.index = todo
        floor = 1 if level == len(_LADDER) - 1 else MIN_COMPARABLE_STORES
        ok = hit["n"].fillna(0) >= floor
        units.loc[todo[ok]] = hit.loc[ok, "wu"]
        dollars.loc[todo[ok]] = hit.loc[ok, "wd"]
        todo = todo[~ok]
    return dollars.where(units >= MIN_WEEKLY_UNITS)


def build(frames):
    """Return (pair_quarters frame, ordered quarter labels, last week)."""
    stores = frames["stores"]
    auth = frames["auth"].rename(columns={"sku": "sku_id"}).copy()
    scans = frames["scans"].rename(columns={"sku": "sku_id"}).copy()
    for col in ("authorized_date", "deauthorized_date"):
        auth[col] = pd.to_datetime(auth[col])
    scans["quarter_start"] = pd.to_datetime(scans["quarter_start"])
    scans["last_week"] = pd.to_datetime(scans["last_week"])
    all_weeks = np.sort(pd.to_datetime(frames["weeks"]["week_ending"]).to_numpy())
    week_index = pd.DatetimeIndex(all_weeks)
    starts = sorted(week_index.to_period("Q").unique().to_timestamp())

    info = stores[["store_id", "retailer_id", "region", "volume_tier"]].copy()
    info["weight"] = info["volume_tier"].map(TIER_WEIGHTS)
    if info["weight"].isna().any():
        raise ValueError("raw.stores has a volume tier Door Math does not know")

    out = []
    for start in starts:
        in_q = week_index.to_period("Q").to_timestamp() == start
        end = week_index[in_q][-1]
        n_weeks = int(in_q.sum())
        seen = all_weeks[all_weeks <= end.to_datetime64()]

        live = auth[
            (auth["authorized_date"] <= end)
            & (auth["deauthorized_date"].isna() | (auth["deauthorized_date"] > end))
        ]
        live = live.drop_duplicates(["sku_id", "store_id"], keep="last")
        pairs = live[["sku_id", "store_id", "authorized_date"]].merge(
            info, on="store_id", how="left"
        )
        q_scans = scans[scans["quarter_start"] == start]
        pairs = pairs.merge(
            q_scans[["sku_id", "store_id", "units"]], on=["sku_id", "store_id"], how="left"
        )
        pairs["scanned"] = pairs.pop("units").notna()

        last = (
            scans[scans["quarter_start"] <= start]
            .groupby(["sku_id", "store_id"], as_index=False)["last_week"]
            .max()
        )
        pairs = pairs.merge(last, on=["sku_id", "store_id"], how="left")
        never = pairs["last_week"].isna().to_numpy()
        since_scan = np.searchsorted(seen, pairs["last_week"].to_numpy(), side="right")
        since_auth = np.searchsorted(seen, pairs["authorized_date"].to_numpy(), side="left")
        pairs["weeks_silent"] = len(seen) - np.where(never, since_auth, since_scan)

        gaps = pairs[~pairs["scanned"]]
        pairs["weekly_value"] = np.nan
        pairs.loc[gaps.index, "weekly_value"] = _value_gaps(gaps, q_scans, stores, seen, n_weeks)
        pairs["quarter"] = quarter_label(start)
        out.append(pairs)

    result = pd.concat(out, ignore_index=True)
    result["product_line"] = result["sku_id"].str.split("-").str[1]
    return result, [quarter_label(s) for s in starts], week_index[-1]
