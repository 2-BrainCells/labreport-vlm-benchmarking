# Syntax cheat-sheet for `validate/pdf_check.py`

Library calls and Python idioms you'll need, each shown **on its own**. Nothing here is the
validator: no row finding, no column finding, no overlap formula. You design how they combine.

All outputs below were produced by running the snippet on the real file
`data/render/r000000/report.pdf` (task `r000000_q00`: TSH on 07 Jun 2025 = 5.35 mIU/L, flag H).
Regenerate that data with `uv run python -m labbench.package --records 10 --seed 0 --overwrite`.

Tests to aim at: `uv run pytest tests/human/test_pdf_check.py -v`.

---

## 1. pdfplumber: opening and pages

```python
import pdfplumber

with pdfplumber.open(pdf_path) as pdf:  # pdf_path: str or Path; closes the file for you
    print(len(pdf.pages))  # 1
    page = pdf.pages[0]  # pages are 0-indexed in Python
    print(page.width, page.height)  # 594.95996 841.91998  (points; 1 pt = 1/72 inch)
```

Use the page objects **inside** the `with` block; after it closes, `page.extract_words()`
raises `PdfminerException: seek of closed file`.
Coordinates: origin top-left, `x` grows right, `top` grows down (same as `Box` in `schemas.py`).

## 2. Words and their positions

```python
words = page.extract_words()  # list[dict], one per word, in reading order
len(words)  # 99
sorted(words[0])  # keys: bottom direction doctop height text top upright width x0 x1
words[0]["text"], words[0]["x0"], words[0]["top"]
# ('Sullivan', 39.75, 53.79)
```

A word is split on spaces, so `"07 Jun 2025"` comes back as three words, all with the same
`top` (149.48), and `"Glucose, fasting"` as two.

Extra attributes per word (font name is useful later for handwritten corrections):

```python
page.extract_words(extra_attrs=["fontname", "size"])[0]["fontname"]  # 'AAAAAA+DejaVuSans-Bold'
```

Filtering a list of dicts:

```python
[w for w in words if w["text"] == "5.35"]
# [{'text': '5.35', 'x0': 176.52, 'x1': 199.9, 'top': 374.48, 'bottom': 384.98, ...}]

[w["text"] for w in words if 140 < w["top"] < 160]
# ['Test', '07', 'Jun', '2025', 'Unit', 'Reference', 'range']
```

## 3. Text inside a rectangle

```python
bbox = (x0, top, x1, bottom)  # a 4-tuple, in this order
page.crop(bbox).extract_text()  # chars that TOUCH the box
page.within_bbox(bbox).extract_text()  # chars ENTIRELY inside the box
page.crop(bbox).extract_words()  # words, same dict format as above
```

Real example: the manifest box of the TSH value is `(176.25, 372.75, 200.25, 384.75)`.

```python
page.crop((176.25, 372.75, 200.25, 384.75)).extract_text()  # '5.35'
page.within_bbox((176.25, 372.75, 200.25, 384.75)).extract_text()  # ''   <- glyphs reach 384.98
page.within_bbox((175.75, 372.25, 200.75, 385.25)).extract_text()  # '5.35' (0.5 pt padding)
```

## 4. Characters, rectangles, lines (for strikethrough work later)

```python
len(page.chars)  # 571; each is a dict like a word, plus 'fontname'
page.chars[0]["text"], page.chars[0]["fontname"]  # ('S', 'AAAAAA+DejaVuSans-Bold')
len(page.rects), len(page.lines)  # 122 0   (table borders are drawn as thin rects)
r = page.rects[0]
r["x0"], r["x1"], r["top"], r["bottom"]  # 39.75 555.75 85.5 87.0   (the header rule)
```

## 5. Python idioms on toy data

```python
xs = [374.5, 149.5, 374.4, 168.2]

sorted(xs)  # [149.5, 168.2, 374.4, 374.5]
sorted(words, key=lambda w: (w["top"], w["x0"]))  # sort dicts by one or more keys

abs(374.5 - 374.4) <= 3.0  # True   tolerance comparison; never == on floats
for a, b in zip(xs, xs[1:]):  # consecutive pairs: (374.5,149.5), (149.5,374.4), ...
    ...

" ".join(["Glucose,", "fasting"])  # 'Glucose, fasting'
" ".join("  LDL   cholesterol ".split())  # 'LDL cholesterol'  (collapse whitespace)

any(x > 300 for x in xs), all(x > 100 for x in xs)  # True True
max(xs), min(xs)  # 374.5 149.5
max([], default=0.0)  # 0.0   (max of an empty list would raise)
min((x for x in xs if x > 1000), default=None)  # None

next((w for w in words if w["text"] == "TSH"), None)  # first match or None, no exception
```

Building a lookup table once instead of searching a list repeatedly:

```python
by_id = {c.cell_id: c for c in manifest.cells}
by_id["tsh|2025-06-07|value"].box
# Box(page=0, x0=176.25, y0=372.75, x1=200.25, y1=384.75)
```

## 6. Dates

```python
from datetime import date, datetime

datetime.strptime("07 Jun 2025", "%d %b %Y").date()  # date(2025, 6, 7)
date.fromisoformat("2025-06-07")  # date(2025, 6, 7)
date(2025, 6, 7) == datetime.strptime("07 Jun 2025", "%d %b %Y").date()  # True
```

`strptime` raises `ValueError` on text that doesn't match; catch it with `try/except ValueError`.
Your own `score.normalise.parse_date` (once written) is the better choice here, because then the
validator doesn't depend on the renderer's date format.

## 7. The project's Pydantic objects

Loading from disk:

```python
from labbench.schemas import PrivateTask, RenderManifest

manifest = RenderManifest.model_validate_json(Path("data/render/r000000/manifest.json").read_text())
task = PrivateTask.model_validate_json(Path("data/tasks/private/r000000_q00.json").read_text())
```

Reading fields (attribute access, not `["..."]`, except for the plain dicts `answer` and
`output_schema`):

```python
task.qtype  # 'value_lookup'
task.referents.tests  # ['TSH']
task.referents.dates  # [datetime.date(2025, 6, 7)]   <- already date objects
task.answer["value"]  # 5.35          (answer is a plain dict)
task.evidence_cells  # ['tsh||name', 'tsh|2025-06-07|value', 'tsh||unit']
manifest.png_paths  # ['render/r000000/page0.png']  (relative to data/)
manifest.knobs.dpi  # 200
manifest.overlays  # []
c = manifest.cells[0]
c.cell_id, c.text, c.box.x0  # ('patient|name', 'Peter Fisher', 83.25)
```

Building a result:

```python
from labbench.schemas import ValidationResult

ValidationResult(status="drop", reasons=["rederived 5.35 != expected 5.53"], max_overlap=0.0)
# status='drop' reasons=[...] rederived_answer=None max_overlap=0.0 min_ocr_confidence=None
```

`status` only accepts `"keep"`, `"drop"`, `"flag"`; anything else raises a `ValidationError`.

Copying with a change (handy in your own experiments):

```python
from labbench.schemas import Box, Overlay

stamp = Overlay(kind="stamp", box=Box(page=0, x0=190, y0=360, x1=260, y1=420))
m2 = manifest.model_copy(update={"overlays": [stamp]})
```

Pass real `Overlay` objects: `model_copy(update=...)` does **not** validate, so a plain dict
would be stored as a dict and `m2.overlays[0].box` would then fail.

## 8. Config thresholds

```python
from labbench.config import load_knobs_config

load_knobs_config()["validation"]  # {'max_overlap': 0.15, 'ocr_min_confidence': 60}
```

## 9. Images and OCR

```python
from PIL import Image
from labbench.config import DATA_DIR

img = Image.open(DATA_DIR / manifest.png_paths[0])
img.size, img.mode  # (1653, 2339) 'RGB'   (width, height) in pixels

scale = manifest.knobs.dpi / 72  # 2.777...  points -> pixels
img.crop((489, 1035, 557, 1070))  # (left, top, right, bottom) in PIXELS, ints
img.crop((489, 1035, 557, 1070)).size  # (68, 35)
```

Tesseract (**not verified yet: Tesseract isn't installed on this machine.**
Install with `sudo apt install tesseract-ocr`, then the calls below work as documented):

```python
import pytesseract
from pytesseract import Output

pytesseract.get_tesseract_version()  # raises pytesseract.TesseractNotFoundError if missing

data = pytesseract.image_to_data(crop, config="--psm 7", output_type=Output.DICT)
data["text"]  # list[str], one entry per detected box
data["conf"]  # list of confidences, 0-100; -1 = layout row, not a word
```

`--psm 7` tells Tesseract "this image is one line of text"; without it, a tiny crop with one
number is often read badly. Pair `text` and `conf` with `zip(data["text"], data["conf"])` and
skip entries whose text is empty or whose conf is -1. Older pytesseract versions return conf
as strings, so convert with `float(...)`.

---

## Pitfalls collected while making this sheet

| Pitfall | What happens | Avoid it by |
|---|---|---|
| Word `top` (374.48) ≠ manifest box `y0` (372.75) | exact comparisons miss | tolerances (a few pt) |
| `within_bbox` with an exact cell box | returns `''` (glyphs stick out 0.2 pt) | `crop`, or pad the box |
| Multi-word labels and dates | `"07 Jun 2025"` is 3 words | join words before comparing |
| `model_copy(update=...)` with dicts | no validation; attribute access fails later | pass Pydantic objects |
| Pixels vs points | crop in the wrong place | multiply by `dpi / 72`, round to int |
| Using page objects after `with` closes | `PdfminerException: seek of closed file` | keep all reads inside the block |
| `max()` on an empty list | `ValueError` | `max(..., default=0.0)` |
