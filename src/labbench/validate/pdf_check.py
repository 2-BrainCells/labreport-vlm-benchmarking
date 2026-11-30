"""Independent validator. *** HUMAN-OWNED *** (see CLAUDE.md). Spec: docs/SPEC.md §6.

This module is the evidence for the claim "reference answers are validated independently
of the generator". It must NEVER import labbench.generate or read the PatientRecord.
Allowed inputs: the rendered PDF, the degraded PNGs, the RenderManifest, and the
PrivateTask (expected answer + referents + evidence cell ids).

Hints
-----
- pdfplumber: `page.extract_words(keep_blank_chars=False, use_text_flow=True)` gives
  words with x0, x1, top, bottom. Group words into rows by `top` (tolerance ~3pt),
  then find the row whose leftmost words match a referent test name.
- Find the column for a referent date by locating the header word(s) for that date and
  taking the x-range of the header cell; the value is the word(s) in that x-range on
  the test's row. Mind multi-page tables: the row may be on page 2.
- Handwritten corrections: the struck-through number and the handwritten number sit in
  the same cell. Decide how to tell them apart (font name in pdfplumber's `chars`
  is one route) and document your choice.
- Overlap = area(cell ∩ overlay) / area(cell). Boxes are PDF points, top-left origin.
- OCR: crop the evidence region from the degraded PNG (convert points -> pixels with
  dpi / 72, and account for rotation_deg if you rotate after rendering), run
  `pytesseract.image_to_data(..., output_type=Output.DICT)` and take the min word conf.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from labbench.schemas import Box, PrivateTask, RenderManifest, ValidationResult


def rederive_answer(pdf_path: Path, task: PrivateTask) -> dict[str, Any] | None:
    """Re-read the answer to `task` directly from the PDF text layer.

    Return a dict in the same shape as `task.answer`, or None if the evidence
    can't be located (which should lead to `drop`).
    """
    raise NotImplementedError("HUMAN-OWNED")


def evidence_boxes(manifest: RenderManifest, task: PrivateTask) -> list[Box]:
    """Boxes of every cell listed in task.evidence_cells (from the manifest)."""
    raise NotImplementedError("HUMAN-OWNED")


def box_overlap_fraction(cell: Box, overlay: Box) -> float:
    """area(cell ∩ overlay) / area(cell); 0.0 if on different pages or disjoint."""
    raise NotImplementedError("HUMAN-OWNED")


def max_overlay_overlap(manifest: RenderManifest, task: PrivateTask) -> float:
    """Largest overlap fraction between any evidence cell and any overlay."""
    raise NotImplementedError("HUMAN-OWNED")


def min_ocr_confidence(manifest: RenderManifest, task: PrivateTask) -> float | None:
    """Lowest Tesseract word confidence over the evidence regions in the degraded PNGs."""
    raise NotImplementedError("HUMAN-OWNED")


def validate_task(
    manifest: RenderManifest,
    task: PrivateTask,
    max_overlap: float = 0.15,
    ocr_min_confidence: float = 60.0,
) -> ValidationResult:
    """Combine the checks:
    - rederived answer != task.answer (after normalisation) -> drop
    - max overlay overlap > max_overlap                       -> drop
    - min OCR confidence < ocr_min_confidence                 -> flag
    - otherwise                                               -> keep
    Record every reason in ValidationResult.reasons.
    """
    raise NotImplementedError("HUMAN-OWNED")
