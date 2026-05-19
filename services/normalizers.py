"""Map free-text values onto the workbook's canonical lists.

These normalizers never invent a list entry. If no acceptable match is
found, they return the original (trimmed) string and the caller flags a
review warning - the workbook's data validation will reject silently
otherwise.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import List, Optional, Tuple

from config import (
    CARD_NETWORK_LIST,
    FUNDING_SOURCE_LIST,
    GATEWAY_LIST,
    MEAE_CATEGORY_DISPLAY_LIST,
    PAYMENT_METHOD_LIST,
    PAYMENT_RAIL_LIST,
    WALLET_LIST,
)


def _best_match(value: str, candidates: List[str], cutoff: float = 0.78) -> Optional[str]:
    if not value:
        return None
    target = value.strip().lower()
    best: Tuple[float, Optional[str]] = (0.0, None)
    for cand in candidates:
        ratio = SequenceMatcher(None, target, cand.lower()).ratio()
        if cand.lower() in target or target in cand.lower():
            ratio = max(ratio, 0.9)
        if ratio > best[0]:
            best = (ratio, cand)
    if best[0] >= cutoff:
        return best[1]
    return None


def normalize_payment_method(raw: str) -> Tuple[str, bool]:
    """Returns (canonical_or_raw, exact_match_found)."""
    if not raw:
        return "", False
    cleaned = raw.strip()
    lower = cleaned.lower()

    keyword_map = {
        "cash": "Cash",
        "bank transfer": "Bank Transfer",
        "instapay": "Bank Transfer",
        "pesonet": "Bank Transfer",
        "wire": "Bank Transfer",
        "card": "Card",
        "credit card": "Card",
        "debit card": "Card",
        "visa": "Card",
        "mastercard": "Card",
        "wallet": "Mobile Wallet",
        "gcash": "Mobile Wallet",
        "maya": "Mobile Wallet",
        "grabpay": "Mobile Wallet",
        "reimburse": "Reimbursement",
        "advance": "Advance",
    }
    for k, canonical in keyword_map.items():
        if k in lower:
            return canonical, True

    match = _best_match(cleaned, PAYMENT_METHOD_LIST, cutoff=0.85)
    if match:
        return match, True
    return cleaned, False


def normalize_payment_rail(raw: str) -> Tuple[str, bool]:
    if not raw:
        return "", False
    cleaned = raw.strip()
    match = _best_match(cleaned, PAYMENT_RAIL_LIST)
    if match:
        return match, True
    lower = cleaned.lower()
    if "instapay" in lower:
        return "InstaPay", True
    if "pesonet" in lower:
        return "PESONet", True
    if "qr" in lower and "ph" in lower:
        return "QR Ph", True
    if "online" in lower and "card" in lower:
        return "Online Card Payment", True
    if "card" in lower and "pos" in lower:
        return "Card POS", True
    if "cash" in lower:
        return "Cash Payment", True
    if "gateway" in lower:
        return "Payment Gateway", True
    if "reimburse" in lower:
        return "Manual Reimbursement", True
    return cleaned, False


def normalize_card_network(raw: str) -> Tuple[str, bool]:
    if not raw:
        return "", False
    cleaned = raw.strip()
    match = _best_match(cleaned, CARD_NETWORK_LIST)
    if match:
        return match, True
    return cleaned, False


def normalize_wallet_provider(raw: str) -> Tuple[str, bool]:
    if not raw:
        return "", False
    cleaned = raw.strip()
    match = _best_match(cleaned, WALLET_LIST)
    if match:
        return match, True
    return cleaned, False


def normalize_gateway_provider(raw: str) -> Tuple[str, bool]:
    if not raw:
        return "", False
    cleaned = raw.strip()
    match = _best_match(cleaned, GATEWAY_LIST)
    if match:
        return match, True
    return cleaned, False


def normalize_funding_source(raw: str) -> Tuple[str, bool]:
    """Map detected funding source onto the workbook list. Never silently
    invents a new entry."""
    if not raw:
        return "", False
    cleaned = raw.strip()
    match = _best_match(cleaned, FUNDING_SOURCE_LIST, cutoff=0.7)
    if match:
        return match, True
    return cleaned, False


# MEAE category suggestion. Returns (suggestion_or_blank, confidence_0_1).
# Phase 2 (2026-05-19) — expanded keyword sets to cover common Philippine
# vendors and receipt vocabulary. All categories still map to one of the
# 8 canonical strings; nothing new is introduced.
MEAE_KEYWORD_TO_CATEGORY = {
    "Frais de voyages | Travel Expenses": (
        # Air travel
        "flight", "airline", "airport", "ticket", "boarding", "baggage",
        "philippine airlines", "cebu pacific", "airasia", "pal flight",
        "tigerair", "skyjet",
        # Long-distance ground / sea
        "intercity", "bus", "ferry", "boat fare", "shipping line",
        "ocean jet", "supercat", "weesam", "2go", "transport hub",
        # Travel insurance is travel
        "travel insurance",
    ),
    "Frais de séjour | Living / Accommodation Expenses": (
        # Lodging
        "hotel", "lodging", "accommodation", "homestay", "guesthouse",
        "inn", "resort", "hostel", "airbnb", "booking.com", "agoda",
        # Meals (per CLAUDE.md "Food, hotel, lodging, daily subsistence")
        "meal", "food", "restaurant", "lunch", "dinner", "breakfast",
        "merienda", "snack", "drink", "coffee", "cafe", "fast food",
        "yogurt", "ice cream",
        # Common PH food brands
        "jollibee", "mcdonald", "mcdo", "kfc", "chowking", "greenwich",
        "mang inasal", "starbucks", "coffee bean", "llallao", "llaollao",
        # Food delivery
        "grabfood", "foodpanda",
        # Subsistence groceries
        "groceries", "grocery", "supermarket",
        "sm supermarket", "robinsons supermarket", "puregold", "savemore",
        "7-eleven", "ministop",
    ),
    "Frais de personnel | Personnel Costs": (
        "salary", "wage", "stipend", "honorarium", "labor", "worker",
        "assistant", "cook", "technician", "field assistant", "porter",
        "guide fee",
    ),
    "Dépenses administratives | Administrative Expenses": (
        # Compliance / paperwork
        "insurance", "visa", "permit", "paperwork", "notary", "license",
        "documentary stamp", "bir", "barangay clearance", "nbi clearance",
        # Stationery / office supplies
        "stationery", "office supplies", "bond paper", "ink", "toner",
        "national bookstore",
        # Communications (internet, SIM, load, plan)
        "internet", "wifi", "sim", "sim card", "load", "prepaid load",
        "data plan", "globe", "smart", "pldt", "converge",
    ),
    "Dépenses logistiques | Logistics Expenses": (
        # Fuel
        "fuel", "diesel", "gas", "petrol", "shell", "petron", "caltex",
        "phoenix petroleum",
        # Vehicle rental / freight / storage
        "freight", "shipping", "courier", "lalamove", "jrs express",
        "lbc", "j&t", "storage", "warehouse",
        "vehicle rental", "car rental", "motor rental",
        # Land transport short-distance
        "boat", "tricycle", "habal habal", "habal-habal",
        "jeepney", "taxi", "grab ride", "grab car", "angkas",
        "joyride", "uv express", "van rental",
    ),
    "Dépenses scientifiques / techniques | Scientific / Technical Expenses": (
        "lab", "laboratory", "analysis", "sample", "research", "equipment",
        "instrument", "scientific", "field equipment", "field supply",
        "field supplies", "tools", "materials",
        "tape measure", "compass", "gps unit", "soil test",
    ),
    "Gestion de site | Site Management": (
        "site", "premises", "security", "maintenance", "fence",
        "site fee", "fieldwork", "field work", "field permit",
        "museum entry", "museum fee", "site visit", "site clearance",
        "caretaker",
    ),
    "Autres charges éventuelles | Other / Miscellaneous Expenses": (
        "bank charge", "service fee", "miscellaneous", "medical",
        "medicine", "drugstore", "pharmacy", "mercury drug", "watsons",
        "first aid",
        "tip", "gratuity",
        "unexpected", "contingency",
    ),
}


def suggest_meae_category(text: str) -> Tuple[str, float]:
    if not text:
        return "", 0.0
    lower = text.lower()
    best_cat = ""
    best_score = 0.0
    for category, keywords in MEAE_KEYWORD_TO_CATEGORY.items():
        hits = sum(1 for kw in keywords if kw in lower)
        if hits == 0:
            continue
        score = min(0.9, 0.4 + 0.15 * hits)
        if score > best_score:
            best_score = score
            best_cat = category
    if best_score < 0.55:
        return "", round(best_score, 3)
    if best_cat in MEAE_CATEGORY_DISPLAY_LIST:
        return best_cat, round(best_score, 3)
    return "", 0.0
