"""How values appear on the page. Shared by the answer oracle (generate.questions) and the
renderer, so question text and the rendered report always use identical strings without
either module importing the other.
"""

from __future__ import annotations

from datetime import date


def format_date(d: date) -> str:
    """Display format for dates on the report and in question text, e.g. '14 Mar 2025'."""
    return d.strftime("%d %b %Y")


def format_value(value: float, decimals: int) -> str:
    """Number exactly as printed, e.g. format_value(5.6, 1) -> '5.6'."""
    return f"{value:.{decimals}f}"


def format_range(low: float, high: float, decimals: int) -> str:
    """Reference range as printed, e.g. '70–99'."""
    return f"{format_value(low, decimals)}–{format_value(high, decimals)}"
