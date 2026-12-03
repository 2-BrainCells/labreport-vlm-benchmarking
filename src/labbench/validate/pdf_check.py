"""Independent validator. Spec: docs/SPEC.md §6.

Ownership: HUMAN-OWNED module, implemented by Claude Code under an explicit developer
override on 2026-12-02 (`override: implement src/labbench/validate/pdf_check.py`), for the
developer to review.

This module is the evidence for the claim "reference answers are validated independently
of the generator". It must NEVER import labbench.generate or read the PatientRecord.
Allowed inputs: the rendered PDF, the degraded PNGs, the RenderManifest, and the
PrivateTask (expected answer + referents + evidence cell ids).

How the answer is re-derived (`rederive_answer`), using only the PDF text layer:
1. Words are grouped into text lines by `top`, and lines closer than ROW_GAP_PT into one
   table row (cells wrap onto 2-3 lines when there are many date columns; one-line cells
   beside them are vertically centred, so a row spans several text lines).
2. The header row is the first row containing the words "Test" and "Unit". Its words are
   split into columns by horizontal position (words of one label, like "07 Jun 2025" or a
   wrapped "10 Jan / 2025", are < 4 pt apart or overlap; neighbouring columns are >= 9 pt
   apart). Columns are left-aligned, so a column runs from its x0 to the next column's x0.
3. The test row is the one whose first-column text equals the referent test name
   (whitespace and case ignored). Exactly one row on all pages must match.
4. The date column is the one whose header parses to the referent date. The validator
   parses dates itself (it does not reuse the renderer's formatter).
5. Wrapped cell text is re-joined with spaces, except after '/' or '-' (see _cell_text).
6. Handwritten corrections: a struck-through number has a thin horizontal rectangle
   through its middle (that is how Chromium draws line-through). Struck numbers are
   ignored, so the remaining number is the corrected, true value. Geometry, not font
   names, because the handwriting font is a fallback that may change. Words are split at
   gaps > WORD_GAP_PT, because the two values sit only 3 pt apart.
Anything ambiguous (no match, two matches, two unstruck numbers) returns None -> drop.

Legibility (`min_ocr_confidence`) is measured only on answer-bearing cells, not on names
and units: Tesseract misreads unit symbols (³, µ, ²) even on clean pages. See ocr_cell_ids.

Rotated pages: the OCR check turns each degraded page back by the angle recorded in
`manifest.page_rotation_deg` before cropping (changed by Claude Code at the developer's
request, 2026-12-03). Re-derivation reads the unrotated PDF and is unaffected.

Not yet handled: qtypes other than value_lookup / flag_lookup (validate_task flags them for
human review).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pdfplumber
import pytesseract
from PIL import Image
from pytesseract import Output

from labbench.config import DATA_DIR
from labbench.schemas import Box, PrivateTask, RenderManifest, ValidationResult

SUPPORTED_QTYPES = frozenset({"value_lookup", "flag_lookup"})

WORD_GAP_PT = 1.5  # split words at gaps wider than this (a correction's two values are 3 pt apart)
ROW_TOLERANCE_PT = 3.0  # words of one text line differ in `top` by < 1 pt
ROW_GAP_PT = 15.0  # lines of one table row are <= 12 pt apart; separate rows >= 18.7 pt
COLUMN_GAP_PT = 7.0  # gap between header words that starts a new column
COLUMN_SLACK_PT = 1.0  # a word may start this far left of its column's header
STRIKE_MAX_HEIGHT_PT = 1.5  # strike lines are 0.75 pt; row fills / borders are taller or off-centre
STRIKE_MIN_COVER = 0.8  # share of the word's width a strike line must cover

OCR_PAD_PX = 4
OCR_MIN_HEIGHT_PX = 48  # small crops are upscaled to this height before OCR

NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
FLAGS = frozenset({"H", "L"})
DATE_FORMATS = ("%d %b %Y", "%Y-%m-%d", "%d-%b-%Y", "%b %d, %Y", "%d/%m/%Y")

Word = dict[str, Any]  # a pdfplumber word: text, x0, x1, top, bottom, ...


class MissingEvidenceError(ValueError):
    """An evidence cell id from the task is not in the render manifest."""


@dataclass(frozen=True)
class Column:
    label: str
    x0: float
    x1: float  # where the next column starts (math.inf for the last one)

    def holds(self, word: Word) -> bool:
        return self.x0 - COLUMN_SLACK_PT <= word["x0"] < self.x1 - COLUMN_SLACK_PT


@dataclass(frozen=True)
class Row:
    top: float
    words: list[Word]  # reading order: line by line, left to right

    def words_in(self, column: Column) -> list[Word]:
        return [w for w in self.words if column.holds(w)]


@dataclass(frozen=True)
class PageTable:
    """The results table as read from one page."""

    columns: list[Column]
    rows: list[Row]  # data rows only (below the header)
    strikes: list[dict[str, Any]]  # thin horizontal rectangles on the page


# ---------- check 1: re-derive the answer from the PDF ----------


def rederive_answer(pdf_path: Path, task: PrivateTask) -> dict[str, Any] | None:
    """Re-read the answer to `task` directly from the PDF text layer.

    Return a dict in the same shape as `task.answer`, or None if the evidence
    can't be located unambiguously (which should lead to `drop`). Never reads
    `task.answer`. Returns None for qtypes it can't re-derive yet (SUPPORTED_QTYPES).
    """
    if task.qtype not in SUPPORTED_QTYPES:
        return None
    if len(task.referents.tests) != 1 or len(task.referents.dates) != 1:
        return None
    test, day = task.referents.tests[0], task.referents.dates[0]

    found = _find_row(_read_tables(pdf_path), test)
    if found is None:
        return None
    table, row = found
    date_col = _single(c for c in table.columns if _parse_date(c.label) == day)
    if date_col is None:
        return None
    cell = row.words_in(date_col)

    if task.qtype == "flag_lookup":
        flags = [w["text"] for w in cell if w["text"] in FLAGS]
        if len(flags) > 1:
            return None
        return {"flag": flags[0] if flags else "none"}

    numbers = [w for w in cell if NUMBER.fullmatch(w["text"]) and not _is_struck(w, table.strikes)]
    unit_col = _single(c for c in table.columns if c.label.casefold() == "unit")
    if len(numbers) != 1 or unit_col is None:
        return None
    unit = _cell_text(row.words_in(unit_col))
    if not unit:
        return None
    return {"value": float(numbers[0]["text"]), "unit": unit}


def _read_tables(pdf_path: Path) -> list[PageTable]:
    """One PageTable per page. A page without its own header reuses the previous one's
    columns (a continued table)."""
    tables: list[PageTable] = []
    columns: list[Column] | None = None
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            rows = _group_rows(page.extract_words(x_tolerance=WORD_GAP_PT))
            header_idx = next((i for i, r in enumerate(rows) if _is_header(r)), None)
            if header_idx is not None:
                columns = _columns(rows[header_idx])
                rows = rows[header_idx + 1 :]
            if columns is None:
                continue
            strikes = [r for r in page.rects if r["height"] <= STRIKE_MAX_HEIGHT_PT]
            tables.append(PageTable(columns=columns, rows=rows, strikes=strikes))
    return tables


def _group_rows(words: list[Word]) -> list[Row]:
    """Group words into text lines (same `top` within ROW_TOLERANCE_PT), then merge lines
    closer than ROW_GAP_PT into one table row, so cells that wrap onto 2-3 lines (and the
    vertically centred one-line cells beside them) stay in one row."""
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(w["top"] - lines[-1][0]["top"]) <= ROW_TOLERANCE_PT:
            lines[-1].append(w)
        else:
            lines.append([w])

    rows: list[list[list[Word]]] = []
    for line in lines:
        if rows and line[0]["top"] - rows[-1][-1][0]["top"] <= ROW_GAP_PT:
            rows[-1].append(line)
        else:
            rows.append([line])
    return [
        Row(
            top=r[0][0]["top"], words=[w for line in r for w in sorted(line, key=lambda w: w["x0"])]
        )
        for r in rows
    ]


def _is_header(row: Row) -> bool:
    """The table header is the row containing the words 'Test' and 'Unit'. 'Unit' alone is
    not enough: addresses like 'Unit 2335 Box 7353' contain it."""
    texts = {w["text"].casefold() for w in row.words}
    return {"test", "unit"} <= texts


def _columns(header: Row) -> list[Column]:
    """Split header words into columns: sweeping left to right, a word starts a new column
    when it begins more than COLUMN_GAP_PT right of everything in the current column.
    Words of a wrapped label (e.g. '10 Jan' over '2025') overlap horizontally, so they stay
    together; the label is read line by line."""
    order = {id(w): i for i, w in enumerate(header.words)}  # reading order
    groups: list[list[Word]] = []
    right_edge = -math.inf
    for w in sorted(header.words, key=lambda w: w["x0"]):
        if groups and w["x0"] - right_edge <= COLUMN_GAP_PT:
            groups[-1].append(w)
            right_edge = max(right_edge, w["x1"])
        else:
            groups.append([w])
            right_edge = w["x1"]
    starts = [g[0]["x0"] for g in groups] + [math.inf]
    return [
        Column(
            label=" ".join(w["text"] for w in sorted(g, key=lambda w: order[id(w)])),
            x0=starts[i],
            x1=starts[i + 1],
        )
        for i, g in enumerate(groups)
    ]


def _find_row(tables: list[PageTable], test: str) -> tuple[PageTable, Row] | None:
    """The single row (on any page) whose first-column text is `test`, else None."""
    target = _squash(test)
    matches = [
        (t, r)
        for t in tables
        for r in t.rows
        if _squash(_cell_text(r.words_in(t.columns[0]))) == target
    ]
    return matches[0] if len(matches) == 1 else None


def _cell_text(words: list[Word]) -> str:
    """Text of one cell, words in reading order. A wrapped cell's lines are joined with a
    space, except after '/' or '-': Chromium also breaks lines there without a space
    (e.g. '10³/' + 'µL' is the unit '10³/µL')."""
    text = ""
    prev: Word | None = None
    for w in words:
        if prev is not None:
            new_line = abs(w["top"] - prev["top"]) > ROW_TOLERANCE_PT
            glued = new_line and prev["text"].endswith(("/", "-"))
            text += "" if glued else " "
        text += w["text"]
        prev = w
    return text


def _is_struck(word: Word, strikes: list[dict[str, Any]]) -> bool:
    """True if a thin rectangle crosses the word's middle and spans most of its width."""
    width = word["x1"] - word["x0"]
    for r in strikes:
        mid = (r["top"] + r["bottom"]) / 2
        covered = min(word["x1"], r["x1"]) - max(word["x0"], r["x0"])
        if word["top"] < mid < word["bottom"] and width > 0 and covered / width >= STRIKE_MIN_COVER:
            return True
    return False


def _parse_date(text: str) -> date | None:
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _squash(text: str) -> str:
    """Case- and whitespace-insensitive form for comparing labels."""
    return " ".join(text.split()).casefold()


def _single(items: Any) -> Any:
    """The only item of an iterable, or None if there are zero or several."""
    items = list(items)
    return items[0] if len(items) == 1 else None


# ---------- check 2: occlusion ----------


def evidence_boxes(manifest: RenderManifest, task: PrivateTask) -> list[Box]:
    """Boxes of every cell listed in task.evidence_cells (from the manifest), same order.

    Raises MissingEvidenceError if any id is absent: that is a renderer/oracle mismatch,
    never something to skip silently.
    """
    by_id = {c.cell_id: c.box for c in manifest.cells}
    missing = [cid for cid in task.evidence_cells if cid not in by_id]
    if missing:
        raise MissingEvidenceError(f"evidence cells missing from manifest: {missing}")
    return [by_id[cid] for cid in task.evidence_cells]


def box_overlap_fraction(cell: Box, overlay: Box) -> float:
    """area(cell ∩ overlay) / area(cell); 0.0 if on different pages, disjoint or only
    touching, or if the cell has no area."""
    if cell.page != overlay.page:
        return 0.0
    width = min(cell.x1, overlay.x1) - max(cell.x0, overlay.x0)
    height = min(cell.y1, overlay.y1) - max(cell.y0, overlay.y0)
    cell_area = (cell.x1 - cell.x0) * (cell.y1 - cell.y0)
    if width <= 0 or height <= 0 or cell_area <= 0:
        return 0.0
    return width * height / cell_area


def max_overlay_overlap(manifest: RenderManifest, task: PrivateTask) -> float:
    """Largest overlap fraction between any evidence cell and any overlay (0.0 if none)."""
    return max(
        (
            box_overlap_fraction(cell, o.box)
            for cell in evidence_boxes(manifest, task)
            for o in manifest.overlays
        ),
        default=0.0,
    )


# ---------- check 3: legibility ----------


def min_ocr_confidence(manifest: RenderManifest, task: PrivateTask) -> float | None:
    """Lowest Tesseract word confidence over the ANSWER-BEARING evidence regions in the
    degraded PNGs (see ocr_cell_ids).

    A region where Tesseract finds no word at all counts as 0.0 (unreadable).
    Returns None when the task has no answer-bearing cells. Needs the tesseract binary.
    """
    wanted = set(ocr_cell_ids(task))
    boxes = [
        b for cid, b in zip(task.evidence_cells, evidence_boxes(manifest, task)) if cid in wanted
    ]
    if not boxes:
        return None
    if manifest.knobs.rotation_deg and not manifest.page_rotation_deg:
        raise ValueError("rotated pages but the manifest doesn't record page_rotation_deg")

    scale = manifest.knobs.dpi / 72
    pages: dict[int, Image.Image] = {}
    worst = 100.0
    for box in boxes:
        if box.page not in pages:
            pages[box.page] = _upright_page(manifest, box.page)
        worst = min(worst, _ocr_confidence(_crop(pages[box.page], box, scale)))
    return worst


def _upright_page(manifest: RenderManifest, page: int) -> Image.Image:
    """Degraded page in greyscale, rotated back by the angle the manifest records so the
    (unrotated) cell boxes line up again. Corners rotated off the page come back white."""
    img = Image.open(DATA_DIR / manifest.png_paths[page]).convert("L")
    angle = manifest.page_rotation_deg[page] if manifest.page_rotation_deg else 0.0
    if angle:
        img = img.rotate(-angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255)
    return img


def ocr_cell_ids(task: PrivateTask) -> list[str]:
    """Evidence cells whose legibility is checked: those carrying the answer (value, flag,
    struck value, patient field), not row-level cells like `<test>||name` or `<test>||unit`.

    Why: Tesseract's English model misreads unit symbols on perfectly clean pages
    ('10³/µL' -> '103/uL' at confidence ~55, 'mL/min/1.73m²' at ~34), so including units
    flagged clean pages. A row-level cell is the same text on every date column, so it is
    rarely what makes one task unreadable; the answer cell is.
    """
    return [cid for cid in task.evidence_cells if not _is_row_level(cid)]


def _is_row_level(cell_id: str) -> bool:
    """'<test>||<field>' (empty date part) belongs to the whole row."""
    parts = cell_id.split("|")
    return len(parts) == 3 and parts[1] == ""


def _crop(page: Image.Image, box: Box, scale: float) -> Image.Image:
    """Cut the box (points) out of the page image (pixels), padded and upscaled if tiny."""
    left = max(math.floor(box.x0 * scale) - OCR_PAD_PX, 0)
    top = max(math.floor(box.y0 * scale) - OCR_PAD_PX, 0)
    right = min(math.ceil(box.x1 * scale) + OCR_PAD_PX, page.width)
    bottom = min(math.ceil(box.y1 * scale) + OCR_PAD_PX, page.height)
    crop = page.crop((left, top, right, bottom))
    if crop.height < OCR_MIN_HEIGHT_PX:
        factor = OCR_MIN_HEIGHT_PX / crop.height
        crop = crop.resize((round(crop.width * factor), OCR_MIN_HEIGHT_PX), Image.LANCZOS)
    return crop


def _ocr_confidence(image: Image.Image) -> float:
    """Minimum confidence of the words Tesseract reads in a one-line image; 0.0 if none."""
    data = pytesseract.image_to_data(image, config="--psm 7", output_type=Output.DICT)
    confs = [float(c) for t, c in zip(data["text"], data["conf"]) if t.strip() and float(c) >= 0]
    return min(confs, default=0.0)


# ---------- combine ----------


def validate_task(
    manifest: RenderManifest,
    task: PrivateTask,
    max_overlap: float = 0.15,
    ocr_min_confidence: float = 60.0,
) -> ValidationResult:
    """Combine the checks:
    - rederived answer missing or != task.answer                -> drop
    - evidence cell missing from the manifest                   -> drop
    - max overlay overlap > max_overlap                         -> drop
    - qtype this validator can't re-derive yet                  -> flag
    - min OCR confidence < ocr_min_confidence                   -> flag
    - otherwise                                                 -> keep
    Every reason is recorded; drop beats flag.
    """
    drop: list[str] = []
    flag: list[str] = []

    rederived = None
    if task.qtype not in SUPPORTED_QTYPES:
        flag.append(f"answer re-derivation not implemented for qtype {task.qtype!r}")
    else:
        rederived = rederive_answer(DATA_DIR / manifest.pdf_path, task)
        if rederived is None:
            drop.append(
                f"could not locate {task.referents.tests} on {task.referents.dates} in the PDF"
            )
        elif mismatch := _answer_mismatch(task.answer, rederived):
            drop.append(mismatch)

    overlap = ocr = None
    try:
        overlap = max_overlay_overlap(manifest, task)
        if overlap > max_overlap:
            drop.append(
                f"overlay covers {overlap:.0%} of an evidence cell (limit {max_overlap:.0%})"
            )
        ocr = min_ocr_confidence(manifest, task)
        if ocr is not None and ocr < ocr_min_confidence:
            flag.append(f"OCR confidence {ocr:.0f} < {ocr_min_confidence:.0f} on evidence")
    except MissingEvidenceError as e:
        drop.append(str(e))

    status = "drop" if drop else "flag" if flag else "keep"
    return ValidationResult(
        status=status,
        reasons=drop + flag,
        rederived_answer=rederived,
        max_overlap=overlap,
        min_ocr_confidence=ocr,
    )


def _answer_mismatch(expected: dict[str, Any], got: dict[str, Any]) -> str | None:
    """Reason string if the answers differ; numbers compared with a tiny tolerance
    (both come from the same printed decimal text, so they should be equal)."""
    if set(expected) != set(got):
        return f"answer fields differ: pdf {sorted(got)} vs expected {sorted(expected)}"
    for key, want in expected.items():
        have = got[key]
        both_numbers = all(
            isinstance(v, int | float) and not isinstance(v, bool) for v in (want, have)
        )
        same = math.isclose(want, have, abs_tol=1e-9) if both_numbers else want == have
        if not same:
            return f"answer mismatch on {key!r}: pdf shows {have!r}, expected {want!r}"
    return None
