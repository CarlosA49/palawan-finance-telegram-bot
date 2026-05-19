"""Top-level orchestrator: file -> ExtractionRecord, batch -> staged outputs.

The pipeline is intentionally side-effect-free until ``write_outputs`` is
called, so callers can inspect / unit-test classification + validation
before disk writes.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional, Tuple

from config import (
    LOW_CONFIDENCE_THRESHOLD,
    RECEIPTS_ATTACHMENTS_DIR,
    REQUIRED_FIELDS_BY_TARGET,
    SUPPORTED_EXTS,
    SUPPORTED_IMAGE_EXTS,
    SUPPORTED_PDF_EXTS,
)
from services.classifier import classify
from services.duplicates import find_possible_duplicate, load_previous_records
from services.mock_extractor import extract_mock_record
from services.normalizers import (
    normalize_funding_source,
    normalize_payment_method,
    suggest_meae_category,
)
from services.parsers import safe_filename_part
from services.schema_v2 import ExtractionRecord
from services.staging import (
    append_log,
    write_aggregate_json,
    write_per_file_json,
    write_raw_text,
    write_review_ready_csv,
    write_review_required,
)


def discover_input_files(folder: Path | None = None) -> List[Path]:
    folder = folder or RECEIPTS_ATTACHMENTS_DIR
    if not folder.exists():
        return []
    found: List[Path] = []
    for path in sorted(folder.iterdir()):
        if path.is_dir():
            continue
        if path.suffix.lower() in SUPPORTED_EXTS:
            found.append(path)
    return found


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _build_document_id(file_path: Path, source_hash: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    short_hash = (source_hash or "nohash")[:10]
    safe = safe_filename_part(file_path.stem) or "doc"
    return f"AI_{safe}_{short_hash}_{stamp}"


def _suggested_filename(record: ExtractionRecord, file_path: Path) -> str:
    date = record.core_fields.transaction_date or record.core_fields.funding_date or "0000-00-00"
    vendor = safe_filename_part(record.core_fields.vendor or "", "UnknownVendor")
    amount = (record.core_fields.amount_php or record.core_fields.amount_eur or "0").replace(".", "_")
    invoice = safe_filename_part(record.core_fields.invoice_no or "", "NoInvoice")
    ext = file_path.suffix or ""
    return f"{date}_{vendor}_{amount}_{invoice}{ext}"


def _classify_attachment_status(record: ExtractionRecord, ocr_confidence: float) -> str:
    if not record.attachment_metadata.attachment_path:
        return "Missing"
    ext = Path(record.attachment_metadata.attachment_path).suffix.lower()
    if ext not in SUPPORTED_EXTS:
        return "Unsupported"
    if record.attachment_metadata.error_message:
        return "Error"
    if record.review.needs_manual_review and record.review.missing_required_fields:
        return "Attached - Review Required"
    if ocr_confidence < LOW_CONFIDENCE_THRESHOLD:
        return "Attached - OCR Partial"
    return "Attached"


def _required_check(record: ExtractionRecord) -> Tuple[List[str], List[str]]:
    """Returns (missing_required_fields, warnings)."""
    target = record.document_classification.suggested_target_sheet
    missing: List[str] = []
    warnings: List[str] = []

    if target not in REQUIRED_FIELDS_BY_TARGET:
        return missing, warnings

    cf = record.core_fields
    pd = record.payment_details
    am = record.attachment_metadata

    requirements = REQUIRED_FIELDS_BY_TARGET[target]
    for req in requirements:
        if req == "transaction_date" and not cf.transaction_date:
            missing.append("transaction_date")
        elif req == "funding_date" and not cf.funding_date:
            missing.append("funding_date")
        elif req == "amount_any" and not (cf.amount_php or cf.amount_eur):
            missing.append("amount_php_or_amount_eur")
        elif req == "vendor_or_description" and not (cf.vendor or cf.description):
            missing.append("vendor_or_description")
        elif req == "payment_method" and not cf.payment_method:
            missing.append("payment_method")
        elif req == "funding_source" and not cf.funding_source:
            missing.append("funding_source")
        elif req == "attachment_path" and not am.attachment_path:
            missing.append("attachment_path")
        elif req == "payment_method_or_rail" and not (cf.payment_method or pd.payment_rail):
            missing.append("payment_method_or_rail")
        elif req == "transaction_reference" and not pd.transaction_reference:
            warnings.append("Payment_Details target but transaction_reference is missing.")
        elif req == "transaction_datetime" and not pd.transaction_datetime:
            warnings.append("Payment_Details target but transaction_datetime is missing.")
    return missing, warnings


def finalize_review(record: ExtractionRecord) -> None:
    """Populate review block + attachment_status. Idempotent."""
    classification_conf = record.document_classification.confidence or 0.0
    field_confs = list(record.review.field_confidence.values()) or [classification_conf]
    overall = round(min(1.0, sum(field_confs) / max(1, len(field_confs))), 3)
    record.review.classification_confidence = round(classification_conf, 3)
    record.review.overall_confidence = overall

    missing, warnings = _required_check(record)
    record.review.missing_required_fields = missing
    record.review.warnings = list(dict.fromkeys((record.review.warnings or []) + warnings))

    reasons: List[str] = []
    if missing:
        reasons.append(f"Missing required fields: {', '.join(missing)}.")
    if record.document_classification.suggested_target_sheet == "Review_Required":
        reasons.append("Document type unknown; route to Review_Required.")
    if classification_conf < LOW_CONFIDENCE_THRESHOLD:
        reasons.append("Classification confidence below threshold.")
    if overall < LOW_CONFIDENCE_THRESHOLD:
        reasons.append("Overall extraction confidence below threshold.")
    if record.review.possible_duplicate:
        reasons.append("Possible duplicate of a previously-staged record.")

    record.review.needs_manual_review = bool(reasons) or record.review.needs_manual_review
    record.review.review_reason = " | ".join(reasons) if reasons else (record.review.review_reason or "")

    record.attachment_metadata.attachment_status = _classify_attachment_status(
        record, ocr_confidence=overall
    )


def apply_normalizers(record: ExtractionRecord) -> None:
    """Map free-text values onto the workbook's canonical lists where
    possible. Adds a warning when the original value didn't match."""
    cf = record.core_fields

    if cf.payment_method:
        canonical, ok = normalize_payment_method(cf.payment_method)
        cf.payment_method = canonical
        if not ok:
            record.review.warnings.append(
                f"Payment Method '{cf.payment_method}' is not in the workbook list."
            )

    if cf.funding_source:
        canonical, ok = normalize_funding_source(cf.funding_source)
        cf.funding_source = canonical
        if not ok:
            record.review.warnings.append(
                f"Funding Source '{cf.funding_source}' is not in the workbook list."
            )

    if not record.expense_fields.meae_category:
        suggestion, conf = suggest_meae_category(
            (cf.description or "") + " " + (cf.vendor or "") + " " + (record.raw_ocr_text or "")
        )
        if suggestion and conf >= 0.6:
            record.expense_fields.meae_category = suggestion
            record.review.field_confidence["meae_category"] = conf
        elif suggestion:
            record.review.warnings.append(
                f"Suggested MEAE category '{suggestion}' but confidence too low to auto-fill."
            )


def process_one(
    file_path: Path,
    use_openai: bool,
    previous_records: List[ExtractionRecord],
) -> ExtractionRecord:
    append_log(f"OCR started: {file_path.name}")
    source_hash = _sha256(file_path)
    document_id = _build_document_id(file_path, source_hash)
    processed_at = _now_iso()

    record: ExtractionRecord
    if use_openai:
        try:
            from services.openai_extractor import extract_with_openai_v2

            record = extract_with_openai_v2(
                file_path=file_path,
                document_id=document_id,
                source_hash=source_hash,
                processed_at=processed_at,
            )
        except Exception as exc:  # noqa: BLE001
            append_log(f"OpenAI extraction failed for {file_path.name}: {exc}")
            record = extract_mock_record(file_path, document_id, source_hash, processed_at)
            record.attachment_metadata.error_message = f"OpenAI failed: {exc}"
    else:
        record = extract_mock_record(file_path, document_id, source_hash, processed_at)

    record.attachment_metadata.original_file_name = file_path.name
    record.attachment_metadata.attachment_path = str(file_path.resolve())
    record.attachment_metadata.attachment_type = file_path.suffix.replace(".", "").upper()
    record.attachment_metadata.processing_status = "extracted"

    classification = classify(record.raw_ocr_text or "", filename=file_path.name)
    if classification.document_type != "unknown" or record.document_classification.confidence < classification.confidence:
        record.document_classification = classification
    append_log(
        f"Classification: {record.document_classification.document_type} -> "
        f"{record.document_classification.suggested_target_sheet} "
        f"(conf={record.document_classification.confidence:.2f})"
    )

    apply_normalizers(record)

    duplicate_id = find_possible_duplicate(record, previous_records)
    if duplicate_id:
        record.review.possible_duplicate = True
        record.review.duplicate_of = duplicate_id
        append_log(f"Possible duplicate: {file_path.name} matches {duplicate_id}")

    record.suggested_filename = _suggested_filename(record, file_path)

    finalize_review(record)
    append_log(
        f"OCR completed: {file_path.name} "
        f"overall_conf={record.review.overall_confidence:.2f} "
        f"missing={record.review.missing_required_fields} "
        f"review={record.review.needs_manual_review}"
    )

    return record


def run_batch(folder: Path | None, use_openai: bool) -> List[ExtractionRecord]:
    files = discover_input_files(folder)
    append_log(f"Discovered {len(files)} candidate files in {folder or RECEIPTS_ATTACHMENTS_DIR}.")

    previous_records: List[ExtractionRecord] = []
    records: List[ExtractionRecord] = []

    for fp in files:
        try:
            record = process_one(fp, use_openai=use_openai, previous_records=previous_records + records)
        except Exception as exc:  # noqa: BLE001
            append_log(f"ERROR processing {fp.name}: {exc}")
            from services.mock_extractor import extract_mock_record
            source_hash = _sha256(fp)
            record = extract_mock_record(fp, _build_document_id(fp, source_hash), source_hash, _now_iso())
            record.attachment_metadata.error_message = str(exc)
            record.document_classification.document_type = "unknown"
            record.document_classification.suggested_target_sheet = "Review_Required"
            record.review.needs_manual_review = True
            record.review.review_reason = f"Pipeline error: {exc}"
            record.attachment_metadata.attachment_status = "Error"
            record.attachment_metadata.processing_status = "error"

        write_raw_text(record, record.raw_ocr_text or "")
        write_per_file_json(record)
        records.append(record)

    return records


def write_outputs(records: List[ExtractionRecord]) -> Tuple[Path, Path, Path]:
    j = write_aggregate_json(records)
    c = write_review_ready_csv(records)
    r = write_review_required(records)
    append_log(f"Aggregate JSON: {j}")
    append_log(f"Review-ready CSV: {c}")
    append_log(f"Review-required JSON: {r}")
    return j, c, r
