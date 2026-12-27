# Door Math — Distribution Penetration Tracker

## Project overview

Distribution penetration dashboard for CPG brands. Tracks door counts, tier-weighted distribution, TDP trends, and the authorization-vs-scanning gap. Part of the Cinderhaven 5-tool sales analytics suite (tool #1). Portfolio piece for lailarallc.com.

## Stack

Python 3.11+ / Dash 3.x / Plotly / pandas / dash-ag-grid / WeasyPrint / Fly.io (1024MB, auto_stop="stop")

No dash-bootstrap-components — lailara-frame.css is the design system.

## Architecture

- `wsgi.py` — thin entry point (NOT `app.py` — avoids import collision with `app/` package)
- `app/` — Dash application package (app.py, layout.py, filters.py, constants.py, charts.py, components.py, calculations.py, export.py, pdf.py)
- `app/views/` — one module per tab (door_count, trends, exceptions, scorecard)
- `app/templates/scorecard.html` — Jinja2 template for PDF generation
- `app/db.py` + `app/pairs.py` — live read of the main Cinderhaven database (read-only login, `DATABASE_URL`), one row per authorized pair per quarter
- `packages/cinderhaven-store-universe/` — test stand-in data only; the app never reads it
- `assets/` — lailara-frame.css, style.css (overrides only), self-hosted woff2 fonts
- `tests/` — pytest

## Conventions

- Follow the Lailara design system for all charts and UI (see global CLAUDE.md)
- Cinderhaven canonical figures are authoritative — do not invent item or retailer data
- All hex values live in `app/constants.py` (Python side) or CSS `:root` — nowhere else
- Dates come from the last week in the data (`DATA_AS_OF`); never use `datetime.now()`
- Show retailer labels (`reference/retailer_display_labels.json`), never a real retailer name; no em or en dashes in page text
- "Retailer" not "banner" — consistent terminology throughout
- Voice v3: read lailara-blog-engine\docs\voice-guide.md and its
  specimens before writing any copy a visitor can see. A working
  consultant showing a peer her work and inviting them to check it.
  Clear, direct, warm. Never sarcastic, never stuffy.
- All charts: the design system chart style, SVG-based, horizontal gridlines only, text labels on every data point (trend charts: values in a list under the chart)
- Click-to-pin interactions (not hover tooltips) per Lailara design system

Never write secrets, tokens, or passwords into tracked files, READMEs, or commit messages — use environment variables and secret stores only.
