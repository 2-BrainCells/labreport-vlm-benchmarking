"""Dataset builder: generate -> question -> render -> validate -> public/private files.
CLAUDE-OWNED. Spec: docs/SPEC.md §7.

Usage:
    uv run python -m labbench.package --design main --preset easy --records 10 --seed 0

Phase 1: `main` design only, one preset per call, no validator yet (validation=None;
the independent validator is Phase 2 and human-owned).
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path

from labbench.config import DATA_DIR, preset
from labbench.generate.questions import IMPLEMENTED, make_questions
from labbench.generate.record import generate_record
from labbench.render.render import Renderer
from labbench.schemas import PrivateTask, PublicTask, QType, Question, RenderManifest

INSTRUCTIONS = (
    "Answer the question using only the lab report image(s). "
    "Copy test names, numbers and units exactly as printed. "
    "Reply with one JSON object that matches the JSON schema."
)


def build_tasks(
    question: Question, manifest: RenderManifest, task_id: str, seed: int
) -> tuple[PublicTask, PrivateTask]:
    """Split one question into what models may see and what they must never see."""
    public = PublicTask(
        task_id=task_id,
        images=manifest.png_paths,
        question=question.text,
        output_schema=question.output_schema,
        instructions=INSTRUCTIONS,
    )
    private = PrivateTask(
        task_id=task_id,
        record_id=manifest.record_id,
        seed=seed,
        qtype=question.qtype,
        level=question.level,
        answer=question.answer,
        referents=question.referents,
        evidence_cells=question.evidence_cells,
        knobs=manifest.knobs,
        split="main",
    )
    return public, private


def build_dataset(
    n_records: int,
    seed: int,
    preset_name: str,
    data_dir: Path = DATA_DIR,
    qtypes: list[QType] | None = None,
    n_per_type: int = 1,
    overwrite: bool = False,
) -> list[PrivateTask]:
    """Generate, render and package `n_records` records with seeds seed..seed+n_records-1."""
    knobs = preset(preset_name)
    records_dir, render_dir = data_dir / "records", data_dir / "render"
    public_dir, private_dir = data_dir / "tasks" / "public", data_dir / "tasks" / "private"
    _prepare_task_dirs(public_dir, private_dir, overwrite)
    records_dir.mkdir(parents=True, exist_ok=True)

    privates: list[PrivateTask] = []
    with Renderer() as renderer:
        for s in range(seed, seed + n_records):
            record = generate_record(s, knobs)
            (records_dir / f"{record.record_id}.json").write_text(
                record.model_dump_json(indent=2), encoding="utf-8"
            )
            questions = make_questions(record, random.Random(f"questions-{s}"), qtypes, n_per_type)
            manifest = renderer.render(record, render_dir)
            for j, q in enumerate(questions):
                public, private = build_tasks(q, manifest, f"{record.record_id}_q{j:02d}", s)
                (public_dir / f"{public.task_id}.json").write_text(
                    public.model_dump_json(indent=2), encoding="utf-8"
                )
                (private_dir / f"{private.task_id}.json").write_text(
                    private.model_dump_json(indent=2), encoding="utf-8"
                )
                privates.append(private)
            print(f"{record.record_id}: {len(questions)} tasks")

    write_manifest_csv(privates, data_dir / "tasks" / "manifest.csv")
    return privates


def write_manifest_csv(tasks: list[PrivateTask], path: Path) -> None:
    """One row per task for analysis joins (ids, qtype, level, split, every knob)."""
    knob_names = list(tasks[0].knobs.model_dump()) if tasks else []
    fields = ["task_id", "record_id", "seed", "qtype", "level", "split", "sweep_knob", "validation"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields + knob_names)
        w.writeheader()
        for t in tasks:
            w.writerow(
                {
                    "task_id": t.task_id,
                    "record_id": t.record_id,
                    "seed": t.seed,
                    "qtype": t.qtype,
                    "level": t.level,
                    "split": t.split,
                    "sweep_knob": t.sweep_knob or "",
                    "validation": t.validation.status if t.validation else "",
                    **t.knobs.model_dump(),
                }
            )


def _prepare_task_dirs(public_dir: Path, private_dir: Path, overwrite: bool) -> None:
    """Refuse to mix a new dataset with stale task files unless --overwrite is given."""
    existing = [p for d in (public_dir, private_dir) if d.is_dir() for p in d.glob("*.json")]
    if existing and not overwrite:
        raise SystemExit(
            f"{len(existing)} task files already exist under {public_dir.parent}; "
            "pass --overwrite to replace them."
        )
    for p in existing:
        p.unlink()
    public_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--design", choices=["main"], default="main", help="sweep arrives in Phase 3")
    ap.add_argument("--preset", default="easy")
    ap.add_argument("--records", type=int, default=10)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--per-type", type=int, default=1, help="questions per qtype per record")
    ap.add_argument("--qtypes", default=",".join(IMPLEMENTED))
    ap.add_argument("--overwrite", action="store_true", help="delete existing task files first")
    args = ap.parse_args()

    tasks = build_dataset(
        n_records=args.records,
        seed=args.seed,
        preset_name=args.preset,
        qtypes=args.qtypes.split(","),
        n_per_type=args.per_type,
        overwrite=args.overwrite,
    )
    print(f"wrote {len(tasks)} tasks to {DATA_DIR / 'tasks'}")


if __name__ == "__main__":
    main()
