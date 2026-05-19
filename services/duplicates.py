"""Duplicate detection over previously-staged JSON records.

Never deletes or auto-rejects - just sets ``possible_duplicate=True`` and
attaches a warning, so the human reviewer decides.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, List, Optional, Tuple

from services.schema_v2 import ExtractionRecord


def _signature(record: ExtractionRecord) -> Tuple[str, str, str, str, str, str]:
    return (
        record.source_hash_sha256 or "",
        (record.core_fields.invoice_no or "").strip().lower(),
        (record.core_fields.vendor or "").strip().lower(),
        (record.core_fields.transaction_date or "").strip(),
        (record.core_fields.amount_php or "").strip(),
        (record.payment_details.transaction_reference or "").strip().lower(),
    )


def find_possible_duplicate(
    record: ExtractionRecord,
    previous_records: Iterable[ExtractionRecord],
) -> Optional[str]:
    """Returns the document_id of the first matching prior record, or None.

    A match requires the file hash to be identical, OR at least three of
    {invoice_no, vendor, transaction_date, amount_php, transaction_reference}
    to match exactly.
    """
    sig = _signature(record)
    file_hash = sig[0]

    for prior in previous_records:
        if prior.document_id == record.document_id:
            continue
        prior_sig = _signature(prior)
        if file_hash and prior_sig[0] and file_hash == prior_sig[0]:
            return prior.document_id

        non_hash_matches = sum(
            1
            for a, b in zip(sig[1:], prior_sig[1:])
            if a and b and a == b
        )
        if non_hash_matches >= 3:
            return prior.document_id
    return None


def load_previous_records(json_dir: Path) -> List[ExtractionRecord]:
    out: List[ExtractionRecord] = []
    if not json_dir.exists():
        return out
    for path in sorted(json_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            out.append(ExtractionRecord.model_validate(data))
        except Exception:
            continue
    return out
