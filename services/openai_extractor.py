"""OpenAI vision extractor adapted to the ai_extraction_v2 schema.

The historical single-record entry-point ``extract_with_openai`` is kept
behind a back-compat shim that converts the legacy EntryForm/PaymentDetails
output into the new ExtractionRecord. New callers should use
``extract_with_openai_v2``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

from openai import OpenAI

from config import OPENAI_API_KEY, OPENAI_MODEL
from services.parsers import parse_amount_text, parse_flexible_date
from services.schema_v2 import (
    CoreFields,
    DocumentClassification,
    ExpenseFields,
    ExtractionRecord,
    FundingFields,
    PaymentDetailsBlock,
    ReviewBlock,
)
from services.utils import data_url_for_image, ensure_reasonable_image_size, prepare_input_as_images, safe_stem


def _load_prompt() -> str:
    return (Path(__file__).resolve().parent.parent / "prompts" / "receipt_extraction_prompt.txt").read_text(
        encoding="utf-8"
    )


def _images_for(file_path: Path) -> List[Path]:
    temp_dir = Path("output") / "temp" / safe_stem(file_path)
    temp_dir.mkdir(parents=True, exist_ok=True)
    image_paths, _ = prepare_input_as_images(file_path, temp_dir)
    return [ensure_reasonable_image_size(p) for p in image_paths]


def extract_with_openai_v2(
    file_path: Path,
    document_id: str,
    source_hash: str,
    processed_at: str,
) -> ExtractionRecord:
    if not OPENAI_API_KEY:
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Run with --mock to use the offline mock extractor "
            "or add the key to .env."
        )
    client = OpenAI()
    images = _images_for(file_path)
    content = [{"type": "input_text", "text": _load_prompt() + f"\n\nSource file: {file_path.name}\n"}]
    for img in images:
        content.append({"type": "input_image", "image_url": data_url_for_image(img)})

    response = client.responses.create(
        model=OPENAI_MODEL,
        input=[{"role": "user", "content": content}],
        text={"format": {"type": "json_object"}},
    )
    raw = response.output_text or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"OpenAI returned non-JSON output: {exc}; raw={raw[:200]}")

    record = ExtractionRecord(
        document_id=document_id,
        source_file=file_path.name,
        source_path=str(file_path.resolve()),
        source_hash_sha256=source_hash,
        processed_at=processed_at,
        extraction_engine=f"openai:{OPENAI_MODEL}",
        document_classification=DocumentClassification(**data.get("document_classification", {})),
        core_fields=CoreFields(**data.get("core_fields", {})),
        expense_fields=ExpenseFields(**data.get("expense_fields", {})),
        funding_fields=FundingFields(**data.get("funding_fields", {})),
        payment_details=PaymentDetailsBlock(**data.get("payment_details", {})),
        review=ReviewBlock(**data.get("review", {})),
        raw_ocr_text=data.get("raw_ocr_text") or "",
    )
    _normalize_amounts_in_place(record)
    _normalize_dates_in_place(record)
    return record


def _normalize_amounts_in_place(record: ExtractionRecord) -> None:
    for attr in ("amount_php", "amount_eur", "exchange_rate"):
        raw = getattr(record.core_fields, attr) or ""
        if not raw:
            continue
        value, _ = parse_amount_text(str(raw))
        if value is None:
            continue
        if attr == "exchange_rate":
            setattr(record.core_fields, attr, f"{value:.6f}".rstrip("0").rstrip("."))
        else:
            setattr(record.core_fields, attr, f"{value:.2f}" if value != int(value) else f"{int(value)}")


def _normalize_dates_in_place(record: ExtractionRecord) -> None:
    for attr in ("transaction_date", "funding_date"):
        raw = getattr(record.core_fields, attr) or ""
        if not raw:
            continue
        normalized, warnings = parse_flexible_date(str(raw))
        if normalized:
            setattr(record.core_fields, attr, normalized)
        if warnings:
            record.review.warnings.extend(warnings)


# ---------------------------------------------------------------------------
# Back-compat shim. Telegram bot + legacy callers still import this name.
# Returns the v2 ExtractionRecord; the historical callers were storing
# .model_dump(), so they continue to work, just with the new schema.
# ---------------------------------------------------------------------------
def extract_with_openai(  # noqa: PLR0913
    image_paths: List[Path],
    source_file: str,
    source_hash: str,
    entered_by: str,
    telegram_user_id: str | None,
    telegram_username: str | None,
    model: str,
    generated_at: str,
) -> ExtractionRecord:
    file_path = Path(image_paths[0]) if image_paths else Path(source_file)
    record = extract_with_openai_v2(
        file_path=file_path,
        document_id=f"AI_{safe_stem(file_path)}_{(source_hash or 'nohash')[:10]}",
        source_hash=source_hash,
        processed_at=generated_at,
    )
    record.core_fields.processed_by = entered_by or record.core_fields.processed_by
    return record
