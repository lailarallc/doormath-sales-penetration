"""Rules for what the page may print: no long dashes, no real retailer names, notice on top."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REAL_NAMES = re.compile(r"Walmart|Kroger|Sprouts|Whole Foods|Costco")


def _strings(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef))
        and n.body
        and isinstance(n.body[0], ast.Expr)
    }
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            yield n.lineno, n.value


def _app_strings():
    for path in (ROOT / "app").rglob("*.py"):
        for line, text in _strings(path):
            yield f"{path.name}:{line}", text


def test_no_em_or_en_dashes_in_page_text():
    bad = [(w, t) for w, t in _app_strings() if re.search("[–—]", t)]
    html = (ROOT / "app/templates/scorecard.html").read_text(encoding="utf-8")
    html = re.sub(r"<!--.*?-->|/\*.*?\*/", "", html, flags=re.S)
    assert not bad
    assert not re.search("[–—]|&[mn]dash;", html)


def test_no_real_retailer_names_in_page_text():
    assert not [(w, t) for w, t in _app_strings() if REAL_NAMES.search(t)]


def test_filters_and_rows_use_labels():
    from app.data import PAIRS
    from app.filters import RETAILER_OPTIONS

    labels = {o["label"] for o in RETAILER_OPTIONS}
    assert "National mass retailer" in labels and "Regional Group" in labels
    assert set(PAIRS["retailer_name"]) == labels
    assert not REAL_NAMES.search(" ".join(labels))


def test_synthetic_notice_is_at_the_top():
    from app.layout import _build_intro

    intro = str(_build_intro())
    assert "Synthetic data" in intro and "six silent weeks" in intro


def test_acv_footnote_says_tier_weighted():
    from app.views.trends import layout

    text = str(layout())
    assert "weighted by store volume tier" in text
    assert "not true all-commodity volume" in text
    assert "all-commodity-volume-weighted" not in text


def test_rebuild_notice_is_under_both_headlines():
    from app.components import REBUILD_NOTICE
    from app.views import door_count, scorecard

    for view in (door_count, scorecard):
        text = str(view.layout())
        assert REBUILD_NOTICE in text
        assert text.index("hero-number") < text.index(REBUILD_NOTICE)


def test_slow_leak_section_says_none_found(monkeypatch):
    import json

    from app.filters import DEFAULT_FILTER_STATE
    from app.views import trends

    monkeypatch.setattr(trends, "_compute_slow_leak_annotations", lambda *a: [])
    children = trends._update_trends_charts(json.dumps(DEFAULT_FILTER_STATE), "trends")[2]
    text = str(children)
    assert "Slow-Leak Watch" in text and "None found in this period." in text


def test_synthetic_notice_sits_above_both_headline_numbers():
    from app.components import SYNTHETIC_NOTICE
    from app.views import door_count, scorecard

    for view in (door_count, scorecard):
        text = str(view.layout())
        assert text.index(SYNTHETIC_NOTICE) < text.index("hero-number")


def test_every_gap_bar_shows_count_and_percentage():
    from app.views.door_count import _build_gap_chart

    rows = [
        {"retailer_name": "A", "authorized_pairs": 200, "scanning_pairs": 195},
        {"retailer_name": "B", "authorized_pairs": 100, "scanning_pairs": 100},
        {"retailer_name": "C", "authorized_pairs": 400, "scanning_pairs": 350},
    ]
    bar = _build_gap_chart(rows, "retailer_name").data[0]
    assert list(bar.x) == [0, 5, 50]
    assert list(bar.text) == ["0 (0.0%)", "5 (2.5%)", "50 (12.5%)"]


def test_changes_are_written_in_points():
    assert not [(w, t) for w, t in _app_strings() if re.search(r"\bpp\b", t)]
    html = (ROOT / "app/templates/scorecard.html").read_text(encoding="utf-8")
    assert not re.search(r"\bpp\b", html)


def test_hero_dollars_are_plain_text():
    import inspect

    from app.views import door_count

    assert "html.B(" not in inspect.getsource(door_count)


def test_tier_weighted_measure_is_never_called_acv_percent():
    assert not [(w, t) for w, t in _app_strings() if "ACV%" in t]
    assert "ACV%" not in (ROOT / "app/templates/scorecard.html").read_text(encoding="utf-8")


def test_dollar_card_leads_with_the_count(monkeypatch):
    import json

    from app.views import door_count

    value = {"pairs": 124, "valued": 124, "annual": 668_854, "per_pair_week": 103.73}
    monkeypatch.setattr(door_count, "gap_value", lambda auth: value)
    lead, sentence, flag, _ = door_count._update_revenue_at_risk(json.dumps({}), "door-count")
    assert lead == "124 authorized pairs not scanning"
    assert "$669K a year" in sentence and "probably too high" in flag
