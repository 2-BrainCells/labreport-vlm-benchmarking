import random

import pytest

from labbench.config import preset
from labbench.display import format_date
from labbench.generate.questions import make_questions
from labbench.generate.record import compute_flag, generate_record
from labbench.schemas import Knobs

SEEDS = range(40)


def test_record_is_deterministic():
    a = generate_record(3, preset("easy"))
    b = generate_record(3, preset("easy"))
    assert a.model_dump_json() == b.model_dump_json()
    assert generate_record(4, preset("easy")).model_dump_json() != a.model_dump_json()


@pytest.mark.parametrize("seed", SEEDS)
def test_record_invariants(seed):
    r = generate_record(seed, preset("easy"))
    assert len(r.results) == 12 and len(r.collection_dates) == 1
    assert 1 <= (r.report_date - r.collection_dates[-1]).days <= 5
    rows = [x.row for x in r.results]
    assert rows == sorted(rows) and set(rows) == set(range(12))
    for x in r.results:
        assert x.value > 0
        assert x.flag == compute_flag(x.value, x.ref_low, x.ref_high)
        assert round(x.value, x.decimals) == x.value
        assert round(x.ref_low, x.decimals) == x.ref_low and x.ref_low < x.ref_high
        assert x.printed_value is None  # easy preset: no corrections


def test_out_of_range_share_is_in_spec():
    flagged = total = 0
    for seed in SEEDS:
        res = generate_record(seed, preset("easy")).results
        flagged += sum(bool(x.flag) for x in res)
        total += len(res)
    assert 0.18 <= flagged / total <= 0.37


def test_multi_date_and_corrections():
    r = generate_record(11, Knobs(n_dates=5, corrections=3))
    dates = r.collection_dates
    assert len(set(dates)) == 5 and dates == sorted(dates)
    assert (dates[-1] - dates[0]).days <= 548
    corrected = [x for x in r.results if x.printed_value is not None]
    assert len(corrected) == 3
    assert all(x.printed_value != x.value for x in corrected)


def test_too_many_tests_is_an_error():
    with pytest.raises(ValueError):
        generate_record(0, Knobs(), n_tests=99)


def test_questions_are_deterministic():
    r = generate_record(5, preset("easy"))
    a = make_questions(r, random.Random(1))
    b = make_questions(r, random.Random(1))
    assert [q.model_dump_json() for q in a] == [q.model_dump_json() for q in b]


@pytest.mark.parametrize("seed", SEEDS)
def test_answers_match_record(seed):
    r = generate_record(seed, preset("easy"))
    by_key = {(x.display_name, x.collected): x for x in r.results}
    qs = make_questions(r, random.Random(seed), n_per_type=3)
    assert {q.qtype for q in qs} == {"value_lookup", "flag_lookup"}
    for q in qs:
        (name,), (d,) = q.referents.tests, q.referents.dates
        x = by_key[(name, d)]
        assert name in q.text and format_date(d) in q.text
        assert set(q.answer) == set(q.output_schema["required"])
        if q.qtype == "value_lookup":
            assert q.answer == {"value": x.value, "unit": x.unit} and q.level == 1
        else:
            assert q.answer == {"flag": x.flag or "none"} and q.level == 2
        assert f"{x.test_id}|{d.isoformat()}|value" in q.evidence_cells


def test_flag_questions_cover_both_answers():
    answers = {
        q.answer["flag"]
        for seed in SEEDS
        for q in make_questions(
            generate_record(seed, preset("easy")), random.Random(seed), ["flag_lookup"]
        )
    }
    assert "none" in answers and answers & {"H", "L"}


def test_no_flag_questions_when_flags_hidden():
    r = generate_record(1, Knobs(show_flags=False))
    assert make_questions(r, random.Random(1), ["flag_lookup"]) == []


def test_unimplemented_qtype_raises():
    r = generate_record(1, Knobs())
    with pytest.raises(NotImplementedError):
        make_questions(r, random.Random(1), ["trend"])
