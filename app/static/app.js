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

  const AUDIT_TOLERANCE = 0.02;

  const ICONS = {
    checkCircleSm:
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>',
    alertTriangleSm:
      '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
    checkCircleMd:
      '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>',
    alertTriangleMd:
      '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
  };

  const el = {
    statusBanner: document.getElementById("status-banner"),
    fileInput: document.getElementById("file-input"),
    dropzone: document.getElementById("dropzone"),
    dropzoneTrigger: document.getElementById("dropzone-trigger"),
    preferLlm: document.getElementById("prefer-llm"),
    btnUpload: document.getElementById("btn-upload"),
    btnResetDemo: document.getElementById("btn-reset-demo"),
    btnExportXlsx: document.getElementById("btn-export-xlsx"),
    btnExportCsv: document.getElementById("btn-export-csv"),
    btnExportJson: document.getElementById("btn-export-json"),

    kpiTotalDocs: document.getElementById("kpi-total-docs"),
    kpiLineItems: document.getElementById("kpi-line-items"),
    kpiVerified: document.getElementById("kpi-verified"),
    kpiVerifiedBar: document.getElementById("kpi-verified-bar"),
    kpiBarVerified: document.getElementById("kpi-bar-verified"),
    kpiBarFlagged: document.getElementById("kpi-bar-flagged"),
    kpiVerifiedSub: document.getElementById("kpi-verified-sub"),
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
    detailCustomer: document.getElementById("detail-customer"),
    detailIssueDate: document.getElementById("detail-issue-date"),
    detailDueDate: document.getElementById("detail-due-date"),
    detailCurrency: document.getElementById("detail-currency"),

    auditBox: document.getElementById("audit-box"),
    auditIcon: document.getElementById("audit-icon"),
    auditTitle: document.getElementById("audit-title"),
    auditMessage: document.getElementById("audit-message"),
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

  function formatSignedAmount(delta, currency = "USD") {
    const num = Number(delta) || 0;
    if (Math.abs(num) <= AUDIT_TOLERANCE) {
      return "Review";
    }
    const sign = num > 0 ? "+" : "-";
    return `${sign}${formatMoney(Math.abs(num), currency)}`;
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
    if (!el.statusBanner) return;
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
    const totalVarianceUsd = state.records.reduce((acc, r) => {
      const delta = Number(r.audit.delta) || 0;
      if (r.audit.math_verified || Math.abs(delta) <= AUDIT_TOLERANCE) {
        return acc;
      }
      return acc + delta * (FX_TO_USD[r.currency] || 1.0);
    }, 0);

    if (el.kpiTotalDocs) el.kpiTotalDocs.textContent = `${totalDocs}`;
    if (el.kpiLineItems) {
      el.kpiLineItems.textContent = `${lineItemsCount} line item${lineItemsCount === 1 ? "" : "s"}`;
    }

    if (el.kpiVerified) el.kpiVerified.textContent = `${verified}`;
    const verifiedPct = totalDocs ? Math.round((verified / totalDocs) * 100) : 0;
    const flaggedPct = totalDocs ? 100 - verifiedPct : 0;
    if (el.kpiBarVerified) el.kpiBarVerified.style.width = `${verifiedPct}%`;
    if (el.kpiBarFlagged) el.kpiBarFlagged.style.width = `${flaggedPct}%`;
    if (el.kpiVerifiedBar) {
      el.kpiVerifiedBar.setAttribute(
        "aria-label",
        `${verified} of ${totalDocs} invoices verified`
      );
    }
    if (el.kpiVerifiedSub) {
      el.kpiVerifiedSub.textContent = "Totals match";
    }

    if (el.kpiDiscrepancies) el.kpiDiscrepancies.textContent = `${discrepancies}`;
    if (el.kpiDeltaSummary) {
      if (discrepancies > 0) {
        let label = "Totals need review";
        if (totalVarianceUsd > AUDIT_TOLERANCE) {
          label = `+${formatMoney(totalVarianceUsd, "USD")} overcharged`;
        } else if (totalVarianceUsd < -AUDIT_TOLERANCE) {
          label = `-${formatMoney(Math.abs(totalVarianceUsd), "USD")} undercharged`;
        }
        el.kpiDeltaSummary.className = "variance-callout has-variance";
        el.kpiDeltaSummary.innerHTML = `${ICONS.alertTriangleSm}<span>${escapeHtml(label)}</span>`;
      } else {
        el.kpiDeltaSummary.className = "variance-callout all-clear";
        el.kpiDeltaSummary.innerHTML = `${ICONS.checkCircleSm}<span>All totals match</span>`;
      }
    }

    if (el.kpiTotalValue) el.kpiTotalValue.textContent = formatMoney(totalUsd, "USD");

    if (el.countAll) el.countAll.textContent = `${totalDocs}`;
    if (el.countVerified) el.countVerified.textContent = `${verified}`;
    if (el.countDiscrepancy) el.countDiscrepancy.textContent = `${discrepancies}`;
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
    if (preserveFocus && el.tableBody) {
      const activeRow = el.tableBody.querySelector(`tr[data-id="${CSS.escape(recordId)}"]`);
      if (activeRow) activeRow.focus();
    }
  }

  function renderTable() {
    if (!el.tableBody) return;
    const rows = getFilteredRecords();
    if (!rows.length) {
      el.tableBody.innerHTML =
        '<tr><td colspan="5" class="empty-cell">No invoices match this filter. Upload invoices or reset demo.</td></tr>';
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
              formatSignedAmount(rec.audit.delta, rec.currency)
            )}</span></span>`;

        return `
          <tr data-id="${escapeHtml(rec.id)}" class="${rowClasses}" tabindex="0"${
            isSelected ? ' aria-current="true"' : ""
          }>
            <td class="nowrap">
              <div class="inv-primary mono">${escapeHtml(rec.invoice_number)}</div>
            </td>
            <td>
              <div class="inv-primary">${escapeHtml(rec.vendor_name)}</div>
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
    if (el.inspectorAccentBar) {
      el.inspectorAccentBar.className = `inspector-accent-bar ${
        isVerified ? "verified" : "discrepancy"
      }`;
    }

    if (el.detailVendor) el.detailVendor.textContent = rec.vendor_name;
    if (el.detailInvoiceNo) el.detailInvoiceNo.textContent = rec.invoice_number;
    if (el.detailFilename) el.detailFilename.textContent = rec.filename;

    if (el.detailStatusBadge) {
      if (isVerified) {
        el.detailStatusBadge.className = "badge badge-verified";
        el.detailStatusBadge.innerHTML = `${ICONS.checkCircleSm}<span>Verified</span>`;
      } else {
        el.detailStatusBadge.className = "badge badge-discrepancy";
        el.detailStatusBadge.innerHTML = `${ICONS.alertTriangleSm}<span>Needs Review</span>`;
      }
    }

    if (el.detailCustomer) el.detailCustomer.textContent = rec.customer_name;
    if (el.detailIssueDate) el.detailIssueDate.textContent = rec.issue_date;
    if (el.detailDueDate) el.detailDueDate.textContent = rec.due_date;
    if (el.detailCurrency) el.detailCurrency.textContent = rec.currency;

    // Single Plain-English Math Check Banner
    if (el.auditBox) {
      el.auditBox.className = `audit-box ${isVerified ? "verified" : "discrepancy"}`;
    }
    if (el.auditIcon) {
      el.auditIcon.innerHTML = isVerified ? ICONS.checkCircleMd : ICONS.alertTriangleMd;
    }

    if (isVerified) {
      if (el.auditTitle) el.auditTitle.textContent = "";
      if (el.auditMessage) {
        el.auditMessage.textContent = `Totals match — items and tax add up to ${formatMoney(
          rec.total,
          rec.currency
        )}.`;
      }
      if (el.auditWarnings) el.auditWarnings.innerHTML = "";
    } else {
      const delta = Number(rec.audit.delta) || 0;
      let titleText = "Totals need review";
      if (delta > AUDIT_TOLERANCE) {
        titleText = `Overcharged by ${formatMoney(delta, rec.currency)}`;
      } else if (delta < -AUDIT_TOLERANCE) {
        titleText = `Undercharged by ${formatMoney(Math.abs(delta), rec.currency)}`;
      }
      if (el.auditTitle) el.auditTitle.textContent = titleText;

      if (el.auditMessage) {
        if (Math.abs(delta) > AUDIT_TOLERANCE) {
          el.auditMessage.textContent = `Items (${formatMoney(
            rec.subtotal,
            rec.currency
          )}) + Tax (${formatMoney(rec.tax, rec.currency)}) = ${formatMoney(
            rec.audit.expected_total,
            rec.currency
          )} expected, but invoice bills ${formatMoney(rec.total, rec.currency)}.`;
        } else {
          el.auditMessage.textContent =
            "Please review the line items and totals on this invoice.";
        }
      }

      const extraWarnings = (rec.audit.warnings || []).filter(
        (w) => !/^printed total \(.*differs from subtotal \+ tax/i.test(String(w))
      );
      if (el.auditWarnings) {
        el.auditWarnings.innerHTML = extraWarnings
          .map((w) => `<li>${ICONS.alertTriangleSm}<span>${escapeHtml(w)}</span></li>`)
          .join("");
      }
    }

    // Line items
    if (el.detailLineCount) {
      el.detailLineCount.textContent = `${rec.line_items.length} item${
        rec.line_items.length === 1 ? "" : "s"
      }`;
    }
    if (el.detailLineItems) {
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
    }

    if (el.detailSubtotal) el.detailSubtotal.textContent = formatMoney(rec.subtotal, rec.currency);
    if (el.detailTax) el.detailTax.textContent = formatMoney(rec.tax, rec.currency);
    if (el.detailTotal) el.detailTotal.textContent = formatMoney(rec.total, rec.currency);
  }

  function renderAll() {
    updateKpis();
    renderTable();
    renderInspector();
  }

  async function loadSamples({ resetFilter = false } = {}) {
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
      // Default-select the flagged invoice so the review alert is immediately visible
      const flagged = state.records.find((r) => !r.audit.math_verified);
      state.selectedId = flagged ? flagged.id : state.records[0]?.id || null;
      if (resetFilter) setFilterTab("all");
      renderAll();
      return true;
    } catch (err) {
      showStatus(err.message || "Could not load sample invoices.", "error");
      return false;
    } finally {
      setButtonBusy(el.btnResetDemo, false);
    }
  }

  async function handleFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const formData = new FormData();
    Array.from(fileList).forEach((f) => formData.append("files", f));
    formData.append("prefer_llm", el.preferLlm && el.preferLlm.checked ? "true" : "false");

    setButtonBusy(el.btnUpload, true);
    try {
      showStatus(`Reading ${fileList.length} invoice(s)…`, "success");
      const res = await fetch("/api/extract", { method: "POST", body: formData });
      const payload = await res.json().catch(() => ({}));
      if (!res.ok) {
        const errMsg =
          typeof payload.detail === "string"
            ? payload.detail
            : `Upload failed (${res.status})`;
        throw new Error(errMsg);
      }
      const incoming = payload.records || [];
      const existingById = new Map(state.records.map((r) => [r.id, r]));
      incoming.forEach((rec) => existingById.set(rec.id, rec));
      state.records = Array.from(existingById.values());
      if (incoming[0]) {
        state.selectedId = incoming[0].id;
      }
      renderAll();
      showStatus(
        `Processed ${incoming.length} file(s): ${payload.verified_count} verified, ${payload.discrepancy_count} need review.`,
        "success"
      );
    } catch (err) {
      showStatus(err.message || "Upload failed.", "error");
    } finally {
      setButtonBusy(el.btnUpload, false);
      if (el.fileInput) el.fileInput.value = "";
    }
  }

  async function triggerExport(endpoint, filename, button) {
    if (!state.records.length) {
      showStatus("No invoices available to export.", "error");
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
      showStatus(`Downloaded ${filename} (${state.records.length} invoices).`, "success");
    } catch (err) {
      showStatus(err.message || "Export failed.", "error");
    } finally {
      setButtonBusy(button, false);
    }
  }

  function exportJson() {
    if (!state.records.length) {
      showStatus("No invoices available to export.", "error");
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
      showStatus(
        `Downloaded docuextract_invoices.json (${state.records.length} invoices).`,
        "success"
      );
    } finally {
      setButtonBusy(el.btnExportJson, false);
    }
  }

  // Event bindings
  if (el.btnUpload && el.fileInput) {
    el.btnUpload.addEventListener("click", () => el.fileInput.click());
  }
  if (el.dropzoneTrigger && el.fileInput) {
    el.dropzoneTrigger.addEventListener("click", () => el.fileInput.click());
  }
  if (el.dropzone) {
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
  }
  if (el.fileInput) {
    el.fileInput.addEventListener("change", (e) => handleFiles(e.target.files));
  }

  if (el.btnResetDemo) {
    el.btnResetDemo.addEventListener("click", async () => {
      if (await loadSamples({ resetFilter: true })) {
        const count = state.records.length;
        showStatus(
          `Reloaded ${count} sample invoice${count === 1 ? "" : "s"}.`,
          "success"
        );
      }
    });
  }

  if (el.btnExportXlsx) {
    el.btnExportXlsx.addEventListener("click", () =>
      triggerExport("/api/export/xlsx", "docuextract_invoices.xlsx", el.btnExportXlsx)
    );
  }
  if (el.btnExportCsv) {
    el.btnExportCsv.addEventListener("click", () =>
      triggerExport("/api/export/csv", "docuextract_invoices.csv", el.btnExportCsv)
    );
  }
  if (el.btnExportJson) {
    el.btnExportJson.addEventListener("click", exportJson);
  }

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
