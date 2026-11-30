"""Dataset builder: generate -> question -> render -> validate -> public/private files.
CLAUDE-OWNED. Spec: docs/SPEC.md §7.

Planned usage:
    uv run python -m labbench.package --design main --records 20 --seed 0
    uv run python -m labbench.package --design sweep --records 10 --seed 1000
"""

from __future__ import annotations


def main() -> None:
    raise NotImplementedError("Phase 1 — see docs/PLAN.md")


if __name__ == "__main__":
    main()
