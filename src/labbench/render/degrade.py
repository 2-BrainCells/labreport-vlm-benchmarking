"""Scan damage for rendered pages. CLAUDE-OWNED. Spec: docs/SPEC.md §5.

Deterministic given seed: same input, knobs and seed -> byte-identical output.
Overlays are drawn before degradation so they are degraded too.

Damage is done with Pillow + NumPy rather than Augraphy: Augraphy's effects are randomised
internally and hard to pin to one seed, and the few effects needed here are short to write.
Order mimics a scan: skew -> optics (blur) -> faded ink -> uneven lighting -> sensor noise
-> speckle -> lossy compression.
"""

from __future__ import annotations

import io
import random
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from labbench.schemas import Knobs


@dataclass(frozen=True)
class Damage:
    blur_px: float  # Gaussian blur radius at 200 dpi; scaled with dpi
    fade: float  # 0 = ink unchanged; 0.3 = ink 30% lighter
    shade: float  # max darkening of the paper by a linear lighting gradient
    noise_sigma: float  # Gaussian sensor noise, in 0-255 grey levels
    speckle: float  # fraction of pixels turned into dark or light specks
    jpeg_quality: int  # lossy compression round trip


DAMAGE: dict[str, Damage] = {
    "light": Damage(
        blur_px=0.6, fade=0.10, shade=0.05, noise_sigma=6, speckle=0.0, jpeg_quality=60
    ),
    "heavy": Damage(
        blur_px=1.2, fade=0.30, shade=0.15, noise_sigma=18, speckle=0.003, jpeg_quality=25
    ),
}


def rotation_angle(knobs: Knobs, seed: int) -> float:
    """Signed rotation applied to a page, in degrees, counter-clockwise positive (Pillow's
    convention): knobs.rotation_deg with a direction chosen by seed. Recorded in the render
    manifest so the validator can turn the page back before OCR."""
    if not knobs.rotation_deg:
        return 0.0
    return knobs.rotation_deg * random.Random(f"rotation-{seed}").choice((1, -1))


def degrade_page(png_path: Path, knobs: Knobs, seed: int, out_path: Path) -> Path:
    """Apply rotation (rotation_angle(knobs, seed), about the page centre, same size) and
    noise (knobs.noise: clean/light/heavy) to one page image; write it to out_path as PNG."""
    if knobs.noise == "clean" and knobs.rotation_deg == 0:
        shutil.copyfile(png_path, out_path)
        return out_path

    rng = np.random.default_rng(seed)
    with Image.open(png_path) as src:
        img = src.convert("RGB")
    angle = rotation_angle(knobs, seed)
    if angle:
        img = img.rotate(
            angle, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(255, 255, 255)
        )
    if knobs.noise != "clean":
        img = apply_damage(img, DAMAGE[knobs.noise], knobs.dpi, rng)
    img.save(out_path, format="PNG", optimize=False)
    return out_path


def apply_damage(img: Image.Image, d: Damage, dpi: int, rng: np.random.Generator) -> Image.Image:
    """Blur, fade, uneven lighting, noise, speckle and JPEG artefacts (see module docstring)."""
    img = img.filter(ImageFilter.GaussianBlur(d.blur_px * dpi / 200))
    a = np.asarray(img, dtype=np.float32)

    a = 255 - (255 - a) * (1 - d.fade)  # faded ink: dark pixels move toward white

    h, w = a.shape[:2]
    angle = rng.uniform(0, 2 * np.pi)  # lighting falls off in a random direction
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ramp = (np.cos(angle) * xx / w + np.sin(angle) * yy / h + 1) / 2  # 0..1 across the page
    a *= (1 - d.shade * ramp)[..., None]

    a += rng.normal(0, d.noise_sigma, size=(h, w, 1)).astype(np.float32)  # grey sensor noise
    if d.speckle:
        spots = rng.random((h, w)) < d.speckle
        a[spots] = rng.choice([30.0, 230.0], size=int(spots.sum()))[:, None]

    img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=d.jpeg_quality)
    buf.seek(0)
    with Image.open(buf) as jpg:
        return jpg.convert("RGB")
