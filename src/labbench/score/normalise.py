"""Answer normalisation. *** HUMAN-OWNED *** (see CLAUDE.md). Spec: docs/SPEC.md §9.

Acceptance tests: tests/human/test_normalise.py
"""

from __future__ import annotations

from datetime import date

from labbench.schemas import Flag


def parse_number(x: str | float | None) -> float | None:
    """'162' / '162.0' / '162 mg/dL' / '1,250' / '5.6%' / 162 -> float; garbage -> None.

    Decide and document: what about '<0.1', '5.6–5.8', '1.2e3'?
    """
    raise NotImplementedError("HUMAN-OWNED")


def normalise_unit(u: str | None) -> str:
    """Canonical unit string: case-insensitive, strip spaces, 'µ'/'u'/'μ' unified,
    '10^3/uL' == '10³/µL', 'mg/dl' == 'mg/dL'. Return '' for None."""
    raise NotImplementedError("HUMAN-OWNED")


def parse_date(s: str | None) -> date | None:
    """Accept '2025-03-14', '14 Mar 2025', '14-Mar-2025', 'Mar 14, 2025', '14/03/2025'.

    Slash dates are DAY-FIRST (Indian/UK convention, matches the rendered reports).
    Unparseable -> None.
    """
    raise NotImplementedError("HUMAN-OWNED")


def normalise_flag(s: str | None) -> Flag:
    """'H', 'h', 'High', 'HIGH', '↑' -> 'H'; 'L', 'Low', '↓' -> 'L';
    None, '', 'none', 'normal', 'N' -> ''."""
    raise NotImplementedError("HUMAN-OWNED")


def normalise_test_name(s: str, aliases: dict[str, str]) -> str:
    """Map a model's test name to the canonical display name using `aliases`
    (lower-cased alias -> display name, see labbench.config.alias_map).
    Unknown names: return the stripped, whitespace-collapsed input unchanged."""
    raise NotImplementedError("HUMAN-OWNED")


def numbers_equal(a: float, b: float, decimals: int) -> bool:
    """Equal at the test's display precision (`decimals` places)."""
    raise NotImplementedError("HUMAN-OWNED")
