"""Scoring. *** HUMAN-OWNED *** (see CLAUDE.md). Spec: docs/SPEC.md §9.

Acceptance tests: tests/human/test_score.py
"""

from __future__ import annotations

from collections.abc import Hashable

from labbench.schemas import ModelResponse, PrivateTask, ScoreRow


def set_prf(predicted: set[Hashable], expected: set[Hashable]) -> tuple[float, float, float]:
    """Precision, recall, F1. Convention: both empty -> (1.0, 1.0, 1.0);
    predicted empty but expected not -> (1.0, 0.0, 0.0)? Decide, document, test."""
    raise NotImplementedError("HUMAN-OWNED")


def score_response(
    response: ModelResponse, task: PrivateTask, aliases: dict[str, str], decimals: int | None = None
) -> ScoreRow:
    """Score one response against task.answer, by task.qtype:

    - value_lookup: numbers_equal(value) AND units match (after normalise_unit)
    - patient_field: normalised string / date equality
    - flag_lookup: normalise_flag equality
    - flagged_set: exact set of canonical test names; also fill precision/recall/f1
    - above_range: yes/no must match (value reported but not required to match)
    - trend: direction equality
    - abnormal_all: exact set of (test, date, flag) tuples; fill precision/recall/f1
    - response.parsed is None -> correct=False (error type assigned by taxonomy)

    Leave error_type=None here; taxonomy.classify_error fills it for wrong answers.
    """
    raise NotImplementedError("HUMAN-OWNED")
