"""Data contracts between pipeline stages. See docs/SPEC.md.

Change these deliberately: other modules (including human-owned ones) depend on them.
"""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field

Flag = Literal["H", "L", ""]
Level = Literal[1, 2, 3, 4]
QType = Literal[
    "value_lookup",
    "patient_field",
    "flag_lookup",
    "flagged_set",
    "above_range",
    "trend",
    "abnormal_all",
]
Condition = Literal["image", "ocr_text", "json_record", "none"]


# ---------- knobs ----------


class Knobs(BaseModel):
    table_style: Literal["ruled", "borderless", "zebra"] = "ruled"
    merged_headers: bool = False
    n_dates: int = 1
    pages: int = 1
    show_flags: bool = True
    stamp: Literal["none", "near_table", "over_table"] = "none"
    corrections: int = 0
    noise: Literal["clean", "light", "heavy"] = "clean"
    rotation_deg: float = 0.0
    dpi: int = 200


# ---------- hidden record ----------


class Patient(BaseModel):
    patient_id: str
    name: str
    sex: Literal["F", "M"]
    dob: date
    physician: str


class Lab(BaseModel):
    name: str
    address: str


class LabResult(BaseModel):
    test_id: str  # catalogue id, never shown to models
    display_name: str  # exactly as rendered
    unit: str
    collected: date
    value: float  # the TRUE value (the corrected one if a correction exists)
    printed_value: float | None = None  # struck-through original, if corrected
    ref_low: float
    ref_high: float
    flag: Flag
    decimals: int
    row: int  # 0-based row index in the rendered table (render order)


class PatientRecord(BaseModel):
    record_id: str
    seed: int
    patient: Patient
    lab: Lab
    report_date: date
    collection_dates: list[date]
    results: list[LabResult]
    knobs: Knobs


# ---------- questions / tasks ----------


class Referents(BaseModel):
    """What the question points at, in display terms. Used by the validator to locate evidence."""

    tests: list[str] = Field(default_factory=list)  # display names
    dates: list[date] = Field(default_factory=list)
    patient_field: str | None = None


Focus = Literal["random", "correction", "neighbour_flag"]


class Question(BaseModel):
    qtype: QType
    level: Level
    # How the referent was chosen: at random, or aimed at a known failure mode
    # (a hand-corrected value; a cell next to one with a different flag). SPEC §4.
    focus: Focus = "random"
    text: str
    output_schema: dict[str, Any]  # JSON Schema shown to the model
    answer: dict[str, Any]  # expected answer, matches output_schema
    referents: Referents
    evidence_cells: list[str] = Field(default_factory=list)  # "<test_id>|<date>|<field>"


class PublicTask(BaseModel):
    """Everything a model may see. Nothing else."""

    task_id: str
    images: list[str]  # paths relative to data/
    question: str
    output_schema: dict[str, Any]
    instructions: str


class PrivateTask(BaseModel):
    task_id: str
    record_id: str
    seed: int
    qtype: QType
    level: Level
    focus: Focus = "random"
    answer: dict[str, Any]
    referents: Referents
    evidence_cells: list[str]
    knobs: Knobs
    split: Literal["main", "sweep", "train"] = "main"
    sweep_knob: str | None = None
    validation: ValidationResult | None = None


# ---------- render ----------


class Box(BaseModel):
    page: int  # 0-based
    x0: float
    y0: float
    x1: float
    y1: float  # PDF points, origin top-left (pdfplumber convention)


class CellBox(BaseModel):
    cell_id: str  # "<test_id>|<date>|<field>", field in {name, value, printed, unit, range, flag}
    box: Box
    text: str  # text as rendered


class Overlay(BaseModel):
    kind: Literal["stamp", "signature", "handwriting", "strikethrough"]
    box: Box


class RenderManifest(BaseModel):
    record_id: str
    pdf_path: str
    png_paths: list[str]  # degraded images, one per page
    page_size_pt: tuple[float, float]
    cells: list[CellBox]
    overlays: list[Overlay]
    knobs: Knobs
    # Signed rotation applied to each degraded page (degrees, counter-clockwise positive,
    # about the page centre). Cell boxes are in unrotated PDF coordinates.
    page_rotation_deg: list[float] = Field(default_factory=list)


# ---------- validation ----------


class ValidationResult(BaseModel):
    status: Literal["keep", "drop", "flag"]
    reasons: list[str] = Field(default_factory=list)
    rederived_answer: dict[str, Any] | None = None
    max_overlap: float | None = None
    min_ocr_confidence: float | None = None


PrivateTask.model_rebuild()


# ---------- eval / scoring ----------


class ModelResponse(BaseModel):
    task_id: str
    model: str
    condition: Condition
    prompt_hash: str
    raw_text: str
    finish_reason: str | None = None  # provider's stop reason ("stop", "length", ...)
    parsed: dict[str, Any] | None = None
    parse_error: str | None = None
    latency_s: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    cached: bool = False


class ErrorType(str, Enum):
    FORMAT_ERROR = "format_error"
    ROW_MISALIGNMENT = "row_misalignment"
    DATE_CONFUSION = "date_confusion"
    CORRECTION_MISSED = "correction_missed"
    UNIT_ERROR = "unit_error"
    FLAG_ERROR = "flag_error"
    RANGE_ERROR = "range_error"
    OMISSION = "omission"
    COMMISSION = "commission"
    HALLUCINATION = "hallucination"
    OTHER = "other"


class ScoreRow(BaseModel):
    task_id: str
    model: str
    condition: Condition
    correct: bool
    precision: float | None = None  # set answers only
    recall: float | None = None
    f1: float | None = None
    error_type: ErrorType | None = None  # None when correct
    detail: str | None = None
