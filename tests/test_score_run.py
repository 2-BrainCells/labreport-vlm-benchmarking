"""score_run glue. The human-owned scorer is replaced by a stub, so these tests check only
loading, aggregation, baselines and error handling, not scoring rules."""

from datetime import date

import pytest

from labbench.analysis import score_run as sr
from labbench.schemas import Knobs, ModelResponse, PrivateTask, Referents, ScoreRow


def _task(tid: str, qtype: str, answer: dict, test: str = "TSH") -> PrivateTask:
    return PrivateTask(
        task_id=tid,
        record_id="r0",
        seed=0,
        qtype=qtype,
        level=1 if qtype == "value_lookup" else 2,
        answer=answer,
        referents=Referents(tests=[test], dates=[date(2025, 6, 7)]),
        evidence_cells=[],
        knobs=Knobs(),
    )


def _resp(tid: str, parsed: dict | None) -> ModelResponse:
    return ModelResponse(
        task_id=tid,
        model="m",
        condition="image",
        prompt_hash="h",
        raw_text="",
        parsed=parsed,
        parse_error=None if parsed is not None else "no JSON",
    )


TASKS = {
    "v1": _task("v1", "value_lookup", {"value": 5.35, "unit": "mIU/L"}),
    "f1": _task("f1", "flag_lookup", {"flag": "H"}),
    "f2": _task("f2", "flag_lookup", {"flag": "H"}),
    "f3": _task("f3", "flag_lookup", {"flag": "none"}),
}


@pytest.fixture
def exact_scorer(monkeypatch):
    """Stand-in for the human scorer: correct iff parsed == expected; records decimals."""
    seen = {}

    def fake(response, task, aliases, decimals=None):
        seen[task.task_id] = decimals
        return ScoreRow(
            task_id=task.task_id,
            model=response.model,
            condition=response.condition,
            correct=response.parsed == task.answer,
        )

    monkeypatch.setattr(sr, "score_response", fake)
    return seen


def test_majority_baseline():
    base = sr.majority_baseline(TASKS)
    assert base["flag_lookup"] == pytest.approx(2 / 3)  # always answering 'H'
    assert base["value_lookup"] == 1.0  # a single task is trivially its own majority


def test_score_and_summarise(exact_scorer):
    responses = [
        _resp("v1", {"value": 5.35, "unit": "mIU/L"}),
        _resp("f1", {"flag": "H"}),
        _resp("f2", {"flag": "none"}),
        _resp("f3", None),
    ]
    rows = sr.score_run(responses, TASKS, {}, sr.decimals_by_name())
    assert exact_scorer["v1"] == 2  # TSH is shown with 2 decimals in the catalogue
    summary = {s.qtype: s for s in sr.summarise(rows, responses, TASKS)}
    assert (summary["value_lookup"].correct, summary["value_lookup"].n) == (1, 1)
    flag = summary["flag_lookup"]
    assert (flag.correct, flag.n, flag.parse_errors) == (1, 3, 1)
    assert flag.accuracy == pytest.approx(1 / 3)
    assert "flag_lookup" in sr.format_table(list(summary.values()))


def test_unknown_task_is_an_error(exact_scorer):
    with pytest.raises(KeyError):
        sr.score_run([_resp("nope", {})], TASKS, {}, {})


def test_task_decimals_unknown_test():
    assert sr.task_decimals(_task("x", "flag_lookup", {}, test="Ferritin"), {"TSH": 2}) is None


def test_load_responses_keeps_last_row_per_key(tmp_path):
    empty, retried, other = (
        _resp("f1", None),
        _resp("f1", {"flag": "H"}),
        _resp("f2", {"flag": "L"}),
    )
    path = tmp_path / "run.jsonl"
    path.write_text("".join(r.model_dump_json() + "\n" for r in (empty, other, retried)))
    loaded = sr.load_responses(path)
    assert [(r.task_id, r.parsed) for r in loaded] == [("f2", {"flag": "L"}), ("f1", {"flag": "H"})]
