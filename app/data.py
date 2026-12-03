"""Data loaded once per process from the main Cinderhaven database."""

from app import db, pairs
from app.retailer_labels import label_by_id

_frames = db.load_frames()

PAIRS, QUARTERS, DATA_AS_OF = pairs.build(_frames)

SKU_NAMES = dict(zip(_frames["products"]["sku"], _frames["products"]["product_name"]))
PRODUCT_LINES = {}
for _sku, _line in zip(_frames["products"]["sku"], _frames["products"]["product_line"]):
    _entry = PRODUCT_LINES.setdefault(_sku.split("-")[1], {"name": _line, "skus": []})
    _entry["skus"].append(_sku)
PL_NAMES = {prefix: info["name"] for prefix, info in PRODUCT_LINES.items()}

# Public labels, never the real retailer names (DECISIONS 2026-12-02).
RETAILER_NAMES = {
    rid: label_by_id(rid) for rid in _frames["stores"]["retailer_id"].drop_duplicates()
}

PAIRS["retailer_name"] = PAIRS["retailer_id"].map(RETAILER_NAMES)

STORES = _frames["stores"].copy()
STORES["retailer_name"] = STORES["retailer_id"].map(RETAILER_NAMES)
STORE_INFO = STORES[["store_id", "retailer_id", "retailer_name", "volume_tier"]].copy()
STORE_INFO["weight"] = STORE_INFO["volume_tier"].map(pairs.TIER_WEIGHTS)

# Authorized pairs that scanned, one row per pair per quarter.
SCAN_QUARTERLY = PAIRS[PAIRS["scanned"]]
