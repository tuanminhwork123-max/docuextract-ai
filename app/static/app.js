(() => {
  const state = {
    records: [],
    selectedId: null,
    filter: "all",
  };

  const CURRENCY_PREFIX = {
    USD: "$",
    EUR: "€",
    GBP: "£",
    VND: "₫",
  };

  const FX_TO_USD = {
    USD: 1.0,
    EUR: 1.08,
    GBP: 1.27,
    VND: 0.00004,
  };

  const el = {
    statusBanner: document.getElementById("status-banner"),
    fileInput: document.getElementById("file-input"),
    dropzone: document.getElementById("dropzone"),
    preferLlm: document.getElementById("prefer-llm"),
    btnUpload: document.getElementById("btn-upload"),
    btnResetDemo: document.getElementById("btn-reset-demo"),
    btnExportXlsx: document.getElementById("btn-export-xlsx"),
    btnExportCsv: document.getElementById("btn-export-csv"),
    btnExportJson: document.getElementById("btn-export-json"),

    kpiTotalDocs: document.getElementById("kpi-total-docs"),
    kpiLineItems: document.getElementById("kpi-line-items"),
    kpiVerified: document.getElementById("kpi-verified"),
    kpiVerifiedRate: document.getElementById("kpi-verified-rate"),
    kpiDiscrepancies: document.getElementById("kpi-discrepancies"),
    kpiDeltaSummary: document.getElementById("kpi-delta-summary"),
    kpiTotalValue: document.getElementById("kpi-total-value"),

    countAll: document.getElementById("count-all"),
    countVerified: document.getElementById("count-verified"),
    countDiscrepancy: document.getElementById("count-discrepancy"),
    tableBody: document.getElementById("invoice-table-body"),

    detailVendor: document.getElementById("detail-vendor"),
    detailInvoiceNo: document.getElementById("detail-invoice-no"),
    detailFilename: document.getElementById("detail-filename"),
    detailStatusBadge: document.getElementById("detail-status-badge"),
    detailConfidenceBadge: document.getElementById("detail-confidence-badge"),
    detailCustomer: document.getElementById("detail-customer"),
    detailIssueDate: document.getElementById("detail-issue-date"),
    detailDueDate: document.getElementById("detail-due-date"),
    detailCurrencyEngine: document.getElementById("detail-currency-engine"),

    auditBox: document.getElementById("audit-box"),
    auditIcon: document.getElementById("audit-icon"),
    auditTitle: document.getElementById("audit-title"),
    auditSubtitle: document.getElementById("audit-subtitle"),
    auditDeltaPill: document.getElementById("audit-delta-pill"),
    auditLinesSum: document.getElementById("audit-lines-sum"),
    auditExpectedTotal: document.getElementById("audit-expected-total"),
    auditPrintedTotal: document.getElementById("audit-printed-total"),
    auditWarnings: document.getElementById("audit-warnings"),

    detailLineCount: document.getElementById("detail-line-count"),
    detailLineItems: document.getElementById("detail-line-items"),
    detailSubtotal: document.getElementById("detail-subtotal"),
    detailTax: document.getElementById("detail-tax"),
    detailTotal: document.getElementById("detail-total"),
  };

  function formatMoney(amount, currency = "USD") {
    const code = (currency || "USD").toUpperCase();
    const prefix = CURRENCY_PREFIX[code] || `${code} `;
    const sign = amount < 0 ? "-" : "";
    const absVal = Math.abs(Number(amount) || 0).toLocaleString("en-US", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    return `${sign}${prefix}${absVal}`;
  }

  function formatSignedDelta(delta, currency = "USD") {
    const num = Number(delta) || 0;
    if (Math.abs(num) < 0.005) {
      return `Δ ${formatMoney(0, currency)}`;
    }
    const sign = num > 0 ? "+" : "-";
    return `Δ ${sign}${formatMoney(Math.abs(num), currency)}`;
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function showStatus(message, type = "success") {
    el.statusBanner.textContent = message;
    el.statusBanner.className = `status-banner ${type}`;
    el.statusBanner.classList.remove("hidden");
    clearTimeout(showStatus._timer);
    showStatus._timer = setTimeout(() => {
      el.statusBanner.classList.add("hidden");
    }, 5500);
  }

  function updateKpis() {
    const totalDocs = state.records.length;
    const verified = state.records.filter((r) => r.audit.math_verified).length;
    const discrepancies = totalDocs - verified;
    const lineItemsCount = state.records.reduce((acc, r) => acc + r.line_items.length, 0);
    const totalUsd = state.records.reduce(
      (acc, r) => acc + r.total * (FX_TO_USD[r.currency] || 1.0),
      0
    );
    const totalVarianceUsd = state.records.reduce(
      (acc, r) => acc + r.audit.delta * (FX_TO_USD[r.currency] || 1.0),
      0
    );

    el.kpiTotalDocs.textContent = `${totalDocs}`;
    el.kpiLineItems.textContent = `${lineItemsCount} structured line items extracted`;
    el.kpiVerified.textContent = `${verified}`;
    const rate = totalDocs ? Math.round((verified / totalDocs) * 100) : 0;
    el.kpiVerifiedRate.textContent = `${rate}% clean arithmetic pass rate`;
    el.kpiDiscrepancies.textContent = `${discrepancies}`;
    if (discrepancies > 0) {
      const sign = totalVarianceUsd >= 0 ? "+" : "-";
      el.kpiDeltaSummary.textContent = `${sign}${formatMoney(Math.abs(totalVarianceUsd), "USD")} net variance detected`;
    } else {
      el.kpiDeltaSummary.textContent = "All batch totals reconciled";
    }
    el.kpiTotalValue.textContent = formatMoney(totalUsd, "USD");

    el.countAll.textContent = `${totalDocs}`;
    el.countVerified.textContent = `${verified}`;
    el.countDiscrepancy.textContent = `${discrepancies}`;
  }

  function getFilteredRecords() {
    if (state.filter === "verified") {
      return state.records.filter((r) => r.audit.math_verified);
    }
    if (state.filter === "discrepancy") {
      return state.records.filter((r) => !r.audit.math_verified);
    }
    return state.records;
  }

  function renderTable() {
    const rows = getFilteredRecords();
    if (!rows.length) {
      el.tableBody.innerHTML =
        '<tr><td colspan="5" class="empty-cell">No invoices match this filter. Upload PDFs or reset samples.</td></tr>';
      return;
    }

    el.tableBody.innerHTML = rows
      .map((rec) => {
        const isSelected = rec.id === state.selectedId;
        const statusBadge = rec.audit.math_verified
          ? '<span class="badge badge-verified">✓ Verified</span>'
          : `<span class="badge badge-discrepancy">! ${escapeHtml(formatSignedDelta(rec.audit.delta, rec.currency))}</span>`;

        return `
          <tr data-id="${escapeHtml(rec.id)}" class="${isSelected ? "selected" : ""}">
            <td>
              <div class="inv-primary mono">${escapeHtml(rec.invoice_number)}</div>
              <div class="inv-sub">${escapeHtml(rec.filename)}</div>
            </td>
            <td>
              <div class="inv-primary">${escapeHtml(rec.vendor_name)}</div>
              <div class="inv-sub">${rec.line_items.length} line items · ${escapeHtml(rec.currency)}</div>
            </td>
            <td class="mono nowrap">${escapeHtml(rec.issue_date)}</td>
            <td class="num mono"><strong>${escapeHtml(formatMoney(rec.total, rec.currency))}</strong></td>
            <td class="center">${statusBadge}</td>
          </tr>
        `;
      })
      .join("");

    el.tableBody.querySelectorAll("tr[data-id]").forEach((row) => {
      row.addEventListener("click", () => {
        state.selectedId = row.getAttribute("data-id");
        renderTable();
        renderInspector();
      });
    });
  }

  function renderInspector() {
    const rec = state.records.find((r) => r.id === state.selectedId) || state.records[0];
    if (!rec) return;
    state.selectedId = rec.id;

    el.detailVendor.textContent = rec.vendor_name;
    el.detailInvoiceNo.textContent = rec.invoice_number;
    el.detailFilename.textContent = rec.filename;

    if (rec.audit.math_verified) {
      el.detailStatusBadge.className = "badge badge-verified";
      el.detailStatusBadge.textContent = "✓ Math Verified";
    } else {
      el.detailStatusBadge.className = "badge badge-discrepancy";
      el.detailStatusBadge.textContent = "! Discrepancy Flagged";
    }

    el.detailConfidenceBadge.textContent = `Confidence ${Math.round(rec.confidence * 100)}%`;
    el.detailCustomer.textContent = rec.customer_name;
    el.detailIssueDate.textContent = rec.issue_date;
    el.detailDueDate.textContent = rec.due_date;
    el.detailCurrencyEngine.textContent = `${rec.currency} · ${rec.engine}`;

    // Audit panel
    el.auditBox.className = `audit-box ${rec.audit.math_verified ? "verified" : "discrepancy"}`;
    el.auditIcon.textContent = rec.audit.math_verified ? "✓" : "!";
    el.auditTitle.textContent = rec.audit.math_verified
      ? "Arithmetic Reconciliation Passed"
      : "Overcharge / Arithmetic Discrepancy Detected";
    el.auditSubtitle.textContent = rec.audit.math_verified
      ? "All line items, subtotal, tax, and printed total match within ±0.02 tolerance."
      : "Automated audit flagged a mismatch between computed totals and printed invoice amount.";
    el.auditDeltaPill.textContent = formatSignedDelta(rec.audit.delta, rec.currency);

    el.auditLinesSum.textContent = formatMoney(rec.audit.line_items_sum, rec.currency);
    el.auditExpectedTotal.textContent = formatMoney(rec.audit.expected_total, rec.currency);
    el.auditPrintedTotal.textContent = formatMoney(rec.total, rec.currency);

    el.auditWarnings.innerHTML = (rec.audit.warnings || [])
      .map((w) => `<li>${escapeHtml(w)}</li>`)
      .join("");

    // Line items
    el.detailLineCount.textContent = `${rec.line_items.length} item${rec.line_items.length === 1 ? "" : "s"}`;
    el.detailLineItems.innerHTML = rec.line_items
      .map(
        (item) => `
          <tr>
            <td>${escapeHtml(item.description)}</td>
            <td class="num mono">${Number(item.quantity).toLocaleString("en-US")}</td>
            <td class="num mono">${escapeHtml(formatMoney(item.unit_price, rec.currency))}</td>
            <td class="num mono"><strong>${escapeHtml(formatMoney(item.amount, rec.currency))}</strong></td>
          </tr>
        `
      )
      .join("");

    el.detailSubtotal.textContent = formatMoney(rec.subtotal, rec.currency);
    el.detailTax.textContent = formatMoney(rec.tax, rec.currency);
    el.detailTotal.textContent = formatMoney(rec.total, rec.currency);
  }

  function renderAll() {
    updateKpis();
    renderTable();
    renderInspector();
  }

  async function loadSamples() {
    try {
      const res = await fetch("/api/samples");
      if (!res.ok) throw new Error(`Failed to load samples (${res.status})`);
      const data = await res.json();
      state.records = data.records || [];
      // Default-select the flagged discrepancy invoice so audit capabilities are immediately visible
      const flagged = state.records.find((r) => !r.audit.math_verified);
      state.selectedId = flagged ? flagged.id : state.records[0]?.id || null;
      renderAll();
    } catch (err) {
      showStatus(err.message || "Could not load sample invoices.", "error");
    }
  }

  async function handleFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const formData = new FormData();
    Array.from(fileList).forEach((f) => formData.append("files", f));
    formData.append("prefer_llm", el.preferLlm.checked ? "true" : "false");

    try {
      showStatus(`Extracting ${fileList.length} document(s)…`, "success");
      const res = await fetch("/api/extract", { method: "POST", body: formData });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        const errMsg =
          typeof payload.detail === "string"
            ? payload.detail
            : `Extraction failed (${res.status})`;
        throw new Error(errMsg);
      }
      const incoming = payload.records || [];
      // Replace existing records with same id or prepend new ones
      const existingById = new Map(state.records.map((r) => [r.id, r]));
      incoming.forEach((rec) => existingById.set(rec.id, rec));
      state.records = Array.from(existingById.values());
      if (incoming[0]) {
        state.selectedId = incoming[0].id;
      }
      renderAll();
      showStatus(
        `Processed ${incoming.length} file(s): ${payload.verified_count} verified, ${payload.discrepancy_count} flagged.`,
        "success"
      );
    } catch (err) {
      showStatus(err.message || "Upload failed.", "error");
    } finally {
      el.fileInput.value = "";
    }
  }

  async function triggerExport(endpoint, filename) {
    if (!state.records.length) {
      showStatus("No records available to export.", "error");
      return;
    }
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ records: state.records }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || `Export failed (${res.status})`);
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showStatus(`Downloaded ${filename} (${state.records.length} records).`, "success");
    } catch (err) {
      showStatus(err.message || "Export failed.", "error");
    }
  }

  function exportJson() {
    if (!state.records.length) {
      showStatus("No records available to export.", "error");
      return;
    }
    const blob = new Blob([JSON.stringify({ records: state.records }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "docuextract_invoices.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showStatus(`Downloaded docuextract_invoices.json (${state.records.length} records).`, "success");
  }

  // Event bindings
  el.btnUpload.addEventListener("click", () => el.fileInput.click());
  el.dropzone.addEventListener("click", () => el.fileInput.click());
  el.dropzone.addEventListener("keydown", (e) => {
    if (e.target !== el.dropzone) return;
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      el.fileInput.click();
    }
  });
  el.fileInput.addEventListener("change", (e) => handleFiles(e.target.files));

  ["dragenter", "dragover"].forEach((evt) => {
    el.dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      el.dropzone.classList.add("drag-over");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    el.dropzone.addEventListener(evt, (e) => {
      e.preventDefault();
      el.dropzone.classList.remove("drag-over");
    });
  });
  el.dropzone.addEventListener("drop", (e) => handleFiles(e.dataTransfer.files));

  el.btnResetDemo.addEventListener("click", () => {
    state.filter = "all";
    document.querySelectorAll(".filter-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.filter === "all");
    });
    loadSamples();
    showStatus("Reloaded default 3-invoice demonstration batch.", "success");
  });

  el.btnExportXlsx.addEventListener("click", () =>
    triggerExport("/api/export/xlsx", "docuextract_invoices.xlsx")
  );
  el.btnExportCsv.addEventListener("click", () =>
    triggerExport("/api/export/csv", "docuextract_invoices.csv")
  );
  el.btnExportJson.addEventListener("click", exportJson);

  document.querySelectorAll(".filter-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.filter = btn.dataset.filter;
      document.querySelectorAll(".filter-pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      renderTable();
    });
  });

  loadSamples();
})();
