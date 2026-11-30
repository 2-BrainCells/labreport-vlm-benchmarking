"""Input conditions: image / ocr_text / json_record / none. CLAUDE-OWNED. Spec: docs/SPEC.md §8.

Only PublicTask content (plus, for ocr_text / json_record, a text rendering of what is
VISIBLE on the page) may enter a prompt. Never answers, internal ids or private fields.
"""

from __future__ import annotations

from typing import Any

from labbench.schemas import Condition, PublicTask

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = (
    "You are reading a medical laboratory report. Answer the question using only the "
    "document provided. Reply with a single JSON object that matches the given JSON schema "
    "and nothing else."
)


def build_messages(
    task: PublicTask, condition: Condition, page_text: str | None = None
) -> list[dict[str, Any]]:
    """Build OpenAI-format messages for one task under one condition.

    - image: images as data URLs (eval.adapters.deepinfra.image_to_data_url) + question + schema
    - ocr_text: `page_text` = Tesseract output of the page(s); no image
    - json_record: `page_text` = answer-free JSON of what is printed on the page; no image
    - none: question + schema only
    """
    raise NotImplementedError("Phase 1 (image), Phase 3 (others)")
