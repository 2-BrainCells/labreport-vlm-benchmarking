"""Static figures for the slides and README, from a finished run (PROVISIONAL scoring:
export_samples.provisional_correct, until the hand-written scorer exists).

    uv run python scripts/make_figures.py      # writes docs/figures/*.png

1. fig_corrections.png  accuracy on hand-corrected values by scan damage, per model, with the
                        range of all other questions as a band
2. fig_error_types.png  what the wrong answers on corrected values were, per model
3. fig_example.png      one corrected cell, clean vs heavy, with each model's answer

Colours: the first three categorical slots of the reference palette (validated all-pairs for
colour-blind readers by the palette's authors). Orange and aqua are below 3:1 contrast on
white, so every series also carries a direct text label.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from export_samples import DATA, ROOT, latest_rows, provisional_correct, variant
from PIL import Image

RUN = SET = "scan_v1"
OUT = ROOT / "docs" / "figures"
MODELS = {  # id -> (label, colour)
    "google/gemini-3.1-pro": ("gemini-3.1-pro", "#257de0"),
    "Qwen/Qwen3-VL-235B-A22B-Instruct": ("qwen3-vl-235b", "#f47230"),
    "google/gemma-4-26B-A4B-it": ("gemma4-26b", "#00b894"),
}
LEVELS = ["clean", "light", "heavy"]
INK, INK_2, GRID, AXIS, BAND = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#efefef"
FOOTNOTE = "scan_v1, provisional exact-match scoring; synthetic reports"
EXAMPLE = "r002030"  # struck 63, corrected 76: struck value and joined-number failures

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 11,
        "axes.edgecolor": AXIS,
        "axes.labelcolor": INK_2,
        "xtick.color": INK_2,
        "ytick.color": INK_2,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def load() -> tuple[dict, dict]:
    tasks = {
        p.stem: json.loads(p.read_text("utf-8"))
        for p in (DATA / "tasks" / SET / "private").glob("*.json")
    }
    return tasks, latest_rows(DATA / "runs" / f"{RUN}.jsonl")


def corrected_result(task: dict) -> dict:
    rec_path = DATA / "records" / SET / variant(task["task_id"]) / f"{task['record_id']}.json"
    rec = json.loads(rec_path.read_text("utf-8"))
    name, day = task["referents"]["tests"][0], task["referents"]["dates"][0]
    return next(x for x in rec["results"] if x["display_name"] == name and x["collected"] == day)


def error_kind(task: dict, parsed: dict | None) -> str:
    res = corrected_result(task)
    try:
        got = float((parsed or {}).get("value"))
    except (TypeError, ValueError):
        return "other"
    if got == res["printed_value"]:
        return "struck-through value"
    if got in joined_readings(res["printed_value"], res["value"]):
        return "both numbers joined"
    return "other"


def joined_readings(struck: float, corrected: float) -> set[float]:
    """Numbers a reader gets by running the two printed numbers together: '63' + '76' ->
    6376 or 63.76; '36' + '40' -> 36.4 (from '36.40'); '4' + '5' -> 45."""
    a, b = f"{struck:g}", f"{corrected:g}"
    out = set()
    for text in (a + b, f"{a}.{b}"):
        try:
            out.add(float(text))
        except ValueError:  # e.g. '4.1.5.1'
            pass
    return out


def spread(ends: dict[str, float], min_gap: float) -> dict[str, float]:
    """Label heights: each line's end value, pushed down until labels are min_gap apart
    (leader lines show which point each label belongs to)."""
    ys: dict[str, float] = {}
    previous = None
    for m in sorted(ends, key=ends.get, reverse=True):
        y = ends[m] if previous is None else min(ends[m], previous - min_gap)
        ys[m] = previous = y
    return ys


def fig_corrections(tasks: dict, rows: dict) -> None:
    acc = defaultdict(lambda: [0, 0])
    for (t, m), r in rows.items():
        task = tasks[t]
        group = "correction" if task["focus"] == "correction" else "other"
        key = (m, group, task["knobs"]["noise"])
        acc[key][0] += provisional_correct(task["answer"], r["parsed"])
        acc[key][1] += 1
    pct = {k: 100 * a / n for k, (a, n) in acc.items()}

    fig, ax = plt.subplots(figsize=(8, 5), dpi=200)
    x = range(len(LEVELS))
    lo = [min(pct[(m, "other", lv)] for m in MODELS) for lv in LEVELS]
    hi = [max(pct[(m, "other", lv)] for m in MODELS) for lv in LEVELS]
    ax.fill_between(x, lo, hi, color=BAND, zorder=1, linewidth=0)
    ax.text(
        2.1,
        (lo[-1] + hi[-1]) / 2,
        "all other questions, every model",
        color=INK_2,
        fontsize=9,
        va="center",
    )
    label_y = spread({m: pct[(m, "correction", LEVELS[-1])] for m in MODELS}, min_gap=6.0)
    for m, (label, colour) in MODELS.items():
        ys = [pct[(m, "correction", lv)] for lv in LEVELS]
        ax.plot(x, ys, color=colour, linewidth=2, solid_capstyle="round", zorder=3, label=label)
        ax.scatter(x, ys, s=64, color=colour, edgecolors="white", linewidths=2, zorder=4)
        ax.annotate(
            f"{label}  {ys[-1]:.0f}%",
            xy=(2, ys[-1]),
            xytext=(2.15, label_y[m]),
            va="center",
            color=INK,
            fontsize=10,
            arrowprops={"arrowstyle": "-", "color": AXIS, "linewidth": 1, "shrinkB": 6},
        )
    ax.set_xticks(list(x), ["clean", "light damage", "heavy damage"])
    ax.set_xlim(-0.15, 3.1)
    ax.set_ylim(0, 105)
    ax.set_yticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
    ax.grid(axis="y", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.legend(loc="lower left", frameon=False, fontsize=10, labelcolor=INK_2)
    fig.suptitle(
        "Hand-corrected values: accuracy by scan damage",
        x=0.02,
        ha="left",
        fontsize=14,
        color=INK,
        fontweight="semibold",
    )
    ax.set_title(
        "39 corrected values per point, same pages at each level; qwen and gemma overlap after clean",
        loc="left",
        fontsize=10,
        color=INK_2,
    )
    fig.tight_layout()
    fig.text(0.99, 0.01, FOOTNOTE, ha="right", va="bottom", fontsize=8, color=INK_2)
    fig.savefig(OUT / "fig_corrections.png")
    plt.close(fig)


def fig_error_types(tasks: dict, rows: dict) -> None:
    kinds = ["struck-through value", "both numbers joined", "other"]
    colours = ["#257de0", "#f47230", "#00b894"]
    counts = {m: Counter() for m in MODELS}
    for (t, m), r in rows.items():
        task = tasks[t]
        if task["focus"] == "correction" and not provisional_correct(task["answer"], r["parsed"]):
            counts[m][error_kind(task, r["parsed"])] += 1

    fig, ax = plt.subplots(figsize=(8, 4.0), dpi=200)
    labels = [MODELS[m][0] for m in MODELS]
    for i, m in enumerate(MODELS):
        left = 0
        for kind, colour in zip(kinds, colours, strict=True):
            n = counts[m][kind]
            if not n:
                continue
            ax.barh(i, n - 0.6, left=left + 0.3, height=0.5, color=colour, zorder=3)
            if n >= 4:  # only when the number fits inside the segment
                ink = "white"
                ax.text(left + n / 2, i, str(n), ha="center", va="center", color=ink, fontsize=10)
            left += n
        ax.text(left + 1, i, f"{left} wrong of 117", va="center", color=INK_2, fontsize=10)
    ax.set_yticks(range(len(labels)), labels, color=INK)
    ax.invert_yaxis()
    ax.set_xlim(0, 85)
    ax.set_xlabel("wrong answers on hand-corrected values (all damage levels)")
    ax.grid(axis="x", color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in colours]
    ax.legend(
        handles,
        kinds,
        loc="lower left",
        bbox_to_anchor=(0, 1.0),
        ncol=3,
        frameon=False,
        fontsize=10,
        labelcolor=INK_2,
    )
    fig.suptitle(
        "Most wrong answers are the crossed-out number",
        x=0.02,
        ha="left",
        fontsize=14,
        color=INK,
        fontweight="semibold",
    )
    fig.tight_layout()
    fig.text(0.99, 0.01, FOOTNOTE, ha="right", va="bottom", fontsize=8, color=INK_2)
    fig.savefig(OUT / "fig_error_types.png")
    plt.close(fig)


def fig_example(tasks: dict, rows: dict) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(8, 4.2), dpi=200)
    for ax, level, v in zip(axes, ["clean", "heavy"], ["base", "noise-heavy"], strict=True):
        task_id = next(
            t
            for t, task in tasks.items()
            if t.startswith(f"{EXAMPLE}_{v}_") and task["focus"] == "correction"
        )
        task = tasks[task_id]
        manifest = json.loads(
            (DATA / "render" / SET / v / EXAMPLE / "manifest.json").read_text("utf-8")
        )
        boxes = {c["cell_id"]: c["box"] for c in manifest["cells"]}
        name, value = boxes[task["evidence_cells"][0]], boxes[task["evidence_cells"][1]]
        s = manifest["knobs"]["dpi"] / 72
        crop = (
            round((name["x0"] - 4) * s),
            round((value["y0"] - 8) * s),
            round((value["x1"] + 70) * s),
            round((value["y1"] + 8) * s),
        )
        with Image.open(DATA / manifest["png_paths"][0]) as page:
            ax.imshow(page.crop(crop))
        ax.set_axis_off()
        answers = "   ".join(
            f"{label}: {(rows[(task_id, m)]['parsed'] or {}).get('value')}"
            for m, (label, _) in MODELS.items()
        )
        ax.set_title(
            f"{level}: correct answer {task['answer']['value']:g}   |   {answers}",
            loc="left",
            fontsize=10,
            color=INK,
        )
    fig.suptitle(
        "Struck 63, corrected by hand to 76: what the models answered",
        x=0.02,
        ha="left",
        fontsize=14,
        color=INK,
        fontweight="semibold",
    )
    fig.tight_layout()
    fig.savefig(OUT / "fig_example.png")
    plt.close(fig)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tasks, rows = load()
    fig_corrections(tasks, rows)
    fig_error_types(tasks, rows)
    fig_example(tasks, rows)
    print(f"wrote {sorted(p.name for p in OUT.glob('*.png'))} to {OUT}")


if __name__ == "__main__":
    main()
