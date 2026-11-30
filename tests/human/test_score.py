import pytest

from labbench.config import alias_map
from labbench.score.score import score_response, set_prf
from tests.human.fixtures import FLAGGED_H_D2, HDL_FLAG_D2, LDL_D2, resp
from tests.human.helpers import call

pytestmark = pytest.mark.human


def test_set_prf_partial():
    assert call(set_prf, {"a", "b"}, {"a", "c"}) == pytest.approx((0.5, 0.5, 0.5))


def test_set_prf_both_empty():
    assert call(set_prf, set(), set()) == (1.0, 1.0, 1.0)


def test_value_lookup_correct_with_messy_formatting():
    row = call(
        score_response, resp(LDL_D2, {"value": "162", "unit": "mg/dl"}), LDL_D2, alias_map(), 0
    )
    assert row.correct


def test_value_lookup_wrong_unit():
    row = call(
        score_response, resp(LDL_D2, {"value": 162, "unit": "mmol/L"}), LDL_D2, alias_map(), 0
    )
    assert not row.correct


def test_flag_lookup():
    ok = call(score_response, resp(HDL_FLAG_D2, {"flag": "Low"}), HDL_FLAG_D2, alias_map())
    bad = call(score_response, resp(HDL_FLAG_D2, {"flag": "none"}), HDL_FLAG_D2, alias_map())
    assert ok.correct and not bad.correct


def test_flagged_set_with_aliases():
    r = resp(FLAGGED_H_D2, {"tests": ["LDL", "fasting glucose"]})
    row = call(score_response, r, FLAGGED_H_D2, alias_map())
    assert row.correct and row.f1 == pytest.approx(1.0)


def test_unparseable_is_incorrect():
    r = resp(LDL_D2, None, raw="I think it's about 160", parse_error="no JSON")
    row = call(score_response, r, LDL_D2, alias_map(), 0)
    assert not row.correct
