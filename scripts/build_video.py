"""Silent, captioned walkthrough video: deck/labreport-vlm-bench-demo.mp4 (1920x1080).

    uv run python scripts/build_deck.py     # the deck PDF first
    uv run python scripts/build_video.py

Frames are the deck's slides, real terminal output captured in deck/logs/ (Docker run,
a task file pair, the results report) and the actual page images models saw. Each frame
carries a caption bar. Needs ffmpeg with libx264.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "deck"
LOGS = DECK / "logs"
PAGES = ROOT / "samples" / "pages" / "scan_v1" / "r002030"
OUT = DECK / "labreport-vlm-bench-demo.mp4"
W, H = 1920, 1080
CAPTION_H = 150
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def slide(pdf: pdfium.PdfDocument, n: int) -> Image.Image:
    """Deck page n (1-based), scaled to fill the frame above the caption bar."""
    page = pdf[n - 1].render(scale=3).to_pil().convert("RGB")
    return _fit(page, W, H - CAPTION_H, background="white")


def terminal(path: Path, lines: slice | None = None, size: int = 26) -> Image.Image:
    text = path.read_text(encoding="utf-8").splitlines()
    text = text[lines] if lines else text
    img = Image.new("RGB", (W, H - CAPTION_H), "#111418")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(MONO, size)
    max_chars = int((W - 120) // font.getlength("M"))
    y = 30
    for line in text:
        colour = "#7ee787" if line.startswith("$") else "#e6edf3"
        draw.text((60, y), line[:max_chars], font=font, fill=colour)
        y += int(size * 1.35)
    return img


def pages_side_by_side() -> Image.Image:
    img = Image.new("RGB", (W, H - CAPTION_H), "white")
    draw = ImageDraw.Draw(img)
    label_font = ImageFont.truetype(FONT, 30)
    for i, (variant, label) in enumerate([("base", "clean"), ("noise-heavy", "heavy damage")]):
        with Image.open(PAGES / variant / "page0.png") as page:
            top = page.crop((0, 0, page.width, int(page.width * 0.62))).convert("RGB")
        top = _fit(top, W // 2 - 40, H - CAPTION_H - 80, background="white")
        x = 20 + i * (W // 2)
        img.paste(top, (x, 70))
        draw.text((x, 20), label, font=label_font, fill="#555555")
    return img


def _fit(im: Image.Image, w: int, h: int, background: str) -> Image.Image:
    scale = min(w / im.width, h / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    canvas = Image.new("RGB", (w, h), background)
    canvas.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return canvas


def with_caption(body: Image.Image, caption: str) -> Image.Image:
    frame = Image.new("RGB", (W, H), "#191919")
    frame.paste(body, (0, 0))
    draw = ImageDraw.Draw(frame)
    font = ImageFont.truetype(FONT, 36)
    words, lines, line = caption.split(), [], ""
    for word in words:  # wrap to the frame width
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) > W - 160:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    y = H - CAPTION_H + (CAPTION_H - 46 * len(lines)) // 2
    for text in lines:
        draw.text((80, y), text, font=font, fill="white")
        y += 46
    return frame


def title_card(title: str, subtitle: str) -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    draw.text((140, 400), title, font=ImageFont.truetype(FONT_BOLD, 64), fill="#191919")
    draw.text((140, 510), subtitle, font=ImageFont.truetype(FONT, 36), fill="#555555")
    return img


def main() -> None:
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg not found")
    pdf = pdfium.PdfDocument(str(DECK / "labreport-vlm-bench.pdf"))
    shots: list[tuple[Image.Image, float]] = [
        (
            title_card(
                "labreport-vlm-bench",
                "A factory for validated lab-report tasks, and where VLMs fail on them",
            ),
            4,
        ),
        (
            with_caption(
                slide(pdf, 1),
                "Insurers copy lab values from scanned records. The dangerous errors are "
                "plausible wrong answers, so we need tasks whose answers are known exactly.",
            ),
            9,
        ),
        (
            with_caption(
                slide(pdf, 3),
                "The pipeline: a seeded hidden record, answers computed in code, rendered "
                "pages with scan damage, an independent validator, cached budget-capped evaluation.",
            ),
            10,
        ),
        (
            with_caption(
                terminal(LOGS / "docker_run.txt"),
                "One command in Docker, no API key: 242 tests pass, a validated sweep set is "
                "built, and its evaluation is priced before any model is called.",
            ),
            12,
        ),
        (
            with_caption(
                pages_side_by_side(),
                "The same report, clean and with heavy scan damage. Glucose on 02 Feb 2024 "
                "was printed 63, struck through, and corrected by hand to 76.",
            ),
            10,
        ),
        (
            with_caption(
                terminal(LOGS / "task.txt", size=19),
                "The model gets only the image, the question and a schema. The private file "
                "holds the answer and the validator's independent re-reading of the PDF.",
            ),
            12,
        ),
        (
            with_caption(
                slide(pdf, 4),
                "Validation: answers are re-derived from the PDF without the generator; "
                "tampered answers and covered cells are dropped; 2,160 of 2,160 re-derived.",
            ),
            9,
        ),
        (
            with_caption(
                terminal(LOGS / "report.txt", lines=slice(0, 24), size=24),
                "477 tasks x 3 models via DeepInfra, $1.50. Everything is easy except "
                "hand-corrected values (provisional exact-match scoring).",
            ),
            12,
        ),
        (
            with_caption(
                slide(pdf, 6),
                "Open models miss corrections even on clean pages. Gemini reads them clean "
                "but drops from 97% to 72% under heavy damage (paired, p = 0.002).",
            ),
            11,
        ),
        (
            with_caption(
                slide(pdf, 7),
                "102 of 135 wrong answers are the crossed-out number, and 31 join both numbers "
                "(63.76). The OCR legibility check passes 99 of them.",
            ),
            11,
        ),
        (
            with_caption(
                slide(pdf, 8),
                "Built on ComplexityWorld (arXiv:2608.07584). New here: a validator independent "
                "of the generator, one setting changed at a time, and scanned documents.",
            ),
            11,
        ),
        (
            with_caption(
                slide(pdf, 9),
                "For Innodata and Synodex: pre-deployment tests and exactly labelled, "
                "privacy-safe data. Not built yet: OCR-text and JSON conditions, more question types.",
            ),
            11,
        ),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        lines = []
        for i, (image, seconds) in enumerate(shots):
            path = Path(tmp) / f"f{i:02d}.png"
            image.save(path)
            lines += [f"file '{path}'", f"duration {seconds}"]
        lines.append(f"file '{Path(tmp) / f'f{len(shots) - 1:02d}.png'}'")  # concat quirk
        (Path(tmp) / "list.txt").write_text("\n".join(lines) + "\n")
        subprocess.run(
            [
                "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                "-i", str(Path(tmp) / "list.txt"), "-vf", "fps=30,format=yuv420p",
                "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart", str(OUT),
            ],
            check=True,
        )  # fmt: skip
    total = sum(s for _, s in shots)
    print(f"wrote {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {total:.0f} s)")


if __name__ == "__main__":
    main()
