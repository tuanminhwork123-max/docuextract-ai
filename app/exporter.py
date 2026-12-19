"""Styled multi-sheet Excel (.xlsx) and RFC-4180 CSV export with formula-injection protection."""

from __future__ import annotations

import csv
import io
from typing import Any

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.models import InvoiceRecord

DANGEROUS_FORMULA_PREFIXES = ("=", "+", "-", "@")

NAVY_HEADER_FILL = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
VERIFIED_FILL = PatternFill(start_color="ECFDF5", end_color="ECFDF5", fill_type="solid")
DISCREPANCY_FILL = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Calibri", size=10, color="0F172A")
VERIFIED_FONT = Font(name="Calibri", size=10, bold=True, color="059669")
DISCREPANCY_FONT = Font(name="Calibri", size=10, bold=True, color="D97706")

THIN_BORDER_SIDE = Side(border_style="thin", color="E2E8F0")
CELL_BORDER = Border(
    left=THIN_BORDER_SIDE,
    right=THIN_BORDER_SIDE,
    top=THIN_BORDER_SIDE,
    bottom=THIN_BORDER_SIDE,
)

MONEY_FORMAT = "#,##0.00"
CONFIDENCE_FORMAT = "0%"


def sanitize_cell(val: Any) -> Any:
    """Prevent spreadsheet CSV/Excel formula injection and strip XML-illegal control characters.

    Removes ASCII control characters rejected by openpyxl (e.g. NUL, form-feed) before
    checking whether the value starts with ``=``, ``+``, ``-``, or ``@`` (even after
    leading whitespace), prefixing dangerous cells with a single apostrophe ``'``.
    """
    if isinstance(val, str):
        cleaned = ILLEGAL_CHARACTERS_RE.sub("", val)
        stripped = cleaned.lstrip(" \t\r\n")
        if stripped.startswith(DANGEROUS_FORMULA_PREFIXES):
            return f"'{cleaned}"
        return cleaned
    return val


def _apply_header_style(ws, headers: list[str]) -> None:
    ws.append(headers)
    ws.row_dimensions[1].height = 26
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = NAVY_HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="left", vertical="center")
        cell.border = CELL_BORDER
    ws.freeze_panes = "A2"


def _autofit_columns(ws, min_width: int = 12, max_width: int = 44) -> None:
    for col_idx, column_cells in enumerate(ws.columns, start=1):
        max_len = 0
        for cell in column_cells:
            val_str = "" if cell.value is None else str(cell.value)
            max_len = max(max_len, len(val_str))
        ws.column_dimensions[get_column_letter(col_idx)].width = max(
            min_width, min(max_width, max_len + 4)
        )


def export_invoices_xlsx(records: list[InvoiceRecord]) -> bytes:
    """Export extracted invoices to a styled two-sheet Excel workbook (.xlsx)."""
    wb = Workbook()

    # Sheet 1: Invoices_Summary
    ws_summary = wb.active
    ws_summary.title = "Invoices_Summary"
    summary_headers = [
        "Invoice Number",
        "Vendor Name",
        "Customer Name",
        "Issue Date",
        "Due Date",
        "Currency",
        "Subtotal",
        "Tax",
        "Total",
        "Expected Total",
        "Audit Delta",
        "Audit Status",
        "Confidence",
        "Engine",
        "Source File",
        "Audit Notes",
    ]
    _apply_header_style(ws_summary, summary_headers)

    money_cols_summary = {7, 8, 9, 10, 11}
    for row_idx, rec in enumerate(records, start=2):
        status = "VERIFIED" if rec.audit.math_verified else "DISCREPANCY"
        notes = "; ".join(rec.audit.warnings) if rec.audit.warnings else "Arithmetic verified"
        row_values = [
            sanitize_cell(rec.invoice_number),
            sanitize_cell(rec.vendor_name),
            sanitize_cell(rec.customer_name),
            sanitize_cell(rec.issue_date),
            sanitize_cell(rec.due_date),
            sanitize_cell(rec.currency),
            rec.subtotal,
            rec.tax,
            rec.total,
            rec.audit.expected_total,
            rec.audit.delta,
            status,
            rec.confidence,
            sanitize_cell(rec.engine),
            sanitize_cell(rec.filename),
            sanitize_cell(notes),
        ]
        ws_summary.append(row_values)
        ws_summary.row_dimensions[row_idx].height = 22
        is_zebra = row_idx % 2 == 1

        for col_idx in range(1, len(summary_headers) + 1):
            cell = ws_summary.cell(row=row_idx, column=col_idx)
            cell.font = BODY_FONT
            cell.border = CELL_BORDER
            if is_zebra:
                cell.fill = ZEBRA_FILL
            if col_idx in money_cols_summary:
                cell.number_format = MONEY_FORMAT
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx == 13:
                cell.number_format = CONFIDENCE_FORMAT
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif col_idx == 12:
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if status == "VERIFIED":
                    cell.fill = VERIFIED_FILL
                    cell.font = VERIFIED_FONT
                else:
                    cell.fill = DISCREPANCY_FILL
                    cell.font = DISCREPANCY_FONT
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    _autofit_columns(ws_summary)

    # Sheet 2: Line_Items
    ws_lines = wb.create_sheet(title="Line_Items")
    line_headers = [
        "Invoice Number",
        "Vendor Name",
        "Currency",
        "Line #",
        "Description",
        "Quantity",
        "Unit Price",
        "Amount",
        "Audit Status",
    ]
    _apply_header_style(ws_lines, line_headers)

    line_row_idx = 2
    for rec in records:
        status = "VERIFIED" if rec.audit.math_verified else "DISCREPANCY"
        for idx, item in enumerate(rec.line_items, start=1):
            ws_lines.append(
                [
                    sanitize_cell(rec.invoice_number),
                    sanitize_cell(rec.vendor_name),
                    sanitize_cell(rec.currency),
                    idx,
                    sanitize_cell(item.description),
                    item.quantity,
                    item.unit_price,
                    item.amount,
                    status,
                ]
            )
            ws_lines.row_dimensions[line_row_idx].height = 21
            is_zebra = line_row_idx % 2 == 1
            for col_idx in range(1, len(line_headers) + 1):
                cell = ws_lines.cell(row=line_row_idx, column=col_idx)
                cell.font = BODY_FONT
                cell.border = CELL_BORDER
                if is_zebra:
                    cell.fill = ZEBRA_FILL
                if col_idx in {7, 8}:
                    cell.number_format = MONEY_FORMAT
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_idx in {4, 6}:
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                elif col_idx == 9:
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                    if status == "VERIFIED":
                        cell.fill = VERIFIED_FILL
                        cell.font = VERIFIED_FONT
                    else:
                        cell.fill = DISCREPANCY_FILL
                        cell.font = DISCREPANCY_FONT
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")
            line_row_idx += 1

    _autofit_columns(ws_lines)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_invoices_csv(records: list[InvoiceRecord]) -> str:
    """Export extracted invoice summary records to RFC-4180 CSV with formula sanitization."""
    output = io.StringIO()
    writer = csv.writer(output, dialect="excel", lineterminator="\r\n")
    writer.writerow(
        [
            "invoice_number",
            "vendor_name",
            "customer_name",
            "issue_date",
            "due_date",
            "currency",
            "subtotal",
            "tax",
            "total",
            "expected_total",
            "audit_delta",
            "audit_status",
            "confidence",
            "engine",
            "filename",
            "audit_warnings",
        ]
    )
    for rec in records:
        status = "VERIFIED" if rec.audit.math_verified else "DISCREPANCY"
        warnings = "; ".join(rec.audit.warnings)
        writer.writerow(
            [
                sanitize_cell(rec.invoice_number),
                sanitize_cell(rec.vendor_name),
                sanitize_cell(rec.customer_name),
                sanitize_cell(rec.issue_date),
                sanitize_cell(rec.due_date),
                sanitize_cell(rec.currency),
                f"{rec.subtotal:.2f}",
                f"{rec.tax:.2f}",
                f"{rec.total:.2f}",
                f"{rec.audit.expected_total:.2f}",
                f"{rec.audit.delta:.2f}",
                status,
                f"{rec.confidence:.2f}",
                sanitize_cell(rec.engine),
                sanitize_cell(rec.filename),
                sanitize_cell(warnings),
            ]
        )
    return output.getvalue()
