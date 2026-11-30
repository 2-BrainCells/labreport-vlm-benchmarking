"""Automatic error-type labelling. *** HUMAN-OWNED *** (see CLAUDE.md). Spec: docs/SPEC.md §9.

Scoring code may read the PatientRecord (it is not part of the independence claim).
Acceptance tests: tests/human/test_taxonomy.py

Rules (first match wins) — see the table in docs/SPEC.md §9:
format_error, row_misalignment, date_confusion, correction_missed, unit_error,
flag_error, range_error, omission, commission, hallucination, other.

Tip: before coding this, hand-label 50–100 real failures (docs/NOTES.md) and check
your rules reproduce your labels. Report rule-vs-human agreement in the write-up.
"""

from __future__ import annotations

from labbench.schemas import ErrorType, ModelResponse, PatientRecord, PrivateTask


def classify_error(response: ModelResponse, task: PrivateTask, record: PatientRecord) -> ErrorType:
    """Assign one ErrorType to a WRONG response. Only call for incorrect answers."""
    raise NotImplementedError("HUMAN-OWNED")
