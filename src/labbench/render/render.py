"""Record -> HTML -> PDF -> PNG + RenderManifest. CLAUDE-OWNED. Spec: docs/SPEC.md §5.

Receives the record and knobs only: never questions or answers.
"""

from __future__ import annotations

from pathlib import Path

from labbench.schemas import PatientRecord, RenderManifest


def render_record(record: PatientRecord, out_dir: Path) -> RenderManifest:
    """Render one record.

    1. Fill `templates/report.html.j2` (choose styling from record.knobs).
    2. Print to PDF with Playwright (Chromium), A4.
    3. Record every `[data-cell]` element's page + bbox (PDF points, top-left origin)
       into RenderManifest.cells, and every stamp/signature/handwriting element into
       RenderManifest.overlays.
    4. Rasterise pages to PNG with pypdfium2 at knobs.dpi, then call degrade.degrade_page.
    """
    raise NotImplementedError("Phase 1 — see docs/PLAN.md")
