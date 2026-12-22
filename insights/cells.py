"""Spreadsheet cells that can't run as formulas.

A downloaded CSV opened in Excel or Google Sheets treats a cell starting with
=, +, -, @ (or a tab or carriage return before one) as a formula, so text that
people typed (a student's answer, a course name) could run as one. Such a cell
gets a leading apostrophe, which spreadsheets show as plain text. Plain numbers
(including negative ones) are left alone.
"""

from __future__ import annotations

import re

_TRIGGERS = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"-?\d+(\.\d+)?")


def safe_cell(v) -> str:
    s = "" if v is None else str(v)
    if s[:1] in _TRIGGERS and not _NUMBER.fullmatch(s):
        return "'" + s
    return s


def safe_row(row) -> list[str]:
    return [safe_cell(v) for v in row]
