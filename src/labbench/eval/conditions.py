"""Input conditions: image / ocr_text / json_record / none. CLAUDE-OWNED. Spec: docs/SPEC.md §8.

Only PublicTask content (plus, for ocr_text / json_record, a text rendering of what is
VISIBLE on the page) may enter a prompt. Never answers, internal ids or private fields.
Phase 1 implements `image`; the others raise NotImplementedError until Phase 3.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from labbench.config import DATA_DIR
from labbench.eval.adapters.deepinfra import image_to_data_url
from labbench.schemas import Condition, PublicTask

PROMPT_VERSION = "v1"

SYSTEM_PROMPT = (
    "You are reading a medical laboratory report. Answer the question using only the "
    "document provided. Reply with a single JSON object that matches the given JSON schema "
    "and nothing else."
)


def user_text(task: PublicTask) -> str:
    """The text part of the prompt: instructions, question and schema. No task id."""
    return (
        f"{task.instructions}\n\n"
        f"Question: {task.question}\n\n"
        f"JSON schema:\n{json.dumps(task.output_schema, sort_keys=True)}"
    )


def build_messages(
    task: PublicTask,
    condition: Condition,
    page_text: str | None = None,
    data_dir: Path = DATA_DIR,
) -> list[dict[str, Any]]:
    """Build OpenAI-format messages for one task under one condition.

    - image: images as data URLs (eval.adapters.deepinfra.image_to_data_url) + question + schema
    - ocr_text: `page_text` = Tesseract output of the page(s); no image        (Phase 3)
    - json_record: `page_text` = answer-free JSON of what is printed on the page (Phase 3)
    - none: question + schema only                                              (Phase 3)
    """
    if condition != "image":
        raise NotImplementedError(f"condition {condition!r} arrives in Phase 3")
    if page_text is not None:
        raise ValueError("the image condition takes no page_text")

    images = [
        {"type": "image_url", "image_url": {"url": image_to_data_url(data_dir / p)}}
        for p in task.images
    ]
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": [*images, {"type": "text", "text": user_text(task)}]},
    ]
