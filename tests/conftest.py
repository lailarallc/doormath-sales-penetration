"""Test data. Replaces the database load with the retired store-universe package, reshaped
to the main dataset's columns, so no test can reach a database. Figures pinned in tests
belong to this stand-in, not to Cinderhaven."""

import os

os.environ.pop("DATABASE_URL", None)

import pandas as pd  # noqa: E402
from cinderhaven_store_universe import get_auth_matrix, get_scan_data, get_stores  # noqa: E402
from cinderhaven_store_universe.constants import PRODUCT_LINES, SKU_NAMES  # noqa: E402

from app import db  # noqa: E402

_FIRST_WEEK = pd.Timestamp("2024-01-06")


def _week_date(label):
    year, week = label.split("-W")
    return _FIRST_WEEK + pd.Timedelta(weeks=(int(year) - 2024) * 52 + int(week) - 1)


def _frames():
    stores = get_stores()
    stores["volume_tier"] = stores["volume_tier"].map({"A": "high", "B": "medium", "C": "low"})
    auth = get_auth_matrix().query("authorized")
    auth = pd.DataFrame(
        {
            "sku": auth["sku_id"],
            "store_id": auth["store_id"],
            "authorized_date": auth["authorized_date"].map(_week_date),
            "deauthorized_date": pd.NaT,
        }
    )
    scans = get_scan_data().query("scanned")
    dates = {w: _week_date(w) for w in scans["week"].unique()}
    weeks = scans["week"].map(dates)
    scans = pd.DataFrame(
        {
            "sku": scans["sku_id"],
            "store_id": scans["store_id"],
            "quarter_start": weeks.dt.to_period("Q").dt.to_timestamp(),
            "units": 2.0,
            "dollars": 20.0,
            "last_week": weeks,
        }
    )
    scans = scans.groupby(["sku", "store_id", "quarter_start"], as_index=False).agg(
        units=("units", "sum"), dollars=("dollars", "sum"), last_week=("last_week", "max")
    )
    products = pd.DataFrame(
        [
            {"sku": s, "product_name": SKU_NAMES[s], "product_line": info["name"]}
            for info in PRODUCT_LINES.values()
            for s in info["skus"]
        ]
    )
    return {
        "stores": stores[["store_id", "retailer_id", "region", "volume_tier"]],
        "auth": auth,
        "products": products,
        "weeks": pd.DataFrame({"week_ending": sorted(dates.values())}),
        "scans": scans,
    }


db.load_frames = _frames
