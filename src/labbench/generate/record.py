"""Synthetic patient-record generator. CLAUDE-OWNED. Spec: docs/SPEC.md §3.

Deterministic: same (seed, knobs, n_tests) -> identical PatientRecord.
No network, no imports from labbench.render / validate / eval.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any

import numpy as np
from faker import Faker

from labbench.config import load_catalog
from labbench.schemas import Flag, Knobs, Lab, LabResult, Patient, PatientRecord

# Window for the most recent collection date; earlier dates fall within 18 months before it.
LATEST_MIN = date(2024, 1, 1)
LATEST_MAX = date(2025, 10, 31)
MAX_SPAN_DAYS = 548  # ~18 months
OUT_OF_RANGE_SHARE = (0.20, 0.35)
RANGE_JITTER = 0.10
LAB_SUFFIXES = ["Diagnostics", "Clinical Laboratories", "Pathology Services", "Medical Labs"]


def generate_record(seed: int, knobs: Knobs, n_tests: int = 12) -> PatientRecord:
    """Build one synthetic record.

    - Faker for patient / physician / lab names (Faker seeded with `seed`).
    - Lab-specific reference ranges: each bound shifted by up to ±10% of the range width.
    - `knobs.n_dates` collection dates within 18 months; report_date = latest + 1–5 days.
    - `n_tests` tests from catalogue panels; 20–35% of values pushed out of range.
    - flag computed from value vs lab range ("H", "L" or "").
    - `knobs.corrections` results get printed_value (struck through) != value (true).
    - `row` follows render order (panel order, then catalogue order).
    """
    catalog = [t for tests in load_catalog().values() for t in tests]
    if not 1 <= n_tests <= len(catalog):
        raise ValueError(f"n_tests={n_tests} outside 1..{len(catalog)} (catalogue size)")
    if knobs.n_dates < 1:
        raise ValueError("knobs.n_dates must be >= 1")

    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)
    fake = Faker("en_US")
    fake.seed_instance(seed)

    patient = _make_patient(rng, fake)
    lab = Lab(
        name=f"{fake.last_name()} {rng.choice(LAB_SUFFIXES)}",
        address=fake.address().replace("\n", ", "),
    )
    dates = _collection_dates(rng, knobs.n_dates)
    report_date = dates[-1] + timedelta(days=rng.randint(1, 5))

    chosen = [catalog[i] for i in sorted(rng.sample(range(len(catalog)), n_tests))]
    ranges = [_lab_range(t, rng) for t in chosen]

    n_values = n_tests * len(dates)
    n_out = round(rng.uniform(*OUT_OF_RANGE_SHARE) * n_values)
    out_slots = set(rng.sample(range(n_values), n_out))

    results: list[LabResult] = []
    for row, (test, (low, high)) in enumerate(zip(chosen, ranges, strict=True)):
        for j, d in enumerate(dates):
            slot = row * len(dates) + j
            if slot in out_slots:
                value = _out_of_range_value(test, low, high, rng)
            else:
                value = _in_range_value(test, low, high, rng, np_rng)
            results.append(
                LabResult(
                    test_id=test["id"],
                    display_name=test["name"],
                    unit=test["unit"],
                    collected=d,
                    value=value,
                    ref_low=low,
                    ref_high=high,
                    flag=compute_flag(value, low, high),
                    decimals=test["decimals"],
                    row=row,
                )
            )

    for i in rng.sample(range(len(results)), min(knobs.corrections, len(results))):
        r = results[i]
        r.printed_value = _misprint(r.value, r.decimals, rng)

    return PatientRecord(
        record_id=f"r{seed:06d}",
        seed=seed,
        patient=patient,
        lab=lab,
        report_date=report_date,
        collection_dates=dates,
        results=results,
        knobs=knobs,
    )


def compute_flag(value: float, low: float, high: float) -> Flag:
    """'H' above the range, 'L' below it, '' inside it (bounds count as inside)."""
    if value > high:
        return "H"
    if value < low:
        return "L"
    return ""


def _make_patient(rng: random.Random, fake: Faker) -> Patient:
    sex = rng.choice(["F", "M"])
    name = fake.name_female() if sex == "F" else fake.name_male()
    dob = date(1945, 1, 1) + timedelta(
        days=rng.randint(0, (date(2002, 12, 31) - date(1945, 1, 1)).days)
    )
    return Patient(
        patient_id=f"PT-{rng.randint(100000, 999999)}",
        name=name,
        sex=sex,
        dob=dob,
        physician=f"Dr. {fake.first_name()} {fake.last_name()}",
    )


def _collection_dates(rng: random.Random, n: int) -> list[date]:
    """n distinct dates, ascending, spanning at most MAX_SPAN_DAYS."""
    latest = LATEST_MIN + timedelta(days=rng.randint(0, (LATEST_MAX - LATEST_MIN).days))
    offsets = rng.sample(range(1, MAX_SPAN_DAYS + 1), n - 1)
    return sorted([latest] + [latest - timedelta(days=o) for o in offsets])


def _lab_range(test: dict[str, Any], rng: random.Random) -> tuple[float, float]:
    """Catalogue range with each bound shifted by up to ±10% of the range width, rounded to
    display precision. A lower bound of 0 (one-sided range, e.g. LDL) stays 0.

    Width-relative, not value-relative: ±10% of 135 would swamp Sodium's 135–145 range.
    """
    d = test["decimals"]
    low, high = test["ref"]
    width = high - low
    if low != 0:
        low = round(low + width * rng.uniform(-RANGE_JITTER, RANGE_JITTER), d)
    high = round(high + width * rng.uniform(-RANGE_JITTER, RANGE_JITTER), d)
    if not low < high:
        raise ValueError(f"degenerate range for {test['id']}: {low}..{high}")
    return low, high


def _in_range_value(
    test: dict[str, Any], low: float, high: float, rng: random.Random, np_rng: np.random.Generator
) -> float:
    """Sample from the test distribution until the rounded value lands in [low, high]."""
    d = test["decimals"]
    mean, sd = test["dist"]
    for _ in range(20):
        v = round(float(np_rng.normal(mean, sd)), d)
        if low <= v <= high:
            return v
    return round(rng.uniform(low, high), d)


def _out_of_range_value(test: dict[str, Any], low: float, high: float, rng: random.Random) -> float:
    """A value strictly outside [low, high]; low values only when they stay positive."""
    d = test["decimals"]
    step = 10**-d
    if rng.random() < 0.4:
        v = round(low * rng.uniform(0.6, 0.95), d)
        if v >= low:
            v = round(low - step, d)
        if v > 0:
            return v
    v = round(high * rng.uniform(1.05, 1.5), d)
    if v <= high:
        v = round(high + step, d)
    return v


def _misprint(value: float, decimals: int, rng: random.Random) -> float:
    """A plausible wrong printed value (5–25% off), different from the true value at display precision."""
    for _ in range(20):
        v = round(value * (1 + rng.choice([-1, 1]) * rng.uniform(0.05, 0.25)), decimals)
        if v != value and v > 0:
            return v
    return round(value + 10**-decimals, decimals)
