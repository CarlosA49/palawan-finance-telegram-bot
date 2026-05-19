from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

SCHEMA_VERSION = "ai_extraction_v2"

DOCUMENT_TYPES = (
    "expense_receipt",
    "expense_invoice",
    "proof_of_payment",
    "bank_transfer",
    "card_payment",
    "wallet_payment",
    "gateway_payment",
    "funding_receipt",
    "funding_confirmation",
    "unknown",
)

TARGET_SHEETS = (
    "Expense_Form",
    "Funding",
    "Payment_Details",
    "Review_Required",
)


class DocumentClassification(BaseModel):
    document_type: str = "unknown"
    confidence: float = 0.0
    reason: str = ""
    suggested_target_sheet: str = "Review_Required"


class CoreFields(BaseModel):
    project_year: Optional[str] = ""
    invoice_no: Optional[str] = ""
    transaction_date: Optional[str] = ""
    funding_date: Optional[str] = ""
    vendor: Optional[str] = ""
    funding_source: Optional[str] = ""
    description: Optional[str] = ""
    amount_php: Optional[str] = ""
    amount_eur: Optional[str] = ""
    exchange_rate: Optional[str] = ""
    payment_method: Optional[str] = ""
    processed_by: Optional[str] = ""
    transaction_by: Optional[str] = ""
    remarks: Optional[str] = ""


class ExpenseFields(BaseModel):
    meae_category: Optional[str] = ""
    expense_line_item: Optional[str] = ""
    quantity_duration: Optional[str] = ""
    record_status: Optional[str] = ""
    bir_deductibility: Optional[str] = ""
    liquidation_status: Optional[str] = ""
    document_retention: Optional[str] = ""


class FundingFields(BaseModel):
    funder_or_source_name: Optional[str] = ""
    funding_reference: Optional[str] = ""
    received_by: Optional[str] = ""
    receiving_method: Optional[str] = ""
    purpose_or_restriction: Optional[str] = ""


class PaymentDetailsBlock(BaseModel):
    payment_rail: Optional[str] = ""
    bank_from: Optional[str] = ""
    bank_to: Optional[str] = ""
    account_from: Optional[str] = ""
    account_to: Optional[str] = ""
    card_network: Optional[str] = ""
    wallet_provider: Optional[str] = ""
    gateway_provider: Optional[str] = ""
    transaction_reference: Optional[str] = ""
    transaction_datetime: Optional[str] = ""


class AttachmentMetadata(BaseModel):
    original_file_name: Optional[str] = ""
    attachment_type: Optional[str] = ""
    attachment_status: Optional[str] = ""
    attachment_path: Optional[str] = ""
    extracted_text_path: Optional[str] = ""
    json_output_path: Optional[str] = ""
    processing_status: Optional[str] = ""
    error_message: Optional[str] = ""


class ReviewBlock(BaseModel):
    field_confidence: Dict[str, float] = Field(default_factory=dict)
    missing_required_fields: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    needs_manual_review: bool = True
    review_reason: str = ""
    overall_confidence: float = 0.0
    classification_confidence: float = 0.0
    possible_duplicate: bool = False
    duplicate_of: Optional[str] = ""


class ExtractionRecord(BaseModel):
    schema_version: str = SCHEMA_VERSION
    document_id: str
    source_file: str
    source_path: str
    source_hash_sha256: Optional[str] = ""
    processed_at: str
    suggested_filename: Optional[str] = ""
    document_classification: DocumentClassification = Field(default_factory=DocumentClassification)
    core_fields: CoreFields = Field(default_factory=CoreFields)
    expense_fields: ExpenseFields = Field(default_factory=ExpenseFields)
    funding_fields: FundingFields = Field(default_factory=FundingFields)
    payment_details: PaymentDetailsBlock = Field(default_factory=PaymentDetailsBlock)
    attachment_metadata: AttachmentMetadata = Field(default_factory=AttachmentMetadata)
    review: ReviewBlock = Field(default_factory=ReviewBlock)
    raw_ocr_text: Optional[str] = ""
    extraction_engine: Optional[str] = ""

    def to_flat_dict(self) -> Dict[str, Any]:
        """Flat projection for the review-ready CSV."""
        return {
            "document_id": self.document_id,
            "document_type": self.document_classification.document_type,
            "target_sheet": self.document_classification.suggested_target_sheet,
            "confidence": round(self.review.overall_confidence, 3),
            "invoice_no": self.core_fields.invoice_no or "",
            "transaction_date": self.core_fields.transaction_date or "",
            "funding_date": self.core_fields.funding_date or "",
            "vendor": self.core_fields.vendor or "",
            "funding_source": self.core_fields.funding_source or "",
            "description": self.core_fields.description or "",
            "amount_php": self.core_fields.amount_php or "",
            "amount_eur": self.core_fields.amount_eur or "",
            "exchange_rate": self.core_fields.exchange_rate or "",
            "payment_method": self.core_fields.payment_method or "",
            "transaction_reference": self.payment_details.transaction_reference or "",
            "attachment_status": self.attachment_metadata.attachment_status or "",
            "needs_manual_review": "TRUE" if self.review.needs_manual_review else "FALSE",
            "review_reason": self.review.review_reason or "",
            "possible_duplicate": "TRUE" if self.review.possible_duplicate else "FALSE",
            "source_path": self.source_path,
            "json_output_path": self.attachment_metadata.json_output_path or "",
            "extracted_text_path": self.attachment_metadata.extracted_text_path or "",
        }


CSV_COLUMNS: List[str] = [
    "document_id",
    "document_type",
    "target_sheet",
    "confidence",
    "invoice_no",
    "transaction_date",
    "funding_date",
    "vendor",
    "funding_source",
    "description",
    "amount_php",
    "amount_eur",
    "exchange_rate",
    "payment_method",
    "transaction_reference",
    "attachment_status",
    "needs_manual_review",
    "review_reason",
    "possible_duplicate",
    "source_path",
    "json_output_path",
    "extracted_text_path",
]
