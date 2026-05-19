"""Date / amount / currency / numeric parsers.

All parsers are non-destructive: they return ``("", warning)`` on failure
instead of raising, and they never invent values. The caller decides
whether to flag review.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import List, Optional, Tuple

PHP_TOKENS = (
    re.compile(r"₱"),                      # ₱
    re.compile(r"\bphp\b", re.IGNORECASE),
    re.compile(r"\bpesos?\b", re.IGNORECASE),
)
EUR_TOKENS = (
    re.compile(r"€"),                      # €
    re.compile(r"\beur\b", re.IGNORECASE),
    re.compile(r"\beuros?\b", re.IGNORECASE),
)

# "Total amount" / "Grand total" / "Amount paid" wins over Subtotal/VAT.
TOTAL_PRIORITY_LABELS = (
    "grand total",
    "amount paid",
    "total amount",
    "amount due",
    "amount received",
    "received amount",
    "transfer amount",
    "net amount",
    "balance due",
    "paid amount",
    "total",
)
SUBTOTAL_LABELS = ("subtotal", "vat", "tax", "vatable sales", "vat amount")

# Number with thousands separator and decimals: 1,234.56 / 1.234,56 / 1234
_NUMBER_RE = re.compile(r"(?<![\d,\.])((?:\d{1,3}(?:[,\.  ]\d{3})+|\d+)(?:[\.,]\d{1,4})?)(?![\d,\.])")

_DATE_PATTERNS: List[Tuple[str, str]] = [
    (r"^\d{4}-\d{2}-\d{2}$", "%Y-%m-%d"),
    (r"^\d{4}/\d{2}/\d{2}$", "%Y/%m/%d"),
    (r"^\d{1,2}/\d{1,2}/\d{4}$", "%m/%d/%Y"),
    (r"^\d{1,2}/\d{1,2}/\d{4}$", "%d/%m/%Y"),
    (r"^\d{1,2}-\d{1,2}-\d{4}$", "%m-%d-%Y"),
    (r"^\d{1,2}-\d{1,2}-\d{4}$", "%d-%m-%Y"),
]

_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
    "jan", "feb", "mar", "apr", "may", "jun",
    "jul", "aug", "sep", "sept", "oct", "nov", "dec",
)


def parse_amount_text(raw: str) -> Tuple[Optional[float], List[str]]:
    """Best-effort numeric parse. Returns (value, warnings)."""
    warnings: List[str] = []
    if raw is None:
        return None, warnings
    text = str(raw).strip()
    if not text:
        return None, warnings

    cleaned = re.sub(r"[₠-⃏]", "", text)
    cleaned = re.sub(r"[A-Za-z]+", "", cleaned).strip()
    cleaned = cleaned.replace(" ", "").replace(" ", "")

    if cleaned.count(",") and cleaned.count("."):
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif cleaned.count(",") >= 1 and cleaned.count(".") == 0:
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", cleaned):
            cleaned = cleaned.replace(",", "")
        else:
            cleaned = cleaned.replace(",", ".")

    try:
        return float(cleaned), warnings
    except ValueError:
        warnings.append(f"Could not parse amount from '{raw}'.")
        return None, warnings


def detect_currency(text: str) -> Tuple[bool, bool]:
    """Returns (has_php, has_eur)."""
    if not text:
        return False, False
    has_php = any(p.search(text) for p in PHP_TOKENS)
    has_eur = any(p.search(text) for p in EUR_TOKENS)
    return has_php, has_eur


def find_priority_amount(text: str) -> Tuple[Optional[float], Optional[str], List[str]]:
    """Find the most likely 'final' amount. Returns (value, raw_text, warnings)."""
    warnings: List[str] = []
    if not text:
        return None, None, warnings
    lower = text.lower()
    for label in TOTAL_PRIORITY_LABELS:
        idx = lower.find(label)
        if idx == -1:
            continue
        window = text[idx: idx + len(label) + 80]
        m = _NUMBER_RE.search(window[len(label):]) or _NUMBER_RE.search(window)
        if m:
            raw_num = m.group(1)
            value, w = parse_amount_text(raw_num)
            warnings.extend(w)
            if value is not None:
                return value, raw_num, warnings
    m = _NUMBER_RE.search(text)
    if m:
        raw_num = m.group(1)
        value, w = parse_amount_text(raw_num)
        warnings.extend(w)
        if value is not None:
            warnings.append("No 'total' label found; used first numeric token as fallback.")
            return value, raw_num, warnings
    return None, None, warnings


def normalize_amount_for_excel(value: Optional[float]) -> str:
    """Plain-decimal string with up to 2 fraction digits, no thousands sep."""
    if value is None:
        return ""
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value))}"
    return f"{value:.2f}"


def parse_flexible_date(raw: str) -> Tuple[Optional[str], List[str]]:
    """Returns (YYYY-MM-DD, warnings). Empty string when unparseable."""
    warnings: List[str] = []
    if raw is None:
        return None, warnings
    text = str(raw).strip()
    if not text:
        return None, warnings

    for pattern, fmt in _DATE_PATTERNS:
        if re.match(pattern, text):
            try:
                dt = datetime.strptime(text, fmt)
                return dt.strftime("%Y-%m-%d"), warnings
            except ValueError:
                continue

    lowered = text.lower()
    for month_name in _MONTH_NAMES:
        if month_name in lowered:
            for fmt in ("%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y",
                        "%d %B %Y", "%d %b %Y"):
                try:
                    dt = datetime.strptime(text, fmt)
                    return dt.strftime("%Y-%m-%d"), warnings
                except ValueError:
                    pass

    if re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{4}$", text):
        warnings.append(f"Ambiguous date '{text}' (could be MM/DD or DD/MM).")
    else:
        warnings.append(f"Unrecognized date format '{text}'.")
    return None, warnings


def safe_filename_part(value: str, fallback: str = "Unknown") -> str:
    if not value:
        return fallback
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("_")
    return cleaned[:40] or fallback
