"""Write per-file JSON, aggregate JSON, review-ready CSV, review-required
JSON, and a human-readable processing log.

All paths come from ``config``. Caller passes in a list of
``ExtractionRecord`` objects; this module owns the disk side-effects.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List

from config import (
    EXTRACTION_RESULTS_CSV,
    EXTRACTION_RESULTS_JSON,
    PROCESSING_LOG,
    REVIEW_REQUIRED_JSON,
    STAGING_JSON_DIR,
    STAGING_PENDING_DIR,
    STAGING_RAW_TEXT_DIR,
)
from services.schema_v2 import CSV_COLUMNS, ExtractionRecord


def ensure_staging_dirs() -> None:
    for d in (
        EXTRACTION_RESULTS_JSON.parent,
        STAGING_JSON_DIR,
        STAGING_RAW_TEXT_DIR,
        STAGING_PENDING_DIR,
    ):
        Path(d).mkdir(parents=True, exist_ok=True)


def write_per_file_json(record: ExtractionRecord) -> Path:
    ensure_staging_dirs()
    out_name = f"{record.document_id}.json"
    out_path = STAGING_JSON_DIR / out_name
    out_path.write_text(
        json.dumps(record.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    record.attachment_metadata.json_output_path = str(out_path.resolve())
    return out_path


def _split_iso_datetime(s: str) -> tuple[str, str]:
    """Split an ISO-ish datetime into (date_part, time_part). Defensive — if
    the input is empty or date-only or weirdly formatted, returns what it can
    rather than raising."""
    s = (s or "").strip()
    if not s:
        return "", ""
    for sep in ("T", " "):
        if sep in s:
            d, _, t = s.partition(sep)
            return d.strip(), t.strip()
    return s, ""


# ---------------------------------------------------------------------------
# Phase 1 OCR regex helpers — used to enrich the legacy Pending JSON with
# payment-slip facts the v2 schema does not yet have dedicated fields for.
# All patterns are conservative; non-matches return "" so the JSON degrades
# gracefully instead of misfiring.
# ---------------------------------------------------------------------------
_CARD_NO_RX = re.compile(
    r"CARD\s*NO\.?\s*[:\-]?\s*(?:[X\*x]+\s*[-\s]?\s*)?(\d{4})\b",
    re.IGNORECASE,
)
_CARD_ENDING_RX = re.compile(r"(?:ending|last\s*4)\D{0,8}(\d{4})\b", re.IGNORECASE)
_TERMINAL_ID_RX = re.compile(r"TERMINAL\s*ID\.?\s*[:\-]?\s*([A-Z0-9]{4,})", re.IGNORECASE)
_MERCHANT_ID_RX = re.compile(r"MERCHANT\s*ID\.?\s*[:\-]?\s*([A-Z0-9]{4,})", re.IGNORECASE)
_REFERENCE_NO_RX = re.compile(r"REFERENCE\s*NO\.?\s*[:\-]?\s*([A-Z0-9\-]{4,})", re.IGNORECASE)
_TRANSACTION_NO_RX = re.compile(r"TRANSACTION\s*NO\.?\s*[:\-]?\s*([A-Z0-9\-]{4,})", re.IGNORECASE)
_APPROVAL_CODE_RX = re.compile(r"APPR\.?\s*CODE\.?\s*[:\-]?\s*([A-Z0-9]{3,})", re.IGNORECASE)
_CARD_TYPE_RX = re.compile(
    r"CARD\s*TYPE\.?\s*[:\-]?\s*(VISA|MASTERCARD|MASTER|JCB|AMEX|AMERICAN\s+EXPRESS|UNIONPAY|DINERS|DISCOVER)\b",
    re.IGNORECASE,
)


def _rx1(rx: "re.Pattern[str]", text: str) -> str:
    if not text:
        return ""
    m = rx.search(text)
    return m.group(1).strip() if m else ""


def _extract_card_last_4(text: str) -> str:
    v = _rx1(_CARD_NO_RX, text)
    return v if v else _rx1(_CARD_ENDING_RX, text)


def _normalize_card_network(s: str) -> str:
    s = (s or "").strip().upper()
    if s in ("AMERICAN EXPRESS", "AMERICAN  EXPRESS"):
        return "AMEX"
    if s == "MASTER":
        return "MASTERCARD"
    return s


# ---------------------------------------------------------------------------
# Vendor alias / brand-cleanup table. Phase 2 (2026-05-19) — externalised to
# services/vendor_aliases.json so non-code edits can grow the alias set.
# Falls back to a small built-in default when the JSON file is missing or
# malformed (defensive — never breaks the translator).
# ---------------------------------------------------------------------------
_VENDOR_ALIAS_CACHE: "Dict[str, object] | None" = None
_VENDOR_ALIAS_PATH = Path(__file__).resolve().parent / "vendor_aliases.json"

_BUILTIN_VENDOR_FALLBACK = {
    "exact_aliases": {"llaollao": "Llallao", "llallao": "Llallao"},
    "location_suffixes": [" Festival Mall", " Mall", " Branch", " Outlet", " Store"],
    "branch_patterns": [],
}


def _load_vendor_aliases() -> "Dict[str, object]":
    global _VENDOR_ALIAS_CACHE
    if _VENDOR_ALIAS_CACHE is not None:
        return _VENDOR_ALIAS_CACHE
    try:
        with _VENDOR_ALIAS_PATH.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        # Compile branch patterns once.
        compiled = []
        for pat in data.get("branch_patterns", []) or []:
            try:
                compiled.append(re.compile(pat, re.IGNORECASE))
            except re.error:
                continue
        data["_compiled_branch_patterns"] = compiled
        # Lowercase alias keys for case-insensitive lookup.
        aliases = data.get("exact_aliases", {}) or {}
        data["_lower_aliases"] = {k.lower().strip(): v for k, v in aliases.items()}
        _VENDOR_ALIAS_CACHE = data
    except (OSError, json.JSONDecodeError):
        # Fall back to the built-in minimal set rather than crashing.
        compiled = []
        fallback = dict(_BUILTIN_VENDOR_FALLBACK)
        fallback["_compiled_branch_patterns"] = compiled
        fallback["_lower_aliases"] = {k.lower(): v for k, v in fallback["exact_aliases"].items()}
        _VENDOR_ALIAS_CACHE = fallback
    return _VENDOR_ALIAS_CACHE


def _clean_vendor_brand(full_name: str) -> tuple[str, str]:
    """Project a raw OCR vendor onto a normalised brand. Returns
    (vendor_brand, normalisation_rule_used) where the rule is one of
    'exact_alias', 'branch_pattern', 'location_suffix', or '' (unchanged).
    """
    if not full_name:
        return "", ""
    raw = full_name.strip().rstrip(",.-")
    if not raw:
        return "", ""
    cfg = _load_vendor_aliases()

    # 1. Exact alias (case-insensitive)
    lower_aliases: dict = cfg.get("_lower_aliases", {}) or {}
    canonical = lower_aliases.get(raw.lower())
    if canonical:
        return canonical, "exact_alias"

    # 2. Branch-pattern regex (e.g. " SM Puerto Princesa" off the end)
    for rx in cfg.get("_compiled_branch_patterns", []) or []:
        m = rx.search(raw)
        if m and m.start() > 0:
            stripped = raw[: m.start()].rstrip(" ,-")
            if stripped:
                # Recurse once to catch a stripped form that is itself an alias.
                final_alias = lower_aliases.get(stripped.lower())
                return (final_alias or stripped), "branch_pattern"

    # 3. Location-suffix exact-string strip (e.g. " Festival Mall")
    raw_lower = raw.lower()
    for suffix in cfg.get("location_suffixes", []) or []:
        if raw_lower.endswith(suffix.lower()):
            stripped = raw[: -len(suffix)].rstrip(" ,-")
            if stripped:
                final_alias = lower_aliases.get(stripped.lower())
                return (final_alias or stripped), "location_suffix"

    return raw, ""


def write_legacy_pending_json(record: ExtractionRecord) -> Path:
    """Project the v2 ExtractionRecord onto the legacy flat shape consumed by
    the workbook macro Import_Pending_AI_Receipts (Module1.bas:4678).

    Writes AI_Staging/Pending/<document_id>.json with the three top-level
    blocks the macro reads via JsonObjectBlock(): entry_form, payment_details,
    confidence_scores. The v2 per-file JSON in AI_Staging/json/ remains the
    canonical record; this is a one-way projection for legacy Excel intake.

    Phase 1 (2026-05-19) additions:
      * Vendor (entry_form.vendor) is cleaned to the brand. Original
        as-printed value goes to payment_details.payee_merchant so the
        receipt audit trail is preserved.
      * Description, Remarks, and Payment Notes are composed from DIFFERENT
        signals so the Excel reviewer sees distinct content in each cell.
      * Payment-slip facts (card last 4, terminal ID, reference number,
        transaction number, card network, approval code, merchant ID) are
        regex-extracted from raw OCR text and used to enrich
        payment_details and the composed Payment Notes string.
    """
    ensure_staging_dirs()

    cf = record.core_fields
    ef = record.expense_fields
    pd = record.payment_details
    am = record.attachment_metadata

    processed_by = cf.processed_by or ""
    transaction_by = cf.transaction_by or processed_by
    settlement_date, settlement_time = _split_iso_datetime(pd.transaction_datetime or "")

    raw_text = record.raw_ocr_text or ""

    # OCR regex extractions — used to enrich the Pending JSON beyond what
    # the v2 schema captures today. All returns are "" when not found.
    card_last_4 = _extract_card_last_4(raw_text)
    terminal_id = _rx1(_TERMINAL_ID_RX, raw_text)
    merchant_id = _rx1(_MERCHANT_ID_RX, raw_text)
    reference_no = _rx1(_REFERENCE_NO_RX, raw_text)
    transaction_no = _rx1(_TRANSACTION_NO_RX, raw_text)
    approval_code = _rx1(_APPROVAL_CODE_RX, raw_text)
    card_type_ocr = _normalize_card_network(_rx1(_CARD_TYPE_RX, raw_text))

    # Prefer the OCR-extracted CARD TYPE since it is directly labeled on the
    # slip; fall back to v2 payment_details.card_network if regex misses.
    card_network_out = card_type_ocr or _normalize_card_network(pd.card_network or "")

    # Vendor brand cleaning. The original full string becomes the Payee.
    original_vendor = (cf.vendor or "").strip()
    vendor_brand, vendor_rule = _clean_vendor_brand(original_vendor)
    vendor_was_cleaned = bool(original_vendor) and vendor_brand != original_vendor

    payment_method = (cf.payment_method or "").strip()
    is_card = payment_method.lower() == "card"

    # Suppress wallet_provider when the OCR'd payment method is Card. The
    # model occasionally hallucinates a wallet name from extraneous text on
    # a card-payment slip (e.g. "maua" header noise on the Llallao receipt
    # was misread as "Maya"). Flag this in Remarks for reviewer visibility.
    wallet_name_out = "" if is_card else (pd.wallet_provider or "")
    wallet_was_suppressed = is_card and bool((pd.wallet_provider or "").strip())

    # ---- Description: short, clean "what was bought / paid for". --------
    if cf.description and cf.description.strip():
        description = cf.description.strip()
    elif ef.expense_line_item and ef.expense_line_item.strip():
        description = ef.expense_line_item.strip()
    elif payment_method and vendor_brand:
        description = f"{payment_method} purchase at {vendor_brand}"
    elif payment_method:
        description = f"{payment_method} purchase"
    elif vendor_brand:
        description = f"Purchase at {vendor_brand}"
    else:
        description = ""

    # ---- Remarks: AI review notes ONLY (uncertainty, missing fields,
    # heuristic disclosures). Never the same content as Description or
    # Payment Notes. Phase 2 (2026-05-19) — human-readable wording that
    # explains WHICH field is weak and WHY, not just "low confidence". --
    fc = record.review.field_confidence or {}

    def _human_conf(name: str) -> "float | None":
        try:
            v = fc.get(name)
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    high_conf_fields = [n for n in ("amount_php", "transaction_date", "vendor", "payment_method")
                        if (_human_conf(n) or 0) >= 0.85]
    weak_conf_fields = [n for n, v in fc.items() if isinstance(v, (int, float)) and 0 < v < 0.70]

    remarks_parts: list[str] = []

    # MEAE category — specific note explaining WHY the category is uncertain.
    if not (ef.meae_category and ef.meae_category.strip()):
        if high_conf_fields:
            shown = ", ".join(n.replace("_", " ") for n in high_conf_fields[:3])
            remarks_parts.append(
                f"AI note: {shown} were clear, but the MEAE category could not be picked "
                f"confidently. Please choose the right category before submitting."
            )
        else:
            remarks_parts.append(
                "AI note: The MEAE category could not be picked confidently from this "
                "receipt. Please choose the right category before submitting."
            )

    # Vendor — explain which normalisation rule fired (exact alias vs suffix).
    if vendor_was_cleaned:
        if vendor_rule == "exact_alias":
            remarks_parts.append(
                f"AI note: Vendor was matched to known brand '{vendor_brand}' from OCR text "
                f"'{original_vendor}'. Verify the brand is correct before submitting."
            )
        elif vendor_rule == "branch_pattern":
            remarks_parts.append(
                f"AI note: Vendor was simplified to '{vendor_brand}' by removing the branch "
                f"or location from '{original_vendor}'. Verify the brand is correct before submitting."
            )
        elif vendor_rule == "location_suffix":
            remarks_parts.append(
                f"AI note: Vendor was cleaned from '{original_vendor}' to '{vendor_brand}' "
                f"by removing a mall/location word. The full receipt name is kept in "
                f"Payment_Details > Payee / Merchant."
            )

    # Wallet mis-extraction — specific note.
    if wallet_was_suppressed:
        remarks_parts.append(
            f"AI note: '{pd.wallet_provider}' showed up as a wallet name, but the payment "
            f"method is Card, so the wallet name was cleared. If this was actually a wallet "
            f"payment, change the Payment Method on Expense_Form."
        )

    # Weak fields — list them by name instead of generic "low confidence".
    if weak_conf_fields:
        shown = ", ".join(n.replace("_", " ") for n in weak_conf_fields[:5])
        remarks_parts.append(
            f"AI note: These fields were uncertain — {shown}. Please double-check them."
        )

    if record.review.missing_required_fields:
        remarks_parts.append(
            "Missing required fields: " + ", ".join(record.review.missing_required_fields) + "."
        )
    for w in (record.review.warnings or []):
        w_s = (w or "").strip()
        if w_s and w_s not in remarks_parts:
            remarks_parts.append(w_s)
    rr = (record.review.review_reason or "").strip()
    if rr and rr not in " ".join(remarks_parts):
        remarks_parts.append(rr)
    remarks = " | ".join(remarks_parts)

    # ---- Payment Notes: payment-specific facts only, composed from OCR
    # regex extractions plus v2 payment_details signals. Never reviewer
    # notes; never the Description. --------------------------------------
    notes_parts: list[str] = []
    if is_card:
        if card_network_out and card_last_4:
            notes_parts.append(f"Card payment via {card_network_out} ending {card_last_4}.")
        elif card_network_out:
            notes_parts.append(f"Card payment via {card_network_out}.")
        elif card_last_4:
            notes_parts.append(f"Card payment ending {card_last_4}.")
        else:
            notes_parts.append("Card payment.")
    if terminal_id:
        notes_parts.append(f"Terminal ID {terminal_id}.")
    if merchant_id and merchant_id != terminal_id:
        notes_parts.append(f"Merchant ID {merchant_id}.")
    if reference_no:
        notes_parts.append(f"Reference No. {reference_no}.")
    elif transaction_no:
        notes_parts.append(f"Transaction No. {transaction_no}.")
    if approval_code:
        notes_parts.append(f"Approval Code {approval_code}.")
    payment_notes = " ".join(notes_parts)

    entry_form = {
        "invoice_no": cf.invoice_no or "",
        "transaction_date": cf.transaction_date or "",
        "meae_category": ef.meae_category or "",
        "item": ef.expense_line_item or "",
        "expense_line_item": ef.expense_line_item or "",
        "description": description,
        "vendor": vendor_brand,
        "transaction_by": transaction_by,
        "quantity_duration": ef.quantity_duration or "",
        "quantity": ef.quantity_duration or "",
        "amount_php": cf.amount_php or "",
        "amount_eur": cf.amount_eur or "",
        "exchange_rate": cf.exchange_rate or "",
        "funding_source": cf.funding_source or "MEAE",
        "payment_method": cf.payment_method or "",
        "entered_by": processed_by,
        "attachment_file": am.original_file_name or "",
        "attachment_path": am.attachment_path or "",
        "notes": remarks,
        "remarks": remarks,
    }

    payment_block = {
        "method": cf.payment_method or "",
        "rail_type": pd.payment_rail or "",
        "source_institution": pd.bank_from or "",
        "source_account_last4": card_last_4,
        "card_last_4": card_last_4,
        "destination_institution": pd.bank_to or "",
        "destination_account_wallet": pd.account_to or "",
        "destination_account": pd.account_to or "",
        "payee_merchant": original_vendor,
        "payee": original_vendor,
        "payment_reference_id": reference_no or pd.transaction_reference or "",
        "trace_id": reference_no or pd.transaction_reference or "",
        "settlement_date": settlement_date,
        "settlement_time": settlement_time,
        "service_fee": "0",
        "card_network": card_network_out or "",
        "wallet_name": wallet_name_out,
        "gateway_processor": pd.gateway_provider or "",
        "payment_notes": payment_notes,
    }

    confidence_scores = {k: float(v) for k, v in (record.review.field_confidence or {}).items()}

    payload = {
        "source_file_path": am.attachment_path or record.source_path or "",
        "document_id": record.document_id,
        "schema_version_source": record.schema_version,
        "entry_form": entry_form,
        "payment_details": payment_block,
        "confidence_scores": confidence_scores,
    }

    out_path = STAGING_PENDING_DIR / f"{record.document_id}.json"
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return out_path


def write_raw_text(record: ExtractionRecord, raw_text: str) -> Path:
    ensure_staging_dirs()
    out_path = STAGING_RAW_TEXT_DIR / f"{record.document_id}.txt"
    out_path.write_text(raw_text or "", encoding="utf-8")
    record.attachment_metadata.extracted_text_path = str(out_path.resolve())
    return out_path


def write_aggregate_json(records: Iterable[ExtractionRecord]) -> Path:
    ensure_staging_dirs()
    payload = {
        "schema_version": "ai_extraction_v2",
        "written_at": _now_iso(),
        "record_count": 0,
        "records": [],
    }
    for record in records:
        payload["records"].append(record.model_dump(mode="json"))
    payload["record_count"] = len(payload["records"])
    EXTRACTION_RESULTS_JSON.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return EXTRACTION_RESULTS_JSON


def write_review_ready_csv(records: Iterable[ExtractionRecord]) -> Path:
    ensure_staging_dirs()
    with EXTRACTION_RESULTS_CSV.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for record in records:
            writer.writerow(record.to_flat_dict())
    return EXTRACTION_RESULTS_CSV


def write_review_required(records: List[ExtractionRecord]) -> Path:
    ensure_staging_dirs()
    flagged = [
        r.model_dump(mode="json")
        for r in records
        if r.review.needs_manual_review
    ]
    payload = {
        "schema_version": "ai_extraction_v2",
        "written_at": _now_iso(),
        "review_required_count": len(flagged),
        "records": flagged,
    }
    REVIEW_REQUIRED_JSON.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return REVIEW_REQUIRED_JSON


def append_log(line: str) -> None:
    ensure_staging_dirs()
    PROCESSING_LOG.parent.mkdir(parents=True, exist_ok=True)
    timestamp = _now_iso()
    with PROCESSING_LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"[{timestamp}] {line}\n")


def reset_log() -> None:
    ensure_staging_dirs()
    if PROCESSING_LOG.exists():
        PROCESSING_LOG.unlink()
    PROCESSING_LOG.write_text("", encoding="utf-8")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
