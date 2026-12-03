# Specification — labreport-vlm-bench

## 1. Problem and application

**Visual task:** reading synthetic medical lab reports (scanned-looking pages with tables of test results) accurately enough to support insurance underwriting decisions.

**Why errors matter:** underwriting and claims teams extract lab values from medical records to price policies and decide coverage. Typical model failures here are not "can't read text" but **layout failures**: reading the value from the wrong row, the wrong date column, missing a flag, ignoring a unit, or dropping rows that continue onto the next page. Each of these silently produces a wrong but plausible answer.

**Why synthetic:** real medical records can't be shared; synthetic records give unlimited, contamination-free tasks with exactly known answers and controllable visual difficulty.

**Research question:** *Where does VLM performance on document-layout reasoning break down, and is the bottleneck perception (reading the page) or reasoning (using what was read)?*

## 2. Pipeline overview

```
config/knobs.yaml + seed
        │
        ▼
generate/record.py ──► PatientRecord (hidden)
        │                     │
        ▼                     ▼
generate/questions.py    render/render.py ──► PDF + PNG + RenderManifest
 (answer oracle,              │
  record only)                ▼
        │               render/degrade.py ──► degraded PNG
        │                     │
        └──────► validate/pdf_check.py ◄──┘   (reads PDF + manifest + expected answer;
                       │                       never the record)
                       ▼
                  package.py ──► data/tasks/public/*.json   (shown to models)
                                 data/tasks/private/*.json  (never shown)
                       │
                       ▼
eval/run.py (4 input conditions × models, cached) ──► data/runs/*.jsonl
                       │
                       ▼
score/ (normalise, score, taxonomy) ──► scored rows
                       │
                       ▼
analysis/ ──► data/reports/ (tables, curves, significance tests)
```

## 3. Record generator (`generate/record.py`)

Input: `seed`, knob settings. Output: `PatientRecord` (see `schemas.py`).

- Synthetic patient: name (Faker), sex, date of birth, patient ID, ordering physician, lab name + address.
- Each **lab** (one per record) has its own reference ranges: each catalogue bound shifted by up to ±10% of the range **width** (a lower bound of 0 stays 0), rounded to the test's decimals. This is why level-3 questions say "this lab's range".
- `n_dates` collection dates (cumulative report, one column per date), 1–5, spread over ≤18 months, report date = latest collection date + 1–5 days.
- 12–30 tests drawn from panels in `generate/catalog.yaml` (`n_tests`, default 12; the catalogue currently has 17 tests, so >17 needs a bigger catalogue). Values sampled per test distribution; ~20–35% of values pushed outside the range so flags occur.
- Flags: `H` if value > ref_high, `L` if value < ref_low, else empty. Computed, never sampled.
- Handwritten corrections (knob): for k results, the printed value is struck through and a corrected value handwritten beside it. **The corrected value is the true value.** The record stores both (`printed_value`, `value`).

## 4. Questions and answer oracle (`generate/questions.py`)

The oracle computes every answer from the `PatientRecord` only. Each question has a `qtype`, a `level`, natural-language `text`, an `output_schema` (JSON Schema shown to the model), the expected `answer`, and `referents` (test names / dates the question refers to — used by the validator to locate evidence).

| Level | qtype | Example text | Answer type |
|---|---|---|---|
| 1 Read | `value_lookup` | "What is the LDL cholesterol result collected on 14 Mar 2025?" | `{"value": number, "unit": str}` |
| 1 Read | `patient_field` | "What is the patient's date of birth?" | `{"value": str}` |
| 2 Layout | `flag_lookup` | "What flag is shown for Potassium on 02 Jan 2025?" | `{"flag": "H"\|"L"\|"none"}` |
| 2 Layout | `flagged_set` | "Which tests are flagged H on 14 Mar 2025?" | `{"tests": [str]}` (set) |
| 3 Cross-ref | `above_range` | "Is the most recent Fasting glucose above this lab's reference range?" | `{"answer": "yes"\|"no", "value": number}` |
| 3 Cross-ref | `trend` | "Did HbA1c increase or decrease between 02 Jan 2025 and 14 Mar 2025?" | `{"direction": "increase"\|"decrease"\|"no change"}` |
| 4 Decide | `abnormal_all` | "List every abnormal result in this report." | `{"results": [{"test", "date", "value", "flag"}]}` (set) |

Rules:
- Use the **display names** exactly as rendered (the model must be able to copy them).
- `above_range` must be answerable when flags are hidden (`show_flags: false`): it tests comparing value to range, not reading a flag.
- Avoid ambiguous questions: no question whose referent appears twice; no `trend` with equal values unless answer is "no change".
- Levels are balanced in the final set.
- **Targeted questions** (`make_questions(..., n_targeted=N)`, `package.py --targeted N`): after the random questions, up to N per record per failure mode seen in the first runs, recorded as `focus` on the question and private task (`random` otherwise):
  - `correction`: `value_lookup` on a hand-corrected value; the answer is the handwritten correction, not the struck-through print.
  - `neighbour_flag`: `flag_lookup` on a result next to a cell with a different flag (same row adjacent date, or same date adjacent row); half aim at flagged cells, half at unflagged ones.
  Random questions are drawn first, so adding targeted ones never changes them.

## 5. Renderer (`render/render.py`, `render/degrade.py`)

- Jinja2 HTML templates in `render/templates/` → PDF via Playwright (Chromium) → PNG via pypdfium2 at the `dpi` knob.
- Every table cell gets a stable `data-cell="<test_id>|<date>|<field>"` id (field ∈ name, value, printed, unit, range, flag; `printed` = struck-through original; row-level fields leave `<date>` empty; also `patient|<field>` and `header|<date>`). Boxes are measured from the PDF itself: a second print wraps each cell in an invisible link, Chromium writes the link rectangles into that PDF, pdfplumber reads them back and checks each box contains the expected text. The published PDF is the link-free print (same layout, verified by test), so internal ids never leak. Results go into a **RenderManifest**. The manifest also lists **overlay boxes** (stamps, signatures, handwriting) with page + bbox.
- The renderer receives the record and knobs, never questions or answers.
- `degrade.py` applies scan damage to PNGs with Pillow + NumPy, deterministic per seed: rotation, then blur, faded ink, uneven lighting, grey sensor noise, speckle, JPEG round trip. `light` = blur 0.6 px, fade 10%, shade 5%, noise σ 6, JPEG q60; `heavy` = blur 1.2 px, fade 30%, shade 15%, noise σ 18, speckle 0.3%, JPEG q25 (blur scaled with dpi). Rotation is about the page centre, same image size; its direction is chosen by seed and the signed angle per page is recorded in `RenderManifest.page_rotation_deg` (cell boxes stay in unrotated PDF coordinates). Overlays (stamps, handwriting) are drawn **before** degradation so they are degraded too.

### Visual knobs (`config/knobs.yaml`)

| Knob | Values | What it stresses |
|---|---|---|
| `table_style` | ruled, borderless, zebra | Row/column alignment |
| `merged_headers` | false, true | Header parsing |
| `n_dates` | 1, 3, 5 | Column selection |
| `pages` | 1, 2, 3 | Cross-page continuation |
| `show_flags` | true, false | Range comparison vs flag reading |
| `stamp` | none, near_table, over_table | Occlusion (evidence never fully covered — validator enforces) |
| `corrections` | 0, 1, 3 | Strikethrough + handwritten values |
| `noise` | clean, light, heavy | Scan quality |
| `rotation_deg` | 0, 1.5, 4 | Skew |
| `dpi` | 200, 150, 100 | Resolution |

Two dataset designs:
- **Main set:** presets `easy` / `medium` / `hard` combining knobs.
- **Sweep set:** one knob varied at a time from a fixed `medium` baseline, same records, so effects are attributable to that single knob (this is the improvement over ComplexityWorld §5.3, which changed several factors at once).

## 6. Independent validator (`validate/pdf_check.py`) — human-owned, implemented by Claude Code under override (2026-12-02)

Inputs: rendered PDF, degraded PNG(s), RenderManifest, private task (expected answer + referents). **Never the record.**

Checks, per task:
1. **Re-derive the answer from the document.** Using pdfplumber words + positions, find the row whose label matches each referent test and the column whose header matches each referent date; read the cell text. Compare with the oracle's expected answer. Mismatch → `drop` (bug in generator or renderer).
2. **Occlusion.** No overlay box may cover more than `max_overlap` (default 0.15) of any evidence cell. Otherwise → `drop`.
3. **Legibility.** OCR (Tesseract) the evidence region on the degraded PNG; if confidence < threshold → `flag` for human review (OCR failing ≠ unreadable for humans).
4. Output a `ValidationResult` with status `keep` / `drop` / `flag` and reasons.

Plus, dataset-level:
- **Human spot-check:** ~50 tasks sampled across levels and knobs, answered by a person from the image only; report agreement rate with oracle answers.
- **No-input baseline:** models given only the question score ≈ chance; proves the image is required.

## 7. Packaging (`package.py`)

- `data/tasks/public/<task_id>.json`: `PublicTask` — task_id, image paths, question text, output_schema, instructions. Nothing else.
- `data/tasks/private/<task_id>.json`: `PrivateTask` — expected answer, qtype, level, referents, knobs, record_id, seed, validation result, evidence cell ids.
- `data/tasks/manifest.csv`: one row per task for analysis joins.
- Every task is checked by the validator while the set is built (thresholds from `config/knobs.yaml` `validation`). `drop` → not written as a task, listed with reasons in `dropped.jsonl`; `flag` → written with `validation.status == "flag"`; `keep` → written.
- `--set NAME` puts a set in `data/tasks/NAME/` (and `data/render/NAME/<variant>/`, `data/records/NAME/<variant>/`) so sets never overwrite each other.
- `--design sweep`: each record is rendered with the baseline preset (variant `base`) and once per (knob, value) from `--vary`, only that knob changed. Task ids are `<record_id>_<variant>_qNN` (e.g. `r001000_dpi-100_q01`), `split="sweep"` and `sweep_knob` set on variants. Questions use the same RNG seed in every variant, so render-only knobs (`table_style`, `dpi`) give exactly paired tasks; data knobs (`n_dates`, `corrections`) change the record, so their tasks are paired by record only. Knob values the renderer can't produce yet are skipped with a printed message.

## 8. Evaluation (`eval/`)

Provider: **DeepInfra** (OpenAI-compatible endpoint `https://api.deepinfra.com/v1/openai`). Models are listed in `config/models.yaml`; check availability with `scripts/list_vision_models.py`. Aim for a panel of 3–4: at least one strong proprietary model available via DeepInfra, one strong open VLM, one small/cheap open VLM.

Input conditions (`eval/conditions.py`):

| Condition | Model receives | Diagnoses |
|---|---|---|
| `image` | page image(s) + question + schema | End-to-end |
| `ocr_text` | Tesseract text of the page(s), no image | Reading text without layout |
| `json_record` | answer-free JSON of what is printed on the page | Reasoning with perfect perception |
| `none` | question + schema only | Guessing / prior knowledge |

`json_record` must contain only information visible on the page (display names, printed values, corrected values as shown, ranges, flags only if `show_flags`), never internal IDs or answers.

Run settings: temperature 0, fixed prompt template (saved with results), max 2 retries with backoff, response cached on disk by hash of (model, condition, prompt, image bytes). Output: `data/runs/<run_id>.jsonl` with raw text, finish reason, parsed JSON (or parse error), latency, token usage, cost (DeepInfra's `usage.estimated_cost` when sent, else the price table). An empty reply is retried up to `max_retries` times and never cached; a re-run asks again and appends the new row, and readers keep the last row per (task, model, condition).

## 9. Scoring (`score/`) — HUMAN-OWNED

- `normalise.py`: numbers (`"162"`, `"162.0"`, `"162 mg/dL"` → 162.0), units (case/spacing/µ variants), dates (many formats → ISO), test names (case, whitespace, common abbreviations from catalogue aliases), flags (`"High"`, `"H"`, `"↑"` → `H`).
- `score.py`: per answer type — exact match after normalisation (numbers within the test's display precision); sets → exact-set correctness plus precision/recall/F1; format failures scored as incorrect with `parse_error`.
- `taxonomy.py`: for each wrong answer, compare against **every cell in the record** to assign one error type:

| Error type | Rule (first match wins) |
|---|---|
| `format_error` | response doesn't parse / violates schema |
| `row_misalignment` | value equals a cell in an adjacent row, same column |
| `date_confusion` | value equals the same test on a different date |
| `correction_missed` | value equals the struck-through printed value |
| `unit_error` | number correct, unit wrong or converted |
| `flag_error` | value right, flag wrong |
| `range_error` | (level 3) value read right, comparison with range wrong |
| `omission` | (sets) missing expected items, no wrong items |
| `commission` | (sets) contains items not expected |
| `hallucination` | value matches no cell anywhere in the record |
| `other` | none of the above |

## 10. Analysis (`analysis/`) — `stats.py` is HUMAN-OWNED

Report (`analysis/report.ipynb` or a script writing to `data/reports/`):
1. Accuracy by model × level (with bootstrap 95% CIs, resampling **records** as clusters).
2. Accuracy by model × condition (image vs ocr_text vs json_record vs none): the perception-vs-reasoning gap.
3. Sweep curves: accuracy vs each knob value, per model.
4. Error-type distribution per model and per knob.
5. Paired comparisons (same task, two knob values or two conditions): exact McNemar with Holm correction.
6. Consistency: share of records answered correctly under all sweep variants (all-k success).
7. A gallery of the most instructive failures (image crop + question + model answer + error type).

## 11. Target size and budget

~400 tasks in the main set (4 levels × ~5 knob presets × ~20 records) plus a sweep set of ~200. 4 conditions × 3–4 models. Estimate cost with `eval/run.py --dry-run` before any full run; keep under `max_usd_per_run`.

## 12. Decision log

- 2026-11-30: domain = synthetic lab reports (fits Innodata's document-intelligence and Synodex businesses; privacy-safe).
- 2026-11-30: provider = DeepInfra only (developer's available key).
- 2026-11-30: validator, scoring, taxonomy, stats are hand-written by the developer (learning goal); everything else may be generated.
- 2026-12-02: the developer overrode this for `validate/pdf_check.py`: Claude Code implemented it, the developer reviews. Scoring, taxonomy and stats remain hand-written.
- 2026-12-02: the validator reads tables by geometry only: rows = text lines merged when < 15 pt apart (wrapped cells), header = row with the words "Test" and "Unit", columns by horizontal position, struck-through values detected by their strike line (not by font). Ambiguity → `None` → drop. Checked on 2,160 tasks over 360 records across all table styles, 1/3/5 dates, corrections and hidden flags: all re-derived.
- 2026-12-02: the legibility check OCRs only answer-bearing cells (value, flag, struck value, patient field), not row-level name/unit cells. Tesseract's English model misreads unit symbols on clean pages ('10³/µL' → '103/uL' at confidence ~55, 'mL/min/1.73m²' at 34), which flagged 3/20 clean slice tasks. After the change: 720 clean-page tasks, min confidence 70, none flagged. Fallback if this proves too narrow: compare OCR text with the expected text, mapping look-alike characters.
- 2026-11-30: range jitter is relative to range width, not to the bound's value (±10% of 135 inverted Sodium's 135–145 range).
- 2026-11-30: dates display as `14 Mar 2025` (`labbench/display.py`, shared by oracle and renderer so neither imports the other).
- 2026-12-03: empty replies are provider glitches, not answers: gemini-3.1-pro returned 4/20 empty replies (0 output tokens) on `slice_v1`, all answered on retry. Scoring them as wrong would penalise the model for an infrastructure fault, so they are retried and not cached. Gemini's reported cost matched DeepInfra's `estimated_cost` exactly (no hidden reasoning tokens billed).
- 2026-12-03: first sweep set `layout_v1` uses baseline preset `medium_clean` (= `medium` without stamp, noise, rotation, which the renderer can't produce yet) and varies table_style, n_dates, corrections, dpi: 12 records × 9 variants × 2 qtypes = 216 tasks, all kept by the validator (min OCR confidence 91 even at 100 dpi). Known limits: only 12 independent question draws (flag answers 80 none / 21 H / 7 L), and no question targets a corrected value, so `corrections` is barely exercised until a correction-aware qtype exists.
- 2026-12-03: scan damage uses Pillow + NumPy instead of Augraphy (still a dependency): Augraphy randomises internally and is hard to pin to one seed, and rebuilds must be byte-identical.
- 2026-12-03: targeted questions (`focus`) added after layout_v1 showed the models near ceiling on random questions; failures clustered on corrected values and on cells next to a differently-flagged cell.
- 2026-12-03: the cost estimate uses per-model image-token fits measured on layout_v1 (`image_tokens` in models.yaml): gemini-3.1-pro 1084 and gemma4-26b 279 tokens per image regardless of resolution, qwen3-vl-235b 977 per megapixel. The 28×28-patch rule over-estimated Gemini's input 4×.
- 2026-12-03: `pdf_check.py` changed by Claude Code at the developer's request: the OCR legibility check turns each degraded page back by `manifest.page_rotation_deg` before cropping. Cropping a 4° page at unrotated boxes gave OCR confidence 0–41 on clean text; turned back, 89–96.
