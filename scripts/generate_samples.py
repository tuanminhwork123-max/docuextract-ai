"""Deterministic sample PDF invoice generator for DocuExtract AI.

Generates three realistic commercial PDF invoices inside ``samples/``:
1. ``acme_cloud_invoice_2026.pdf`` — USD cloud infrastructure invoice (math verified).
2. ``nordic_freight_logistics.pdf`` — EUR logistics & customs invoice (math verified).
3. ``apex_supply_discrepancy.pdf`` — USD hardware invoice with an intentional +45.00 overcharge.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "samples"


@dataclass(frozen=True)
class SampleLineItem:
    description: str
    quantity: float
    unit_price: float
    amount: float


@dataclass(frozen=True)
class SampleInvoiceSpec:
    filename: str
    vendor_name: str
    vendor_address: str
    vendor_tax_id: str
    customer_name: str
    customer_address: str
    invoice_number: str
    issue_date: str
    due_date: str
    currency: str
    currency_symbol: str
    tax_label: str
    line_items: tuple[SampleLineItem, ...]
    subtotal: float
    tax: float
    total: float
    notes: str


SAMPLE_SPECS: tuple[SampleInvoiceSpec, ...] = (
    SampleInvoiceSpec(
        filename="acme_cloud_invoice_2026.pdf",
        vendor_name="Acme Cloud Infrastructure Inc.",
        vendor_address="548 Market Street, Suite 41200, San Francisco, CA 94104, USA",
        vendor_tax_id="EIN 84-2910482",
        customer_name="BrightPath Analytics LLC",
        customer_address="200 Congress Ave, Floor 14, Austin, TX 78701, USA",
        invoice_number="INV-2026-0841",
        issue_date="2026-11-15",
        due_date="2026-12-15",
        currency="USD",
        currency_symbol="$",
        tax_label="Sales Tax (10%)",
        line_items=(
            SampleLineItem("GPU Cluster Compute (H100 8x Node - 160 hrs)", 160, 24.50, 3920.00),
            SampleLineItem("Vector DB Managed Storage (2 TB Dedicated)", 2, 420.00, 840.00),
            SampleLineItem("Priority Enterprise SLA & 24/7 Support", 1, 650.00, 650.00),
        ),
        subtotal=5410.00,
        tax=541.00,
        total=5951.00,
        notes="Payment Terms: Net 30 via ACH or Wire Transfer. Reference INV-2026-0841.",
    ),
    SampleInvoiceSpec(
        filename="nordic_freight_logistics.pdf",
        vendor_name="Nordic Freight & Customs AB",
        vendor_address="Skeppsbron 4, SE-411 21 Gothenburg, Sweden",
        vendor_tax_id="VAT SE556891042101",
        customer_name="Vanguard Retail GmbH",
        customer_address="Am Sandtorkai 50, 20457 Hamburg, Germany",
        invoice_number="NF-2026-3109",
        issue_date="2026-11-22",
        due_date="2026-12-22",
        currency="EUR",
        currency_symbol="EUR ",
        tax_label="VAT (19%)",
        line_items=(
            SampleLineItem("40ft Reefer Container Sea Freight (GOT-HAM)", 2, 1850.00, 3700.00),
            SampleLineItem("EU Customs Brokerage & HS Tariff Clearance", 1, 480.00, 480.00),
            SampleLineItem("Cold-Chain Port Handling & Terminal Security", 4, 165.00, 660.00),
            SampleLineItem("Inland Intermodal Drayage Delivery", 2, 310.00, 620.00),
        ),
        subtotal=5460.00,
        tax=1037.40,
        total=6497.40,
        notes="SEPA IBAN settlement within 30 days. Incoterms: CIF Hamburg.",
    ),
    SampleInvoiceSpec(
        filename="apex_supply_discrepancy.pdf",
        vendor_name="Apex Office Hardware Ltd.",
        vendor_address="1120 W Fulton Market, Suite 300, Chicago, IL 60607, USA",
        vendor_tax_id="EIN 36-4819203",
        customer_name="BrightPath Analytics LLC",
        customer_address="200 Congress Ave, Floor 14, Austin, TX 78701, USA",
        invoice_number="APX-99204",
        issue_date="2026-12-01",
        due_date="2026-12-31",
        currency="USD",
        currency_symbol="$",
        tax_label="Tax (8%)",
        line_items=(
            SampleLineItem("27-inch 4K IPS Ergonomic Monitor (ProSeries)", 6, 415.00, 2490.00),
            SampleLineItem("Thunderbolt 4 Universal Docking Station", 6, 195.00, 1170.00),
            SampleLineItem("Mechanical Wireless Keyboard & Mouse Kit", 8, 120.00, 960.00),
        ),
        subtotal=4620.00,
        tax=369.60,
        total=5034.60,  # Intentional +45.00 USD overcharge (expected 4,989.60)
        notes="Hardware fulfillment order #PO-2026-4412. Standard 30-day return warranty.",
    ),
)


def _fmt_money(symbol: str, value: float) -> str:
    return f"{symbol}{value:,.2f}"


def _fmt_qty(value: float) -> str:
    return f"{int(value)}" if float(value).is_integer() else f"{value:g}"


def render_invoice_pdf(spec: SampleInvoiceSpec, output_path: Path) -> None:
    """Render a crisp, structured commercial invoice PDF using ReportLab."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(output_path), pagesize=LETTER)
    width, height = LETTER

    navy = colors.HexColor("#0F172A")
    slate = colors.HexColor("#475569")
    border = colors.HexColor("#CBD5E1")
    surface = colors.HexColor("#F8FAFC")
    accent = colors.HexColor("#1D4ED8")

    margin = 0.75 * inch
    y = height - 0.75 * inch

    # Top header banner bar
    c.setFillColor(navy)
    c.rect(0, height - 12, width, 12, fill=1, stroke=0)

    # Vendor block
    c.setFillColor(navy)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(margin, y, f"Vendor: {spec.vendor_name}")
    c.setFont("Helvetica", 9.5)
    c.setFillColor(slate)
    c.drawString(margin, y - 16, spec.vendor_address)
    c.drawString(margin, y - 30, f"Tax ID: {spec.vendor_tax_id}")

    # Invoice badge on right
    c.setFillColor(accent)
    c.setFont("Helvetica-Bold", 20)
    c.drawRightString(width - margin, y, "INVOICE")

    # Metadata block
    y -= 62
    c.setFillColor(surface)
    c.setStrokeColor(border)
    c.roundRect(margin, y - 66, width - 2 * margin, 74, 4, fill=1, stroke=1)

    c.setFillColor(navy)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(margin + 12, y - 10, f"Bill To: {spec.customer_name}")
    c.setFont("Helvetica", 9)
    c.setFillColor(slate)
    c.drawString(margin + 12, y - 26, spec.customer_address)
    c.drawString(margin + 12, y - 42, f"Currency: {spec.currency}")

    right_col_x = width - margin - 210
    c.setFillColor(navy)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(right_col_x, y - 10, f"Invoice Number: {spec.invoice_number}")
    c.setFont("Helvetica", 9)
    c.drawString(right_col_x, y - 26, f"Issue Date: {spec.issue_date}")
    c.drawString(right_col_x, y - 42, f"Due Date: {spec.due_date}")

    # Line items table header
    y -= 98
    table_width = width - 2 * margin
    c.setFillColor(navy)
    c.rect(margin, y - 6, table_width, 24, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 9.5)
    col_desc = margin + 10
    col_qty = margin + 275
    col_unit = margin + 355
    col_amt = width - margin - 10

    c.drawString(col_desc, y + 2, "Description")
    c.drawRightString(col_qty, y + 2, "Qty")
    c.drawRightString(col_unit, y + 2, "Unit Price")
    c.drawRightString(col_amt, y + 2, "Amount")

    # Line item rows
    y -= 28
    c.setFont("Helvetica", 9.5)
    for idx, item in enumerate(spec.line_items):
        if idx % 2 == 1:
            c.setFillColor(surface)
            c.rect(margin, y - 6, table_width, 22, fill=1, stroke=0)
        c.setFillColor(navy)
        c.drawString(col_desc, y + 1, item.description)
        c.drawRightString(col_qty, y + 1, _fmt_qty(item.quantity))
        c.drawRightString(col_unit, y + 1, _fmt_money(spec.currency_symbol, item.unit_price))
        c.drawRightString(col_amt, y + 1, _fmt_money(spec.currency_symbol, item.amount))
        c.setStrokeColor(border)
        c.line(margin, y - 6, width - margin, y - 6)
        y -= 24

    # Totals summary box
    y -= 18
    totals_label_x = width - margin - 200
    c.setFont("Helvetica", 10)
    c.setFillColor(slate)
    c.drawString(totals_label_x, y, "Subtotal:")
    c.setFillColor(navy)
    c.drawRightString(col_amt, y, _fmt_money(spec.currency_symbol, spec.subtotal))

    y -= 20
    c.setFillColor(slate)
    c.drawString(totals_label_x, y, f"{spec.tax_label}:")
    c.setFillColor(navy)
    c.drawRightString(col_amt, y, _fmt_money(spec.currency_symbol, spec.tax))

    y -= 10
    c.setStrokeColor(navy)
    c.setLineWidth(1.2)
    c.line(totals_label_x, y, width - margin, y)

    y -= 20
    c.setFont("Helvetica-Bold", 11.5)
    c.setFillColor(navy)
    c.drawString(totals_label_x, y, "Total Due:")
    c.drawRightString(col_amt, y, _fmt_money(spec.currency_symbol, spec.total))

    # Footer notes
    c.setLineWidth(0.5)
    c.setStrokeColor(border)
    c.line(margin, 1.15 * inch, width - margin, 1.15 * inch)
    c.setFont("Helvetica", 8.5)
    c.setFillColor(slate)
    c.drawString(margin, 0.95 * inch, spec.notes)
    c.drawString(margin, 0.78 * inch, "Generated for DocuExtract AI Portfolio Verification Suite.")

    c.showPage()
    c.save()


def generate_all_samples(target_dir: Path = SAMPLES_DIR, specs: Iterable[SampleInvoiceSpec] = SAMPLE_SPECS) -> list[Path]:
    """Generate all deterministic sample invoice PDFs and return their paths."""
    created: list[Path] = []
    for spec in specs:
        dest = target_dir / spec.filename
        render_invoice_pdf(spec, dest)
        created.append(dest)
    return created


if __name__ == "__main__":
    paths = generate_all_samples()
    for p in paths:
        print(f"Generated: {p}")
