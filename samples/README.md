# Sample outputs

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
| `gallery/failures.csv` | 147 wrong answers on targeted questions in scan_v1 (provisional check) |
| `gallery/<task_id>.png` | the asked row, cut from the page image the model saw |

Image paths inside task files are relative to `data/` in a full build
(`bash scripts/reproduce.sh` rebuilds the demo set; `python -m labbench.package` the rest).
