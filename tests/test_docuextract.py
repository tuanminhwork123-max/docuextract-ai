"""Comprehensive test suite for DocuExtract AI."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from openpyxl import load_workbook
from pypdf import PdfReader, PdfWriter
import pytest
import respx

from app.exporter import export_invoices_csv, export_invoices_xlsx, sanitize_cell
from app.extractor import (
    GEMINI_ENDPOINT,
    MAX_FILE_SIZE_BYTES,
    build_audit_report,
    extract_invoice,
)
from app.main import app
from app.models import AuditReport, InvoiceRecord, LineItem
from scripts.generate_samples import SAMPLES_DIR, generate_all_samples


@pytest.fixture(scope="session", autouse=True)
def ensure_sample_pdfs() -> None:
    expected = (
        "acme_cloud_invoice_2026.pdf",
        "nordic_freight_logistics.pdf",
        "apex_supply_discrepancy.pdf",
    )
    if not all((SAMPLES_DIR / name).exists() for name in expected):
        generate_all_samples(SAMPLES_DIR)


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["service"] == "DocuExtract AI"
    assert body["samples_loaded"] == 3


def test_samples_endpoint_returns_three_invoices(client: TestClient) -> None:
    res = client.get("/api/samples")
    assert res.status_code == 200
    body = res.json()
    assert len(body["records"]) == 3
    assert body["verified_count"] == 2
    assert body["discrepancy_count"] == 1
    assert body["total_value_usd_equiv"] > 15000.0


def test_all_three_sample_pdfs_parse_accurately(client: TestClient) -> None:
    expected = {
        "acme_cloud_invoice_2026.pdf": {
            "vendor_name": "Acme Cloud Infrastructure Inc.",
            "customer_name": "BrightPath Analytics LLC",
            "invoice_number": "INV-2026-0841",
            "currency": "USD",
            "line_items": 3,
            "total": 5951.00,
            "verified": True,
        },
        "nordic_freight_logistics.pdf": {
            "vendor_name": "Nordic Freight & Customs AB",
            "customer_name": "Vanguard Retail GmbH",
            "invoice_number": "NF-2026-3109",
            "currency": "EUR",
            "line_items": 4,
            "total": 6497.40,
            "verified": True,
        },
        "apex_supply_discrepancy.pdf": {
            "vendor_name": "Apex Office Hardware Ltd.",
            "customer_name": "BrightPath Analytics LLC",
            "invoice_number": "APX-99204",
            "currency": "USD",
            "line_items": 3,
            "total": 5034.60,
            "verified": False,
        },
    }

    files = [
        ("files", (name, (SAMPLES_DIR / name).read_bytes(), "application/pdf"))
        for name in expected
    ]
    res = client.post("/api/extract", files=files)
    assert res.status_code == 200
    records_by_file = {r["filename"]: r for r in res.json()["records"]}

    for name, exp in expected.items():
        rec = records_by_file[name]
        assert rec["vendor_name"] == exp["vendor_name"]
        assert rec["customer_name"] == exp["customer_name"]
        assert rec["invoice_number"] == exp["invoice_number"]
        assert rec["currency"] == exp["currency"]
        assert len(rec["line_items"]) == exp["line_items"]
        assert rec["total"] == pytest.approx(exp["total"], abs=0.01)
        assert rec["audit"]["math_verified"] is exp["verified"]


def test_apex_discrepancy_flags_45_dollar_overcharge(client: TestClient) -> None:
    pdf_bytes = (SAMPLES_DIR / "apex_supply_discrepancy.pdf").read_bytes()
    res = client.post(
        "/api/extract",
        files=[("files", ("apex_supply_discrepancy.pdf", pdf_bytes, "application/pdf"))],
    )
    assert res.status_code == 200
    rec = res.json()["records"][0]
    audit = rec["audit"]
    assert audit["math_verified"] is False
    assert abs(audit["delta"] - 45.0) < 0.01
    assert audit["expected_total"] == pytest.approx(4989.60, abs=0.01)
    assert len(audit["warnings"]) >= 1
    assert "45.00" in audit["warnings"][0]


def test_rejects_invalid_extension_exe(client: TestClient) -> None:
    res = client.post(
        "/api/extract",
        files=[("files", ("malware.exe", b"MZ\x90\x00", "application/octet-stream"))],
    )
    assert res.status_code in (400, 422)
    assert "Unsupported file extension" in res.json()["detail"]


def test_rejects_zero_byte_file(client: TestClient) -> None:
    res = client.post(
        "/api/extract",
        files=[("files", ("empty.pdf", b"", "application/pdf"))],
    )
    assert res.status_code in (400, 422)
    assert "empty" in res.json()["detail"].lower()


def test_rejects_corrupt_pdf_bytes(client: TestClient) -> None:
    res = client.post(
        "/api/extract",
        files=[("files", ("broken.pdf", b"%PDF-1.4\nnot-actually-a-valid-pdf-stream", "application/pdf"))],
    )
    assert res.status_code in (400, 422)


def test_export_xlsx_returns_two_sheets_and_expected_rows(client: TestClient) -> None:
    samples = client.get("/api/samples").json()["records"]
    res = client.post("/api/export/xlsx", json={"records": samples})
    assert res.status_code == 200
    assert (
        res.headers["content-type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

    wb = load_workbook(io.BytesIO(res.content))
    assert wb.sheetnames == ["Invoices_Summary", "Line_Items"]

    ws_summary = wb["Invoices_Summary"]
    # 1 header row + 3 invoice rows
    assert ws_summary.max_row == 4
    statuses = [ws_summary.cell(row=r, column=12).value for r in range(2, 5)]
    assert statuses == ["VERIFIED", "VERIFIED", "DISCREPANCY"]

    ws_lines = wb["Line_Items"]
    # 1 header row + (3 + 4 + 3 = 10) line items
    assert ws_lines.max_row == 11


def test_formula_injection_sanitized_in_csv_and_xlsx(client: TestClient) -> None:
    payload_str = "=CMD|' /C calc'!A0"
    assert sanitize_cell(payload_str) == f"'{payload_str}"
    assert sanitize_cell("+SUM(A1:A5)") == "'+SUM(A1:A5)"
    assert sanitize_cell("-10+20") == "'-10+20"
    assert sanitize_cell("@HYPERLINK(\"http://evil\")") == "'@HYPERLINK(\"http://evil\")"

    malicious_record = InvoiceRecord(
        id="inv_sec01",
        filename="=evil.pdf",
        vendor_name=payload_str,
        customer_name="BrightPath Analytics LLC",
        invoice_number="SEC-001",
        issue_date="2026-12-05",
        due_date="2027-01-05",
        currency="USD",
        line_items=[
            LineItem(
                description="=HYPERLINK(\"http://attacker\",\"Click\")",
                quantity=1,
                unit_price=100.0,
                amount=100.0,
            )
        ],
        subtotal=100.0,
        tax=0.0,
        total=100.0,
        confidence=0.95,
        engine="deterministic-hybrid",
        audit=AuditReport(
            math_verified=True,
            line_items_sum=100.0,
            expected_total=100.0,
            delta=0.0,
            warnings=[],
        ),
    )

    # Check CSV export endpoint
    csv_res = client.post("/api/export/csv", json={"records": [malicious_record.model_dump()]})
    assert csv_res.status_code == 200
    csv_text = csv_res.text
    assert f"'{payload_str}" in csv_text
    assert "'=evil.pdf" in csv_text

    # Check XLSX export directly & via endpoint
    xlsx_bytes = export_invoices_xlsx([malicious_record])
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    assert wb["Invoices_Summary"].cell(row=2, column=2).value == f"'{payload_str}"
    assert wb["Line_Items"].cell(row=2, column=5).value.startswith("'=")


@respx.mock
def test_gemini_503_gracefully_falls_back_to_deterministic_hybrid(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret_key = "test-super-secret-gemini-key-999"
    monkeypatch.setenv("GEMINI_API_KEY", secret_key)
    route = respx.post(GEMINI_ENDPOINT).mock(
        return_value=httpx.Response(503, json={"error": {"message": "Service Unavailable"}})
    )

    pdf_bytes = (SAMPLES_DIR / "acme_cloud_invoice_2026.pdf").read_bytes()
    with caplog.at_level(logging.WARNING):
        res = client.post(
            "/api/extract",
            files=[("files", ("acme_cloud_invoice_2026.pdf", pdf_bytes, "application/pdf"))],
            data={"prefer_llm": "true"},
        )
    assert res.status_code == 200
    assert route.called
    sent_req = route.calls.last.request
    assert sent_req.headers.get("x-goog-api-key") == secret_key
    assert "key=" not in str(sent_req.url)
    assert secret_key not in caplog.text

    rec = res.json()["records"][0]
    assert rec["engine"] == "deterministic-hybrid"
    assert rec["invoice_number"] == "INV-2026-0841"
    assert rec["audit"]["math_verified"] is True


@respx.mock
def test_gemini_200_success_uses_header_and_sanitizes_currency(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret_key = "test-gemini-live-header-key"
    monkeypatch.setenv("GEMINI_API_KEY", secret_key)
    llm_payload = {
        "vendor_name": "CloudScale AI Corp",
        "customer_name": "BrightPath Analytics LLC",
        "invoice_number": "CS-2026-500",
        "issue_date": "2026-12-10",
        "due_date": "2027-01-10",
        "currency": '<img src=x onerror="&#x61;&#x6c;&#x65;&#x72;&#x74;(1)">',
        "line_items": [
            {
                "description": "Dedicated Inference Cluster",
                "quantity": 2,
                "unit_price": 450.0,
                "amount": 900.0,
            }
        ],
        "subtotal": 900.0,
        "tax": 90.0,
        "total": 1005.0,
    }
    route = respx.post(GEMINI_ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(llm_payload)}]}}
                ]
            },
        )
    )

    pdf_bytes = (SAMPLES_DIR / "acme_cloud_invoice_2026.pdf").read_bytes()
    res = client.post(
        "/api/extract",
        files=[("files", ("acme_cloud_invoice_2026.pdf", pdf_bytes, "application/pdf"))],
        data={"prefer_llm": "true"},
    )
    assert res.status_code == 200
    assert route.called
    sent_req = route.calls.last.request
    assert sent_req.headers.get("x-goog-api-key") == secret_key
    assert "key=" not in str(sent_req.url)

    rec = res.json()["records"][0]
    assert rec["engine"] == "gemini-2.5-flash"
    assert rec["currency"] == "USD"
    assert rec["invoice_number"] == "CS-2026-500"
    assert len(rec["line_items"]) == 1
    assert rec["audit"]["math_verified"] is False
    assert abs(rec["audit"]["delta"] - 15.0) < 0.01


def test_encrypted_pdf_returns_400_cleanly(client: TestClient) -> None:
    reader = PdfReader(SAMPLES_DIR / "acme_cloud_invoice_2026.pdf")
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt("top-secret-password")
    buf = io.BytesIO()
    writer.write(buf)

    res = client.post(
        "/api/extract",
        files=[("files", ("locked.pdf", buf.getvalue(), "application/pdf"))],
    )
    assert res.status_code == 400
    assert "encrypted" in res.json()["detail"].lower() or "unreadable" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_balance_due_parsed_and_missing_total_never_stamped_verified() -> None:
    balance_due_txt = (
        "Vendor: Northstar Consulting\n"
        "Bill To: BrightPath Analytics LLC\n"
        "Invoice Number: NS-101\n"
        "Issue Date: 2026-12-01\n"
        "Due Date: 2026-12-31\n"
        "Currency: USD\n"
        "API Audit Sprint 2 $100.00 $200.00\n"
        "Subtotal: $200.00\n"
        "Tax (10%): $20.00\n"
        "Balance Due: $299.00\n"
    ).encode("utf-8")
    rec_balance = await extract_invoice(balance_due_txt, "northstar.txt")
    assert rec_balance.total == 299.0
    assert rec_balance.audit.math_verified is False
    assert abs(rec_balance.audit.delta - 79.0) < 0.01

    missing_total_txt = (
        "Vendor: Mystery Billing Co\n"
        "Bill To: BrightPath Analytics LLC\n"
        "Invoice Number: MB-202\n"
        "Issue Date: 2026-12-01\n"
        "Due Date: 2026-12-31\n"
        "Currency: USD\n"
        "Consulting Retainer 1 $500.00 $500.00\n"
        "Subtotal: $500.00\n"
        "Tax: $50.00\n"
    ).encode("utf-8")
    rec_missing = await extract_invoice(missing_total_txt, "mystery.txt")
    assert rec_missing.audit.math_verified is False
    assert any("total could not be extracted" in w.lower() for w in rec_missing.audit.warnings)


def test_exact_002_float_drift_boundary_passes_audit() -> None:
    audit = build_audit_report(
        line_items=[LineItem(description="Widget", quantity=1, unit_price=100.04, amount=100.02)],
        subtotal=100.04,
        tax=0.0,
        total=100.04,
        currency="USD",
    )
    assert audit.math_verified is True
    assert audit.warnings == []


def test_control_characters_stripped_and_formula_guard_preserved(client: TestClient) -> None:
    assert sanitize_cell("\x00=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_cell("Line\x0cBreak") == "LineBreak"

    record = InvoiceRecord(
        id="inv_ctrl01",
        filename="ctrl\x0c.pdf",
        vendor_name="\x00=CMD|' /C calc'!A0",
        customer_name="BrightPath\x0bLLC",
        invoice_number="CTRL-01",
        issue_date="2026-12-05",
        due_date="2027-01-05",
        currency="USD",
        line_items=[
            LineItem(description="Item\x0cOne", quantity=1, unit_price=50.0, amount=50.0)
        ],
        subtotal=50.0,
        tax=0.0,
        total=50.0,
        confidence=0.95,
        engine="deterministic-hybrid",
        audit=AuditReport(
            math_verified=True,
            line_items_sum=50.0,
            expected_total=50.0,
            delta=0.0,
            warnings=[],
        ),
    )

    xlsx_res = client.post("/api/export/xlsx", json={"records": [record.model_dump()]})
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    assert wb["Invoices_Summary"].cell(row=2, column=2).value == "'=CMD|' /C calc'!A0"
    assert wb["Line_Items"].cell(row=2, column=5).value == "ItemOne"

    csv_res = client.post("/api/export/csv", json={"records": [record.model_dump()]})
    assert csv_res.status_code == 200
    assert "'=CMD|' /C calc'!A0" in csv_res.text


def test_oversized_upload_returns_400(client: TestClient) -> None:
    oversized = b"A" * (MAX_FILE_SIZE_BYTES + 1024)
    res = client.post(
        "/api/extract",
        files=[("files", ("huge.txt", oversized, "text/plain"))],
    )
    assert res.status_code == 400
    assert "exceeds maximum" in res.json()["detail"].lower()


@pytest.mark.anyio
async def test_indented_summary_bom_and_keyword_prefixed_line_items() -> None:
    raw_txt = (
        "\ufeff  Vendor: Summit Tax & Audit LLP\n"
        "  Bill To: BrightPath Analytics LLC\n"
        "  Invoice Number: STA-2026-88\n"
        "  Issue Date: 2026-12-12\n"
        "  Due Date: 2027-01-11\n"
        "  Currency: USD\n"
        "  Description Qty Unit Price Amount\n"
        "  Tax Advisory & Filing Services 4 $250.00 $1,000.00\n"
        "  Total Security Monitoring Plan 2 $120.00 $240.00\n"
        "    Subtotal: $1,240.00\n"
        "    Tax (10%): $124.00\n"
        "    Total Due: $1,364.00\n"
    ).encode("utf-8")

    rec = await extract_invoice(raw_txt, "summit_tax.txt")
    assert rec.vendor_name == "Summit Tax & Audit LLP"
    assert len(rec.line_items) == 2
    assert rec.line_items[0].description == "Tax Advisory & Filing Services"
    assert rec.line_items[1].description == "Total Security Monitoring Plan"
    assert rec.subtotal == 1240.0
    assert rec.tax == 124.0
    assert rec.total == 1364.0
    assert rec.audit.math_verified is True


@pytest.mark.anyio
async def test_vnd_whole_numbers_and_hyphenated_keyword_line_items() -> None:
    vnd_txt = (
        "Vendor: VietCloud Infrastructure JSC\n"
        "Bill To: Hanoi AI Labs\n"
        "Invoice Number: VC-2026-09\n"
        "Issue Date: 2026-12-15\n"
        "Due Date: 2027-01-15\n"
        "Currency: VND\n"
        "Tax-Exempt Consulting Services 2 ₫500,000 ₫1,000,000\n"
        "Vendor-Managed Cloud Backup 1 ₫300,000 ₫300,000\n"
        "Subtotal: ₫1,300,000\n"
        "VAT (0%): ₫0\n"
        "Total Due: ₫1,300,000\n"
    ).encode("utf-8")

    rec = await extract_invoice(vnd_txt, "vietcloud_vnd.txt")
    assert rec.currency == "VND"
    assert len(rec.line_items) == 2
    assert rec.line_items[0].description == "Tax-Exempt Consulting Services"
    assert rec.line_items[1].description == "Vendor-Managed Cloud Backup"
    assert rec.total == 1300000.0
    assert rec.audit.math_verified is True


@pytest.mark.anyio
async def test_hyphenated_items_do_not_hijack_vendor_tax_or_total() -> None:
    raw_txt = (
        "Atlas Financial Partners LLC\n"
        "Bill To: BrightPath Analytics LLC\n"
        "Invoice Number: AFP-2026-44\n"
        "Issue Date: 2026-12-16\n"
        "Due Date: 2027-01-15\n"
        "Currency: USD\n"
        "Vendor-Managed Cloud Backup 1 $300.00 $300.00\n"
        "Tax-1099 Filing Services 1 $200.00 $200.00\n"
        "Total-360 Security Audit 1 $500.00 $500.00\n"
        "Subtotal: $1,000.00\n"
        "Tax (8%): $80.00\n"
        "Total: $1,080.00\n"
    ).encode("utf-8")

    rec = await extract_invoice(raw_txt, "atlas_hyphenated.txt")
    assert rec.vendor_name == "Atlas Financial Partners LLC"
    assert len(rec.line_items) == 3
    assert rec.subtotal == 1000.0
    assert rec.tax == 80.0
    assert rec.total == 1080.0
    assert rec.audit.math_verified is True


@pytest.mark.anyio
async def test_plain_text_invoice_extraction_and_csv_helper() -> None:
    raw_txt = (
        "Vendor: Horizon Legal Partners\n"
        "Bill To: BrightPath Analytics LLC\n"
        "Invoice Number: HLP-2026-77\n"
        "Issue Date: 2026-12-10\n"
        "Due Date: 2027-01-09\n"
        "Currency: USD\n"
        "Description Qty Unit Price Amount\n"
        "IP Patent Filing Advisory 4 $350.00 $1,400.00\n"
        "Subtotal: $1,400.00\n"
        "Tax (0%): $0.00\n"
        "Total Due: $1,400.00\n"
    ).encode("utf-8")

    record = await extract_invoice(raw_txt, "horizon_legal.txt")
    assert record.vendor_name == "Horizon Legal Partners"
    assert record.invoice_number == "HLP-2026-77"
    assert record.audit.math_verified is True

    csv_output = export_invoices_csv([record])
    assert "HLP-2026-77" in csv_output
    assert "VERIFIED" in csv_output


def test_frontend_dropzone_a11y_and_audit_tolerance_invariants(client: TestClient) -> None:
    html_res = client.get("/")
    assert html_res.status_code == 200
    html = html_res.text
    assert '<div id="dropzone" class="dropzone">' in html
    assert '<button type="button" id="dropzone-trigger" class="dropzone-left">' in html
    assert 'onclick="event.stopPropagation()"' not in html
    assert 'id="prefer-llm" class="switch-input" role="switch"' in html

    js_res = client.get("/static/app.js")
    assert js_res.status_code == 200
    js = js_res.text
    assert "const AUDIT_TOLERANCE = 0.02;" in js
    assert 'aria-current="true"' in js
    assert "<tr " not in js or 'aria-selected="' not in js.split("function renderTable()")[1].split("function renderInspector()")[0]
    assert "if (await loadSamples({ resetFilter: true }))" in js
