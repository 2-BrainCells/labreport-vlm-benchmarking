"""Config loading helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from labbench.schemas import Knobs

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"
CATALOG_PATH = Path(__file__).resolve().parent / "generate" / "catalog.yaml"


def load_yaml(path: Path) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_knobs_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "knobs.yaml")


def load_models_config() -> dict[str, Any]:
    return load_yaml(CONFIG_DIR / "models.yaml")


def preset(name: str) -> Knobs:
    """Return the Knobs for a named preset in config/knobs.yaml (easy / medium / hard)."""
    return Knobs(**load_knobs_config()["presets"][name])


def load_catalog() -> dict[str, list[dict[str, Any]]]:
    return load_yaml(CATALOG_PATH)["panels"]


def alias_map() -> dict[str, str]:
    """Lower-cased alias or display name -> canonical display name, for scoring."""
    out: dict[str, str] = {}
    for tests in load_catalog().values():
        for t in tests:
            out[t["name"].lower()] = t["name"]
            for a in t.get("aliases", []):
                out[a.lower()] = t["name"]
    return out
