# Build plan

Owner tags: **[CLAUDE]** = Claude Code implements. **[HUMAN]** = developer writes by hand (see CLAUDE.md). **[BOTH]** = developer decides, Claude Code helps.

Tick items as they are done. Don't start a phase until the previous one runs end to end.

## Phase 0 — Setup
- [x] [HUMAN] `uv sync`, `uv run playwright install chromium`, install Tesseract (5.5.0 verified 2026-12-02)
- [ ] [HUMAN] Copy `.env.example` → `.env`, add `DEEPINFRA_TOKEN`
- [x] [CLAUDE] Run `scripts/list_vision_models.py`; propose a 3–4 model panel in `config/models.yaml` (one strong proprietary, one strong open, one cheap open) with prices
- [x] [HUMAN] Approve the model panel and the budget cap (gemini-3.1-pro, qwen3-vl-235b, gemma4-26b; $2 per run, 2026-12-03)

## Phase 1 — Thin end-to-end slice (goal: one number on the screen)
- [x] [CLAUDE] `generate/record.py`: records with 1 date, 12 tests, no corrections
- [x] [CLAUDE] `generate/questions.py`: `value_lookup` and `flag_lookup` only
- [x] [CLAUDE] `render/render.py`: one template (`ruled`), 1 page, PDF + PNG + manifest
- [x] [CLAUDE] `package.py`: public/private split for ~20 tasks
- [x] [CLAUDE] `eval/conditions.py` (`image` only) + `eval/run.py` with cache — first real run `slice_v1` (20 tasks × 3 models, $0.07, 2026-12-03)
- [x] [CLAUDE] `analysis/score_run.py`: score a run with the human scorer, print accuracy per model × condition × qtype next to a majority-answer baseline
- [ ] [HUMAN] `score/normalise.py` + `score/score.py` for numbers and flags (make `tests/human/test_normalise.py` pass)
- [ ] [BOTH] Look at every wrong answer by hand; write notes in `docs/NOTES.md`

## Phase 2 — Validator and knobs
- [x] [HUMAN→CLAUDE, override 2026-12-02] `validate/pdf_check.py`: re-derive answer from PDF, occlusion check, legibility flag — awaiting developer review; OCR check verified on clean pages only (scan damage arrives with degrade.py)
- [ ] [CLAUDE] Templates: `borderless`, `zebra`, `merged_headers`; multi-date columns; multi-page continuation
- [ ] [CLAUDE] `render/degrade.py`: noise, blur, rotation, dpi; stamps and signatures as overlays recorded in the manifest
  - [x] noise levels (blur, fade, lighting, noise, speckle, JPEG) — 2026-12-03
  - [ ] rotation in sets: implemented in degrade.py, blocked until the validator handles rotated pages
  - [ ] stamps and signatures
- [ ] [CLAUDE] Handwritten corrections (strikethrough + handwritten-style font)
- [x] [CLAUDE] Wire validator into `package.py` (keep / drop / flag); sweep design + `--set` folders (2026-12-03)
- [ ] [HUMAN] Human spot-check of ~50 tasks → `validate/human_review.csv` + agreement rate

## Phase 3 — Full question set, conditions and models
- [x] [CLAUDE] Targeted questions (`focus`: correction, neighbour_flag) — 2026-12-03
- [ ] [CLAUDE] Remaining qtypes: `patient_field`, `flagged_set`, `above_range`, `trend`, `abnormal_all`
- [ ] [CLAUDE] Conditions `ocr_text`, `json_record`, `none`
- [ ] [CLAUDE] Main set (~400 tasks) and sweep set (~200 tasks); `--dry-run` cost estimate
- [ ] [HUMAN] `score/taxonomy.py` (make `tests/human/test_taxonomy.py` pass)
- [ ] [BOTH] Full runs across the model panel

## Phase 4 — Analysis and story
- [ ] [HUMAN] `analysis/stats.py`: McNemar (exact) + Holm, cluster bootstrap CIs (make `tests/human/test_stats.py` pass)
- [ ] [CLAUDE] Report figures: level × model, condition gap, sweep curves, error-type bars, failure gallery
- [ ] [CLAUDE] Streamlit demo app: browse task → image → each model's answer → error type
- [ ] [BOTH] Write-up: application, why errors matter, how answers are validated, findings, limitations
- [ ] [HUMAN] Final slides / pitch with the Innodata framing

## Stretch (only after Phase 4 is solid)
- [ ] [BOTH] Train split (different records, held-out layouts); LoRA fine-tune an open VLM; evaluate on held-out knob settings
