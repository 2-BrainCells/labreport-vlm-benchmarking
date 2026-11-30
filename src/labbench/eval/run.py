"""Evaluation runner CLI. CLAUDE-OWNED. Spec: docs/SPEC.md §8.

Planned usage:
    uv run python -m labbench.eval.run --tasks data/tasks/public --models all \
        --conditions image,ocr_text,json_record,none --run-id main_v1 [--dry-run] [--limit N]

- --dry-run: count calls, estimate tokens/cost from a few sample calls, print, exit.
- Resumable: skip (task, model, condition) already in data/runs/<run_id>.jsonl.
- Enforce config/models.yaml budget.max_usd_per_run.
- Parse the first JSON object from the reply; on failure store parse_error.
- Write one ModelResponse per line.
"""

from __future__ import annotations


def main() -> None:
    raise NotImplementedError("Phase 1 — see docs/PLAN.md")


if __name__ == "__main__":
    main()
