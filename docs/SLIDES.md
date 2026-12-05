# Slide outline and demo-video script

Built versions: `deck/labreport-vlm-bench.pdf` (`scripts/build_deck.py`) and a silent,
captioned walkthrough `deck/labreport-vlm-bench-demo.mp4` (`scripts/build_video.py`).
The script below is for recording a narrated version.

Deck: PDF, at most 5 MB, 9 slides. Figures are in `docs/figures/`, rebuilt by
`uv run python scripts/make_figures.py`. Every number below is in README.md or
docs/RUN_NOTES.md; update both if the hand-written scorer changes them.

## Slides

1. **Can a VLM read a lab report well enough to underwrite on?**
   - Insurers price policies from values in scanned medical records (cf. Synodex).
   - The costly errors are plausible wrong answers, not unreadable pages.
2. **Why synthetic.**
   - Real records can't be shared.
   - Synthetic reports give exact answers, unlimited volume and controllable difficulty.
   - Visual: one clean page next to its heavy-damage version (`samples/pages/scan_v1/r002002/`).
3. **The factory.** Pipeline diagram (README "How it works"): seed → hidden record → oracle
   answers → HTML/PDF/PNG → scan damage → independent validator → public/private tasks →
   cached, budget-capped evaluation.
4. **Answers you can trust.**
   - The validator never imports the generator. It re-reads each answer from the PDF and
     checks occlusion and legibility.
   - It re-derived all 2,160 answers in a stress test.
   - A tampered answer is dropped, and every rebuild is byte-identical.
   - Docker: 242 tests pass.
5. **Targeted difficulty.**
   - Knobs: table style, dates, corrections, noise, rotation, dpi.
   - Random questions were near the ceiling, so questions are aimed at failure modes:
     hand-corrected values, and a flag next to a different flag.
6. **Finding: corrections break models.** `fig_corrections.png`.
   - Other questions: 93–100%.
   - Corrected values: the open models get 46–64% on clean pages.
   - Gemini drops from 97% to 72% under heavy damage. It went from right to wrong on 10
     questions and never the other way round (p = 0.002).
7. **The wrong answers look right.** `fig_error_types.png` + `fig_example.png`.
   - 102 of 135 wrong answers are the crossed-out number, and 31 join both numbers (63.76).
   - The OCR legibility check passes 99 of the 135.
8. **Builds on ComplexityWorld** (arXiv:2608.07584; full comparison in TECHNICAL.md §10).
   - Taken: seeded generate → render → verify, mutation tests, exact McNemar.
   - New: a validator independent of the generator, one setting changed at a time, scanned
     documents in an underwriting domain. Also where it is stronger.
9. **Limits, and what this gives Innodata.**
   - For Innodata/Synodex: pre-deployment tests, privacy-safe labelled data, and new test
     sets in minutes.
   - Built so far: only the image condition and 2 question types. No multi-page reports or
     stamps yet. The handwriting is a serif font. Scoring is provisional.
   - Next: the OCR-text and JSON conditions (separating perception from reasoning), more
     question types, and a human agreement check.
   - Spent $2.27 in total.

## Demo video script (about 3 minutes)

| Time | Show | Say |
|---|---|---|
| 0:00 | README title, slide 1 | The problem: underwriting from scanned lab reports, and why plausible errors are the danger. |
| 0:25 | `docker run --rm labbench` in a terminal | One command: tests pass, a validated task set is built, and the evaluation cost is priced with no API key. |
| 0:55 | `data/render/demo/.../page0.png`: clean, then heavy | The same report at three damage levels. The answer is known exactly from the hidden record. |
| 1:20 | a private task JSON: answer, focus, validation | Each task carries its answer and the validator's independent re-reading of the PDF. |
| 1:40 | `scripts/provisional_report.py` output | 477 tasks × 3 models. Everything is easy except hand-corrected values. |
| 2:05 | `fig_example.png` | Struck 63, corrected 76: Gemini says 63, and the open models say 63.76. |
| 2:30 | `fig_corrections.png`, slide 8 | Open models fail corrections even on clean pages, and damage breaks Gemini. Then the limits and next steps. |
