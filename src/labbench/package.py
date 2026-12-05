"""Dataset builder: generate -> question -> render -> validate -> public/private files.
CLAUDE-OWNED. Spec: docs/SPEC.md §7.

Usage:
    uv run python -m labbench.package --design main --preset easy --records 10 --seed 0
    uv run python -m labbench.package --design sweep --preset medium_clean --records 12 \
        --seed 1000 --set layout_v1 --vary table_style,n_dates,corrections,dpi

Designs:
- main:  every record rendered once with one preset.
- sweep: every record rendered with the baseline preset and once per (knob, value) with
         only that knob changed (SPEC §6), so differences are attributable to that knob.
         Knob values the renderer can't produce yet are skipped with a message.

Every task is checked by the independent validator (validate/pdf_check.py) while the set
is built. Dropped tasks are not written as tasks; they are listed in dropped.jsonl with
the reasons. Flagged tasks are written, with validation.status == "flag".

--set NAME writes to data/tasks/NAME/ and data/render/NAME/ so sets don't overwrite each
other. Without it, tasks go to data/tasks/ (the Phase-1 slice layout).
"""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path
from typing import Literal

from labbench.config import DATA_DIR, load_knobs_config, preset
from labbench.generate.questions import IMPLEMENTED, make_questions
from labbench.generate.record import generate_record
from labbench.render.render import Renderer, check_supported
from labbench.schemas import Knobs, PrivateTask, PublicTask, QType, Question, RenderManifest
from labbench.validate.pdf_check import validate_task

Design = Literal["main", "sweep"]

INSTRUCTIONS = (
    "Answer the question using only the lab report image(s). "
    "Copy test names, numbers and units exactly as printed. "
    "Reply with one JSON object that matches the JSON schema."
)


def build_tasks(
    question: Question,
    manifest: RenderManifest,
    task_id: str,
    seed: int,
    sweep_knob: str | None = None,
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
        focus=question.focus,
        answer=question.answer,
        referents=question.referents,
        evidence_cells=question.evidence_cells,
        knobs=manifest.knobs,
        split="main" if sweep_knob is None else "sweep",
        sweep_knob=sweep_knob,
    )
    return public, private


def sweep_variants(baseline: Knobs, vary: list[str]) -> list[tuple[str, Knobs, str | None]]:
    """(variant name, knobs, varied knob) for the baseline and each one-knob change.

    Values come from config/knobs.yaml `knobs`; unsupported ones are skipped and reported.
    """
    choices = load_knobs_config()["knobs"]
    variants: list[tuple[str, Knobs, str | None]] = [("base", baseline, None)]
    for knob in vary:
        for value in choices[knob]:
            if value == getattr(baseline, knob):
                continue
            knobs = baseline.model_copy(update={knob: value})
            name = f"{knob}-{str(value).lower()}"
            try:
                check_supported(knobs)
            except NotImplementedError as e:
                print(f"skipping variant {name}: {e}")
                continue
            variants.append((name, knobs, knob))
    return variants


def build_dataset(
    n_records: int,
    seed: int,
    preset_name: str,
    data_dir: Path = DATA_DIR,
    qtypes: list[QType] | None = None,
    n_per_type: int = 1,
    overwrite: bool = False,
    design: Design = "main",
    vary: list[str] | None = None,
    set_name: str | None = None,
    n_targeted: int = 0,
) -> list[PrivateTask]:
    """Generate, render, validate and package records with seeds seed..seed+n_records-1.

    Returns the tasks that were written (kept or flagged); dropped ones go to dropped.jsonl.
    """
    baseline = preset(preset_name)
    if design == "main":
        variants: list[tuple[str, Knobs, str | None]] = [("", baseline, None)]
    else:
        vary = vary if vary is not None else load_knobs_config()["sweep"]["vary"]
        variants = sweep_variants(baseline, vary)
    check_supported(baseline)

    sub = Path(set_name) if set_name else Path()
    task_dir = data_dir / "tasks" / sub
    public_dir, private_dir = task_dir / "public", task_dir / "private"
    _prepare_task_dirs(public_dir, private_dir, overwrite)
    thresholds = load_knobs_config()["validation"]

    written: list[PrivateTask] = []
    dropped: list[PrivateTask] = []
    with Renderer() as renderer:
        for s in range(seed, seed + n_records):
            for name, knobs, sweep_knob in variants:
                record = generate_record(s, knobs)
                records_dir = data_dir / "records" / sub / name
                records_dir.mkdir(parents=True, exist_ok=True)
                (records_dir / f"{record.record_id}.json").write_text(
                    record.model_dump_json(indent=2), encoding="utf-8"
                )
                rng = random.Random(f"questions-{s}")
                questions = make_questions(record, rng, qtypes, n_per_type, n_targeted)
                manifest = renderer.render(record, data_dir / "render" / sub / name)
                prefix = f"{record.record_id}_{name}" if name else record.record_id
                for j, q in enumerate(questions):
                    public, private = build_tasks(q, manifest, f"{prefix}_q{j:02d}", s, sweep_knob)
                    private.validation = validate_task(
                        manifest,
                        private,
                        max_overlap=thresholds["max_overlap"],
                        ocr_min_confidence=thresholds["ocr_min_confidence"],
                    )
                    if private.validation.status == "drop":
                        dropped.append(private)
                        continue
                    (public_dir / f"{public.task_id}.json").write_text(
                        public.model_dump_json(indent=2), encoding="utf-8"
                    )
                    (private_dir / f"{private.task_id}.json").write_text(
                        private.model_dump_json(indent=2), encoding="utf-8"
                    )
                    written.append(private)
            print(f"seed {s}: {len(variants)} variant(s) rendered")

    write_manifest_csv(written + dropped, task_dir / "manifest.csv")
    (task_dir / "dropped.jsonl").write_text(
        "".join(t.model_dump_json() + "\n" for t in dropped), encoding="utf-8"
    )
    flagged = sum(t.validation.status == "flag" for t in written if t.validation)
    print(f"validation: {len(written) - flagged} keep, {flagged} flag, {len(dropped)} drop")
    for t in dropped:
        print(f"  dropped {t.task_id}: {'; '.join(t.validation.reasons)}")
    return written


def write_manifest_csv(tasks: list[PrivateTask], path: Path) -> None:
    """One row per task for analysis joins (ids, qtype, level, split, every knob)."""
    knob_names = list(tasks[0].knobs.model_dump()) if tasks else []
    fields = [
        "task_id",
        "record_id",
        "seed",
        "qtype",
        "level",
        "focus",
        "split",
        "sweep_knob",
        "validation",
    ]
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
                    "focus": t.focus,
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
    ap.add_argument("--design", choices=["main", "sweep"], default="main")
    ap.add_argument("--set", dest="set_name", default=None, help="subfolder name for this set")
    ap.add_argument("--vary", default=None, help="sweep knobs, comma list (default: config)")
    ap.add_argument(
        "--targeted",
        type=int,
        default=0,
        help="extra questions per record per failure mode (corrections, neighbour flags)",
    )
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
        design=args.design,
        vary=args.vary.split(",") if args.vary else None,
        set_name=args.set_name,
        n_targeted=args.targeted,
    )
    print(f"wrote {len(tasks)} tasks to {DATA_DIR / 'tasks' / (args.set_name or '')}")


if __name__ == "__main__":
    main()
