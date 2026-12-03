"""Score one evaluation run and print accuracy. CLAUDE-OWNED glue around the HUMAN-OWNED
`labbench.score.score.score_response` (this module does no scoring logic itself).

Usage:
    uv run python -m labbench.analysis.score_run --run-id slice_v1

Reads data/runs/<run_id>.jsonl and data/tasks/private/, writes
data/runs/<run_id>.scores.jsonl (one ScoreRow per response) and prints accuracy per
model × condition × qtype next to a majority-answer baseline: the accuracy of always
giving the most common expected answer for that qtype. A model is only interesting where
it beats that baseline (e.g. 'H' is the answer to 6 of 10 slice flag questions).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from labbench.config import DATA_DIR, alias_map, load_catalog
from labbench.schemas import ModelResponse, PrivateTask, ScoreRow
from labbench.score.score import score_response


@dataclass(frozen=True)
class Summary:
    model: str
    condition: str
    qtype: str
    n: int
    correct: int
    parse_errors: int
    baseline: float  # majority-answer accuracy for this qtype

    @property
    def accuracy(self) -> float:
        return self.correct / self.n if self.n else 0.0


def load_responses(path: Path) -> list[ModelResponse]:
    """Responses in file order, keeping only the LAST row per (task, model, condition):
    eval.run appends a retry after an empty reply instead of rewriting the file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    latest: dict[tuple[str, str, str], ModelResponse] = {}
    for line in lines:
        if line.strip():
            r = ModelResponse.model_validate_json(line)
            latest.pop((r.task_id, r.model, r.condition), None)
            latest[(r.task_id, r.model, r.condition)] = r
    return list(latest.values())


def load_private(task_dir: Path) -> dict[str, PrivateTask]:
    tasks = (PrivateTask.model_validate_json(p.read_text("utf-8")) for p in task_dir.glob("*.json"))
    return {t.task_id: t for t in tasks}


def decimals_by_name() -> dict[str, int]:
    """Display name -> display precision, from the catalogue (needed to compare numbers)."""
    return {t["name"]: t["decimals"] for tests in load_catalog().values() for t in tests}


def task_decimals(task: PrivateTask, decimals: dict[str, int]) -> int | None:
    """Precision of the task's single referent test, or None (non-numeric questions)."""
    tests = task.referents.tests
    return decimals.get(tests[0]) if len(tests) == 1 else None


def score_run(
    responses: list[ModelResponse],
    tasks: dict[str, PrivateTask],
    aliases: dict[str, str],
    decimals: dict[str, int],
) -> list[ScoreRow]:
    """One ScoreRow per response. A response for an unknown task is an error, not skipped."""
    unknown = sorted({r.task_id for r in responses} - set(tasks))
    if unknown:
        raise KeyError(f"responses for tasks missing from private/: {unknown[:5]}")
    return [
        score_response(r, tasks[r.task_id], aliases, task_decimals(tasks[r.task_id], decimals))
        for r in responses
    ]


def majority_baseline(tasks: dict[str, PrivateTask]) -> dict[str, float]:
    """Per qtype: share of tasks whose expected answer is that qtype's most common answer."""
    by_qtype: dict[str, Counter[str]] = defaultdict(Counter)
    for t in tasks.values():
        by_qtype[t.qtype][json.dumps(t.answer, sort_keys=True)] += 1
    return {q: c.most_common(1)[0][1] / c.total() for q, c in by_qtype.items()}


def summarise(
    rows: list[ScoreRow], responses: list[ModelResponse], tasks: dict[str, PrivateTask]
) -> list[Summary]:
    """Aggregate scored rows by (model, condition, qtype), sorted."""
    parse_err = {(r.task_id, r.model, r.condition) for r in responses if r.parse_error}
    baseline = majority_baseline(tasks)
    groups: dict[tuple[str, str, str], list[ScoreRow]] = defaultdict(list)
    for row in rows:
        groups[(row.model, row.condition, tasks[row.task_id].qtype)].append(row)
    return [
        Summary(
            model=m,
            condition=c,
            qtype=q,
            n=len(g),
            correct=sum(r.correct for r in g),
            parse_errors=sum((r.task_id, r.model, r.condition) in parse_err for r in g),
            baseline=baseline[q],
        )
        for (m, c, q), g in sorted(groups.items())
    ]


def format_table(summaries: list[Summary]) -> str:
    """Plain-text table, one line per (model, condition, qtype)."""
    header = (
        f"{'model':<40} {'cond':<6} {'qtype':<13} {'correct':>9} {'acc':>5} "
        f"{'baseline':>9} {'parse_err':>9}"
    )
    lines = [header, "-" * len(header)]
    for s in summaries:
        lines.append(
            f"{s.model:<40} {s.condition:<6} {s.qtype:<13} {f'{s.correct}/{s.n}':>9} "
            f"{s.accuracy:>5.0%} {s.baseline:>9.0%} {s.parse_errors:>9}"
        )
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--tasks", type=Path, default=DATA_DIR / "tasks" / "private")
    args = ap.parse_args()

    run_path = DATA_DIR / "runs" / f"{args.run_id}.jsonl"
    if not run_path.exists():
        raise SystemExit(f"no run file {run_path}; run `python -m labbench.eval.run` first")
    responses = load_responses(run_path)
    tasks = load_private(args.tasks)

    try:
        rows = score_run(responses, tasks, alias_map(), decimals_by_name())
    except NotImplementedError as e:
        print(
            f"Scoring needs the human-owned scorer, which isn't implemented yet ({e}).\n"
            "Implement score/normalise.py and score/score.py, then check with:\n"
            "  uv run pytest tests/human/test_normalise.py tests/human/test_score.py -v",
            file=sys.stderr,
        )
        sys.exit(2)

    out = run_path.with_suffix(".scores.jsonl")
    out.write_text("".join(r.model_dump_json() + "\n" for r in rows), encoding="utf-8")
    summaries = summarise(rows, responses, tasks)
    print(format_table(summaries))
    total = sum(s.correct for s in summaries), sum(s.n for s in summaries)
    print(f"\noverall: {total[0]}/{total[1]} correct; scored rows written to {out}")


if __name__ == "__main__":
    main()
