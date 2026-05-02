from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class EntryForm(BaseModel):
    transaction_date: Optional[str] = Field(default=None, description="YYYY-MM-DD")
    meae_category: Optional[str] = None
    sub_category: Optional[str] = None
    description: Optional[str] = None
    beneficiary: Optional[str] = None
    quantity_duration: Optional[str] = None
    vendor: Optional[str] = None
    local_amount: Optional[float] = None
    currency_code: Optional[str] = None
    exchange_rate: Optional[float] = None
    funding_source: Optional[str] = "MEAE"
    payment_method: Optional[str] = None
    receipt_reference: Optional[str] = None
    notes: Optional[str] = None
    entered_by: Optional[str] = None
    attachment_file: Optional[str] = None
    attachment_type: Optional[str] = None
    attachment_status: Optional[str] = "AI Imported - Needs Review"
    attachment_path: Optional[str] = None


class PaymentDetails(BaseModel):
    method: Optional[str] = None
    rail_type: Optional[str] = None
    source_institution: Optional[str] = None
    source_account_card_last4: Optional[str] = None
    destination_institution: Optional[str] = None
    destination_account_wallet: Optional[str] = None
    payee: Optional[str] = None
    trace_id: Optional[str] = None
    settlement_date: Optional[str] = None
    settlement_time: Optional[str] = None
    service_fee: Optional[float] = 0
    card_network: Optional[str] = None
    wallet_name: Optional[str] = None
    gateway_processor: Optional[str] = None
    payment_status: Optional[str] = "AI Imported - Needs Review"
    payment_notes: Optional[str] = None


class ConfidenceScores(BaseModel):
    transaction_date: float = 0
    meae_category: float = 0
    sub_category: float = 0
    description: float = 0
    beneficiary: float = 0
    quantity_duration: float = 0
    vendor: float = 0
    local_amount: float = 0
    currency_code: float = 0
    exchange_rate: float = 1
    funding_source: float = 1
    payment_method: float = 0
    receipt_reference: float = 0
    notes: float = 1
    method: float = 0
    rail_type: float = 0
    source_institution: float = 0
    source_account_card_last4: float = 0
    destination_institution: float = 0
    destination_account_wallet: float = 0
    payee: float = 0
    trace_id: float = 0
    settlement_date: float = 0
    settlement_time: float = 0
    service_fee: float = 0
    card_network: float = 0
    wallet_name: float = 0
    gateway_processor: float = 0


class Metadata(BaseModel):
    source_file: str
    source_file_hash_sha256: str
    generated_at: str
    telegram_user_id: Optional[str] = None
    telegram_username: Optional[str] = None
    entered_by_source: str = "local_mvp_default"
    extraction_model: str
    needs_review: bool = True


class ExtractionResult(BaseModel):
    metadata: Metadata
    entry_form: EntryForm
    payment_details: PaymentDetails
    confidence_scores: ConfidenceScores
