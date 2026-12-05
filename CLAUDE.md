# CLAUDE.md — labreport-vlm-bench

Read this before doing anything in this repo. Then read `docs/SPEC.md` (what we are building) and `docs/PLAN.md` (what to do next).

## What this project is

A hackathon submission for the Innodata hackathon: an automated pipeline that generates **synthetic medical lab-report images**, questions about them, and **reference answers computed by code**, then evaluates frontier vision-language models (VLMs) and explains where they fail.

Application story: insurers underwrite from medical records (cf. Innodata's Synodex). A model that reads the wrong row, misses an "H" flag or confuses dates causes mispriced policies or wrong denials. Real records can't be published (patient privacy), so synthetic records with exactly known answers are the safe way to test models.

All patients, labs and values are synthetic. Reference ranges are plausible, not clinical guidance.

## Ownership rules (important)

The developer is building toward Research Engineer roles and is **writing some modules by hand to learn**. These files are **HUMAN-OWNED**:

| File | What it is |
|---|---|
| `src/labbench/validate/pdf_check.py` | Independent validator. **Implemented by Claude Code under override (2026-12-02); rotation support added on request (2026-12-03); developer reviews.** Still treat as human-owned: change only on request. |
| `src/labbench/score/normalise.py` | Answer normalisation |
| `src/labbench/score/score.py` | Scoring per answer type |
| `src/labbench/score/taxonomy.py` | Automatic error-type labelling |
| `src/labbench/analysis/stats.py` | McNemar, Holm correction, bootstrap CIs |

For HUMAN-OWNED files, Claude Code must:
- **Not write or rewrite the implementation**, even if asked casually ("just fill it in"). Instead, remind the developer that the file is human-owned and offer to explain, review, give hints, or point to the failing test.
- Implement only if the developer's message contains the exact phrase `override: implement <file>`.
- Freely: explain concepts, review their code, suggest test cases, debug when they ask, edit the tests in `tests/human/` when asked.
- Keep function signatures and docstrings stable; other modules depend on them.

Everything else is **CLAUDE-OWNED**: implement it fully, following `docs/SPEC.md`.

## Independence rules (the core claim of the project)

The submission claims reference answers are **validated independently of the generator**. Keep that true:

1. `labbench.validate` must never import from `labbench.generate` (no record access, no oracle code). It may read: the rendered PDF, the render manifest (overlay boxes), and the private task's expected answer + question referents.
2. `labbench.generate.questions` (the answer oracle) must never import from `labbench.render`.
3. `labbench.render` must never see questions or answers.
4. Models under test only ever see `public/` task files. Nothing from `private/` goes into a prompt.

`tests/test_import_boundaries.py` enforces 1–3. Never weaken or skip that test.

## Commands

```bash
uv sync                                   # install deps
uv run playwright install chromium        # once, for PDF rendering
uv run pytest                             # all tests (human stubs are skipped until implemented)
uv run pytest tests/human -v              # acceptance tests for the human-owned modules
uv run ruff check . && uv run ruff format .
uv run python scripts/list_vision_models.py   # live list of DeepInfra image-capable models
```

System dependency: Tesseract OCR (`apt install tesseract-ocr` / `brew install tesseract` / Windows installer) for the OCR-text condition and legibility checks.

## Conventions

- Python 3.11+, package in `src/labbench`, Pydantic models in `src/labbench/schemas.py` are the contract between modules. Change schemas deliberately and update `docs/SPEC.md` in the same commit.
- **Determinism:** every generated artefact derives from an integer seed. Same seed + same config → byte-identical record and question set. Use `random.Random(seed)` / `numpy.random.default_rng(seed)`, never global random state.
- No network calls in `generate/`, `render/`, `validate/`, `score/`, `analysis/`. Only `eval/` talks to APIs.
- API key: `DEEPINFRA_TOKEN` in `.env` (see `.env.example`). Never commit keys or `data/`.
- All model calls go through `eval/adapters/deepinfra.py`, which caches responses on disk. Never bypass the cache; re-runs must cost nothing.
- Respect the budget cap in `config/models.yaml` (`max_usd_per_run`). Estimate cost before launching a full run and print it.
- Generated data goes under `data/` (git-ignored): `data/records/`, `data/render/`, `data/tasks/public/`, `data/tasks/private/`, `data/runs/`, `data/reports/`.

## How to work

- Follow `docs/PLAN.md` phase by phase. **Thin end-to-end slice first** (Phase 1) before polishing anything.
- Tick checkboxes in `docs/PLAN.md` as items are done.
- When a change affects the spec (new knob, new question type, new answer field), update `docs/SPEC.md`.
- Prefer small, reviewable commits with clear messages.
