# Technical explanation

Track 2 (Visual Task Factory) submission. This page covers the design decisions, assumptions,
reused components, model choices and task-variation strategy. It points into
[`SPEC.md`](SPEC.md) for detail, and states what is **not** built.

## 1. The visual problem

Insurance underwriters and claims teams copy lab values out of scanned medical records. The
costly errors are not unreadable pages. They are **plausible wrong answers**: a value taken from
the wrong row or date column, a flag that isn't there, or a crossed-out number read instead of
its handwritten correction. Real records can't be published, so the factory generates
synthetic lab reports whose every answer is known exactly.

## 2. Pipeline

```
seed + knobs ─► record (hidden) ─► questions + answers (oracle reads the record only)
                     │
                     └─► HTML ─► PDF (Chromium) ─► PNG ─► scan damage ─► page image
                                     │
              validator: re-reads every answer from the PDF, checks occlusion and OCR legibility
                                     │
              public task (image + question + JSON schema)   private task (answer, knobs, checks)
                                     │
              DeepInfra models (cached, budget-capped) ─► answers ─► scoring and analysis
```

The same seed always gives byte-identical records, questions, page images and task files
on one machine. Rebuilding the evaluated set reproduced every image and task exactly; only
the PDF's creation timestamp differs.

In the Docker image (`Dockerfile`) the layout is identical: same fonts, every cell box within
0.0 pt. Font anti-aliasing changes about 9 of 3.9 million pixels on a clean page. The image
has Tesseract 5.3 instead of 5.5, so a legibility flag can occasionally differ: 1 of 36 demo
tasks. Answers and dropped tasks do not change.

## 3. Design decisions

| Decision | Why |
|---|---|
| **Answers come from code, not models.** The oracle computes each answer from the hidden record. | The answers contain no model bias, and there is no circularity in grading. |
| **Independent validation.** `validate/pdf_check.py` never imports the generator. It re-derives each answer from the rendered PDF's words and positions alone (rows, date columns, struck-through values). A test enforces the import boundary. | It catches bugs in the generator or renderer that a shared code path would hide. A wrong or unlocatable answer is dropped. |
| **Exact cell boxes.** Each cell's box is measured from the PDF itself: a second print wraps every cell in an invisible link, and the link rectangles are read back. | Occlusion checks, OCR crops and failure crops use exact cell positions, not guessed ones. |
| **Legibility is flagged, not dropped.** Tesseract confidence below 60 on the answer cell marks a task `flag`. | OCR failing is not the same as a human failing to read it. Flagged tasks are kept and reported separately. |
| **One-knob sweeps on the same records.** Each record is rendered once at a baseline and once per changed knob. | Differences can be attributed to one knob, and render-only knobs (noise, dpi, table style, rotation) give exactly paired questions for McNemar tests. |
| **Targeted questions.** Besides random questions, each record gets questions aimed at failure modes seen in the first runs: hand-corrected values, and flags next to a different flag. | Random questions were near the ceiling for every model, so targeted questions measure the errors that matter. |
| **Public/private split.** Models only ever see `public/` files: image path, question and JSON schema. | No leakage of answers or internal ids into prompts. |
| **Cost safety.** Every call is cached on disk. A run checks a pre-run estimate against a per-run cap and stops at the cap. It also stops at the provider's first spending-limit error. | Re-runs are free, and the budget can't be overrun by accident. |

## 4. Assumptions

- **Values are plausible, not clinical.** Reference ranges come from a small test catalogue.
  Each lab shifts its range bounds by up to ±10% of the range width. Out-of-range values are
  drawn so that 20–35% of results carry flags. Some values are physiologically implausible
  (e.g. sodium 185 mmol/L); models are not asked to judge plausibility.
- **A correction means the handwritten value is the true one.** The struck-through print is
  shown beside it.
- **Handwriting is not real handwriting.** It is rendered as blue Liberation Serif, because
  the template's handwriting font is not installed. It is identical in Docker and locally.
- **One page per report; no stamps.** Multi-page reports, merged headers and stamps are
  specified in the SPEC but not built (see §8).

## 5. Reused components

| Component | Role |
|---|---|
| Faker | synthetic names and addresses |
| Jinja2 | report HTML |
| Playwright + Chromium | HTML → PDF |
| pypdfium2 | PDF → PNG |
| pdfplumber | words, positions, strike lines and link boxes from the PDF |
| Tesseract via pytesseract | legibility check |
| Pillow + NumPy | scan damage |
| Pydantic | schemas shared by all modules |
| OpenAI Python SDK | DeepInfra's OpenAI-compatible API |
| diskcache, tenacity | response cache, retries |
| pytest, ruff | tests, linting |

## 6. Models

All models are called through DeepInfra at temperature 0 with the same prompt
(`eval/conditions.py`, version `v1`). Prices are per 1M input / output tokens:

| Role | Model | Price | Measured image tokens per page |
|---|---|---|---|
| Strong proprietary | `google/gemini-3.1-pro` | $2.00 / $12.00 | 1,084, fixed |
| Strong open | `Qwen/Qwen3-VL-235B-A22B-Instruct` | $0.20 / $0.88 | 977 per megapixel |
| Small open | `google/gemma-4-26B-A4B-it` | $0.07 / $0.34 | 279, fixed |

**Development tools.** Code was written with Claude Code (Claude Opus 5.5) under the
developer's direction and review. These modules are developer-owned:
- scoring (`score/normalise.py`, `score/score.py`, `score/taxonomy.py`)
- statistics (`analysis/stats.py`)
- the validator (`validate/pdf_check.py`), implemented by Claude Code at the developer's
  explicit request

## 7. Task variation

Variation comes from **content** and from **appearance**, controlled separately:

- **Content (seed).**
  - patient, lab, test panel
  - per-lab reference ranges
  - 1–5 collection dates
  - which results are out of range
  - which results are hand-corrected
  - which questions are asked
- **Appearance (knobs).**
  - table style (ruled, borderless, zebra)
  - number of date columns
  - corrections
  - scan noise (clean, light, heavy)
  - rotation (0°, 1.5°, 4°)
  - resolution (100, 150, 200 dpi)
- **Question focus.** Random value, random flag, hand-corrected value, and a flag next to a
  different flag. Flag questions are balanced so that always answering "none" doesn't score.

## 8. Not built (honest scope)

- **Input conditions.** Only `image` is implemented. The planned `ocr_text`, `json_record` and
  `none` conditions, which separate perception from reasoning, are not.
- **Question types.** Only `value_lookup` and `flag_lookup` exist. `patient_field`,
  `flagged_set`, `above_range`, `trend` and `abnormal_all` are not built.
- **Rendering.** Multi-page reports, merged headers, stamps and signatures are not built.
- **Scoring and statistics.** The developer-owned scorer and statistics modules are pending.
  Reported numbers use a provisional exact-match check, described in
  [`RUN_NOTES.md`](RUN_NOTES.md).
- **Human agreement.** No human spot-check of the answers has been done.

## 9. Validation evidence

- **Validator robustness.** On 2,160 tasks over 360 records, covering all table styles,
  1/3/5 dates, corrections and hidden flags, the validator re-derived every answer.
- **Mutation tests.** A tampered answer (value + 1 or a changed flag) is dropped. An overlay
  covering the answer cell is dropped.
- **Built sets.**
  - layout_v1: 216 kept, 0 dropped.
  - scan_v1: 424 kept, 53 flagged for low OCR confidence (41 on heavy-noise pages), 0 dropped.
- **Tests.** 242 automated tests: import boundaries, determinism, oracle answers, renderer
  boxes, scan damage, the validator, and the eval runner (cache, resume, budget, empty
  replies, spending-limit stop).
- **Failure cases.** Each one was checked against the page image; see
  [`RUN_NOTES.md`](RUN_NOTES.md) and `samples/gallery/`.

## 10. Inspiration: ComplexityWorld, and what is new

The design builds on **ComplexityWorld** (Pan, Li and Tang, *ComplexityWorld: Benchmarking
Vision-Language Models on Verifiable Visual Decision Making*, arXiv:2608.07584, 2026;
[link](https://arxiv.org/abs/2608.07584)). It has 390 synthetic visual decision tasks (maps,
boards, grids), each produced by a seeded generator, a solver and an executable verifier.

**Taken from it**
- The generate → render → verify pipeline, with seeded generation and answers computed in code.
- Mutation testing the checker: they altered 596 outputs to test their verifier (§3.3); our
  validator tests do the same with tampered answers and covered cells.
- Exact McNemar tests on paired items (§5.3).
- Comparing the image with an explicit data record (§5.2). This is the source of our planned
  OCR-text and JSON input conditions, which are not built yet (section 8 above).

**Different here.** Each row answers a limitation the paper states (§ numbers in this section refer to the paper).

| ComplexityWorld | This project |
|---|---|
| "Generation and verification share task-specific code", so its mutation test is "behavioural evidence only" (§3.3). | The validator never imports the generator (enforced by `tests/test_import_boundaries.py`) and re-derives every answer from the rendered PDF alone. |
| §5.3 changes framing, layout, icons, wording and labels together, so it "measures presentation sensitivity rather than the causal effect of one design choice". | Sweep sets change **one setting at a time on the same records**, so a paired test attributes an effect to that setting (scan damage → Gemini right-to-wrong on 10 questions, never the reverse, p = 0.002). |
| Clean synthetic scenes; performance "may differ on noisier real-world imagery" (§6). | Scan damage, rotation and resolution are settings, and damage is what broke Gemini on corrections. |
| No difficulty settings are described. | Table style, number of dates, corrections, noise, rotation and dpi. |
| Puzzle-like decision worlds; documents, OCR, tables and medical content are not covered. | Medical lab reports read for insurance underwriting, where a wrong answer has a cost. |

**Where ComplexityWorld is stronger.** It covers 39 worlds and 29 decision categories, where
we have 2 question types, both lookups. Its verifier accepts any feasible solution, which is
harder than checking one correct answer. It has run the image-vs-record comparison and Holm
correction for multiple comparisons; we have neither yet.

## 11. Why this matters for Innodata

- **Checking document models before deployment.** Innodata's Synodex extracts data from
  medical records for insurers. The factory tests whether a model is safe for that work, and
  exposes failures such as reading the crossed-out number, before any real patient data is
  involved.
- **Training data with exact labels.** The factory produces privacy-safe tasks with
  independently validated answers, aimed at a known failure. Evaluating one task costs about
  $0.003 on the model panel used here.
- **A repeatable evaluation service.** Each new failure idea (a new layout, a new kind of
  damage, a new question type) becomes a validated, paired test set in minutes, and a
  three-model run costs under $2.
