"""Scan damage: deterministic, size-preserving, and actually damaging."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from labbench.render.degrade import degrade_page, rotation_angle
from labbench.schemas import Knobs


@pytest.fixture
def page(tmp_path):
    img = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(img).text((40, 40), "Sodium 141 mmol/L", fill="black")
    path = tmp_path / "clean.png"
    img.save(path)
    return path


def _pixels(path):
    return np.asarray(Image.open(path).convert("L"), dtype=float)


def test_clean_is_an_exact_copy(page, tmp_path):
    out = degrade_page(page, Knobs(), seed=1, out_path=tmp_path / "out.png")
    assert out.read_bytes() == page.read_bytes()


@pytest.mark.parametrize(
    "knobs", [Knobs(noise="light"), Knobs(noise="heavy"), Knobs(rotation_deg=4)]
)
def test_deterministic_and_same_size(page, tmp_path, knobs):
    a = degrade_page(page, knobs, seed=3, out_path=tmp_path / "a.png")
    b = degrade_page(page, knobs, seed=3, out_path=tmp_path / "b.png")
    c = degrade_page(page, knobs, seed=4, out_path=tmp_path / "c.png")
    assert a.read_bytes() == b.read_bytes()
    assert Image.open(a).size == Image.open(page).size
    if knobs.noise != "clean":
        assert a.read_bytes() != c.read_bytes()  # the seed matters


def test_heavy_damages_more_than_light(page, tmp_path):
    clean = _pixels(page)
    light = _pixels(degrade_page(page, Knobs(noise="light"), 1, tmp_path / "l.png"))
    heavy = _pixels(degrade_page(page, Knobs(noise="heavy"), 1, tmp_path / "h.png"))
    assert 0 < np.abs(light - clean).mean() < np.abs(heavy - clean).mean()


def test_rotation_moves_ink(page, tmp_path):
    rotated = _pixels(degrade_page(page, Knobs(rotation_deg=4), 1, tmp_path / "r.png"))
    clean = _pixels(page)
    assert (rotated < 128).sum() > 0 and not np.array_equal(rotated < 128, clean < 128)


def test_rotation_angle_is_signed_and_deterministic():
    angles = {rotation_angle(Knobs(rotation_deg=4), seed) for seed in range(20)}
    assert angles == {4.0, -4.0}
    assert rotation_angle(Knobs(rotation_deg=4), 3) == rotation_angle(Knobs(rotation_deg=4), 3)
    assert rotation_angle(Knobs(), 3) == 0.0
