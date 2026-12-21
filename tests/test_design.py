"""The design pass's rules, kept by tests."""

import re
from datetime import datetime, timezone
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "insights" / "static"
FRONTEND = Path(__file__).resolve().parent.parent / "frontend" / "src"
# Glyphs (close crosses, carets, arrows) and badge numerals, not text.
GLYPH_RULES = (".caret", ".chip-x", ".sort-arrow", "-x ", "close", "arrow", "tabbar span", "bell-count", "unit-label")
GLYPH_SIZES = {"9px", "10px", "10.5px", "18px", "19px", "20px", "22px", "24px", "26px", "28px"}


def test_text_sizes_come_from_the_scale():
    stray = []
    for css in [*STATIC.glob("*.css"), *FRONTEND.rglob("*.css")]:
        for n, line in enumerate(css.read_text(encoding="utf-8").splitlines(), 1):
            if any(g in line for g in GLYPH_RULES):
                continue
            for size in re.findall(r"font-size:\s*([0-9.]+px)", line):
                if size not in GLYPH_SIZES:
                    stray.append(f"{css.name}:{n} {size}")
    assert stray == [], "Use var(--fs-…) for text sizes: " + ", ".join(stray)


def test_card_dates_read_like_dates():
    from insights.transitions import _md

    assert _md("2026-11-24") == "Nov 24"
    assert _md("") == ""


def test_attendance_read_note(app, monkeypatch):
    from insights import class_attendance as ca

    monkeypatch.setattr(ca, "_now", lambda: datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc))
    with app.app_context():
        assert ca._read_note("2026-12-20T15:05:00Z") == "Read from Blackbaud today at 7:05 AM"
        assert ca._read_note("2026-12-01T15:05:00Z") == "Read from Blackbaud on Dec 1 at 7:05 AM"
        assert ca._read_note("") == ""
