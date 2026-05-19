"""Heuristic document classifier.

Operates on extracted OCR text (or fallback file metadata + filename) and
returns a DocumentClassification block. Conservative by design - if nothing
matches strongly, it returns ``unknown`` and routes to Review_Required.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List, Tuple

from services.schema_v2 import DocumentClassification

EXPENSE_KEYWORDS = (
    "official receipt", "or no", "or no.",
    "sales invoice", "si no", "si no.",
    "cash invoice", "billing statement", "acknowledgement receipt",
    "collection receipt", "receipt", "invoice", "vendor",
    "vatable sales", "vat amount", "zero-rated sales", "vat-exempt",
    "tin", "vat", "non-vat", "purchase", "paid to", "amount due",
    "amount paid", "subtotal", "grand total", "total amount",
    "senior", "pwd discount",
)

FUNDING_KEYWORDS = (
    "donation", "grant", "funds received", "funding received",
    "transfer received", "deposit received", "contribution",
    "remittance received", "allocation", "incoming funds", "donor",
    "fund release", "budget release", "fund disbursement to",
    "received from", "received by",
)

PROOF_OF_PAYMENT_KEYWORDS = (
    "successful transfer", "transfer successful", "sent to", "from account",
    "to account", "transaction id", "trace number", "trace no",
    "confirmation number", "reference number", "ref no", "ref:",
    "transferred amount", "amount transferred",
)

CARD_KEYWORDS = (
    "visa", "mastercard", "jcb", "american express", "diners club",
    "card payment", "card last 4", "auth code", "approval code",
    "merchant copy", "cardholder",
)

WALLET_KEYWORDS = (
    "gcash", "maya", "grabpay", "shopeepay", "coins.ph", "palawanpay",
    "lazada wallet", "starpay", "toktokwallet", "wallet",
    "mobile money", "e-wallet",
)

GATEWAY_KEYWORDS = (
    "dragonpay", "paymongo", "paypal", "wise", "stripe", "bayad center",
    "paynamics", "coda payments", "razer merchant", "global payments",
)

BANK_TRANSFER_KEYWORDS = (
    "instapay", "pesonet", "qr ph", "bank transfer", "internal transfer",
    "fund transfer", "wire transfer",
)


@dataclass
class ClassificationEvidence:
    matched: List[str]
    score: float


def _scan(text: str, vocab: Iterable[str]) -> ClassificationEvidence:
    if not text:
        return ClassificationEvidence(matched=[], score=0.0)
    lower = text.lower()
    hits: List[str] = []
    for term in vocab:
        if term and term in lower:
            hits.append(term)
    score = min(1.0, 0.4 + 0.1 * len(hits)) if hits else 0.0
    return ClassificationEvidence(matched=hits, score=score)


def classify(text: str, filename: str = "") -> DocumentClassification:
    """Classify a single document. Returns a populated DocumentClassification."""
    blob = (text or "") + "\n" + (filename or "")

    expense = _scan(blob, EXPENSE_KEYWORDS)
    funding = _scan(blob, FUNDING_KEYWORDS)
    proof = _scan(blob, PROOF_OF_PAYMENT_KEYWORDS)
    card = _scan(blob, CARD_KEYWORDS)
    wallet = _scan(blob, WALLET_KEYWORDS)
    gateway = _scan(blob, GATEWAY_KEYWORDS)
    bank = _scan(blob, BANK_TRANSFER_KEYWORDS)

    # Priority ladder. Funding-first when funding terms dominate; otherwise
    # the document is treated as expense-side and the payment-method
    # subclassifiers decide whether it routes to Payment_Details too.
    if funding.score > 0 and funding.score >= max(expense.score, 0.5):
        return DocumentClassification(
            document_type="funding_receipt",
            confidence=round(min(0.92, funding.score), 3),
            reason=(
                "Funding-related terms dominate: "
                + ", ".join(funding.matched[:5])
                + "."
            ),
            suggested_target_sheet="Funding",
        )

    # Card / wallet / gateway signals push toward Payment_Details rather
    # than the bare expense form because those fields belong to the
    # payment-detail layer.
    if card.score >= 0.5:
        return DocumentClassification(
            document_type="card_payment",
            confidence=round(min(0.92, card.score), 3),
            reason="Card transaction signals: " + ", ".join(card.matched[:5]) + ".",
            suggested_target_sheet="Payment_Details",
        )
    if wallet.score >= 0.5:
        return DocumentClassification(
            document_type="wallet_payment",
            confidence=round(min(0.92, wallet.score), 3),
            reason="E-wallet signals: " + ", ".join(wallet.matched[:5]) + ".",
            suggested_target_sheet="Payment_Details",
        )
    if gateway.score >= 0.5:
        return DocumentClassification(
            document_type="gateway_payment",
            confidence=round(min(0.92, gateway.score), 3),
            reason="Gateway/processor signals: " + ", ".join(gateway.matched[:5]) + ".",
            suggested_target_sheet="Payment_Details",
        )
    if bank.score >= 0.5:
        return DocumentClassification(
            document_type="bank_transfer",
            confidence=round(min(0.92, bank.score), 3),
            reason="Bank transfer signals: " + ", ".join(bank.matched[:5]) + ".",
            suggested_target_sheet="Payment_Details",
        )

    if proof.score >= 0.5:
        return DocumentClassification(
            document_type="proof_of_payment",
            confidence=round(min(0.9, proof.score), 3),
            reason="Proof-of-payment markers: " + ", ".join(proof.matched[:5]) + ".",
            suggested_target_sheet="Payment_Details",
        )

    if expense.score >= 0.5:
        # Distinguish receipt vs invoice if either label literally appears.
        kind = "expense_invoice" if "invoice" in (text or "").lower() else "expense_receipt"
        return DocumentClassification(
            document_type=kind,
            confidence=round(min(0.9, expense.score), 3),
            reason="Expense markers: " + ", ".join(expense.matched[:5]) + ".",
            suggested_target_sheet="Expense_Form",
        )

    return DocumentClassification(
        document_type="unknown",
        confidence=0.0,
        reason=(
            "No strong markers found in OCR text or filename. Manual review required."
        ),
        suggested_target_sheet="Review_Required",
    )
