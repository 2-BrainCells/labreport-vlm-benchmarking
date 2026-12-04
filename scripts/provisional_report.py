"""PROVISIONAL accuracy report for a noise-sweep run, until the hand-written scorer
(score/score.py) and statistics (analysis/stats.py) exist. Not the official scoring.

    uv run python scripts/provisional_report.py --run scan_v1 --set scan_v1

Correctness uses export_samples.provisional_correct: numbers exact, flags case-insensitive,
units compared after Unicode NFKC with '^' and spaces removed (so µ/μ and 10³/10^3 match).
Paired comparisons use the same question on the clean and damaged renders of a record;
b = right on clean and wrong on damaged, c = the reverse; exact McNemar p = two-sided
binomial test of b vs c, not corrected for multiple comparisons.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict

from export_samples import DATA, latest_rows, provisional_correct, variant
from scipy.stats import binomtest

SHORT = {
    "google/gemini-3.1-pro": "gemini-3.1-pro",
    "Qwen/Qwen3-VL-235B-A22B-Instruct": "qwen3-vl-235b",
    "google/gemma-4-26B-A4B-it": "gemma4-26b",
}
LEVELS = ["clean", "light", "heavy"]
FOCUS = ["random", "correction", "neighbour_flag"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--set", dest="set_name", required=True)
    args = ap.parse_args()

    tasks = {
        p.stem: json.loads(p.read_text("utf-8"))
        for p in (DATA / "tasks" / args.set_name / "private").glob("*.json")
    }
    rows = latest_rows(DATA / "runs" / f"{args.run}.jsonl")
    ok = {
        (SHORT[m], t): provisional_correct(tasks[t]["answer"], r["parsed"])
        for (t, m), r in rows.items()
    }
    models = [m for m in SHORT.values() if any(k[0] == m for k in ok)]

    acc: dict[tuple, list[int]] = defaultdict(lambda: [0, 0])
    for (m, t), right in ok.items():
        task = tasks[t]
        noise, focus = task["knobs"]["noise"], task["focus"]
        ocr = "ocr_flagged" if task["validation"]["status"] == "flag" else "ocr_ok"
        for key in [("all", "all"), (noise, "all"), ("all", focus), (noise, focus), (noise, ocr)]:
            acc[(m, *key)][0] += right
            acc[(m, *key)][1] += 1

    def line(label: str, noise: str, group: str) -> str:
        cells = []
        for m in models:
            a, n = acc[(m, noise, group)]
            cells.append(f"{a:>4}/{n:<4} {a / n if n else 0:>4.0%}")
        return f"| {label} | " + " | ".join(cells) + " |"

    print(f"Run {args.run} on {args.set_name} (PROVISIONAL exact-match check)\n")
    print("| | " + " | ".join(models) + " |")
    print("|---" * (len(models) + 1) + "|")
    print(line("all", "all", "all"))
    for lv in LEVELS:
        print(line(f"noise={lv}", lv, "all"))
    for f in FOCUS:
        print(line(f"focus={f}", "all", f))
        for lv in LEVELS:
            print(line(f"  {f}, {lv}", lv, f))
    for lv in ["light", "heavy"]:
        print(line(f"{lv}, OCR-flagged", lv, "ocr_flagged"))
        print(line(f"{lv}, OCR-ok", lv, "ocr_ok"))

    print("\nPaired clean vs damaged, same question (b: clean right -> damaged wrong; c: reverse)")
    groups: dict[str, dict[str, str]] = defaultdict(dict)
    for t, task in tasks.items():
        groups[t.replace(f"_{variant(t)}_", "_")][task["knobs"]["noise"]] = t
    for focus in ["all", "correction"]:
        for m in models:
            for lv in ["light", "heavy"]:
                b = c = n = 0
                for g in groups.values():
                    if "clean" not in g or lv not in g:
                        continue
                    if focus != "all" and tasks[g["clean"]]["focus"] != focus:
                        continue
                    x, y = ok.get((m, g["clean"])), ok.get((m, g[lv]))
                    if x is None or y is None:
                        continue
                    n += 1
                    b += x and not y
                    c += y and not x
                p = binomtest(b, b + c, 0.5).pvalue if b + c else 1.0
                print(
                    f"  {focus:<10} {m:<15} clean vs {lv:<5} n={n:<4} b={b:<3} c={c:<3} p={p:.3g}"
                )

    issues = defaultdict(int)
    cost = defaultdict(float)
    for (t, m), r in rows.items():
        cost[SHORT[m]] += r.get("cost_usd") or 0
        if not r["raw_text"] or r["parse_error"]:
            issues[SHORT[m]] += 1
    print(f"\nempty or unparseable replies: {dict(issues) or 0}")
    print(
        "cost: "
        + ", ".join(f"{m} ${v:.3f}" for m, v in cost.items())
        + f"; total ${sum(cost.values()):.3f}"
    )


if __name__ == "__main__":
    main()
