"""Record -> HTML -> PDF -> PNG + RenderManifest. CLAUDE-OWNED. Spec: docs/SPEC.md §5.

Receives the record and knobs only: never questions or answers.

How cell boxes are measured: the template is printed twice by Chromium. In the measuring
pass every evidence cell is wrapped in an invisible link; Chromium writes each link's exact
rectangle (page + position) into the PDF, which pdfplumber reads back. The clean pass has
no links and is the PDF we keep, so internal test ids never appear in the published PDF.
Both passes have identical layout (tests/test_render.py checks this).
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Self
from urllib.parse import unquote

import jinja2
import pdfplumber
import pypdfium2 as pdfium
from playwright.sync_api import Browser, Playwright, sync_playwright

from labbench.config import DATA_DIR
from labbench.display import format_date, format_range, format_value
from labbench.render.degrade import degrade_page
from labbench.schemas import Box, CellBox, Knobs, PatientRecord, RenderManifest

TEMPLATES = Path(__file__).resolve().parent / "templates"
LINK_PREFIX = "https://cell.invalid/"

_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATES),
    autoescape=True,
    undefined=jinja2.StrictUndefined,
)


class RenderError(RuntimeError):
    """The rendered document doesn't match the record (layout overflow, missing cell...)."""


class Renderer:
    """Holds one Chromium instance for many renders. Use as a context manager."""

    def __enter__(self) -> Self:
        self._pw: Playwright = sync_playwright().start()
        self.browser: Browser = self._pw.chromium.launch()
        return self

    def __exit__(self, *exc: object) -> None:
        self.browser.close()
        self._pw.stop()

    def render(self, record: PatientRecord, out_dir: Path) -> RenderManifest:
        """Render one record into out_dir/<record_id>/ and return its manifest."""
        knobs = record.knobs
        check_supported(knobs)
        rec_dir = Path(out_dir) / record.record_id
        rec_dir.mkdir(parents=True, exist_ok=True)

        context = template_context(record)
        template = _env.get_template("report.html.j2")
        clean_pdf = self._print(template.render(**context, measure=False))
        measure_pdf = self._print(template.render(**context, measure=True))

        pdf_path = rec_dir / "report.pdf"
        pdf_path.write_bytes(clean_pdf)
        cells, page_size, n_pages = measure_cells(measure_pdf, expected_cell_texts(context))
        if n_pages != knobs.pages:
            raise RenderError(
                f"{record.record_id}: rendered {n_pages} pages, knobs.pages={knobs.pages}"
            )

        png_paths = []
        for i, raw_png in enumerate(rasterise(pdf_path, knobs.dpi, rec_dir)):
            out = degrade_page(raw_png, knobs, record.seed * 100 + i, rec_dir / f"page{i}.png")
            png_paths.append(_rel(out))

        manifest = RenderManifest(
            record_id=record.record_id,
            pdf_path=_rel(pdf_path),
            png_paths=png_paths,
            page_size_pt=page_size,
            cells=cells,
            overlays=[],  # stamps / signatures / handwriting boxes arrive in Phase 2
            knobs=knobs,
        )
        (rec_dir / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return manifest

    def _print(self, html: str) -> bytes:
        page = self.browser.new_page()
        try:
            page.set_content(html, wait_until="load")
            return page.pdf(format="A4", prefer_css_page_size=True, print_background=True)
        finally:
            page.close()


def render_record(record: PatientRecord, out_dir: Path) -> RenderManifest:
    """Render one record (starts and stops its own browser; use Renderer for batches)."""
    with Renderer() as r:
        return r.render(record, out_dir)


def check_supported(knobs: Knobs) -> None:
    """Fail loudly on knob values the Phase-1 renderer can't produce yet."""
    unsupported = []
    if knobs.merged_headers:
        unsupported.append("merged_headers=true")
    if knobs.pages != 1:
        unsupported.append(f"pages={knobs.pages}")
    if knobs.stamp != "none":
        unsupported.append(f"stamp={knobs.stamp}")
    if knobs.rotation_deg != 0:
        # degrade.py can rotate, but the validator's legibility check can't map cell boxes
        # onto a rotated page yet (validate/pdf_check.py, human-owned), so a rotated set
        # couldn't be validated.
        unsupported.append(f"rotation_deg={knobs.rotation_deg} (validator can't check it yet)")
    if unsupported:
        raise NotImplementedError(f"renderer does not support {unsupported} yet (Phase 2)")


def template_context(record: PatientRecord) -> dict[str, Any]:
    """Everything the template prints, already formatted as display strings."""
    by_row: dict[int, list] = {}
    for r in record.results:
        by_row.setdefault(r.row, []).append(r)

    rows = []
    for row_idx in sorted(by_row):
        results = sorted(by_row[row_idx], key=lambda r: r.collected)
        first = results[0]
        rows.append(
            {
                "test_id": first.test_id,
                "display_name": first.display_name,
                "unit": first.unit,
                "range_text": format_range(first.ref_low, first.ref_high, first.decimals),
                "cells": [
                    {
                        "iso": r.collected.isoformat(),
                        "value_text": format_value(r.value, r.decimals),
                        "printed_text": None
                        if r.printed_value is None
                        else format_value(r.printed_value, r.decimals),
                        "flag": r.flag,
                    }
                    for r in results
                ],
            }
        )
    p = record.patient
    return {
        "lab": record.lab,
        "report_date": format_date(record.report_date),
        "patient": {
            "name": p.name,
            "patient_id": p.patient_id,
            "dob": format_date(p.dob),
            "sex": p.sex,
            "physician": p.physician,
        },
        "dates": [{"iso": d.isoformat(), "text": format_date(d)} for d in record.collection_dates],
        "rows": rows,
        "knobs": record.knobs,
    }


def expected_cell_texts(context: dict[str, Any]) -> dict[str, str]:
    """cell_id -> text the template prints for it. Mirrors the cell() calls in the template."""
    p = context["patient"]
    out = {
        "patient|name": p["name"],
        "patient|id": p["patient_id"],
        "patient|dob": p["dob"],
        "patient|sex": p["sex"],
        "patient|physician": p["physician"],
    }
    for d in context["dates"]:
        out[f"header|{d['iso']}"] = d["text"]
    show_flags = context["knobs"].show_flags
    for row in context["rows"]:
        tid = row["test_id"]
        out[f"{tid}||name"] = row["display_name"]
        out[f"{tid}||unit"] = row["unit"]
        out[f"{tid}||range"] = row["range_text"]
        for c in row["cells"]:
            out[f"{tid}|{c['iso']}|value"] = c["value_text"]
            if c["printed_text"] is not None:
                out[f"{tid}|{c['iso']}|printed"] = c["printed_text"]
            if show_flags and c["flag"]:
                out[f"{tid}|{c['iso']}|flag"] = c["flag"]
    return out


def measure_cells(
    measure_pdf: bytes, expected: dict[str, str]
) -> tuple[list[CellBox], tuple[float, float], int]:
    """Read link rectangles from the measuring PDF; check each box holds the expected text.

    Returns (cells, page size in points, number of pages).
    """
    boxes: dict[str, Box] = {}
    with pdfplumber.open(io.BytesIO(measure_pdf)) as pdf:
        page_size = (float(pdf.pages[0].width), float(pdf.pages[0].height))
        n_pages = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages):
            for link in page.hyperlinks:
                uri = link.get("uri") or ""
                if not uri.startswith(LINK_PREFIX):
                    continue
                cell_id = unquote(uri[len(LINK_PREFIX) :])
                box = Box(
                    page=page_no, x0=link["x0"], y0=link["top"], x1=link["x1"], y1=link["bottom"]
                )
                boxes[cell_id] = _union(boxes[cell_id], box) if cell_id in boxes else box

            for cell_id, box in boxes.items():
                if box.page != page_no:
                    continue
                got = page.within_bbox(_padded(box, page)).extract_text()
                if _squash(got) != _squash(expected.get(cell_id, "")):
                    raise RenderError(
                        f"cell {cell_id}: PDF shows {got!r}, expected {expected.get(cell_id)!r}"
                    )

    missing = sorted(set(expected) - set(boxes))
    extra = sorted(set(boxes) - set(expected))
    if missing or extra:
        raise RenderError(f"cell mismatch: missing={missing[:5]} extra={extra[:5]}")
    cells = [CellBox(cell_id=cid, box=boxes[cid], text=expected[cid]) for cid in expected]
    return cells, page_size, n_pages


def rasterise(pdf_path: Path, dpi: int, out_dir: Path) -> list[Path]:
    """Render every PDF page to an undamaged PNG at `dpi`."""
    out = []
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        for i in range(len(pdf)):
            path = out_dir / f"page{i}_clean.png"
            pdf[i].render(scale=dpi / 72).to_pil().save(path)
            out.append(path)
    finally:
        pdf.close()
    return out


def _union(a: Box, b: Box) -> Box:
    """A link that wraps onto two lines yields two rectangles; merge them."""
    if a.page != b.page:
        raise RenderError("a cell was split across pages")
    return Box(
        page=a.page, x0=min(a.x0, b.x0), y0=min(a.y0, b.y0), x1=max(a.x1, b.x1), y1=max(a.y1, b.y1)
    )


def _padded(box: Box, page: Any, pad: float = 0.5) -> tuple[float, float, float, float]:
    return (
        max(box.x0 - pad, 0),
        max(box.y0 - pad, 0),
        min(box.x1 + pad, float(page.width)),
        min(box.y1 + pad, float(page.height)),
    )


def _squash(s: str | None) -> str:
    return "".join((s or "").split())


def _rel(path: Path) -> str:
    """Path relative to data/ when inside it (as PublicTask.images expects), else absolute."""
    path = Path(path).resolve()
    try:
        return path.relative_to(DATA_DIR.resolve()).as_posix()
    except ValueError:
        return path.as_posix()
