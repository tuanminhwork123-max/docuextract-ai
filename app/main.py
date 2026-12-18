"""FastAPI application entrypoint for DocuExtract AI."""

from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
from typing import Union

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.exporter import export_invoices_csv, export_invoices_xlsx
from app.extractor import MAX_FILE_SIZE_BYTES, build_batch_response, extract_invoice
from app.models import BatchExtractionResponse, ExportPayload, InvoiceRecord
from scripts.generate_samples import SAMPLE_SPECS, SAMPLES_DIR, generate_all_samples

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


async def _load_sample_records() -> list[InvoiceRecord]:
    """Ensure sample PDFs exist and pre-extract them in deterministic order."""
    missing = [spec for spec in SAMPLE_SPECS if not (SAMPLES_DIR / spec.filename).exists()]
    if missing:
        generate_all_samples(SAMPLES_DIR)

    records: list[InvoiceRecord] = []
    for spec in SAMPLE_SPECS:
        pdf_path = SAMPLES_DIR / spec.filename
        record = await extract_invoice(
            file_bytes=pdf_path.read_bytes(),
            filename=pdf_path.name,
            api_key=None,
            prefer_llm=False,
        )
        records.append(record)
    return records


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.sample_records = await _load_sample_records()
    yield


app = FastAPI(
    title="DocuExtract AI",
    description="Batch PDF Invoice & Receipt Data Extractor with Arithmetic Audit Verification",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _unwrap_records(payload: Union[ExportPayload, list[InvoiceRecord]]) -> list[InvoiceRecord]:
    if isinstance(payload, ExportPayload):
        return payload.records
    return payload


@app.get("/", include_in_schema=False)
async def serve_dashboard() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health_check() -> dict[str, object]:
    sample_records: list[InvoiceRecord] = getattr(app.state, "sample_records", [])
    return {
        "status": "ok",
        "service": "DocuExtract AI",
        "version": "1.0.0",
        "samples_loaded": len(sample_records),
        "gemini_configured": bool(os.getenv("GEMINI_API_KEY")),
    }


@app.get("/api/samples", response_model=BatchExtractionResponse)
async def get_sample_batch() -> BatchExtractionResponse:
    sample_records: list[InvoiceRecord] = getattr(app.state, "sample_records", [])
    if not sample_records:
        sample_records = await _load_sample_records()
        app.state.sample_records = sample_records
    return build_batch_response(sample_records)


@app.post("/api/extract", response_model=BatchExtractionResponse)
async def extract_batch(
    files: list[UploadFile] = File(...),
    prefer_llm: bool = Form(False),
) -> BatchExtractionResponse:
    if not files:
        raise HTTPException(status_code=400, detail="At least one invoice file is required.")

    api_key = os.getenv("GEMINI_API_KEY")
    records: list[InvoiceRecord] = []

    for upload in files:
        filename = upload.filename or ""
        file_bytes = await upload.read(MAX_FILE_SIZE_BYTES + 1)
        try:
            record = await extract_invoice(
                file_bytes=file_bytes,
                filename=filename,
                api_key=api_key,
                prefer_llm=prefer_llm,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        records.append(record)

    return build_batch_response(records)


@app.post("/api/export/xlsx")
async def export_xlsx(payload: Union[ExportPayload, list[InvoiceRecord]]) -> Response:
    records = _unwrap_records(payload)
    if not records:
        raise HTTPException(status_code=400, detail="No invoice records provided for export.")
    workbook_bytes = export_invoices_xlsx(records)
    return Response(
        content=workbook_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="docuextract_invoices.xlsx"'},
    )


@app.post("/api/export/csv")
async def export_csv(payload: Union[ExportPayload, list[InvoiceRecord]]) -> Response:
    records = _unwrap_records(payload)
    if not records:
        raise HTTPException(status_code=400, detail="No invoice records provided for export.")
    csv_text = export_invoices_csv(records)
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="docuextract_invoices.csv"'},
    )
