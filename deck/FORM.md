# Submission form texts (paste into hack2skill)

Challenge: **Visual Task Factory** (Track 2)

## Prototype brief (≤ 1024 characters)

<!-- brief -->
Insurers underwrite from scanned medical records, and the dangerous model errors are plausible wrong answers. We built a factory that generates synthetic lab reports (seeded patient, lab-specific ranges, H/L flags, 1-5 dates, hand corrections), renders them HTML->PDF->PNG with controllable scan damage, rotation and layout, and computes every answer in code. An independent validator re-reads each answer from the PDF without the generator, checks occlusion and OCR legibility, and drops or flags bad tasks (2,160/2,160 re-derived; tampered answers dropped). On 477 tasks x 3 models (Gemini 3.1 Pro, Qwen3-VL-235B, Gemma 4 26B), ordinary values and flags score 93-100%, but hand-corrected values fail: open models score 46-64% even on clean pages, and heavy damage drops Gemini from 97% to 72% (paired McNemar p=0.002). 102 of 135 wrong answers are the crossed-out number; 31 join both numbers (63.76). Scoring is a provisional exact-match check. One Docker command reproduces it.
<!-- /brief -->

## Tech stack (≤ 1024 characters)

<!-- stack -->
Python 3.12, uv, Pydantic (schemas as contracts between modules), Faker (synthetic patients and labs), Jinja2 HTML templates, Playwright Chromium (HTML->PDF), pypdfium2 (PDF->PNG), Pillow + NumPy (seeded scan damage and rotation), pdfplumber (independent answer re-derivation from PDF words and positions), Tesseract OCR via pytesseract (legibility check), OpenAI-compatible client to DeepInfra (models: google/gemini-3.1-pro, Qwen/Qwen3-VL-235B-A22B-Instruct, google/gemma-4-26B-A4B-it), diskcache (every response cached; re-runs cost $0; per-run budget cap), SciPy (exact McNemar), matplotlib (figures), pytest (242 tests incl. import-boundary and determinism tests), ruff, Docker (python:3.12-slim + Tesseract + Chromium). Built with Claude Code (Claude Opus 5.5) under the developer's direction and review; developer-owned modules are listed in docs/TECHNICAL.md.
<!-- /stack -->

## Links

- GitHub repo (public): https://github.com/2-BrainCells/labreport-vlm-benchmarking
- Demo video: upload `deck/labreport-vlm-bench-demo.mp4` (YouTube unlisted or Google Drive, anyone with link), paste the link
- Deck: `deck/labreport-vlm-bench.pdf`
