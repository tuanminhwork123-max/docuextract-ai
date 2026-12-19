"""Pydantic v2 data contracts for DocuExtract AI."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: str = Field(..., min_length=1)
    quantity: float = Field(..., ge=0.0)
    unit_price: float = Field(..., ge=0.0)
    amount: float = Field(..., ge=0.0)


class AuditReport(BaseModel):
    math_verified: bool
    line_items_sum: float
    expected_total: float
    delta: float
    warnings: list[str] = Field(default_factory=list)


class InvoiceRecord(BaseModel):
    id: str
    filename: str
    vendor_name: str
    customer_name: str
    invoice_number: str
    issue_date: str
    due_date: str
    currency: str
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: float
    tax: float
    total: float
    confidence: float = Field(..., ge=0.0, le=1.0)
    engine: str
    audit: AuditReport


class BatchExtractionResponse(BaseModel):
    records: list[InvoiceRecord]
    verified_count: int
    discrepancy_count: int
    total_value_usd_equiv: float


class ExportPayload(BaseModel):
    records: list[InvoiceRecord]
