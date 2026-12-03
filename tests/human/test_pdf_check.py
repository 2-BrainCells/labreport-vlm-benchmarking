"""Acceptance tests for validate/pdf_check.py (HUMAN-OWNED module).

Every test skips while the function it calls still raises NotImplementedError.

Fixtures render fresh records into a temp dir (data/ is git-ignored). The TESTS use the
generator to make realistic tasks; the validator itself must still never import it.

Design assumptions these tests make (change the tests if you decide otherwise):
- validate_task() calls the module-level min_ocr_confidence(), so tests can replace it with
  monkeypatch and check keep/drop logic without Tesseract installed.
- rederive_answer() returns {"value": number, "unit": str} for value_lookup and
  {"flag": "H" | "L" | "none"} for flag_lookup, and None when the evidence can't be found.

Not covered yet (Phase 2): real stamps from the renderer, multi-page.
"""

from __future__ import annotations

import random
import shutil
from pathlib import Path

import pytest

from labbench.config import preset
from labbench.generate.questions import make_questions
from labbench.generate.record import generate_record
from labbench.package import build_tasks
from labbench.render.render import Renderer
from labbench.schemas import Box, Knobs, Overlay, PrivateTask, Referents, RenderManifest
from labbench.validate import pdf_check as pc
from tests.human.helpers import call

pytestmark = pytest.mark.human

needs_tesseract = pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract not installed (apt install tesseract-ocr)"
)

Case = tuple[RenderManifest, PrivateTask]


def _cases(renderer: Renderer, out: Path, seed: int, knobs: Knobs) -> list[Case]:
    record = generate_record(seed, knobs)
    manifest = renderer.render(record, out)
    questions = make_questions(record, random.Random(seed), n_per_type=3)
    return [
        (manifest, build_tasks(q, manifest, f"{record.record_id}_q{j:02d}", seed)[1])
        for j, q in enumerate(questions)
    ]


def _value_task(record, x) -> PrivateTask:
    """A value_lookup task for one result, built by hand (any cell, not a sampled one)."""
    iso = x.collected.isoformat()
    return PrivateTask(
        task_id=f"{record.record_id}_{x.test_id}_{iso}",
        record_id=record.record_id,
        seed=record.seed,
        qtype="value_lookup",
        level=1,
        answer={"value": x.value, "unit": x.unit},
        referents=Referents(tests=[x.display_name], dates=[x.collected]),
        evidence_cells=[f"{x.test_id}||name", f"{x.test_id}|{iso}|value", f"{x.test_id}||unit"],
        knobs=record.knobs,
    )


def _correction_cases(renderer: Renderer, out: Path) -> list[Case]:
    """value_lookup tasks aimed at every corrected (struck + handwritten) result."""
    record = generate_record(11, Knobs(n_dates=3, corrections=3))
    manifest = renderer.render(record, out)
    corrected = [x for x in record.results if x.printed_value is not None]
    return [(manifest, _value_task(record, x)) for x in corrected]


@pytest.fixture(scope="module")
def cases(tmp_path_factory) -> dict[str, list[Case]]:
    """'easy': 5 one-date records; 'multi': one record with 3 date columns;
    'corrections': tasks about values printed, struck through and corrected by hand."""
    out = tmp_path_factory.mktemp("render")
    with Renderer() as r:
        easy = [c for s in range(5) for c in _cases(r, out, s, preset("easy"))]
        multi = _cases(r, out, 11, Knobs(n_dates=3))
        corrections = _correction_cases(r, out / "corr")
    return {"easy": easy, "multi": multi, "corrections": corrections}


def _first(cases: list[Case], qtype: str) -> Case:
    return next((m, t) for m, t in cases if t.qtype == qtype)


def _cell_box(manifest: RenderManifest, cell_id: str) -> Box:
    return next(c.box for c in manifest.cells if c.cell_id == cell_id)


def _value_cell(task: PrivateTask) -> str:
    return next(c for c in task.evidence_cells if c.endswith("|value"))


def _with_overlay(manifest: RenderManifest, box: Box) -> RenderManifest:
    return manifest.model_copy(update={"overlays": [Overlay(kind="stamp", box=box)]})


def _assert_same_answer(got: dict | None, expected: dict) -> None:
    assert got is not None, "evidence not found"
    if "value" in expected:
        assert float(got["value"]) == pytest.approx(expected["value"])
        assert got["unit"] == expected["unit"]
    else:
        assert got == expected


# ---------- box_overlap_fraction: pure geometry ----------

CELL = Box(page=0, x0=176.25, y0=372.75, x1=200.25, y1=384.75)  # real TSH value cell, 24 x 12 pt


@pytest.mark.parametrize(
    "overlay,expected",
    [
        (Box(page=0, x0=300, y0=500, x1=320, y1=520), 0.0),  # disjoint
        (Box(page=1, x0=176.25, y0=372.75, x1=200.25, y1=384.75), 0.0),  # same spot, other page
        (Box(page=0, x0=200.25, y0=372.75, x1=220, y1=384.75), 0.0),  # touches the edge only
        (Box(page=0, x0=100, y0=300, x1=300, y1=400), 1.0),  # covers the whole cell
        (Box(page=0, x0=190, y0=360, x1=260, y1=420), 10.25 * 12 / (24 * 12)),  # right part
        (Box(page=0, x0=180, y0=375, x1=184, y1=378), 4 * 3 / (24 * 12)),  # small, inside cell
    ],
)
def test_box_overlap_fraction(overlay, expected):
    assert call(pc.box_overlap_fraction, CELL, overlay) == pytest.approx(expected)


def test_overlap_is_a_fraction_of_the_cell_not_the_overlay():
    big = Box(page=0, x0=0, y0=0, x1=100, y1=100)
    small = Box(page=0, x0=0, y0=0, x1=10, y1=10)
    assert call(pc.box_overlap_fraction, small, big) == pytest.approx(1.0)
    assert call(pc.box_overlap_fraction, big, small) == pytest.approx(0.01)


# ---------- evidence_boxes / max_overlay_overlap ----------


def test_evidence_boxes_match_manifest(cases):
    for manifest, task in cases["easy"][:4]:
        expected = [_cell_box(manifest, cid) for cid in task.evidence_cells]
        assert call(pc.evidence_boxes, manifest, task) == expected


def test_max_overlay_overlap_without_overlays_is_zero(cases):
    manifest, task = cases["easy"][0]
    assert manifest.overlays == []
    assert call(pc.max_overlay_overlap, manifest, task) == 0.0


def test_max_overlay_overlap_on_evidence(cases):
    manifest, task = _first(cases["easy"], "value_lookup")
    covered = _with_overlay(manifest, _cell_box(manifest, _value_cell(task)))
    assert call(pc.max_overlay_overlap, covered, task) == pytest.approx(1.0)


def test_overlay_elsewhere_does_not_count(cases):
    manifest, task = _first(cases["easy"], "value_lookup")
    elsewhere = _with_overlay(manifest, _cell_box(manifest, "patient|name"))
    assert call(pc.max_overlay_overlap, elsewhere, task) == 0.0


# ---------- rederive_answer: read the answer back from the PDF ----------


@pytest.mark.parametrize("which", ["easy", "multi", "corrections"])
def test_rederive_matches_oracle(cases, which):
    """'corrections': the handwritten (true) value must win over the struck-through one."""
    assert cases[which]
    for manifest, task in cases[which]:
        got = call(pc.rederive_answer, Path(manifest.pdf_path), task)
        _assert_same_answer(got, task.answer)


def test_easy_cases_include_flagged_and_unflagged(cases):
    """Guards the fixture: flag questions must exercise both 'none' and H/L."""
    flags = {t.answer["flag"] for _, t in cases["easy"] if t.qtype == "flag_lookup"}
    assert "none" in flags and flags & {"H", "L"}


def test_rederive_unknown_test_returns_none(cases):
    manifest, task = _first(cases["easy"], "value_lookup")
    ghost = task.model_copy(
        update={"referents": Referents(tests=["Ferritin"], dates=task.referents.dates)}
    )
    assert call(pc.rederive_answer, Path(manifest.pdf_path), ghost) is None


def test_rederive_unknown_date_returns_none(cases):
    manifest, task = _first(cases["multi"], "value_lookup")
    wrong_day = task.referents.dates[0].replace(year=1999)
    ghost = task.model_copy(
        update={"referents": Referents(tests=task.referents.tests, dates=[wrong_day])}
    )
    assert call(pc.rederive_answer, Path(manifest.pdf_path), ghost) is None


# ---------- validate_task: combining the checks ----------


@pytest.fixture
def ocr(monkeypatch):
    """Replace OCR with a fixed confidence: ocr(99.0) -> legible, ocr(10.0) -> illegible."""

    def set_conf(conf: float) -> None:
        monkeypatch.setattr(pc, "min_ocr_confidence", lambda manifest, task: conf)

    return set_conf


def test_real_tasks_are_kept(cases, ocr):
    ocr(99.0)
    for manifest, task in cases["easy"] + cases["multi"]:
        res = call(pc.validate_task, manifest, task)
        assert res.status == "keep", (task.task_id, res.reasons)
        assert res.reasons == []
        _assert_same_answer(res.rederived_answer, task.answer)
        assert res.max_overlap == 0.0


def test_wrong_value_is_dropped(cases, ocr):
    ocr(99.0)
    manifest, task = _first(cases["easy"], "value_lookup")
    wrong = task.model_copy(update={"answer": {**task.answer, "value": task.answer["value"] + 1}})
    res = call(pc.validate_task, manifest, wrong)
    assert res.status == "drop" and res.reasons


def test_wrong_flag_is_dropped(cases, ocr):
    ocr(99.0)
    manifest, task = _first(cases["easy"], "flag_lookup")
    flipped = "none" if task.answer["flag"] in ("H", "L") else "H"
    res = call(pc.validate_task, manifest, task.model_copy(update={"answer": {"flag": flipped}}))
    assert res.status == "drop" and res.reasons


def test_occluded_evidence_is_dropped(cases, ocr):
    ocr(99.0)
    manifest, task = _first(cases["easy"], "value_lookup")
    covered = _with_overlay(manifest, _cell_box(manifest, _value_cell(task)))
    res = call(pc.validate_task, covered, task)
    assert res.status == "drop"
    assert res.max_overlap == pytest.approx(1.0)


def test_small_overlap_is_tolerated(cases, ocr):
    ocr(99.0)
    manifest, task = _first(cases["easy"], "value_lookup")
    b = _cell_box(manifest, _value_cell(task))
    corner = Box(page=b.page, x0=b.x0, y0=b.y0, x1=b.x0 + (b.x1 - b.x0) * 0.1, y1=b.y1)  # 10%
    res = call(pc.validate_task, _with_overlay(manifest, corner), task)
    assert res.status == "keep"
    assert res.max_overlap == pytest.approx(0.1)


def test_low_ocr_confidence_is_flagged(cases, ocr):
    ocr(10.0)
    manifest, task = cases["easy"][0]
    res = call(pc.validate_task, manifest, task)
    assert res.status == "flag" and res.reasons
    assert res.min_ocr_confidence == 10.0


def test_every_reason_is_recorded(cases, ocr):
    ocr(10.0)
    manifest, task = _first(cases["easy"], "value_lookup")
    wrong = task.model_copy(update={"answer": {**task.answer, "value": task.answer["value"] + 1}})
    covered = _with_overlay(manifest, _cell_box(manifest, _value_cell(task)))
    res = call(pc.validate_task, covered, wrong)
    assert res.status == "drop"  # drop beats flag
    assert len(res.reasons) >= 3  # wrong answer + occlusion + low OCR


# ---------- min_ocr_confidence: real Tesseract ----------


@needs_tesseract
def test_clean_page_is_legible(cases):
    manifest, task = _first(cases["easy"], "value_lookup")
    conf = call(pc.min_ocr_confidence, manifest, task)
    assert conf is not None and 60 <= conf <= 100


def test_address_containing_unit_is_not_the_header(tmp_path: Path):
    """Regression: seed 1000's lab address is 'Unit 2335 Box 7353, ...'; the word 'Unit'
    alone must not be mistaken for the table header."""
    record = generate_record(1000, preset("easy"))
    assert record.lab.address.startswith("Unit")  # guards the fixture
    with Renderer() as r:
        manifest = r.render(record, tmp_path)
    for q in make_questions(record, random.Random(0), n_per_type=3):
        _, task = build_tasks(q, manifest, "t", record.seed)
        _assert_same_answer(call(pc.rederive_answer, Path(manifest.pdf_path), task), task.answer)


def test_every_cell_of_a_crowded_page(tmp_path: Path):
    """Regression (seed 1143): 5 date columns force wrapping ('10³/' + 'µL' must read
    '10³/µL'), and a correction's struck and handwritten values sit only 3 pt apart
    ('1.58' and '1.69' must not merge into '1.581.69'). Asks for every value on the page."""
    knobs = Knobs(table_style="zebra", n_dates=5, corrections=3, show_flags=False)
    record = generate_record(1143, knobs)
    assert any(x.printed_value is not None for x in record.results)  # guards the fixture
    with Renderer() as r:
        manifest = r.render(record, tmp_path)
    for x in record.results:
        task = _value_task(record, x)
        _assert_same_answer(call(pc.rederive_answer, Path(manifest.pdf_path), task), task.answer)


def test_ocr_skips_row_level_cells(cases, monkeypatch):
    """Only answer-bearing cells are OCR'd: units like '10³/µL' score low on clean pages."""
    manifest, task = _first(cases["easy"], "value_lookup")
    assert call(pc.ocr_cell_ids, task) == [_value_cell(task)]
    crops = []
    monkeypatch.setattr(pc, "_ocr_confidence", lambda img: crops.append(img) or 90.0)
    assert call(pc.min_ocr_confidence, manifest, task) == 90.0
    assert len(crops) == 1


@needs_tesseract
def test_awkward_units_do_not_flag_a_clean_page(tmp_path: Path):
    """Regression: on clean pages, tasks about WBC (10³/µL) and eGFR (mL/min/1.73m²) were
    flagged because Tesseract can't read those unit symbols."""
    record = generate_record(5, preset("easy"))  # r000005 has eGFR and WBC count
    with Renderer() as r:
        manifest = r.render(record, tmp_path)
    awkward = [x for x in record.results if x.test_id in {"egfr", "wbc"}]
    assert awkward  # guards the fixture
    for x in awkward:
        conf = call(pc.min_ocr_confidence, manifest, _value_task(record, x))
        assert conf is not None and conf >= 60, (x.display_name, conf)


@needs_tesseract
@pytest.mark.parametrize("seed", [5, 6])  # one page turns each way
def test_rotated_page_is_turned_back_before_ocr(tmp_path: Path, seed: int):
    """A 4-degree skew moves a cell up to ~25 px at 150 dpi, so cropping the rotated
    image at the unrotated box would cut the text. Turning the page back first keeps
    every answer cell as legible as on the straight page."""
    knobs = Knobs(rotation_deg=4, dpi=150)
    record = generate_record(seed, knobs)
    with Renderer() as r:
        manifest = r.render(record, tmp_path)
    assert manifest.page_rotation_deg and abs(manifest.page_rotation_deg[0]) == 4
    for x in record.results[:6]:
        task = _value_task(record, x)
        conf = call(pc.min_ocr_confidence, manifest, task)
        assert conf is not None and conf >= 60, (x.display_name, conf)
        assert call(pc.validate_task, manifest, task).status == "keep"


def test_rotation_without_recorded_angle_is_an_error(cases):
    """A manifest written before page_rotation_deg existed can't be un-rotated."""
    manifest, task = _first(cases["easy"], "value_lookup")
    knobs = manifest.knobs.model_copy(update={"rotation_deg": 4})
    old = manifest.model_copy(update={"knobs": knobs, "page_rotation_deg": []})
    with pytest.raises(ValueError):
        pc.min_ocr_confidence(old, task)
