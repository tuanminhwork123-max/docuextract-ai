"""Comprehensive test suite for DocuExtract AI."""

from __future__ import annotations

import io
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from openpyxl import load_workbook
import pytest
import respx

from app.exporter import export_invoices_csv, export_invoices_xlsx, sanitize_cell
from app.extractor import GEMINI_ENDPOINT, extract_invoice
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
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    respx.post(GEMINI_ENDPOINT).mock(
        return_value=httpx.Response(503, json={"error": {"message": "Service Unavailable"}})
    )

    pdf_bytes = (SAMPLES_DIR / "acme_cloud_invoice_2026.pdf").read_bytes()
    res = client.post(
        "/api/extract",
        files=[("files", ("acme_cloud_invoice_2026.pdf", pdf_bytes, "application/pdf"))],
        data={"prefer_llm": "true"},
    )
    assert res.status_code == 200
    rec = res.json()["records"][0]
    assert rec["engine"] == "deterministic-hybrid"
    assert rec["invoice_number"] == "INV-2026-0841"
    assert rec["audit"]["math_verified"] is True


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
