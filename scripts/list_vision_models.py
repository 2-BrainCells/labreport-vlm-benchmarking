"""List DeepInfra models that accept image input, with prices.

Usage: uv run python scripts/list_vision_models.py [--json]
Uses DeepInfra's public model list; no API key needed.
"""

from __future__ import annotations

import argparse
import json
import urllib.request

URL = "https://api.deepinfra.com/models/list"
IMAGE_TAGS = {"vision", "multimodal"}


def per_million(pricing: dict) -> tuple[float | None, float | None]:
    """Best-effort conversion of DeepInfra pricing to USD per 1M tokens."""
    if not isinstance(pricing, dict):
        return None, None
    cin = pricing.get("cents_per_input_token")
    cout = pricing.get("cents_per_output_token")
    if cin is not None and cout is not None:
        return round(cin * 1e6 / 100, 4), round(cout * 1e6 / 100, 4)
    return None, None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true", help="print raw JSON entries")
    args = ap.parse_args()

    with urllib.request.urlopen(URL, timeout=60) as r:
        models = json.load(r)

    rows = []
    for m in models:
        tags = set(m.get("tags") or [])
        if tags & IMAGE_TAGS:
            pin, pout = per_million(m.get("pricing", {}))
            rows.append((m.get("model_name"), pin, pout, m.get("pricing")))

    rows.sort(key=lambda r: (r[1] is None, r[1] or 0))
    if args.json:
        print(json.dumps([{"model": r[0], "pricing": r[3]} for r in rows], indent=2))
        return
    print(f"{'model':60s} {'$/1M in':>10s} {'$/1M out':>10s}")
    for name, pin, pout, raw in rows:
        if pin is None:
            print(f"{name:60s} {'?':>10s} {'?':>10s}   raw={raw}")
        else:
            print(f"{name:60s} {pin:>10.3f} {pout:>10.3f}")
    print(f"\n{len(rows)} image-capable models. Add chosen ids (and prices) to config/models.yaml.")


if __name__ == "__main__":
    main()
