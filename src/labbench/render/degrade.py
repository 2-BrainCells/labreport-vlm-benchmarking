"""Scan damage for rendered pages. CLAUDE-OWNED. Spec: docs/SPEC.md §5.

Deterministic given seed. Overlays are drawn before degradation so they are degraded too.
Phase 1 supports only the undamaged setting (noise=clean, rotation_deg=0); anything else
raises NotImplementedError until Phase 2.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from labbench.schemas import Knobs


def degrade_page(png_path: Path, knobs: Knobs, seed: int, out_path: Path) -> Path:
    """Apply noise (clean/light/heavy via Augraphy), rotation (knobs.rotation_deg),
    blur/JPEG artefacts, and write to out_path."""
    if knobs.noise != "clean" or knobs.rotation_deg != 0:
        raise NotImplementedError(
            f"scan damage (noise={knobs.noise}, rotation_deg={knobs.rotation_deg}) is Phase 2"
        )
    shutil.copyfile(png_path, out_path)
    return out_path
