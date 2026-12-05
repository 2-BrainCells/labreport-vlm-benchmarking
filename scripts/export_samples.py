"""Copy a small, inspectable subset of data/ (git-ignored) into samples/ (committed).

    uv run python scripts/export_samples.py

What goes in (see samples/README.md, written by this script):
- every run file (model answers, tokens, cost) and its meta
- for each task set: manifest.csv, dropped.jsonl, and all public + private task files
- full page images + PDF for a few records, in every variant
- a failure gallery: the answer cell (with its row) cut from the page, for wrong answers on
  targeted questions, plus a table of what each model answered

"Wrong" here uses the same provisional exact-match rule as docs/RUN_NOTES.md, until the
hand-written scorer (score/score.py) exists.
"""

from __future__ import annotations

import csv
import json
import shutil
import unicodedata
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA, OUT = ROOT / "data", ROOT / "samples"
SETS = ["layout_v1", "scan_v1"]
RUNS = ["slice_v1", "layout_v1", "scan_v1"]
PAGE_RECORDS = {
    "scan_v1": ["r002002", "r002019", "r002030"]
}  # struck-value failures; r002030 is the figure example
GALLERY_RUN, GALLERY_SET = "scan_v1", "scan_v1"


def provisional_correct(expected: dict, got: dict | None) -> bool:
    """Numbers exact, flags case-insensitive, units after NFKC with '^' and spaces removed."""
    if not got:
        return False

    def unit(u: object) -> str:
        return unicodedata.normalize("NFKC", str(u)).replace("^", "").replace(" ", "").casefold()

    for key, want in expected.items():
        have = got.get(key)
        if key == "value":
            try:
                if abs(float(have) - float(want)) > 1e-9:
                    return False
            except (TypeError, ValueError):
                return False
        elif key == "unit":
            if unit(have) != unit(want):
                return False
        elif str(have).strip().upper() != str(want).strip().upper():
            return False
    return True


def latest_rows(run: Path) -> dict[tuple[str, str], dict]:
    rows = {}
    for line in run.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            rows[(r["task_id"], r["model"])] = r  # last row per key wins (retries)
    return rows


def variant(task_id: str) -> str:
    return task_id.split("_", 1)[1].rsplit("_q", 1)[0]


def export_runs() -> None:
    dst = OUT / "runs"
    dst.mkdir(parents=True)
    for run in RUNS:
        for suffix in (".jsonl", ".meta.json"):
            src = DATA / "runs" / f"{run}{suffix}"
            if src.exists():
                shutil.copy2(src, dst / src.name)


def export_tasks() -> None:
    for s in SETS:
        src, dst = DATA / "tasks" / s, OUT / "tasks" / s
        for name in ("manifest.csv", "dropped.jsonl"):
            if (src / name).exists():
                dst.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src / name, dst / name)
        for side in ("public", "private"):
            shutil.copytree(src / side, dst / side)


def export_pages() -> None:
    for s, records in PAGE_RECORDS.items():
        for v_dir in sorted((DATA / "render" / s).iterdir()):
            for rec in records:
                src = v_dir / rec
                dst = OUT / "pages" / s / rec / v_dir.name
                dst.mkdir(parents=True)
                for name in ("page0.png", "report.pdf", "manifest.json"):
                    shutil.copy2(src / name, dst / name)


def export_gallery() -> list[dict]:
    """Crop the evidence row of every wrong answer on a targeted question."""
    tasks = DATA / "tasks" / GALLERY_SET / "private"
    rows = latest_rows(DATA / "runs" / f"{GALLERY_RUN}.jsonl")
    dst = OUT / "gallery"
    dst.mkdir(parents=True)
    entries = []
    for (task_id, model), r in sorted(rows.items()):
        task = json.loads((tasks / f"{task_id}.json").read_text(encoding="utf-8"))
        if task["focus"] == "random" or provisional_correct(task["answer"], r["parsed"]):
            continue
        render = DATA / "render" / GALLERY_SET / variant(task_id) / task["record_id"]
        manifest = json.loads((render / "manifest.json").read_text(encoding="utf-8"))
        boxes = {c["cell_id"]: c["box"] for c in manifest["cells"]}
        cell = next(c for c in task["evidence_cells"] if c.endswith("|value"))
        name_box, value_box = boxes[task["evidence_cells"][0]], boxes[cell]
        scale = manifest["knobs"]["dpi"] / 72
        crop_pt = (
            name_box["x0"] - 4,
            min(name_box["y0"], value_box["y0"]) - 14,
            value_box["x1"] + 60,
            max(name_box["y1"], value_box["y1"]) + 14,
        )
        image_name = f"{task_id}.png"
        if not (dst / image_name).exists():
            with Image.open(DATA / manifest["png_paths"][0]) as page:
                page.crop(tuple(round(v * scale) for v in crop_pt)).save(dst / image_name)
        entries.append(
            {
                "task_id": task_id,
                "model": model,
                "focus": task["focus"],
                "noise": task["knobs"]["noise"],
                "question": _question(task_id),
                "expected": json.dumps(task["answer"], ensure_ascii=False),
                "model_answer": json.dumps(r["parsed"], ensure_ascii=False),
                "validator": task["validation"]["status"],
                "image": f"gallery/{image_name}",
            }
        )
    with open(dst / "failures.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(entries[0]) if entries else ["task_id"])
        w.writeheader()
        w.writerows(entries)
    return entries


def _question(task_id: str) -> str:
    public = DATA / "tasks" / GALLERY_SET / "public" / f"{task_id}.json"
    return json.loads(public.read_text(encoding="utf-8"))["question"]


def write_readme(n_failures: int) -> None:
    (OUT / "README.md").write_text(
        f"""# Sample outputs

Generated from `data/` by `uv run python scripts/export_samples.py`; do not edit by hand.
All patients, labs and values are synthetic.

| Path | What it is |
|---|---|
| `runs/<run>.jsonl` | every model answer: task, model, raw reply, parsed JSON, tokens, cost, latency |
| `runs/<run>.meta.json` | models, prompt version and generation settings of the run |
| `tasks/<set>/public/*.json` | exactly what a model was given (image path, question, JSON schema) |
| `tasks/<set>/private/*.json` | expected answer, knobs, focus, evidence cells, validator result |
| `tasks/<set>/manifest.csv` | one row per task: knobs, qtype, focus, validation status |
| `pages/<set>/<record>/<variant>/` | page image models saw, the PDF it came from, cell boxes |
| `gallery/failures.csv` | {n_failures} wrong answers on targeted questions in scan_v1 (provisional check) |
| `gallery/<task_id>.png` | the asked row, cut from the page image the model saw |

Image paths inside task files are relative to `data/` in a full build
(`bash scripts/reproduce.sh` rebuilds the demo set; `python -m labbench.package` the rest).
""",
        encoding="utf-8",
    )


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    export_runs()
    export_tasks()
    export_pages()
    write_readme(len(export_gallery()))
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"wrote {sum(1 for p in OUT.rglob('*') if p.is_file())} files, {size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
