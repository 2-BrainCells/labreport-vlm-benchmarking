from datetime import date

import pytest

from labbench.config import alias_map
from labbench.score import normalise as n
from tests.human.helpers import call

pytestmark = pytest.mark.human


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("162", 162.0),
        ("162.0", 162.0),
        ("162 mg/dL", 162.0),
        ("1,250", 1250.0),
        ("5.6%", 5.6),
        (162, 162.0),
        ("abc", None),
        (None, None),
    ],
)
def test_parse_number(raw, expected):
    assert call(n.parse_number, raw) == expected


@pytest.mark.parametrize(
    "a,b", [("mg/dl", "mg/dL"), ("10^3/uL", "10³/µL"), ("10³/μL", "10³/µL"), (" mmol/L ", "mmol/L")]
)
def test_normalise_unit_equivalences(a, b):
    assert call(n.normalise_unit, a) == call(n.normalise_unit, b)


def test_normalise_unit_distinct():
    assert call(n.normalise_unit, "mg/dL") != call(n.normalise_unit, "mmol/L")


@pytest.mark.parametrize(
    "raw", ["2025-03-14", "14 Mar 2025", "14-Mar-2025", "Mar 14, 2025", "14/03/2025"]
)
def test_parse_date(raw):
    assert call(n.parse_date, raw) == date(2025, 3, 14)


def test_parse_date_garbage():
    assert call(n.parse_date, "yesterday-ish") is None


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("H", "H"),
        ("h", "H"),
        ("High", "H"),
        ("↑", "H"),
        ("L", "L"),
        ("Low", "L"),
        ("↓", "L"),
        (None, ""),
        ("", ""),
        ("none", ""),
        ("normal", ""),
        ("N", ""),
    ],
)
def test_normalise_flag(raw, expected):
    assert call(n.normalise_flag, raw) == expected


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("LDL", "LDL cholesterol"),
        ("  ldl-c ", "LDL cholesterol"),
        ("Hb", "Hemoglobin"),
        ("Something Else", "Something Else"),
    ],
)
def test_normalise_test_name(raw, expected):
    assert call(n.normalise_test_name, raw, alias_map()) == expected


@pytest.mark.parametrize(
    "a,b,d,expected",
    [(162, 162.0, 0, True), (5.6, 5.6, 1, True), (5.6, 5.7, 1, False), (0.95, 0.951, 2, True)],
)
def test_numbers_equal(a, b, d, expected):
    assert call(n.numbers_equal, a, b, d) is expected
