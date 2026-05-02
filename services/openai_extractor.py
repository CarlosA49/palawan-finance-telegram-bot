from __future__ import annotations

import json
from pathlib import Path
from typing import List

from openai import OpenAI

from services.schema import ExtractionResult
from services.utils import data_url_for_image


EXTRACTION_JSON_SCHEMA = {
    "name": "excel_ai_receipt_extraction",
    "schema": ExtractionResult.model_json_schema(),
    "strict": False,
}


def load_prompt() -> str:
    return Path("prompts/receipt_extraction_prompt.txt").read_text(encoding="utf-8")


def extract_with_openai(
    image_paths: List[Path],
    source_file: str,
    source_hash: str,
    entered_by: str,
    telegram_user_id: str | None,
    telegram_username: str | None,
    model: str,
    generated_at: str,
) -> ExtractionResult:
    client = OpenAI()

    content = [
        {
            "type": "input_text",
            "text": (
                load_prompt()
                + "\n\nSender metadata already verified. Use this exact entered_by value: "
                + entered_by
                + "\nSource file: "
                + source_file
            ),
        }
    ]

    for img in image_paths:
        content.append({"type": "input_image", "image_url": data_url_for_image(img)})

    response = client.responses.create(
        model=model,
        input=[{"role": "user", "content": content}],
        text={
            "format": {
                "type": "json_schema",
                "name": EXTRACTION_JSON_SCHEMA["name"],
                "schema": EXTRACTION_JSON_SCHEMA["schema"],
                "strict": False,
            }
        },
    )

    # The official SDK exposes output_text for text responses.
    raw = response.output_text
    data = json.loads(raw)

    # Force trusted metadata values after model output.
    data.setdefault("metadata", {})
    data["metadata"].update(
        {
            "source_file": source_file,
            "source_file_hash_sha256": source_hash,
            "generated_at": generated_at,
            "telegram_user_id": telegram_user_id,
            "telegram_username": telegram_username,
            "entered_by_source": "local_mvp_default_or_telegram_metadata",
            "extraction_model": model,
            "needs_review": True,
        }
    )
    data.setdefault("entry_form", {})
    data["entry_form"]["entered_by"] = entered_by
    data["entry_form"]["attachment_file"] = source_file
    data["entry_form"]["attachment_status"] = "AI Imported - Needs Review"

    return ExtractionResult.model_validate(data)
