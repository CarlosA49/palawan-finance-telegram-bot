"""Centralized configuration for the AI receipt backend.

All folder paths and workbook list values live here so the backend can be
re-pointed (CI, OneDrive, another laptop) by editing one file or by
overriding via environment variables / .env.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Tuple

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Backend + AI tree roots
# ---------------------------------------------------------------------------
BACKEND_ROOT = Path(__file__).resolve().parent  # canonical repo root


def _resolve_ai_root() -> Path:
    """Resolve the AI tree root.

    Canonical Telegram bot repo: there is no sibling Receipts_Attachments/
    + AI_Staging/ tree, so AI_ROOT defaults to BACKEND_ROOT (the repo root)
    and the staging tree lives directly under the repo. The AI_ROOT
    environment variable still overrides for users who want to point at
    OneDrive or a shared finance folder.
    """
    env_override = os.getenv("AI_ROOT")
    if env_override:
        candidate = Path(env_override).expanduser().resolve()
        if candidate.exists():
            return candidate
    return BACKEND_ROOT


AI_ROOT: Path = _resolve_ai_root()

RECEIPTS_ATTACHMENTS_DIR: Path = Path(os.getenv("RECEIPTS_ATTACHMENTS_DIR", AI_ROOT / "Receipts_Attachments"))
AI_STAGING_DIR: Path = Path(os.getenv("AI_STAGING_DIR", AI_ROOT / "AI_Staging"))

STAGING_PENDING_DIR: Path = AI_STAGING_DIR / "Pending"
STAGING_REVIEW_DIR: Path = AI_STAGING_DIR / "Review"
STAGING_ERROR_DIR: Path = AI_STAGING_DIR / "Error"
STAGING_ARCHIVE_DIR: Path = AI_STAGING_DIR / "Archive"
STAGING_RAW_TEXT_DIR: Path = AI_STAGING_DIR / "raw_text"
STAGING_JSON_DIR: Path = AI_STAGING_DIR / "json"
STAGING_BACKUPS_DIR: Path = AI_STAGING_DIR / "backups"

EXTRACTION_RESULTS_JSON: Path = AI_STAGING_DIR / "extraction_results.json"
EXTRACTION_RESULTS_CSV: Path = AI_STAGING_DIR / "extraction_results.csv"
REVIEW_REQUIRED_JSON: Path = AI_STAGING_DIR / "review_required.json"
PROCESSING_LOG: Path = AI_STAGING_DIR / "processing_log.txt"

# ---------------------------------------------------------------------------
# Backward-compat: old code paths still reference these names. Re-pointed at
# the new staging tree so legacy callers do not write outside AI_Staging.
# ---------------------------------------------------------------------------
PENDING_OUTPUT_DIR: Path = STAGING_PENDING_DIR

# ---------------------------------------------------------------------------
# OpenAI / Telegram
# ---------------------------------------------------------------------------
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

DEFAULT_ENTERED_BY = os.getenv("DEFAULT_ENTERED_BY", "Eric Robles")
DEFAULT_TELEGRAM_USER_ID = os.getenv("DEFAULT_TELEGRAM_USER_ID", "987654321")

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
AUTHORIZED_TELEGRAM_USERS_RAW = os.getenv("AUTHORIZED_TELEGRAM_USERS", "").strip()
TELEGRAM_DOWNLOAD_DIR = Path(os.getenv("TELEGRAM_DOWNLOAD_DIR", BACKEND_ROOT / "input" / "telegram"))


def parse_authorized_telegram_users(raw: str | None = None) -> Dict[str, str]:
    raw_value = (raw if raw is not None else AUTHORIZED_TELEGRAM_USERS_RAW).strip()
    users: Dict[str, str] = {}
    if not raw_value:
        return users
    for item in raw_value.split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        user_id, entered_by = item.split(":", 1)
        user_id = user_id.strip()
        entered_by = entered_by.strip()
        if user_id and entered_by:
            users[user_id] = entered_by
    return users


# ---------------------------------------------------------------------------
# Supported file types
# ---------------------------------------------------------------------------
SUPPORTED_IMAGE_EXTS: Tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")
SUPPORTED_PDF_EXTS: Tuple[str, ...] = (".pdf",)
SUPPORTED_EXTS: Tuple[str, ...] = SUPPORTED_IMAGE_EXTS + SUPPORTED_PDF_EXTS

# ---------------------------------------------------------------------------
# Workbook target sheet names (must match the live Excel workbook).
# Source: VBA_Standard_Modules/Module1.bas, post-2026-05-08 layout.
# ---------------------------------------------------------------------------
WORKBOOK_SHEETS = {
    "expense_form": "Expense_Form",
    "funding": "Funding",
    "payment_details": "Payment_Details",
    "data_transactions": "Data_Transactions",
    "data_funding": "Data_Funding",
    "dashboard": "Dashboard",
    "calendar_picker": "Calendar_Picker",
    "ref_lists": "Ref_Lists",
}

# ---------------------------------------------------------------------------
# Workbook list values. Mirror Module1.bas BuildListReference output so AI
# normalizers produce values the Excel data-validation layer accepts.
# Update these when the workbook lists change.
# ---------------------------------------------------------------------------
PAYMENT_METHOD_LIST: List[str] = [
    "Cash",
    "Bank Transfer",
    "Card",
    "Mobile Wallet",
    "Reimbursement",
    "Advance",
]

PAYMENT_RAIL_LIST: List[str] = [
    "Cash Payment",
    "Internal Bank Transfer",
    "InstaPay",
    "PESONet",
    "QR Ph",
    "Card POS",
    "Online Card Payment",
    "Payment Gateway",
    "Manual Reimbursement",
]

CARD_NETWORK_LIST: List[str] = [
    "Visa",
    "Mastercard",
    "JCB",
    "American Express",
    "Diners Club",
    "Other Card Network",
]

WALLET_LIST: List[str] = [
    "GCash",
    "Maya Wallet",
    "GrabPay",
    "ShopeePay",
    "Coins.ph",
    "PalawanPay",
    "Lazada Wallet",
    "StarPay",
    "Toktokwallet",
    "Other Wallet",
    "Not Applicable",
]

GATEWAY_LIST: List[str] = [
    "Dragonpay",
    "PayMongo",
    "Maya Business",
    "GCash Merchant",
    "Global Payments",
    "Bayad Center",
    "Paynamics",
    "Coda Payments",
    "Razer Merchant Services",
    "Other Gateway",
    "Not Applicable",
]

BANK_LIST: List[str] = [
    "BDO", "BPI", "Metrobank", "Landbank", "Security Bank", "UnionBank", "RCBC",
    "PNB", "China Bank", "EastWest Bank", "AUB", "Maybank", "DBP", "PSBank",
    "CIMB", "Maya Bank", "GoTyme Bank", "Tonik Bank", "UnionDigital Bank",
    "UNO Digital Bank", "OwnBank", "SeaBank", "Other Bank",
]

# Tail two are bare prefixes that trigger the workbook's custom-name popup.
FUNDING_SOURCE_LIST: List[str] = [
    "Frais MEAE | MEAE Funding",
    "Ambassade de France | French Embassy Funding",
    "Campus France | Campus France",
    "CEPAM | CEPAM",
    "DIADE | DIADE",
    "HNHP | HNHP",
    "Erasmus+ | Erasmus+",
    "UISPP | UISPP",
    "Salatiga | Salatiga",
    "National Museum of the Philippines | National Museum of the Philippines",
    "Palawan State University | Palawan State University",
    "University of the Philippines | University of the Philippines",
    "Private Patronage",
    "Other Source",
]

MEAE_CATEGORY_DISPLAY_LIST: List[str] = [
    "Frais de voyages | Travel Expenses",
    "Frais de séjour | Living / Accommodation Expenses",
    "Frais de personnel | Personnel Costs",
    "Dépenses administratives | Administrative Expenses",
    "Dépenses logistiques | Logistics Expenses",
    "Dépenses scientifiques / techniques | Scientific / Technical Expenses",
    "Gestion de site | Site Management",
    "Autres charges éventuelles | Other / Miscellaneous Expenses",
]

RECORD_STATUS_ALL_LIST: List[str] = [
    "Draft", "Pending", "Approved", "Posted", "Liquidated", "Rejected",
    "Cancelled", "Void",
]

ENTERED_BY_LIST: List[str] = [
    "Hermine Xhauflair",
    "Eric Robles",
    "Francisco Nola Claravall",
]

# ---------------------------------------------------------------------------
# Required-field policy for review flagging.
# ---------------------------------------------------------------------------
REQUIRED_FIELDS_BY_TARGET: Dict[str, List[str]] = {
    "Expense_Form": [
        "transaction_date",
        "amount_any",  # PHP or EUR
        "vendor_or_description",
        "payment_method",
        "attachment_path",
    ],
    "Funding": [
        "funding_date",
        "funding_source",
        "amount_any",
        "attachment_path",
    ],
    "Payment_Details": [
        "payment_method_or_rail",
        "transaction_reference",
        "transaction_datetime",
    ],
}

LOW_CONFIDENCE_THRESHOLD: float = float(os.getenv("LOW_CONFIDENCE_THRESHOLD", "0.85"))


__all__ = [
    "AI_ROOT",
    "BACKEND_ROOT",
    "RECEIPTS_ATTACHMENTS_DIR",
    "AI_STAGING_DIR",
    "STAGING_PENDING_DIR",
    "STAGING_REVIEW_DIR",
    "STAGING_ERROR_DIR",
    "STAGING_ARCHIVE_DIR",
    "STAGING_RAW_TEXT_DIR",
    "STAGING_JSON_DIR",
    "STAGING_BACKUPS_DIR",
    "EXTRACTION_RESULTS_JSON",
    "EXTRACTION_RESULTS_CSV",
    "REVIEW_REQUIRED_JSON",
    "PROCESSING_LOG",
    "PENDING_OUTPUT_DIR",
    "OPENAI_MODEL",
    "OPENAI_API_KEY",
    "DEFAULT_ENTERED_BY",
    "DEFAULT_TELEGRAM_USER_ID",
    "TELEGRAM_BOT_TOKEN",
    "AUTHORIZED_TELEGRAM_USERS_RAW",
    "TELEGRAM_DOWNLOAD_DIR",
    "parse_authorized_telegram_users",
    "SUPPORTED_IMAGE_EXTS",
    "SUPPORTED_PDF_EXTS",
    "SUPPORTED_EXTS",
    "WORKBOOK_SHEETS",
    "PAYMENT_METHOD_LIST",
    "PAYMENT_RAIL_LIST",
    "CARD_NETWORK_LIST",
    "WALLET_LIST",
    "GATEWAY_LIST",
    "BANK_LIST",
    "FUNDING_SOURCE_LIST",
    "MEAE_CATEGORY_DISPLAY_LIST",
    "RECORD_STATUS_ALL_LIST",
    "ENTERED_BY_LIST",
    "REQUIRED_FIELDS_BY_TARGET",
    "LOW_CONFIDENCE_THRESHOLD",
]
