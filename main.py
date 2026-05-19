"""Backend entry-point.

Single-file mode (legacy):
    python main.py path/to/receipt.jpg

Batch mode (new):
    python main.py --batch
        Walks Receipts_Attachments and writes:
            AI_Staging/json/<doc_id>.json
            AI_Staging/raw_text/<doc_id>.txt
            AI_Staging/extraction_results.json
            AI_Staging/extraction_results.csv
            AI_Staging/review_required.json
            AI_Staging/processing_log.txt

OpenAI is opt-in (--use-openai). Default = mock so the pipeline runs
offline without an API key.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config import (
    AI_ROOT,
    DEFAULT_ENTERED_BY,
    DEFAULT_TELEGRAM_USER_ID,
    OPENAI_API_KEY,
    RECEIPTS_ATTACHMENTS_DIR,
    STAGING_PENDING_DIR,
)
from services.pipeline import (
    discover_input_files,
    process_one,
    run_batch,
    write_outputs,
)
from services.staging import append_log, ensure_staging_dirs, reset_log


def _print_banner() -> None:
    print("=" * 72)
    print("Palawan Finance AI Receipt Backend - schema_version=ai_extraction_v2")
    print(f"AI_ROOT:                {AI_ROOT}")
    print(f"Receipts_Attachments:   {RECEIPTS_ATTACHMENTS_DIR}")
    print(f"Staging output:         {STAGING_PENDING_DIR.parent}")
    print(f"OpenAI key configured:  {'YES' if OPENAI_API_KEY else 'NO (will use mock)'}")
    print("=" * 72)


def cmd_batch(args: argparse.Namespace) -> int:
    use_openai = bool(args.use_openai and OPENAI_API_KEY)
    ensure_staging_dirs()
    if args.fresh_log:
        reset_log()
    append_log("Batch start.")
    append_log(f"Config loaded. use_openai={use_openai}")
    folder = Path(args.folder).resolve() if args.folder else RECEIPTS_ATTACHMENTS_DIR

    records = run_batch(folder=folder, use_openai=use_openai)
    j, c, r = write_outputs(records)
    append_log("Batch completed.")

    print(f"\nProcessed {len(records)} record(s).")
    print(f"Aggregate JSON: {j}")
    print(f"Review CSV:     {c}")
    print(f"Review queue:   {r}")
    review_count = sum(1 for x in records if x.review.needs_manual_review)
    print(f"Need review:    {review_count}/{len(records)}")
    return 0 if records else 0


def cmd_single(args: argparse.Namespace) -> int:
    use_openai = bool(args.use_openai and OPENAI_API_KEY)
    file_path = Path(args.file).resolve()
    if not file_path.exists():
        print(f"ERROR: file not found: {file_path}", file=sys.stderr)
        return 1
    ensure_staging_dirs()
    if args.fresh_log:
        reset_log()
    append_log("Single-file start.")
    append_log(f"Config loaded. use_openai={use_openai}")

    from services.pipeline import process_one
    from services.staging import write_per_file_json, write_raw_text

    record = process_one(file_path=file_path, use_openai=use_openai, previous_records=[])
    write_raw_text(record, record.raw_ocr_text or "")
    out_path = write_per_file_json(record)

    print(f"\nWrote: {out_path}")
    print(f"document_type: {record.document_classification.document_type}")
    print(f"target_sheet:  {record.document_classification.suggested_target_sheet}")
    print(f"needs_review:  {record.review.needs_manual_review}")
    return 0


# ---------------------------------------------------------------------------
# Back-compat: telegram_bot.py imports `extract_file` from main and expects
# (Path) -> Path semantics. The shim runs the new pipeline on a single file
# and returns the per-file JSON path.
# ---------------------------------------------------------------------------
def extract_file(  # noqa: D401 - back-compat name
    file_path: Path,
    entered_by: str = "",
    telegram_user_id: str | None = None,
    telegram_username: str | None = None,
) -> Path:
    from services.pipeline import process_one
    from services.staging import write_legacy_pending_json, write_per_file_json, write_raw_text

    ensure_staging_dirs()
    use_openai = bool(OPENAI_API_KEY)
    record = process_one(file_path=file_path, use_openai=use_openai, previous_records=[])
    if entered_by and not record.core_fields.processed_by:
        record.core_fields.processed_by = entered_by
    write_raw_text(record, record.raw_ocr_text or "")
    json_path = write_per_file_json(record)
    write_legacy_pending_json(record)
    return json_path


def main() -> int:
    _print_banner()
    parser = argparse.ArgumentParser(description="Palawan Finance AI receipt backend (ai_extraction_v2).")
    parser.add_argument("file", nargs="?", help="Path to a single receipt/invoice. Omit to use --batch.")
    parser.add_argument("--batch", action="store_true", help="Process every supported file in Receipts_Attachments.")
    parser.add_argument("--folder", help="Override the source folder for batch mode.")
    parser.add_argument("--use-openai", action="store_true", help="Use OpenAI vision (requires OPENAI_API_KEY). Default: mock.")
    parser.add_argument("--mock", action="store_true", help="Force mock extractor even if OPENAI_API_KEY is set.")
    parser.add_argument("--fresh-log", action="store_true", help="Truncate processing_log.txt before this run.")
    # Legacy flags kept so the Telegram bot's call signature still parses.
    parser.add_argument("--entered-by", default=DEFAULT_ENTERED_BY)
    parser.add_argument("--telegram-user-id", default=DEFAULT_TELEGRAM_USER_ID)
    parser.add_argument("--telegram-username", default=None)
    args = parser.parse_args()

    if args.mock:
        args.use_openai = False

    if args.batch or not args.file:
        if not RECEIPTS_ATTACHMENTS_DIR.exists() and not args.folder:
            print(f"ERROR: Receipts folder not found: {RECEIPTS_ATTACHMENTS_DIR}", file=sys.stderr)
            return 1
        return cmd_batch(args)
    return cmd_single(args)


if __name__ == "__main__":
    raise SystemExit(main())
