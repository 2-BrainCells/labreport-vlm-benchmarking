"""A tiny hand-built record and tasks for scoring/taxonomy tests.

Rows (render order) and values (d1 = 2025-01-02, d2 = 2025-03-14):
    row 0  Glucose, fasting  d1=95    d2=110 (H)
    row 1  LDL cholesterol   d1=120   d2=162 (H; printed 158, corrected by hand to 162)
    row 2  HDL cholesterol   d1=45    d2=38 (L)
"""

from __future__ import annotations

from datetime import date

from labbench.schemas import (
    Knobs,
    Lab,
    LabResult,
    ModelResponse,
    Patient,
    PatientRecord,
    PrivateTask,
    Referents,
)

D1, D2 = date(2025, 1, 2), date(2025, 3, 14)


def _r(test_id, name, unit, d, v, lo, hi, flag, row, printed=None, decimals=0):
    return LabResult(
        test_id=test_id,
        display_name=name,
        unit=unit,
        collected=d,
        value=v,
        printed_value=printed,
        ref_low=lo,
        ref_high=hi,
        flag=flag,
        decimals=decimals,
        row=row,
    )


RECORD = PatientRecord(
    record_id="r_test",
    seed=0,
    patient=Patient(
        patient_id="P-1", name="Test Person", sex="F", dob=date(1980, 1, 1), physician="Dr Test"
    ),
    lab=Lab(name="Test Lab", address="1 Test Road"),
    report_date=date(2025, 3, 16),
    collection_dates=[D1, D2],
    results=[
        _r("glucose_fasting", "Glucose, fasting", "mg/dL", D1, 95, 70, 99, "", 0),
        _r("glucose_fasting", "Glucose, fasting", "mg/dL", D2, 110, 70, 99, "H", 0),
        _r("ldl", "LDL cholesterol", "mg/dL", D1, 120, 0, 129, "", 1),
        _r("ldl", "LDL cholesterol", "mg/dL", D2, 162, 0, 129, "H", 1, printed=158),
        _r("hdl", "HDL cholesterol", "mg/dL", D1, 45, 40, 90, "", 2),
        _r("hdl", "HDL cholesterol", "mg/dL", D2, 38, 40, 90, "L", 2),
    ],
    knobs=Knobs(n_dates=2, corrections=1),
)


def task(qtype, level, answer, tests=(), dates=(), cells=()):
    return PrivateTask(
        task_id=f"t_{qtype}",
        record_id=RECORD.record_id,
        seed=0,
        qtype=qtype,
        level=level,
        answer=answer,
        referents=Referents(tests=list(tests), dates=list(dates)),
        evidence_cells=list(cells),
        knobs=RECORD.knobs,
    )


LDL_D2 = task(
    "value_lookup",
    1,
    {"value": 162, "unit": "mg/dL"},
    tests=["LDL cholesterol"],
    dates=[D2],
    cells=[f"ldl|{D2}|value"],
)
HDL_FLAG_D2 = task("flag_lookup", 2, {"flag": "L"}, tests=["HDL cholesterol"], dates=[D2])
FLAGGED_H_D2 = task(
    "flagged_set", 2, {"tests": ["Glucose, fasting", "LDL cholesterol"]}, dates=[D2]
)


def resp(t: PrivateTask, parsed, raw="", parse_error=None):
    return ModelResponse(
        task_id=t.task_id,
        model="m",
        condition="image",
        prompt_hash="h",
        raw_text=raw,
        parsed=parsed,
        parse_error=parse_error,
    )
