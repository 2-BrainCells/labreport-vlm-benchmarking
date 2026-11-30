import pytest

from labbench.schemas import ErrorType as E
from labbench.score.taxonomy import classify_error
from tests.human.fixtures import FLAGGED_H_D2, HDL_FLAG_D2, LDL_D2, RECORD, resp
from tests.human.helpers import call

pytestmark = pytest.mark.human


@pytest.mark.parametrize(
    "parsed,expected",
    [
        (None, E.FORMAT_ERROR),
        ({"value": 110, "unit": "mg/dL"}, E.ROW_MISALIGNMENT),  # Glucose, row above, same date
        ({"value": 38, "unit": "mg/dL"}, E.ROW_MISALIGNMENT),  # HDL, row below, same date
        ({"value": 120, "unit": "mg/dL"}, E.DATE_CONFUSION),  # LDL, other date
        ({"value": 158, "unit": "mg/dL"}, E.CORRECTION_MISSED),  # struck-through value
        ({"value": 162, "unit": "mmol/L"}, E.UNIT_ERROR),
        ({"value": 999, "unit": "mg/dL"}, E.HALLUCINATION),
    ],
)
def test_value_lookup_errors(parsed, expected):
    r = resp(LDL_D2, parsed, parse_error=None if parsed else "no JSON")
    assert call(classify_error, r, LDL_D2, RECORD) == expected


def test_flag_error():
    assert (
        call(classify_error, resp(HDL_FLAG_D2, {"flag": "none"}), HDL_FLAG_D2, RECORD)
        == E.FLAG_ERROR
    )


def test_set_omission():
    r = resp(FLAGGED_H_D2, {"tests": ["Glucose, fasting"]})
    assert call(classify_error, r, FLAGGED_H_D2, RECORD) == E.OMISSION


def test_set_commission():
    r = resp(FLAGGED_H_D2, {"tests": ["Glucose, fasting", "LDL cholesterol", "HDL cholesterol"]})
    assert call(classify_error, r, FLAGGED_H_D2, RECORD) == E.COMMISSION
