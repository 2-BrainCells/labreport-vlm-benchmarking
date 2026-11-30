"""Enforce the independence rules in CLAUDE.md. Never weaken or skip this test."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PKG = Path(__file__).resolve().parents[1] / "src" / "labbench"


def imported_modules(path: Path) -> set[str]:
    """Absolute module names imported by a file (relative imports resolved)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    rel_parts = path.relative_to(PKG.parent).with_suffix("").parts  # ('labbench', 'validate', 'x')
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = list(rel_parts[: -node.level])
                mod = ".".join(base + ([node.module] if node.module else []))
            else:
                mod = node.module or ""
            out.add(mod)
            out.update(f"{mod}.{a.name}" for a in node.names)
    return out


def files_in(subpkg: str) -> list[Path]:
    root = PKG / subpkg
    return sorted(root.rglob("*.py")) if root.is_dir() else [root.with_suffix(".py")]


RULES = [
    ("validate", "labbench.generate", "validator must not see the record or the oracle"),
    ("generate/questions", "labbench.render", "answer oracle must not depend on rendering"),
    ("render", "labbench.generate.questions", "renderer must never see questions or answers"),
    ("render", "labbench.score", "renderer must never see scoring"),
]


@pytest.mark.parametrize("subpkg,forbidden,why", RULES)
def test_boundary(subpkg: str, forbidden: str, why: str) -> None:
    for f in files_in(subpkg):
        bad = {m for m in imported_modules(f) if m == forbidden or m.startswith(forbidden + ".")}
        assert not bad, f"{f.relative_to(PKG)} imports {sorted(bad)}: {why}"
