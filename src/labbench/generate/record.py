"""Synthetic patient-record generator. CLAUDE-OWNED. Spec: docs/SPEC.md §3.

Deterministic: same (seed, knobs) -> identical PatientRecord.
No network, no imports from labbench.render / validate / eval.
"""

from __future__ import annotations

from labbench.schemas import Knobs, PatientRecord


def generate_record(seed: int, knobs: Knobs) -> PatientRecord:
    """Build one synthetic record.

    - Faker for patient / physician / lab names (seed Faker with `seed`).
    - Lab-specific reference ranges: catalogue range jittered ±0–10%, rounded to `decimals`.
    - `knobs.n_dates` collection dates within 18 months; report_date = latest + 1–5 days.
    - 12–30 tests from catalogue panels; ~20–35% of values pushed out of range.
    - flag computed from value vs lab range ("H", "L" or "").
    - `knobs.corrections` results get printed_value (struck through) != value (true).
    - Assign `row` in render order (panel order, then catalogue order).
    """
    raise NotImplementedError("Phase 1 — see docs/PLAN.md")
