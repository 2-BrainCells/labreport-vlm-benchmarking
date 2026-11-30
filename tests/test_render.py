"""Renderer tests. Need Chromium: `uv run playwright install chromium`."""

import io
import json
from pathlib import Path

import pdfplumber
import pytest
from PIL import Image

from labbench.config import preset
from labbench.generate.record import generate_record
from labbench.render.render import Renderer, check_supported, template_context
from labbench.schemas import Knobs


@pytest.fixture(scope="module")
def renderer():
    with Renderer() as r:
        yield r


def _words(pdf_bytes: bytes) -> list[tuple]:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        return [
            (i, w["text"], round(w["x0"], 2), round(w["top"], 2))
            for i, p in enumerate(pdf.pages)
            for w in p.extract_words()
        ]


def test_measuring_pass_has_same_layout_as_clean_pass(renderer):
    from labbench.render.render import _env

    ctx = template_context(generate_record(2, Knobs(n_dates=3, corrections=2)))
    t = _env.get_template("report.html.j2")
    clean = renderer._print(t.render(**ctx, measure=False))
    measure = renderer._print(t.render(**ctx, measure=True))
    assert _words(clean) == _words(measure)
    with pdfplumber.open(io.BytesIO(clean)) as pdf:
        assert all(not p.hyperlinks for p in pdf.pages)  # no cell ids leak into the kept PDF


def test_render_manifest(renderer, tmp_path: Path):
    record = generate_record(7, preset("easy"))
    m = renderer.render(record, tmp_path)

    rec_dir = tmp_path / record.record_id
    assert json.loads((rec_dir / "manifest.json").read_text())["record_id"] == record.record_id
    ids = {c.cell_id for c in m.cells}
    for x in record.results:
        assert f"{x.test_id}|{x.collected.isoformat()}|value" in ids
        assert (f"{x.test_id}|{x.collected.isoformat()}|flag" in ids) == bool(x.flag)
    assert all(c.box.page == 0 for c in m.cells)

    # Each box holds exactly its text in the published (clean) PDF.
    with pdfplumber.open(m.pdf_path) as pdf:
        page = pdf.pages[0]
        for c in m.cells:
            b = c.box
            got = page.within_bbox((b.x0 - 0.5, b.y0 - 0.5, b.x1 + 0.5, b.y1 + 0.5)).extract_text()
            assert "".join(got.split()) == "".join(c.text.split()), c.cell_id

    # Rows are rendered top-to-bottom in record row order.
    names = sorted((c for c in m.cells if c.cell_id.endswith("||name")), key=lambda c: c.box.y0)
    assert [c.text for c in names] == [
        x.display_name for x in sorted(record.results, key=lambda x: x.row)
    ]

    with Image.open(m.png_paths[0]) as im:
        assert im.width == round(m.page_size_pt[0] * record.knobs.dpi / 72)


def test_unsupported_knobs_raise():
    with pytest.raises(NotImplementedError):
        check_supported(Knobs(stamp="over_table"))
    with pytest.raises(NotImplementedError):
        check_supported(Knobs(pages=2))
