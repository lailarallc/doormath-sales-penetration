# Door Math — Distribution Penetration Tracker

**Live:** https://doormath.lailarallc.com

Of the stores that could carry an item, how many actually do — and is that number growing or quietly eroding? Distribution penetration is the denominator for everything downstream: velocity, household penetration, repeat rates. Most brands cannot state theirs accurately by retailer. Door Math tracks door counts, tier-weighted distribution, TDP, and the gap between authorized and scanning stores.

## What it does

- **% of addressable doors carrying** — authorized doors / total addressable doors, by item
- **Tier-weighted distribution**: share of authorized pairs scanning, weighted by store volume tier
- **TDP (Total Distribution Points)** — each item's share of total store weight, summed across items; captures breadth and depth
- **Authorized vs scanning gap** — the delta between "retailer says yes" and "the shelf says yes"
- **Slow-leak detection**: any item that whose share of authorized stores scanning fell more than 10 points from its peak quarter

Four views: Door Count (current state), Trends (tier-weighted distribution and TDP), Exceptions (authorized-but-not-scanning), Scorecard (one-page PDF summary).

## Why it matters

Every downstream sales metric divides by distribution — get the denominator wrong and velocity, forecasts, and trade-spend ROI are all wrong with it. Doors rarely disappear all at once; they leak one store at a time, below the threshold any topline report will flag. A brand that can state its penetration by retailer, see the trend, and catch the leak early negotiates resets from evidence instead of memory.

## Cinderhaven context

Built on the Cinderhaven synthetic dataset — a ~$25M specialty food brand, 50 SKUs across 5 product lines and 6 contracted retailers. Data is synthetic; methodology and deliverables are real.

## Data contract

Read live from the main Cinderhaven database over a read-only connection (shared `retail_velocity_decision_tool` login, which cannot write these tables): `raw.stores`, `raw.distribution_log`, `raw.scan_data`, `raw.product_master`. These are the tables Void Finder reads. The app refuses to start if the database is unreachable or a table is empty.

- **Gap:** an authorized item-store pair with no scan in the selected quarter. Void Finder's test is six silent weeks.
- **Dollar value:** median weekly sales of the same item in comparable stores (same volume tier and region), the Void Finder rule.
- **Tier-weighted distribution:** weighted by store volume tier, not true all-commodity volume (ACV).
- **Retailers:** shown by label (`reference/retailer_display_labels.json`).

`packages/cinderhaven-store-universe/` is test data only.

## Quick start

```
git clone <repo-url>
cd doormath-sales-penetration
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -e packages/cinderhaven-store-universe
pip install -e packages/lailara-palette
pip install -e ".[dev]"
python wsgi.py                # needs DATABASE_URL
```

Open http://localhost:8050

### PDF export (requires Linux system libraries)

```
pip install -e ".[pdf]"
```

WeasyPrint requires pango/cairo system libraries. On Debian/Ubuntu:

```
apt-get install libpango-1.0-0 libpangoft2-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-xlib-2.0-0 fonts-liberation
```

PDF generation works inside the Docker container. On Windows, the scorecard screen view works but PDF download is unavailable.

### Docker

```
docker build -t doormath .
docker run -p 8050:8050 -e DATABASE_URL doormath
```

### Tests

```
python -m pytest tests/ packages/cinderhaven-store-universe/tests/ -v
```

## Tech stack

- Python 3.11+
- Dash 3.x / Plotly (SVG charts)
- dash-ag-grid (exception table)
- pandas / numpy
- psycopg2 (Postgres, read-only)
- WeasyPrint + Jinja2 (PDF scorecard)
- Gunicorn, Docker
- Fly.io (1024MB, auto-stop)

## Quality notes

The app targets mobile layouts down to 375px (horizontal-scrolling tabs and charts, collapsible filters, frozen grid columns) and WCAG AA accessibility (keyboard navigation, focus-visible outlines, aria-labeled charts, `prefers-reduced-motion` support, 4.5:1 text contrast, no color-only encoding).

## License

MIT

---

Built by [Lailara LLC](https://lailarallc.com): data and process hygiene for data operations, AI auditing and training, and business intelligence.
