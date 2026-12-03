"""Read-only load from the main Cinderhaven database (the tables Void Finder reads).

Door Math needs only quarterly totals per item-store pair, so the weekly scans are
summed in SQL. Tests replace ``load_frames`` (tests/conftest.py).
"""

import os
import time

import pandas as pd
import psycopg2

_ATTEMPTS = 5
_TIMEOUT_MS = 60_000

_QUERIES = {
    "stores": "SELECT store_id, retailer_id, region, volume_tier FROM raw.stores ORDER BY store_id",
    "auth": (
        "SELECT sku, store_id, authorized_date, deauthorized_date "
        "FROM raw.distribution_log ORDER BY sku, store_id, authorized_date"
    ),
    "products": "SELECT sku, product_name, product_line FROM raw.product_master ORDER BY sku",
    "weeks": "SELECT DISTINCT week_ending::date AS week_ending FROM raw.scan_data ORDER BY 1",
    "scans": (
        "SELECT sku, store_id, date_trunc('quarter', week_ending::date)::date AS quarter_start, "
        "SUM(units_sold)::float8 AS units, SUM(dollars_sold)::float8 AS dollars, "
        "MAX(week_ending::date) AS last_week "
        "FROM raw.scan_data WHERE units_sold > 0 GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
    ),
}


def _read(url):
    conn = psycopg2.connect(
        url,
        connect_timeout=15,
        options=f"-c statement_timeout={_TIMEOUT_MS} -c default_transaction_read_only=on",
    )
    try:
        out = {}
        with conn.cursor() as cur:
            for name, sql in _QUERIES.items():
                cur.execute(sql)
                out[name] = pd.DataFrame(cur.fetchall(), columns=[d[0] for d in cur.description])
        return out
    finally:
        conn.close()


def load_frames():
    """Return the five frames. Raises if the database stays unreachable or a table is
    empty: a page built on missing rows would report a false gap."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    for attempt in range(_ATTEMPTS):
        try:
            frames = _read(url)
            break
        except psycopg2.OperationalError:
            if attempt == _ATTEMPTS - 1:
                raise
            time.sleep(2**attempt)
    empty = [name for name, df in frames.items() if df.empty]
    if empty:
        raise RuntimeError(f"no rows in: {', '.join(empty)}")
    return frames
