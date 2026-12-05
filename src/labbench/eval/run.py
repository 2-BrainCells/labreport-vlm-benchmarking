"""Evaluation runner CLI. CLAUDE-OWNED. Spec: docs/SPEC.md §8.

Usage:
    uv run python -m labbench.eval.run --models qwen3-vl-235b --conditions image \
        --run-id slice_v1 [--dry-run] [--limit N]

- Always prints a cost estimate first; --dry-run stops there (no API key needed).
- Refuses to start if the estimate exceeds config/models.yaml budget.max_usd_per_run, and
  stops mid-run if actual (uncached) spend reaches it.
- Resumable: skips (task, model, condition) already in data/runs/<run_id>.jsonl.
- Parses the first JSON object from the reply; on failure stores parse_error.
- Writes one ModelResponse per line, plus <run_id>.meta.json with the prompt template.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import APIError
from PIL import Image

from labbench.config import DATA_DIR, load_models_config
from labbench.eval import conditions
from labbench.schemas import Condition, ModelResponse, PublicTask

# Cost-estimate heuristics (no API call needed). Image tokens come from the model's
# measured `image_tokens` in config/models.yaml when present (fixed + per_mpx * megapixels);
# otherwise they assume 28x28-pixel patches, which over-counts for models that downscale
# pages. Output assumes a short JSON answer, which under-counts for "thinking" models.
# Real costs are printed after the run from the provider's token counts.
PIXELS_PER_IMAGE_TOKEN = 28 * 28
CHARS_PER_TEXT_TOKEN = 4
EST_OUTPUT_TOKENS = 80

THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


@dataclass(frozen=True)
class Estimate:
    calls: int
    input_tokens: int
    output_tokens: int
    usd: float


def parse_json_object(text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Return (first JSON object in text, None) or (None, reason).

    Ignores <think> blocks and ``` fences, then tries to decode from each '{'.
    """
    cleaned = THINK_BLOCK.sub("", text)
    decoder = json.JSONDecoder()
    for i, ch in enumerate(cleaned):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(cleaned, i)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return obj, None
    return None, "no JSON object found in reply"


def load_tasks(task_dir: Path, limit: int | None = None) -> list[PublicTask]:
    paths = sorted(task_dir.glob("*.json"))[:limit]
    if not paths:
        raise SystemExit(f"no task files in {task_dir}; run `python -m labbench.package` first")
    return [PublicTask.model_validate_json(p.read_text(encoding="utf-8")) for p in paths]


def select_models(cfg: dict[str, Any], spec: str) -> list[dict[str, Any]]:
    """'all' or a comma list of labels/ids from config/models.yaml. Every model needs prices."""
    models = cfg["models"]
    if spec != "all":
        wanted = set(spec.split(","))
        models = [m for m in models if m["label"] in wanted or m["id"] in wanted]
        unknown = wanted - {m["label"] for m in models} - {m["id"] for m in models}
        if unknown:
            raise SystemExit(f"unknown models {sorted(unknown)}; see config/models.yaml")
    for m in models:
        if m.get("price_in_per_m") is None or m.get("price_out_per_m") is None:
            raise SystemExit(f"{m['id']}: add price_in_per_m / price_out_per_m to models.yaml")
    return models


def image_tokens(model: dict[str, Any], pixels: int) -> int:
    """Input tokens for one image: the model's measured fit if configured, else patches."""
    fit = model.get("image_tokens")
    if fit:
        return math.ceil(fit.get("fixed", 0) + fit.get("per_mpx", 0) * pixels / 1e6)
    return math.ceil(pixels / PIXELS_PER_IMAGE_TOKEN)


def estimate(
    tasks: list[PublicTask], model: dict[str, Any], condition: Condition, data_dir: Path
) -> Estimate:
    """Heuristic token and cost estimate for one model × condition (see constants above)."""
    tokens_in = 0
    for t in tasks:
        text = conditions.SYSTEM_PROMPT + conditions.user_text(t)
        tokens_in += len(text) // CHARS_PER_TEXT_TOKEN
        if condition == "image":
            for p in t.images:
                with Image.open(data_dir / p) as im:
                    tokens_in += image_tokens(model, im.width * im.height)
    tokens_out = EST_OUTPUT_TOKENS * len(tasks)
    usd = (tokens_in * model["price_in_per_m"] + tokens_out * model["price_out_per_m"]) / 1e6
    return Estimate(len(tasks), tokens_in, tokens_out, usd)


def done_keys(out_path: Path) -> set[tuple[str, str, str]]:
    """(task_id, model, condition) already answered in this run file.

    Rows with an empty reply don't count, so a re-run asks again; the new row is appended
    and readers keep the last row per key (see analysis.score_run.load_responses).
    """
    if not out_path.exists():
        return set()
    keys = set()
    for line in out_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if r["raw_text"]:
                keys.add((r["task_id"], r["model"], r["condition"]))
    return keys


def to_response(
    task_id: str, model: str, condition: Condition, out: dict[str, Any]
) -> ModelResponse:
    """Turn an adapter result into a ModelResponse row, parsing the JSON answer."""
    parsed, err = parse_json_object(out["text"])
    return ModelResponse(
        task_id=task_id,
        model=model,
        condition=condition,
        prompt_hash=out["hash"],
        raw_text=out["text"],
        finish_reason=out.get("finish_reason"),
        parsed=parsed,
        parse_error=err,
        latency_s=out.get("latency_s"),
        input_tokens=out.get("input_tokens"),
        output_tokens=out.get("output_tokens"),
        cost_usd=0.0 if out.get("cached") else out.get("cost_usd"),
        cached=bool(out.get("cached")),
    )


def run(
    client: Any,
    tasks: list[PublicTask],
    models: list[dict[str, Any]],
    conds: list[Condition],
    out_path: Path,
    budget_usd: float,
    data_dir: Path = DATA_DIR,
) -> tuple[int, int, float]:
    """Call every (task, model, condition) not yet in out_path. Returns (written, failed, usd).

    `client` needs a `chat(model, messages) -> dict` method (DeepInfraClient in practice).
    """
    done = done_keys(out_path)
    written = failed = 0
    spent = 0.0
    with open(out_path, "a", encoding="utf-8") as f:
        for m in models:
            for cond in conds:
                for t in tasks:
                    if (t.task_id, m["id"], cond) in done:
                        continue
                    if spent >= budget_usd:
                        print(f"budget of ${budget_usd:.2f} reached; stopping", file=sys.stderr)
                        return written, failed, spent
                    messages = conditions.build_messages(t, cond, data_dir=data_dir)
                    try:
                        out = client.chat(m["id"], messages)
                    except APIError as e:
                        failed += 1
                        print(f"FAILED {t.task_id} {m['label']} {cond}: {e}", file=sys.stderr)
                        if getattr(e, "status_code", None) == 402:
                            # Key or account out of credit: every later call fails too.
                            print(
                                "stopping: the API key reached its spending limit (402); "
                                "raise it and re-run the same command to resume",
                                file=sys.stderr,
                            )
                            return written, failed, spent
                        continue
                    resp = to_response(t.task_id, m["id"], cond, out)
                    spent += resp.cost_usd or 0.0
                    f.write(resp.model_dump_json() + "\n")
                    f.flush()
                    written += 1
                    status = "parse_error" if resp.parse_error else json.dumps(resp.parsed)
                    print(f"{t.task_id} {m['label']:<16} {cond:<6} {status}")
    return written, failed, spent


def write_meta(path: Path, models: list[dict[str, Any]], conds: list[str], cfg: dict) -> None:
    """Save the prompt template and settings next to the results."""
    meta = {
        "prompt_version": conditions.PROMPT_VERSION,
        "system_prompt": conditions.SYSTEM_PROMPT,
        "user_template": "{instructions}\\n\\nQuestion: {question}\\n\\nJSON schema:\\n{schema}",
        "models": models,
        "conditions": conds,
        "generation": cfg.get("generation", {}),
    }
    path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--tasks", type=Path, default=DATA_DIR / "tasks" / "public")
    ap.add_argument("--models", default="all", help="'all' or comma list of labels/ids")
    ap.add_argument("--conditions", default="image")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--limit", type=int, default=None, help="first N tasks only")
    ap.add_argument("--dry-run", action="store_true", help="print the estimate and exit")
    args = ap.parse_args()

    cfg = load_models_config()
    models = select_models(cfg, args.models)
    conds: list[Condition] = args.conditions.split(",")
    tasks = load_tasks(args.tasks, args.limit)
    budget = float(cfg["budget"]["max_usd_per_run"])
    runs_dir = DATA_DIR / "runs"
    out_path = runs_dir / f"{args.run_id}.jsonl"
    done = done_keys(out_path)

    total = 0.0
    print(
        f"{'model':<18} {'condition':<10} {'calls':>6} {'in tok':>10} {'out tok':>8} {'est $':>8}"
    )
    for m in models:
        for c in conds:
            pending = [t for t in tasks if (t.task_id, m["id"], c) not in done]
            e = estimate(pending, m, c, DATA_DIR)
            total += e.usd
            print(
                f"{m['label']:<18} {c:<10} {e.calls:>6} {e.input_tokens:>10} {e.output_tokens:>8} {e.usd:>8.3f}"
            )
    print(
        f"estimated total ${total:.3f} for calls not yet in {out_path.name} "
        f"(heuristic; cached calls cost $0) — budget ${budget:.2f}"
    )
    if args.dry_run:
        return
    if total > budget:
        raise SystemExit("estimate exceeds budget.max_usd_per_run; reduce --limit or models")

    from labbench.eval.adapters.deepinfra import DeepInfraClient  # needs DEEPINFRA_TOKEN

    runs_dir.mkdir(parents=True, exist_ok=True)
    write_meta(runs_dir / f"{args.run_id}.meta.json", models, conds, cfg)
    written, failed, spent = run(DeepInfraClient(cfg), tasks, models, conds, out_path, budget)
    print(f"wrote {written} responses to {out_path}; {failed} failed; spent ${spent:.4f}")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
