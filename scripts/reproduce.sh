#!/usr/bin/env bash
# One command, no API key needed: run the tests, build a small validated task set, and
# print what an evaluation of it would cost. Model calls need DEEPINFRA_TOKEN and are
# never made by this script.
#
#   bash scripts/reproduce.sh          # locally (needs uv, Tesseract, Playwright Chromium)
#   docker run --rm labbench           # same, inside the container (see Dockerfile)
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1/3 tests (boundary, generator, renderer, validator, eval runner) =="
uv run pytest -q

echo "== 2/3 build a small sweep set: 3 records x clean/light/heavy scans, targeted questions =="
uv run python -m labbench.package --design sweep --preset medium_clean --records 3 \
    --seed 2000 --set demo --vary noise --targeted 1 --overwrite

echo "== 3/3 cost estimate for evaluating it on the model panel (no calls made) =="
uv run python -m labbench.eval.run --tasks data/tasks/demo/public --run-id demo --dry-run

cat <<'EOF'

Done. Inspect:
  data/render/demo/<variant>/<record>/page0.png   the page images models see
  data/tasks/demo/public/*.json                    what models are given
  data/tasks/demo/private/*.json                   answers + validation results
  data/tasks/demo/manifest.csv                     one row per task
To evaluate (costs money, needs DEEPINFRA_TOKEN in .env):
  uv run python -m labbench.eval.run --tasks data/tasks/demo/public --run-id demo
EOF
