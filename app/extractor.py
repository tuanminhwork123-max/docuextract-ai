"""Invoice PDF text extraction, deterministic hybrid parser, Gemini fallback, and arithmetic auditing."""

from __future__ import annotations

from datetime import datetime
import hashlib
import io
import json
import logging
from pathlib import Path
import re
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.models import AuditReport, BatchExtractionResponse, InvoiceRecord, LineItem

logger = logging.getLogger(__name__)

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt"}
GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    "gemini-2.5-flash:generateContent"
)

FX_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "VND": 0.00004,
}


class _LLMLineItem(BaseModel):
    description: str
    quantity: float = Field(ge=0.0)
    unit_price: float = Field(ge=0.0)
    amount: float = Field(ge=0.0)


class _LLMInvoiceSchema(BaseModel):
    vendor_name: str
    customer_name: str
    invoice_number: str
    issue_date: str
    due_date: str
    currency: str = "USD"
    line_items: list[_LLMLineItem] = Field(default_factory=list)
    subtotal: float
    tax: float = 0.0
    total: float


def validate_upload(file_bytes: bytes, filename: str) -> str:
    """Validate upload extension and size, returning normalized lowercase extension."""
    if not filename or not filename.strip():
        raise ValueError("Filename is required.")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )
    if not file_bytes:
        raise ValueError(f"Uploaded file '{filename}' is empty (0 bytes).")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError(
            f"Uploaded file '{filename}' exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB."
        )
    return ext


def extract_text_from_pdf(file_bytes: bytes) -> str:
    """Extract text from PDF bytes using pypdf, raising ValueError on invalid/empty inputs."""
    if not file_bytes:
        raise ValueError("PDF payload is empty.")
    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError("PDF payload exceeds maximum file size limit (10 MB).")

    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if not reader.pages:
            raise ValueError("PDF contains zero pages.")

        pages_text: list[str] = []
        for page in reader.pages:
            extracted = page.extract_text() or ""
            if extracted.strip():
                pages_text.append(extracted)
    except ValueError:
        raise
    except (PdfReadError, Exception) as exc:
        raise ValueError(f"Corrupted, encrypted, or unreadable PDF document: {type(exc).__name__}") from exc

    full_text = "\n".join(pages_text).strip()
    if not full_text:
        raise ValueError("No extractable text found in PDF (scanned image-only PDFs require OCR).")
    return full_text


def _parse_money(raw: str) -> float:
    cleaned = raw.strip()
    cleaned = re.sub(r"^(USD|EUR|GBP|VND|\$|€|£|₫)\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace(",", "").strip()
    return round(float(cleaned), 2)


def _normalize_date(raw: str | None) -> str:
    if not raw:
        return ""
    candidate = raw.strip()
    formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%m/%d/%Y",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d %b %Y",
        "%d %B %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(candidate, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    iso_match = re.search(r"(\d{4}-\d{2}-\d{2})", candidate)
    return iso_match.group(1) if iso_match else candidate


def _detect_currency(text: str) -> str:
    explicit = re.search(r"Currency\s*[:\-]\s*(USD|EUR|GBP|VND)\b", text, flags=re.IGNORECASE)
    if explicit:
        return explicit.group(1).upper()
    for code in ("EUR", "GBP", "VND", "USD"):
        if re.search(rf"\b{code}\b", text):
            return code
    if "€" in text:
        return "EUR"
    if "£" in text:
        return "GBP"
    if "₫" in text:
        return "VND"
    return "USD"


def _extract_field(patterns: list[str], text: str, default: str = "") -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            value = match.group(1).strip()
            if value:
                return value
    return default


def _extract_amount_field(patterns: list[str], text: str) -> float | None:
    money_token = r"(?:(?:USD|EUR|GBP|VND|\$|€|£|₫)\s*)?([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
    for pattern in patterns:
        full_pat = pattern.replace("{MONEY}", money_token)
        match = re.search(full_pat, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            try:
                return _parse_money(match.group(1))
            except ValueError:
                continue
    return None


def _extract_line_items(text: str) -> list[LineItem]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    items: list[LineItem] = []

    money_part = r"((?:USD|EUR|GBP|VND|\$|€|£|₫)\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?|[0-9][0-9,]*\.[0-9]{2})"
    row_pattern = re.compile(
        rf"^(?P<desc>.+?)\s+(?P<qty>\d+(?:\.\d+)?)\s+{money_part}\s+{money_part}$",
        flags=re.IGNORECASE,
    )

    metadata_line_re = re.compile(
        r"^(?:subtotal|sub-?total|sales\s+tax|tax|vat|gst|total\s+due|grand\s+total|"
        r"amount\s+due|balance\s+due|total|invoice(?:\s+(?:number|no\.?|#|date))?|"
        r"receipt(?:\s+(?:number|no\.?|#))?|bill\s+to|billed\s+to|vendor|from|"
        r"supplier|issued\s+by|customer|client|issue\s+date|due\s+date|payment\s+due|"
        r"currency|payment\s+terms|tax\s+id)(?:\s*\([^)]*\))?\s*(?::|-\s)",
        flags=re.IGNORECASE,
    )
    table_header_re = re.compile(
        r"^description\b.*\b(?:qty|quantity)\b.*\b(?:amount|total|price)\b",
        flags=re.IGNORECASE,
    )

    for line in lines:
        if metadata_line_re.match(line) or table_header_re.match(line):
            continue
        match = row_pattern.match(line)
        if match:
            desc = match.group("desc").strip(" -|")
            qty = float(match.group("qty"))
            unit_price = _parse_money(match.group(3))
            amount = _parse_money(match.group(4))
            if desc:
                items.append(
                    LineItem(
                        description=desc,
                        quantity=qty,
                        unit_price=unit_price,
                        amount=amount,
                    )
                )
    return items


def build_audit_report(
    line_items: list[LineItem],
    subtotal: float,
    tax: float,
    total: float,
    currency: str,
    subtotal_missing: bool = False,
    total_missing: bool = False,
) -> AuditReport:
    """Verify line-item arithmetic and subtotal + tax == total within 0.02 tolerance."""
    line_items_sum = round(sum(item.amount for item in line_items), 2)
    expected_total = round(subtotal + tax, 2)
    delta = round(total - expected_total, 2)
    warnings: list[str] = []

    if subtotal_missing:
        warnings.append("Printed subtotal could not be extracted; value was inferred from line items.")
    if total_missing:
        warnings.append("Printed invoice total could not be extracted; manual total verification required.")

    for item in line_items:
        expected_line = round(item.quantity * item.unit_price, 2)
        if round(abs(expected_line - item.amount), 2) > 0.02:
            warnings.append(
                f"Line item '{item.description}' quantity x unit price ({expected_line:,.2f}) "
                f"does not match stated amount ({item.amount:,.2f} {currency})."
            )

    lines_match = True
    if line_items:
        if round(abs(line_items_sum - subtotal), 2) > 0.02:
            lines_match = False
            line_diff = round(subtotal - line_items_sum, 2)
            warnings.append(
                f"Line items sum ({line_items_sum:,.2f} {currency}) differs from stated subtotal "
                f"({subtotal:,.2f} {currency}) by {line_diff:+,.2f} {currency}."
            )
    else:
        warnings.append("No structured line items were extracted; manual line verification advised.")

    total_match = abs(delta) <= 0.02
    if not total_match:
        direction = "overcharge" if delta > 0 else "undercharge"
        warnings.append(
            f"Printed total ({total:,.2f} {currency}) differs from subtotal + tax "
            f"({expected_total:,.2f} {currency}) by {delta:+,.2f} {currency} ({direction})."
        )

    math_verified = (
        bool(line_items)
        and lines_match
        and total_match
        and not subtotal_missing
        and not total_missing
        and not warnings
    )
    return AuditReport(
        math_verified=math_verified,
        line_items_sum=line_items_sum,
        expected_total=expected_total,
        delta=delta,
        warnings=warnings,
    )


def _compute_confidence(
    vendor_name: str,
    customer_name: str,
    invoice_number: str,
    issue_date: str,
    due_date: str,
    line_items: list[LineItem],
    total: float,
    audit: AuditReport,
    from_llm: bool = False,
) -> float:
    score = 0.35
    if vendor_name and vendor_name != "Unknown Vendor":
        score += 0.12
    if customer_name and customer_name != "Unknown Customer":
        score += 0.08
    if invoice_number and invoice_number != "UNKNOWN":
        score += 0.12
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", issue_date):
        score += 0.07
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", due_date):
        score += 0.06
    if line_items:
        score += 0.12
    if total > 0:
        score += 0.04
    if audit.math_verified:
        score += 0.04
    elif abs(audit.delta) > 0.02:
        # High extraction confidence even when vendor invoice itself has a math error
        score += 0.01
    if from_llm:
        score = min(0.99, score + 0.01)
    return round(max(0.0, min(0.99, score)), 2)


def _stable_record_id(filename: str, invoice_number: str) -> str:
    digest = hashlib.sha256(f"{filename}:{invoice_number}".encode("utf-8")).hexdigest()[:10]
    return f"inv_{digest}"


def parse_invoice_deterministic(text: str, filename: str) -> InvoiceRecord:
    """Deterministically parse commercial invoice text and run arithmetic verification."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    text = "\n".join(lines)
    currency = _detect_currency(text)

    vendor_name = _extract_field(
        [
            r"^Vendor\s*(?::|-\s)\s*(.+)$",
            r"^From\s*(?::|-\s)\s*(.+)$",
            r"^Supplier\s*(?::|-\s)\s*(.+)$",
            r"^Issued\s+By\s*(?::|-\s)\s*(.+)$",
        ],
        text,
        default=lines[0] if lines else "Unknown Vendor",
    )

    customer_name = _extract_field(
        [
            r"^Bill\s+To\s*(?::|-\s)\s*(.+)$",
            r"^Customer\s*(?::|-\s)\s*(.+)$",
            r"^Billed\s+To\s*(?::|-\s)\s*(.+)$",
            r"^Client\s*(?::|-\s)\s*(.+)$",
        ],
        text,
        default="Unknown Customer",
    )

    invoice_number = _extract_field(
        [
            r"Invoice\s*(?:Number|No\.?|#)\s*(?::|-\s)?\s*([A-Z0-9][A-Z0-9\-_/]+)",
            r"Receipt\s*(?:Number|No\.?|#)\s*(?::|-\s)?\s*([A-Z0-9][A-Z0-9\-_/]+)",
        ],
        text,
        default="UNKNOWN",
    )

    raw_issue = _extract_field(
        [
            r"Issue\s+Date\s*(?::|-\s)\s*([A-Za-z0-9,/\-\s]+?)(?:\s{2,}|$)",
            r"Invoice\s+Date\s*(?::|-\s)\s*([A-Za-z0-9,/\-\s]+?)(?:\s{2,}|$)",
            r"^Date\s*(?::|-\s)\s*([A-Za-z0-9,/\-\s]+?)(?:\s{2,}|$)",
        ],
        text,
        default="",
    )
    raw_due = _extract_field(
        [
            r"Due\s+Date\s*(?::|-\s)\s*([A-Za-z0-9,/\-\s]+?)(?:\s{2,}|$)",
            r"Payment\s+Due\s*(?::|-\s)\s*([A-Za-z0-9,/\-\s]+?)(?:\s{2,}|$)",
        ],
        text,
        default="",
    )

    issue_date = _normalize_date(raw_issue) or "1970-01-01"
    due_date = _normalize_date(raw_due) or issue_date

    line_items = _extract_line_items(text)

    subtotal = _extract_amount_field(
        [
            r"^Subtotal\s*(?::|-\s)\s*{MONEY}",
            r"Sub-?total\s*(?::|-\s)\s*{MONEY}",
        ],
        text,
    )
    tax = _extract_amount_field(
        [
            r"^(?:Sales\s+)?Tax(?:\s*\([^)]*\))?\s*(?::|-\s)\s*{MONEY}",
            r"^VAT(?:\s*\([^)]*\))?\s*(?::|-\s)\s*{MONEY}",
            r"^GST(?:\s*\([^)]*\))?\s*(?::|-\s)\s*{MONEY}",
        ],
        text,
    )
    total = _extract_amount_field(
        [
            r"^Total\s+Due\s*(?::|-\s)\s*{MONEY}",
            r"^Grand\s+Total\s*(?::|-\s)\s*{MONEY}",
            r"^Amount\s+Due\s*(?::|-\s)\s*{MONEY}",
            r"^Balance\s+Due\s*(?::|-\s)\s*{MONEY}",
            r"^Total\s*(?::|-\s)\s*{MONEY}",
        ],
        text,
    )

    subtotal_missing = subtotal is None
    total_missing = total is None
    if subtotal is None:
        subtotal = round(sum(item.amount for item in line_items), 2)
    if tax is None:
        tax = 0.0
    if total is None:
        total = round(subtotal + tax, 2)

    audit = build_audit_report(
        line_items=line_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
        subtotal_missing=subtotal_missing,
        total_missing=total_missing,
    )
    confidence = _compute_confidence(
        vendor_name=vendor_name,
        customer_name=customer_name,
        invoice_number=invoice_number,
        issue_date=issue_date,
        due_date=due_date,
        line_items=line_items,
        total=total,
        audit=audit,
        from_llm=False,
    )

    return InvoiceRecord(
        id=_stable_record_id(filename, invoice_number),
        filename=filename,
        vendor_name=vendor_name,
        customer_name=customer_name,
        invoice_number=invoice_number,
        issue_date=issue_date,
        due_date=due_date,
        currency=currency,
        line_items=line_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        confidence=confidence,
        engine="deterministic-hybrid",
        audit=audit,
    )


async def _extract_with_gemini(text: str, filename: str, api_key: str) -> InvoiceRecord:
    """Call Gemini 2.5 Flash REST API with structured JSON schema and verify math deterministically."""
    response_schema: dict[str, Any] = {
        "type": "OBJECT",
        "properties": {
            "vendor_name": {"type": "STRING"},
            "customer_name": {"type": "STRING"},
            "invoice_number": {"type": "STRING"},
            "issue_date": {"type": "STRING"},
            "due_date": {"type": "STRING"},
            "currency": {"type": "STRING"},
            "line_items": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "description": {"type": "STRING"},
                        "quantity": {"type": "NUMBER"},
                        "unit_price": {"type": "NUMBER"},
                        "amount": {"type": "NUMBER"},
                    },
                    "required": ["description", "quantity", "unit_price", "amount"],
                },
            },
            "subtotal": {"type": "NUMBER"},
            "tax": {"type": "NUMBER"},
            "total": {"type": "NUMBER"},
        },
        "required": [
            "vendor_name",
            "customer_name",
            "invoice_number",
            "issue_date",
            "due_date",
            "currency",
            "line_items",
            "subtotal",
            "tax",
            "total",
        ],
    }

    prompt = (
        "Extract invoice fields strictly from the document text below. "
        "Do NOT alter or 'correct' the printed total, subtotal, or tax values — extract the exact "
        "printed numbers so our downstream accounting engine can audit discrepancies. "
        "Normalize dates to YYYY-MM-DD and currency to 3-letter ISO code (USD, EUR, GBP, VND).\n\n"
        f"DOCUMENT TEXT:\n{text}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.0,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        },
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.post(
            GEMINI_ENDPOINT,
            headers={"x-goog-api-key": api_key},
            json=payload,
        )
        response.raise_for_status()
        data = response.json()

    raw_json_text = (
        data["candidates"][0]["content"]["parts"][0]["text"]
    )
    parsed = _LLMInvoiceSchema.model_validate(json.loads(raw_json_text))
    line_items = [
        LineItem(
            description=item.description,
            quantity=item.quantity,
            unit_price=round(item.unit_price, 2),
            amount=round(item.amount, 2),
        )
        for item in parsed.line_items
    ]
    raw_currency = parsed.currency.upper().strip()
    currency = raw_currency if re.fullmatch(r"[A-Z]{3}", raw_currency) else "USD"
    subtotal = round(parsed.subtotal, 2)
    tax = round(parsed.tax, 2)
    total = round(parsed.total, 2)
    issue_date = _normalize_date(parsed.issue_date)
    due_date = _normalize_date(parsed.due_date) or issue_date

    audit = build_audit_report(
        line_items=line_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        currency=currency,
    )
    confidence = _compute_confidence(
        vendor_name=parsed.vendor_name,
        customer_name=parsed.customer_name,
        invoice_number=parsed.invoice_number,
        issue_date=issue_date,
        due_date=due_date,
        line_items=line_items,
        total=total,
        audit=audit,
        from_llm=True,
    )

    return InvoiceRecord(
        id=_stable_record_id(filename, parsed.invoice_number),
        filename=filename,
        vendor_name=parsed.vendor_name.strip(),
        customer_name=parsed.customer_name.strip(),
        invoice_number=parsed.invoice_number.strip(),
        issue_date=issue_date,
        due_date=due_date,
        currency=currency,
        line_items=line_items,
        subtotal=subtotal,
        tax=tax,
        total=total,
        confidence=confidence,
        engine="gemini-2.5-flash",
        audit=audit,
    )


async def extract_invoice(
    file_bytes: bytes,
    filename: str,
    api_key: str | None = None,
    prefer_llm: bool = False,
) -> InvoiceRecord:
    """Validate, extract text, parse via optional Gemini or deterministic fallback, and audit."""
    ext = validate_upload(file_bytes, filename)
    if ext == ".pdf":
        text = extract_text_from_pdf(file_bytes)
    else:
        try:
            text = file_bytes.decode("utf-8-sig").strip()
        except UnicodeDecodeError as exc:
            raise ValueError("Text file is not valid UTF-8.") from exc
        if not text:
            raise ValueError("Uploaded text file contains only whitespace.")

    if prefer_llm and api_key:
        try:
            return await _extract_with_gemini(text, filename, api_key)
        except (httpx.HTTPError, KeyError, IndexError, ValueError, ValidationError) as exc:
            status_hint = (
                f" HTTP {exc.response.status_code}"
                if isinstance(exc, httpx.HTTPStatusError)
                else ""
            )
            logger.warning(
                "Gemini extraction failed for '%s' (%s%s); falling back to deterministic-hybrid.",
                filename,
                type(exc).__name__,
                status_hint,
            )

    return parse_invoice_deterministic(text, filename)


def build_batch_response(records: list[InvoiceRecord]) -> BatchExtractionResponse:
    """Aggregate batch KPIs including verified/discrepancy counts and USD-equivalent volume."""
    verified_count = sum(1 for r in records if r.audit.math_verified)
    discrepancy_count = len(records) - verified_count
    total_usd = sum(
        r.total * FX_TO_USD.get(r.currency.upper(), 1.0)
        for r in records
    )
    return BatchExtractionResponse(
        records=records,
        verified_count=verified_count,
        discrepancy_count=discrepancy_count,
        total_value_usd_equiv=round(total_usd, 2),
    )
