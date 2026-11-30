"""Question templates and the answer oracle. CLAUDE-OWNED. Spec: docs/SPEC.md §4.

The oracle computes answers from the PatientRecord ONLY.
Must never import labbench.render (enforced by tests/test_import_boundaries.py).
"""

from __future__ import annotations

import random

from labbench.schemas import PatientRecord, QType, Question


def make_questions(
    record: PatientRecord, rng: random.Random, qtypes: list[QType] | None = None
) -> list[Question]:
    """Return questions (with answers, referents and evidence cell ids) for one record.

    Use display names exactly as rendered. Skip any question that would be ambiguous
    (duplicate referents, equal values for `trend` unless the answer is "no change").
    `above_range` must be answerable when flags are hidden.
    """
    raise NotImplementedError("Phase 1 (value_lookup, flag_lookup), Phase 3 (rest)")
