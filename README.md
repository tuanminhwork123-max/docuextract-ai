# DocuExtract AI — Batch PDF Invoice Extractor & Arithmetic Audit Studio

**DocuExtract AI** is a production-minded FastAPI web application for finance and operations teams that turns multi-vendor PDF and text invoices into verified, ERP-ready spreadsheets. Every uploaded invoice is parsed into strict Pydantic v2 models, checked by an **automated accounting arithmetic auditor** (`line_items_sum == subtotal` and `subtotal + tax == total`), and exported to **styled multi-sheet Excel (`.xlsx`), RFC-4180 CSV, and JSON** with built-in spreadsheet formula-injection sanitization.

![DocuExtract AI Studio](docs/screenshots/dashboard.png)

## Key Capabilities

- **Batch PDF & TXT Extraction:** Upload multiple invoices at once (up to 10 MB per file) with strict extension, empty-file, and corrupted-PDF validation.
- **Automated Arithmetic Audit:** Flags line-item calculation mismatches, subtotal discrepancies, and overcharges/undercharges (e.g., catching an intentional **+$45.00** vendor billing error in `apex_supply_discrepancy.pdf`).
- **Deterministic-First Hybrid Engine:** Runs zero-cost, instant deterministic extraction out of the box, with optional **Gemini 2.5 Flash** structured JSON schema mode (`GEMINI_API_KEY`) that gracefully falls back to `deterministic-hybrid` on network or 5xx errors.
- **Styled Multi-Sheet Excel & Safe CSV Export:** Generates a two-sheet workbook (`Invoices_Summary` + `Line_Items`) with deep-navy headers, currency formatting (`#,##0.00`), status highlighting (`VERIFIED` / `DISCREPANCY`), and OWASP CSV/Excel formula-injection protection (`=`, `+`, `-`, `@` prefixed with `'`).
- **Executive FinTech Audit Studio UI:** Pre-loaded with 3 deterministic sample invoices (USD & EUR) so reviewers can inspect verified vs. flagged records and export spreadsheets immediately.

## Architecture

```mermaid
flowchart LR
    A["Batch PDF / TXT Upload<br/>(FastAPI Multipart)"] --> B["Upload Validator<br/>(Ext, 10MB Cap, pypdf)"]
    B --> C{"Gemini 2.5 Flash<br/>Enabled & Key Set?"}
    C -- Yes --> D["Gemini REST API<br/>(Strict JSON Schema)"]
    D -- "5xx / Timeout Fallback" --> E["Deterministic Hybrid Parser"]
    C -- No --> E
    D -- Success --> F["Arithmetic Audit Engine<br/>(Lines == Sub, Sub + Tax == Total)"]
    E --> F
    F --> G["Pydantic v2 InvoiceRecord<br/>+ AuditReport"]
    G --> H["FinTech Audit Studio UI"]
    G --> I["Formula-Safe Exporters<br/>(.xlsx 2-Sheet / .csv / .json)"]
```

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/` | Serves the FinTech Accounting Audit Studio web UI |
| `GET` | `/api/health` | Service health check, sample count, and Gemini key status |
| `GET` | `/api/samples` | Returns the pre-extracted 3-invoice demonstration batch |
| `POST` | `/api/extract` | Accepts multipart `files` (`.pdf`, `.txt`) + optional `prefer_llm` flag |
| `POST` | `/api/export/xlsx` | Returns styled 2-sheet Excel workbook (`Invoices_Summary` & `Line_Items`) |
| `POST` | `/api/export/csv` | Returns formula-sanitized RFC-4180 CSV file |

## Quickstart (Local)

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure Gemini API key for LLM mode
cp .env.example .env

# 3. Generate deterministic sample invoices (also auto-runs on startup)
python scripts/generate_samples.py

# 4. Run the application
uvicorn app.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

## Running Tests

```bash
pytest tests -v
```

## Deploying to Render

This repository includes a production `Dockerfile` and `render.yaml` Blueprint:

1. Push this repository to GitHub or GitLab.
2. In the [Render Dashboard](https://dashboard.render.com/), choose **New + -> Blueprint** and select the repository.
3. Render automatically provisions the Docker web service with `/api/health` health checks.
4. Optionally add `GEMINI_API_KEY` in the Render Environment tab to enable Gemini 2.5 Flash extraction alongside the deterministic engine.
