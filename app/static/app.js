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

  const ICONS = {
    checkCircleSm:
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>',
    alertTriangleSm:
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
    checkCircleMd:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>',
    alertTriangleMd:
      '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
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
    kpiCurrencies: document.getElementById("kpi-currencies"),
    kpiVerified: document.getElementById("kpi-verified"),
    kpiVerifiedRate: document.getElementById("kpi-verified-rate"),
    kpiVerifiedBar: document.getElementById("kpi-verified-bar"),
    kpiBarVerified: document.getElementById("kpi-bar-verified"),
    kpiBarFlagged: document.getElementById("kpi-bar-flagged"),
    kpiDiscrepancies: document.getElementById("kpi-discrepancies"),
    kpiDeltaSummary: document.getElementById("kpi-delta-summary"),
    kpiTotalValue: document.getElementById("kpi-total-value"),

    countAll: document.getElementById("count-all"),
    countVerified: document.getElementById("count-verified"),
    countDiscrepancy: document.getElementById("count-discrepancy"),
    tableBody: document.getElementById("invoice-table-body"),

    inspectorAccentBar: document.getElementById("inspector-accent-bar"),
    detailVendor: document.getElementById("detail-vendor"),
    detailInvoiceNo: document.getElementById("detail-invoice-no"),
    detailFilename: document.getElementById("detail-filename"),
    detailStatusBadge: document.getElementById("detail-status-badge"),
    detailConfidenceValue: document.getElementById("detail-confidence-value"),
    detailConfidenceBar: document.getElementById("detail-confidence-bar"),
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

  function setButtonBusy(button, busy) {
    if (!button) return;
    button.disabled = busy;
    if (busy) {
      button.setAttribute("aria-busy", "true");
    } else {
      button.removeAttribute("aria-busy");
    }
  }

  function showStatus(message, type = "success") {
    const icon = type === "error" ? ICONS.alertTriangleSm : ICONS.checkCircleSm;
    el.statusBanner.innerHTML = `${icon}<span>${escapeHtml(message)}</span>`;
    el.statusBanner.className = `status-banner ${type}`;
    el.statusBanner.classList.remove("hidden");
    clearTimeout(showStatus._timer);
    showStatus._timer = setTimeout(() => {
      el.statusBanner.classList.add("hidden");
    }, 5500);
  }

  function setFilterTab(filterValue) {
    state.filter = filterValue;
    document.querySelectorAll(".filter-pill").forEach((btn) => {
      const isSelected = btn.dataset.filter === filterValue;
      btn.classList.toggle("active", isSelected);
      btn.setAttribute("aria-selected", isSelected ? "true" : "false");
    });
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

    const currencies = Array.from(
      new Set(state.records.map((r) => (r.currency || "USD").toUpperCase()))
    );

    el.kpiTotalDocs.textContent = `${totalDocs}`;
    el.kpiLineItems.textContent = `${lineItemsCount} line items extracted`;
    el.kpiCurrencies.innerHTML = currencies
      .map((code) => `<span class="currency-chip">${escapeHtml(code)}</span>`)
      .join("");

    el.kpiVerified.textContent = `${verified}`;
    const verifiedPct = totalDocs ? Math.round((verified / totalDocs) * 100) : 0;
    const flaggedPct = totalDocs ? 100 - verifiedPct : 0;
    el.kpiVerifiedRate.textContent = `${verifiedPct}% pass`;
    el.kpiBarVerified.style.width = `${verifiedPct}%`;
    el.kpiBarFlagged.style.width = `${flaggedPct}%`;
    el.kpiVerifiedBar.setAttribute(
      "aria-label",
      `${verified} of ${totalDocs} invoices math verified (${verifiedPct}%)`
    );

    el.kpiDiscrepancies.textContent = `${discrepancies}`;
    if (discrepancies > 0) {
      const sign = totalVarianceUsd >= 0 ? "+" : "-";
      el.kpiDeltaSummary.className = "variance-callout mono has-variance";
      el.kpiDeltaSummary.innerHTML = `${ICONS.alertTriangleSm}<span>${escapeHtml(
        `${sign}${formatMoney(Math.abs(totalVarianceUsd), "USD")} net variance`
      )}</span>`;
    } else {
      el.kpiDeltaSummary.className = "variance-callout mono all-clear";
      el.kpiDeltaSummary.innerHTML = `${ICONS.checkCircleSm}<span>All totals reconciled</span>`;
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

  function selectInvoice(recordId, preserveFocus = false) {
    state.selectedId = recordId;
    renderTable();
    renderInspector();
    if (preserveFocus) {
      const activeRow = el.tableBody.querySelector(`tr[data-id="${CSS.escape(recordId)}"]`);
      if (activeRow) activeRow.focus();
    }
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
        const isVerified = Boolean(rec.audit.math_verified);
        const rowClasses = [
          isSelected ? "selected" : "",
          isVerified ? "row-verified" : "row-discrepancy",
        ]
          .filter(Boolean)
          .join(" ");

        const statusBadge = isVerified
          ? `<span class="badge badge-verified">${ICONS.checkCircleSm}<span>Verified</span></span>`
          : `<span class="badge badge-discrepancy">${ICONS.alertTriangleSm}<span class="mono">${escapeHtml(
              formatSignedDelta(rec.audit.delta, rec.currency)
            )}</span></span>`;

        return `
          <tr data-id="${escapeHtml(rec.id)}" class="${rowClasses}" tabindex="0" aria-selected="${
            isSelected ? "true" : "false"
          }">
            <td>
              <div class="inv-primary mono">${escapeHtml(rec.invoice_number)}</div>
              <div class="inv-sub">${escapeHtml(rec.filename)}</div>
            </td>
            <td>
              <div class="inv-primary">${escapeHtml(rec.vendor_name)}</div>
              <div class="inv-sub">${rec.line_items.length} line item${
                rec.line_items.length === 1 ? "" : "s"
              } · ${escapeHtml(rec.currency)}</div>
            </td>
            <td class="mono nowrap">${escapeHtml(rec.issue_date)}</td>
            <td class="num mono"><strong>${escapeHtml(
              formatMoney(rec.total, rec.currency)
            )}</strong></td>
            <td class="center">${statusBadge}</td>
          </tr>
        `;
      })
      .join("");

    el.tableBody.querySelectorAll("tr[data-id]").forEach((row) => {
      const id = row.getAttribute("data-id");
      row.addEventListener("click", () => {
        selectInvoice(id, false);
      });
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectInvoice(id, true);
        }
      });
    });
  }

  function renderInspector() {
    const rec = state.records.find((r) => r.id === state.selectedId) || state.records[0];
    if (!rec) return;
    state.selectedId = rec.id;

    const isVerified = Boolean(rec.audit.math_verified);
    el.inspectorAccentBar.className = `inspector-accent-bar ${
      isVerified ? "verified" : "discrepancy"
    }`;

    el.detailVendor.textContent = rec.vendor_name;
    el.detailInvoiceNo.textContent = rec.invoice_number;
    el.detailFilename.textContent = rec.filename;

    if (isVerified) {
      el.detailStatusBadge.className = "badge badge-verified";
      el.detailStatusBadge.innerHTML = `${ICONS.checkCircleSm}<span>Math Verified</span>`;
    } else {
      el.detailStatusBadge.className = "badge badge-discrepancy";
      el.detailStatusBadge.innerHTML = `${ICONS.alertTriangleSm}<span>Discrepancy Flagged</span>`;
    }

    const confidencePct = Math.max(0, Math.min(100, Math.round((Number(rec.confidence) || 0) * 100)));
    el.detailConfidenceValue.textContent = `${confidencePct}%`;
    el.detailConfidenceBar.style.width = `${confidencePct}%`;

    el.detailCustomer.textContent = rec.customer_name;
    el.detailIssueDate.textContent = rec.issue_date;
    el.detailDueDate.textContent = rec.due_date;
    el.detailCurrencyEngine.textContent = `${rec.currency} · ${rec.engine}`;

    // 3-Step Arithmetic Reconciliation Card
    el.auditBox.className = `audit-box ${isVerified ? "verified" : "discrepancy"}`;
    el.auditIcon.innerHTML = isVerified ? ICONS.checkCircleMd : ICONS.alertTriangleMd;
    el.auditTitle.textContent = isVerified
      ? "Arithmetic Reconciliation Passed"
      : "Overcharge / Arithmetic Discrepancy Detected";
    el.auditSubtitle.textContent = isVerified
      ? "All line items, subtotal, tax, and printed total match within ±0.02 tolerance."
      : "Automated audit flagged a mismatch between computed totals and printed invoice amount.";
    el.auditDeltaPill.textContent = formatSignedDelta(rec.audit.delta, rec.currency);

    el.auditLinesSum.textContent = formatMoney(rec.audit.line_items_sum, rec.currency);
    el.auditExpectedTotal.textContent = formatMoney(rec.audit.expected_total, rec.currency);
    el.auditPrintedTotal.textContent = formatMoney(rec.total, rec.currency);

    el.auditWarnings.innerHTML = (rec.audit.warnings || [])
      .map((w) => `<li>${ICONS.alertTriangleSm}<span>${escapeHtml(w)}</span></li>`)
      .join("");

    // Line items
    el.detailLineCount.textContent = `${rec.line_items.length} item${
      rec.line_items.length === 1 ? "" : "s"
    }`;
    el.detailLineItems.innerHTML = rec.line_items
      .map(
        (item) => `
          <tr>
            <td>${escapeHtml(item.description)}</td>
            <td class="num mono">${Number(item.quantity).toLocaleString("en-US")}</td>
            <td class="num mono">${escapeHtml(formatMoney(item.unit_price, rec.currency))}</td>
            <td class="num mono"><strong>${escapeHtml(
              formatMoney(item.amount, rec.currency)
            )}</strong></td>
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
    setButtonBusy(el.btnResetDemo, true);
    try {
      const res = await fetch("/api/samples");
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const errMsg =
          typeof data.detail === "string"
            ? data.detail
            : `Failed to load samples (${res.status})`;
        throw new Error(errMsg);
      }
      state.records = data.records || [];
      // Default-select the flagged discrepancy invoice so audit capabilities are immediately visible
      const flagged = state.records.find((r) => !r.audit.math_verified);
      state.selectedId = flagged ? flagged.id : state.records[0]?.id || null;
      renderAll();
    } catch (err) {
      showStatus(err.message || "Could not load sample invoices.", "error");
    } finally {
      setButtonBusy(el.btnResetDemo, false);
    }
  }

  async function handleFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const formData = new FormData();
    Array.from(fileList).forEach((f) => formData.append("files", f));
    formData.append("prefer_llm", el.preferLlm.checked ? "true" : "false");

    setButtonBusy(el.btnUpload, true);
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
      // Replace existing records with same id or append new ones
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
      setButtonBusy(el.btnUpload, false);
      el.fileInput.value = "";
    }
  }

  async function triggerExport(endpoint, filename, button) {
    if (!state.records.length) {
      showStatus("No records available to export.", "error");
      return;
    }
    setButtonBusy(button, true);
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ records: state.records }),
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        const errMsg =
          typeof payload.detail === "string"
            ? payload.detail
            : `Export failed (${res.status})`;
        throw new Error(errMsg);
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
    } finally {
      setButtonBusy(button, false);
    }
  }

  function exportJson() {
    if (!state.records.length) {
      showStatus("No records available to export.", "error");
      return;
    }
    setButtonBusy(el.btnExportJson, true);
    try {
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
    } finally {
      setButtonBusy(el.btnExportJson, false);
    }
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

  el.btnResetDemo.addEventListener("click", async () => {
    setFilterTab("all");
    await loadSamples();
    showStatus("Reloaded default 3-invoice demonstration batch.", "success");
  });

  el.btnExportXlsx.addEventListener("click", () =>
    triggerExport("/api/export/xlsx", "docuextract_invoices.xlsx", el.btnExportXlsx)
  );
  el.btnExportCsv.addEventListener("click", () =>
    triggerExport("/api/export/csv", "docuextract_invoices.csv", el.btnExportCsv)
  );
  el.btnExportJson.addEventListener("click", exportJson);

  const filterTabs = Array.from(document.querySelectorAll(".filter-pill"));
  filterTabs.forEach((btn, idx) => {
    btn.addEventListener("click", () => {
      setFilterTab(btn.dataset.filter);
      renderTable();
    });
    btn.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        const nextIdx =
          e.key === "ArrowRight"
            ? (idx + 1) % filterTabs.length
            : (idx - 1 + filterTabs.length) % filterTabs.length;
        const nextTab = filterTabs[nextIdx];
        setFilterTab(nextTab.dataset.filter);
        nextTab.focus();
        renderTable();
      }
    });
  });

  loadSamples();
})();
