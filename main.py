from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from config import DEFAULT_ENTERED_BY, DEFAULT_TELEGRAM_USER_ID, OPENAI_MODEL, PENDING_OUTPUT_DIR
from services.openai_extractor import extract_with_openai
from services.utils import (
    ensure_reasonable_image_size,
    now_iso,
    prepare_input_as_images,
    safe_stem,
    sha256_file,
)


def extract_file(file_path: Path, entered_by: str, telegram_user_id: str | None, telegram_username: str | None) -> Path:
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")

    temp_dir = Path("output") / "temp" / safe_stem(file_path)
    temp_dir.mkdir(parents=True, exist_ok=True)

    source_hash = sha256_file(file_path)
    generated_at = now_iso()

    image_paths, input_type = prepare_input_as_images(file_path, temp_dir)
    processed_images = [ensure_reasonable_image_size(p) for p in image_paths]

    result = extract_with_openai(
        image_paths=processed_images,
        source_file=file_path.name,
        source_hash=source_hash,
        entered_by=entered_by,
        telegram_user_id=telegram_user_id,
        telegram_username=telegram_username,
        model=OPENAI_MODEL,
        generated_at=generated_at,
    )

    PENDING_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_name = f"AI_{safe_stem(file_path)}_{source_hash[:10]}.json"
    out_path = PENDING_OUTPUT_DIR / out_name

    # Store original file path in JSON so Excel can link it.
    result.entry_form.attachment_path = str(file_path.resolve())
    result.entry_form.attachment_type = file_path.suffix.replace(".", "").upper() or input_type.upper()

    out_path.write_text(
        json.dumps(result.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return out_path


def create_mock_json(file_path: Path, entered_by: str) -> Path:
    PENDING_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    source_hash = sha256_file(file_path) if file_path.exists() else "mockhash"
    data = {
        "metadata": {
            "source_file": file_path.name,
            "source_file_hash_sha256": source_hash,
            "generated_at": now_iso(),
            "telegram_user_id": DEFAULT_TELEGRAM_USER_ID,
            "telegram_username": None,
            "entered_by_source": "mock_mode",
            "extraction_model": "mock",
            "needs_review": True,
        },
        "entry_form": {
            "transaction_date": "2026-05-01",
            "meae_category": "Dépenses logistiques | Logistics Expenses",
            "sub_category": "Fuel / Field Transport",
            "description": "Mock receipt extraction for field transport fuel",
            "beneficiary": "Mission Palawan",
            "quantity_duration": "1 receipt",
            "vendor": "Sample Fuel Station",
            "local_amount": 2500.00,
            "currency_code": "PHP",
            "exchange_rate": None,
            "funding_source": "MEAE",
            "payment_method": "Card",
            "receipt_reference": "MOCK-001",
            "notes": "Mock JSON created for Excel AI import testing.",
            "entered_by": entered_by,
            "attachment_file": file_path.name,
            "attachment_type": file_path.suffix.replace(".", "").upper(),
            "attachment_status": "AI Imported - Needs Review",
            "attachment_path": str(file_path.resolve()),
        },
        "payment_details": {
            "method": "Card",
            "rail_type": "Online Card Payment",
            "source_institution": "BPI",
            "source_account_card_last4": "1234",
            "destination_institution": "",
            "destination_account_wallet": "",
            "payee": "Sample Fuel Station",
            "trace_id": "AUTH-MOCK-001",
            "settlement_date": "2026-05-01",
            "settlement_time": "14:30:00",
            "service_fee": 0,
            "card_network": "Visa",
            "wallet_name": "Not Applicable",
            "gateway_processor": "Not Applicable",
            "payment_status": "AI Imported - Needs Review",
            "payment_notes": "Mock payment details for testing.",
        },
        "confidence_scores": {
            "transaction_date": 0.95,
            "meae_category": 0.82,
            "sub_category": 0.88,
            "description": 0.88,
            "beneficiary": 0.9,
            "quantity_duration": 0.9,
            "vendor": 0.95,
            "local_amount": 0.99,
            "currency_code": 0.99,
            "exchange_rate": 1,
            "funding_source": 1,
            "payment_method": 0.75,
            "receipt_reference": 0.9,
            "notes": 1,
            "method": 0.75,
            "rail_type": 0.75,
            "source_institution": 0.6,
            "source_account_card_last4": 0.7,
            "destination_institution": 0,
            "destination_account_wallet": 0,
            "payee": 0.95,
            "trace_id": 0.85,
            "settlement_date": 0.9,
            "settlement_time": 0.7,
            "service_fee": 0.99,
            "card_network": 0.7,
            "wallet_name": 1,
            "gateway_processor": 1,
        },
    }
    out_path = PENDING_OUTPUT_DIR / f"AI_MOCK_{safe_stem(file_path)}_{source_hash[:10]}.json"
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="AI Receipt Backend MVP: file/PDF/image -> Excel-ready JSON")
    parser.add_argument("file", help="Path to receipt/invoice image or PDF")
    parser.add_argument("--entered-by", default=DEFAULT_ENTERED_BY, help="Exact Excel Entered By value")
    parser.add_argument("--telegram-user-id", default=DEFAULT_TELEGRAM_USER_ID, help="Optional sender ID for metadata")
    parser.add_argument("--telegram-username", default=None, help="Optional sender username for metadata")
    parser.add_argument("--mock", action="store_true", help="Create mock JSON without calling OpenAI")
    args = parser.parse_args()

    file_path = Path(args.file)
    try:
        if args.mock:
            out_path = create_mock_json(file_path, args.entered_by)
        else:
            out_path = extract_file(file_path, args.entered_by, args.telegram_user_id, args.telegram_username)
        print(f"SUCCESS: Excel-ready JSON created:\n{out_path.resolve()}")
        return 0
    except Exception as exc:
        error_dir = Path("output/error")
        error_dir.mkdir(parents=True, exist_ok=True)
        error_file = error_dir / "last_error.txt"
        error_file.write_text(str(exc), encoding="utf-8")
        print(f"ERROR: {exc}", file=sys.stderr)
        print(f"Details saved to {error_file.resolve()}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
