"""Question templates and the answer oracle. CLAUDE-OWNED. Spec: docs/SPEC.md §4.

The oracle computes answers from the PatientRecord ONLY.
Must never import labbench.render (enforced by tests/test_import_boundaries.py).
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Callable

from labbench.display import format_date
from labbench.schemas import LabResult, Level, PatientRecord, QType, Question, Referents

IMPLEMENTED: tuple[QType, ...] = ("value_lookup", "flag_lookup")

VALUE_SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "number"}, "unit": {"type": "string"}},
    "required": ["value", "unit"],
    "additionalProperties": False,
}
FLAG_SCHEMA = {
    "type": "object",
    "properties": {"flag": {"type": "string", "enum": ["H", "L", "none"]}},
    "required": ["flag"],
    "additionalProperties": False,
}


def make_questions(
    record: PatientRecord,
    rng: random.Random,
    qtypes: list[QType] | None = None,
    n_per_type: int = 1,
    n_targeted: int = 0,
) -> list[Question]:
    """Return questions (with answers, referents and evidence cell ids) for one record.

    Up to `n_per_type` questions per qtype, each about a different result. Uses display
    names exactly as rendered and skips ambiguous referents (a test name shown on more
    than one row). Requesting a qtype that isn't built yet raises NotImplementedError.

    `n_targeted` adds, after the random ones, up to that many questions per failure mode
    seen in the first runs (docs/RUN_NOTES.md), each about a result not already asked:
    - focus="correction": value_lookup on a hand-corrected value (answer = the correction).
    - focus="neighbour_flag": flag_lookup on a result whose flag differs from a flag next
      to it (same row, adjacent date; or same date, adjacent row). Half target a flagged
      cell, half an unflagged one, so 'none' is not a safe constant answer.
    Random questions are drawn first, so n_targeted never changes them.
    """
    qtypes = list(qtypes or IMPLEMENTED)
    missing = [q for q in qtypes if q not in IMPLEMENTED]
    if missing:
        raise NotImplementedError(f"qtypes not implemented yet (Phase 3): {missing}")

    builders: dict[QType, Callable[[PatientRecord, random.Random, int], list[Question]]] = {
        "value_lookup": _value_lookup,
        "flag_lookup": _flag_lookup,
    }
    out: list[Question] = []
    for qtype in qtypes:
        out.extend(builders[qtype](record, rng, n_per_type))
    if n_targeted:
        if "value_lookup" in qtypes:
            out.extend(_correction_lookup(record, rng, n_targeted, _asked(out, "value_lookup")))
        if "flag_lookup" in qtypes:
            out.extend(_neighbour_flag(record, rng, n_targeted, _asked(out, "flag_lookup")))
    return out


def _asked(questions: list[Question], qtype: QType) -> set[tuple[str, object]]:
    return {(q.referents.tests[0], q.referents.dates[0]) for q in questions if q.qtype == qtype}


def _unambiguous_results(record: PatientRecord) -> list[LabResult]:
    """Results whose display name appears on exactly one row."""
    distinct_rows = {(r.display_name, r.row) for r in record.results}
    rows_per_name = Counter(name for name, _ in distinct_rows)
    return [r for r in record.results if rows_per_name[r.display_name] == 1]


def _cell(r: LabResult, field: str) -> str:
    return f"{r.test_id}|{r.collected.isoformat()}|{field}"


def _row_cell(r: LabResult, field: str) -> str:
    """Cells that belong to the row, not to a date column (name, unit, range)."""
    return f"{r.test_id}||{field}"


def _question(
    qtype: QType,
    level: Level,
    text: str,
    schema: dict,
    answer: dict,
    r: LabResult,
    cells: list[str],
) -> Question:
    return Question(
        qtype=qtype,
        level=level,
        text=text,
        output_schema=schema,
        answer=answer,
        referents=Referents(tests=[r.display_name], dates=[r.collected]),
        evidence_cells=cells,
    )


def _value_lookup(record: PatientRecord, rng: random.Random, n: int) -> list[Question]:
    pool = _unambiguous_results(record)
    return [_value_question(r) for r in rng.sample(pool, min(n, len(pool)))]


def _value_question(r: LabResult) -> Question:
    text = f"What is the {r.display_name} result collected on {format_date(r.collected)}?"
    answer = {"value": r.value, "unit": r.unit}
    cells = [_row_cell(r, "name"), _cell(r, "value"), _row_cell(r, "unit")]
    return _question("value_lookup", 1, text, VALUE_SCHEMA, answer, r, cells)


def _flag_question(r: LabResult) -> Question:
    text = f"What flag is shown for {r.display_name} on {format_date(r.collected)}?"
    answer = {"flag": r.flag or "none"}
    cells = [_row_cell(r, "name"), _cell(r, "value")] + ([_cell(r, "flag")] if r.flag else [])
    return _question("flag_lookup", 2, text, FLAG_SCHEMA, answer, r, cells)


def _correction_lookup(
    record: PatientRecord, rng: random.Random, n: int, asked: set
) -> list[Question]:
    """value_lookup on hand-corrected results: the printed value is struck through and the
    expected answer is the handwritten correction."""
    pool = [
        r
        for r in _unambiguous_results(record)
        if r.printed_value is not None and (r.display_name, r.collected) not in asked
    ]
    chosen = rng.sample(pool, min(n, len(pool)))
    return [_value_question(r).model_copy(update={"focus": "correction"}) for r in chosen]


def _neighbour_flag(
    record: PatientRecord, rng: random.Random, n: int, asked: set
) -> list[Question]:
    """flag_lookup on results next to a cell with a different flag (see make_questions)."""
    if not record.knobs.show_flags:
        return []
    dates = sorted({r.collected for r in record.results})
    rows = sorted({r.row for r in record.results})
    at = {(r.row, r.collected): r for r in record.results}

    def neighbours(r: LabResult) -> list[LabResult]:
        di, ri = dates.index(r.collected), rows.index(r.row)
        spots = [(r.row, dates[i]) for i in (di - 1, di + 1) if 0 <= i < len(dates)]
        spots += [(rows[i], r.collected) for i in (ri - 1, ri + 1) if 0 <= i < len(rows)]
        return [at[s] for s in spots if s in at]

    pool = [
        r
        for r in _unambiguous_results(record)
        if (r.display_name, r.collected) not in asked
        and any(nb.flag != r.flag for nb in neighbours(r))
    ]
    flagged = [r for r in pool if r.flag]
    unflagged = [r for r in pool if not r.flag]
    out = []
    for _ in range(n):
        want_flagged = rng.random() < 0.5
        source = flagged if (want_flagged and flagged) or not unflagged else unflagged
        if not source:
            break
        r = source.pop(rng.randrange(len(source)))
        out.append(_flag_question(r).model_copy(update={"focus": "neighbour_flag"}))
    return out


def _flag_lookup(record: PatientRecord, rng: random.Random, n: int) -> list[Question]:
    """Each question targets a flagged or an unflagged result with probability 1/2, so a
    constant answer ('none' or 'H') can't score well.

    Skipped when flags are hidden: "what flag is shown" would always be 'none'.
    """
    if not record.knobs.show_flags:
        return []
    pool = _unambiguous_results(record)
    flagged = [r for r in pool if r.flag]
    unflagged = [r for r in pool if not r.flag]
    out = []
    for _ in range(n):
        want_flagged = rng.random() < 0.5
        source = flagged if (want_flagged and flagged) or not unflagged else unflagged
        if not source:
            break
        r = source.pop(rng.randrange(len(source)))
        out.append(_flag_question(r))
    return out
