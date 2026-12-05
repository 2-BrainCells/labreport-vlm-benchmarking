"""Build the submission deck: deck/slides.html -> deck/labreport-vlm-bench.pdf (16:9).

    uv run python scripts/make_figures.py   # figures first
    uv run python scripts/build_deck.py

Page images are copied from samples/ and saved as JPEG to keep the PDF under the
hackathon's 5 MB limit. The PDF is printed by the same Playwright Chromium the
renderer uses.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
DECK = ROOT / "deck"
PAGES = ROOT / "samples" / "pages" / "scan_v1" / "r002002"
MAX_BYTES = 5 * 1024 * 1024


def assets() -> None:
    out = DECK / "assets"
    out.mkdir(exist_ok=True)
    for variant, name in [("base", "page_clean.jpg"), ("noise-heavy", "page_heavy.jpg")]:
        with Image.open(PAGES / variant / "page0.png") as page:
            page.convert("RGB").save(out / name, quality=82, optimize=True)


def main() -> None:
    assets()
    pdf = DECK / "labreport-vlm-bench.pdf"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto((DECK / "slides.html").as_uri(), wait_until="load")
        page.pdf(path=str(pdf), prefer_css_page_size=True, print_background=True)
        browser.close()
    size = pdf.stat().st_size
    print(f"wrote {pdf} ({size / 1e6:.2f} MB)")
    if size > MAX_BYTES:
        raise SystemExit("deck is over the 5 MB submission limit")


if __name__ == "__main__":
    main()
