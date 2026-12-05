# labreport-vlm-bench

**Can a vision-language model read a lab report well enough to underwrite on?**

An automated factory that generates synthetic medical lab reports and questions about them. It
computes every reference answer in code and checks each answer independently against the
rendered page. It then tests vision-language models on scanned-looking pages and shows
exactly where they fail.

Innodata AI Hackathon, Track 2 (Visual Task Factory). All patients, labs and values are
synthetic.

## Main finding

**Models read a crossed-out number instead of its handwritten correction, and scan damage
makes it worse.**

![Accuracy on hand-corrected values by scan damage](docs/figures/fig_corrections.png)

On 477 tasks (40 records, each rendered clean, lightly damaged and heavily damaged), every
model reads ordinary values and flags almost perfectly. The exception is a value that has
been struck through and corrected by hand:

| Hand-corrected value | clean | light damage | heavy damage |
|---|---|---|---|
| gemini-3.1-pro | 38/39 (97%) | 35/39 (90%) | **28/39 (72%)** |
| qwen3-vl-235b | **18/39 (46%)** | 20/39 (51%) | 16/39 (41%) |
| gemma4-26b | 25/39 (64%) | 20/39 (51%) | 16/39 (41%) |
| *other 120 questions per level, all models* | *93–100%* | *95–100%* | *93–100%* |

- **The wrong answers look right.** Of 135 wrong answers on corrected values, 102 are the
  **struck-through number**, a real value printed on the page. Another 31 fuse the two
  numbers into one that appears nowhere: Qwen and Gemma answer `63.76` for a struck "63"
  corrected to "76". In underwriting this is the worst kind of error: plausible, specific,
  and wrong.
- **Two failure profiles.**
  - The open models miss corrections even on clean pages.
  - Gemini handles clean corrections, but scan damage breaks it. It went from right to
    wrong on 10 questions between the clean and heavily damaged versions of the same page,
    and never the other way round (exact McNemar p = 0.002, uncorrected).
- **The OCR check misses most of these errors.** 99 of the 135 happen on tasks where
  Tesseract reads the answer cell with confidence ≥ 60, so a legibility filter would not
  catch them.

![What the wrong answers were](docs/figures/fig_error_types.png)

Scores come from a provisional exact-match check (`scripts/provisional_report.py`). Numbers
must match exactly; units are compared after Unicode normalisation. The hand-written scorer
(`score/`) is in progress. Every failure class above was checked by hand against the page
images; see `samples/gallery/` and [`docs/RUN_NOTES.md`](docs/RUN_NOTES.md).

## Builds on ComplexityWorld, and why it matters for Innodata

The pipeline follows [ComplexityWorld](https://arxiv.org/abs/2608.07584) (Pan, Li and Tang,
2026): seeded generation, answers computed in code, a verifier, and mutation tests of that
verifier. Three things are new here, each answering a limitation the paper states:
- **An independent validator.** The paper's generator and verifier share code. Ours never
  imports the generator, and re-reads every answer from the rendered PDF.
- **One setting changed at a time** on the same records, so a paired test can show that scan
  damage caused an error. The paper's presentation study changed several factors at once.
- **Scanned-looking documents.** Noise, rotation and resolution are settings, in a domain
  where errors cost money.

For Innodata, whose Synodex extracts data from medical records for insurers, this is a
privacy-safe way to:
- test document models before deployment
- produce exactly labelled training data for known failures
- turn each new failure idea into a validated test set for under $2 per three-model run

Full comparison, including where ComplexityWorld is stronger:
[`docs/TECHNICAL.md`](docs/TECHNICAL.md) §10–11.

## How it works

1. **Generate** a hidden patient record: tests, values, units, the lab's own reference
   ranges, H/L flags, 1–5 collection dates and hand-corrections. Everything is seeded and
   deterministic.
2. **Ask** questions whose answers the oracle computes from the record: random values and
   flags, plus questions **targeted** at failure modes (corrected values, a flag next to a
   different flag).
3. **Render** HTML → PDF (Chromium) → PNG, then apply controllable damage: table style,
   date columns, corrections, scan noise, rotation and resolution. Exact cell boxes are
   measured from the PDF.
4. **Validate** every task without the generator. The answer is re-derived from the PDF's
   words and positions, occlusion of the answer is checked, and the answer cell's legibility
   is checked with OCR. A wrong answer is dropped; an unclear page is flagged.
5. **Evaluate** models via DeepInfra. Calls are cached, so re-runs are free. Each run is
   capped by a budget and stops at the provider's spending limit.
6. **Score and explain** with exact matching, paired clean-vs-damaged comparisons and a
   failure gallery.

Details: [`docs/TECHNICAL.md`](docs/TECHNICAL.md) (design decisions, assumptions, models,
scope) and [`docs/SPEC.md`](docs/SPEC.md) (full specification).

## Reproduce

**Docker** (what judges run; no API key needed):

```bash
docker build -t labbench .
docker run --rm labbench     # 242 tests, then builds a small validated set and prices it
```

**Locally** (needs [uv](https://docs.astral.sh/uv/) and Tesseract):

```bash
uv sync && uv run playwright install chromium
bash scripts/reproduce.sh
```

**Full evaluation** (costs money; put `DEEPINFRA_TOKEN` in `.env`):

```bash
uv run python -m labbench.package --design sweep --preset medium_clean --records 40 \
    --seed 2000 --set scan_v1 --vary noise --targeted 1
uv run python -m labbench.eval.run --tasks data/tasks/scan_v1/public --run-id scan_v1
uv run python scripts/provisional_report.py --run scan_v1 --set scan_v1
```

The run cost $1.50: 477 tasks × 3 models. The same seed rebuilds byte-identical tasks and
images.

## Outputs you can inspect without running anything

`samples/` contains:
- every model answer from the three runs
- every task file (what models saw, and the expected answers with their validation results)
- full page images for three records in all three damage levels
- a failure gallery: the answer row cut from the page, next to each model's answer

See [`samples/README.md`](samples/README.md).

## Models and tools

| Model (DeepInfra) | Role |
|---|---|
| `google/gemini-3.1-pro` | strong proprietary |
| `Qwen/Qwen3-VL-235B-A22B-Instruct` | strong open |
| `google/gemma-4-26B-A4B-it` | small open |

Code was written with Claude Code (Claude Opus 5.5) under the developer's direction and
review. See [`docs/TECHNICAL.md`](docs/TECHNICAL.md) §6 for which modules are developer-owned.

## Repo layout

```
config/            knobs (difficulty settings), model panel, budget
docs/              TECHNICAL (for judges), SPEC, PLAN, RUN_NOTES, NOTES (hand-labelled)
scripts/           reproduce.sh, export_samples.py, provisional_report.py, model listing
samples/           committed outputs (see above)
src/labbench/
  generate/        record generator, test catalogue, questions + answer oracle
  render/          HTML → PDF → PNG, cell boxes, scan damage
  validate/        independent validator (never imports generate/)
  package.py       builds validated public / private task sets
  eval/            DeepInfra adapter (cached), prompt, runner with budget guard
  score/           normalisation, scoring, error taxonomy (developer-owned, in progress)
  analysis/        run scoring glue; statistics (developer-owned, in progress)
tests/             boundary, determinism, renderer, validator, runner tests
data/              generated artefacts (git-ignored; rebuild with the commands above)
```
