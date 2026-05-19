"""Heuristic offline extractor.

When the OpenAI API key is missing or ``--mock`` is requested, this
extractor produces a deterministic record from filename + file metadata
only. Useful for end-to-end pipeline testing without any cloud calls.

It will never invent an amount, vendor, or date - it returns blanks and
flags review when nothing can be derived from the filename.
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Tuple

from services.parsers import parse_flexible_date
from services.schema_v2 import (
    CoreFields,
    DocumentClassification,
    ExpenseFields,
    ExtractionRecord,
    FundingFields,
    PaymentDetailsBlock,
    ReviewBlock,
)

_PROJECT_YEAR_RE = re.compile(r"\b(20\d{2})\b")
_INVOICE_RE = re.compile(r"\b([A-Z]{2,4}\d{4}-[A-Z]{1,4}-\d{4,6})\b", re.IGNORECASE)


def derive_from_filename(filename: str) -> Tuple[str, str, str]:
    """Returns (project_year, invoice_no, hint_text)."""
    project_year = ""
    invoice_no = ""
    m = _PROJECT_YEAR_RE.search(filename)
    if m:
        project_year = m.group(1)
    m = _INVOICE_RE.search(filename)
    if m:
        invoice_no = m.group(1)
    hint = filename.replace("_", " ").replace("-", " ")
    return project_year, invoice_no, hint


def extract_mock_record(
    file_path: Path,
    document_id: str,
    source_hash: str,
    processed_at: str,
) -> ExtractionRecord:
    project_year, invoice_no, hint = derive_from_filename(file_path.name)

    record = ExtractionRecord(
        document_id=document_id,
        source_file=file_path.name,
        source_path=str(file_path.resolve()),
        source_hash_sha256=source_hash,
        processed_at=processed_at,
        extraction_engine="mock_filename_only_v1",
        document_classification=DocumentClassification(
            document_type="unknown",
            confidence=0.0,
            reason="Mock extractor: no OCR performed; classification deferred to text scan of filename only.",
            suggested_target_sheet="Review_Required",
        ),
        core_fields=CoreFields(
            project_year=project_year,
            invoice_no=invoice_no,
        ),
        expense_fields=ExpenseFields(),
        funding_fields=FundingFields(),
        payment_details=PaymentDetailsBlock(),
        review=ReviewBlock(
            needs_manual_review=True,
            review_reason="Mock extraction: no OCR engine ran. All financial fields are blank by design.",
            warnings=["Mock extractor used. No amounts, vendor, or date were extracted from image content."],
            overall_confidence=0.0,
            classification_confidence=0.0,
        ),
        raw_ocr_text=hint,
    )
    return record
