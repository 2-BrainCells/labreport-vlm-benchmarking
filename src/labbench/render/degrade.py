"""Scan damage for rendered pages. CLAUDE-OWNED. Spec: docs/SPEC.md §5.

Deterministic given seed. Overlays are drawn before degradation so they are degraded too.
"""

from __future__ import annotations

from pathlib import Path

from labbench.schemas import Knobs


def degrade_page(png_path: Path, knobs: Knobs, seed: int, out_path: Path) -> Path:
    """Apply noise (clean/light/heavy via Augraphy), rotation (knobs.rotation_deg),
    blur/JPEG artefacts, and write to out_path."""
    raise NotImplementedError("Phase 2 — see docs/PLAN.md")
