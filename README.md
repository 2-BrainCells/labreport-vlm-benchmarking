# labreport-vlm-bench

**Can a vision-language model read a lab report well enough to underwrite on?**

An automated pipeline that generates synthetic medical lab reports, asks questions about them, computes the reference answers in code, validates those answers independently of the generator, and evaluates frontier VLMs to find exactly where they fail.

Built for the Innodata hackathon. All patients, labs and values are synthetic.

## How it works

1. **Generate** a hidden patient record (tests, values, units, lab-specific reference ranges, flags, dates).
2. **Ask** questions at four levels (read → layout → cross-reference → decide). Answers come from the record.
3. **Render** the record as a realistic, scanned-looking report with controllable difficulty (borders, merged headers, multiple dates, page breaks, stamps, handwritten corrections, noise, skew, resolution).
4. **Validate** each answer independently by re-reading it from the rendered PDF, checking occlusion and legibility.
5. **Evaluate** models under four input conditions (image, OCR text, clean JSON, no input) to separate perception failures from reasoning failures.
6. **Score and explain**: exact scoring plus automatic error types (row misalignment, date confusion, missed corrections, hallucination…).

See `docs/SPEC.md` for the full specification and `docs/PLAN.md` for the build plan.

## Quick start

```bash
uv sync
uv run playwright install chromium
cp .env.example .env            # add your DEEPINFRA_TOKEN
uv run python scripts/list_vision_models.py
uv run pytest
```

Requires Tesseract OCR installed on the system.

## Repo layout

```
config/            knobs, model panel, budget
docs/              SPEC, PLAN, notes
scripts/           utilities (model listing)
src/labbench/
  schemas.py       contracts between modules (Pydantic)
  generate/        record generator, test catalogue, questions + answer oracle
  render/          HTML templates → PDF → PNG, scan damage
  validate/        independent validator (never imports generate/)
  package.py       public / private task files
  eval/            DeepInfra adapter (cached), input conditions, runner
  score/           normalisation, scoring, error taxonomy
  analysis/        statistics and report
tests/             boundary tests + acceptance tests for hand-written modules
data/              generated artefacts (git-ignored)
```
