/* Local SNF Billing Review Queue UI (plain JS, zero external dependencies).
 * Security invariant: all untrusted document/review values are inserted via
 * textContent (never raw HTML string assignment).
 */

(function () {
  "use strict";

  const FIELD_LABELS = {
    claim_number: "Claim Number",
    statement_date: "Statement Date",
    remittance_number: "Remittance Number",
    payment_date: "Payment Date",
    eft_trace_number: "EFT Trace Number",
    facility: "Facility",
    patient_name: "Patient Name",
    member_id: "Member ID",
    payer: "Payer",
    service_start_date: "Service Start Date",
    service_end_date: "Service End Date",
    total: "Total",
    revenue_code: "Rev Code",
    description: "Description",
    units: "Units",
    amount: "Amount",
  };

  const LINE_ITEM_FIELDS = ["revenue_code", "description", "units", "amount"];
  const INT_FIELDS = new Set(["units"]);
  const FLOAT_FIELDS = new Set(["total", "amount"]);
  const CURRENCY_FMT = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  const LOCAL_TIME_FMT = new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });

  const state = {
    view: "queue",
    queueData: null,
    currentDoc: null,
    editMode: false,
    pendingAction: null, // { decision, corrected }
    zoomMode: "fit", // "fit" or number percentage
    // Tracks user edits in Correct mode:
    // topChoices[field] = { mode: "ocr"|"image"|"custom", customValue: string }
    topChoices: {},
    // lineChoices[`${idx}.${field}`] = { mode: "ocr"|"image"|"custom", customValue: string }
    lineChoices: {},
    expandedLineEdits: new Set(),
  };

  const els = {
    dbLabel: document.getElementById("db-label"),
    navQueue: document.getElementById("nav-queue"),
    navHistory: document.getElementById("nav-history"),
    navQueueCount: document.getElementById("nav-queue-count"),
    navHistoryCount: document.getElementById("nav-history-count"),
    globalNotice: document.getElementById("global-notice"),

    viewQueue: document.getElementById("view-queue"),
    queueContainer: document.getElementById("queue-container"),
    btnRefreshQueue: document.getElementById("btn-refresh-queue"),

    viewReview: document.getElementById("view-review"),
    btnBackQueue: document.getElementById("btn-back-queue"),
    reviewDocTitle: document.getElementById("review-doc-title"),
    reviewDocType: document.getElementById("review-doc-type"),
    reviewStatusPill: document.getElementById("review-status-pill"),
    reviewFlagBadges: document.getElementById("review-flag-badges"),
    reviewWaitTime: document.getElementById("review-wait-time"),
    reviewReasonsList: document.getElementById("review-reasons-list"),
    reviewedBanner: document.getElementById("reviewed-banner"),

    scanImage: document.getElementById("scan-image"),
    zoomLevel: document.getElementById("zoom-level"),
    btnZoomOut: document.getElementById("btn-zoom-out"),
    btnZoomIn: document.getElementById("btn-zoom-in"),
    btnZoom100: document.getElementById("btn-zoom-100"),
    btnZoomFit: document.getElementById("btn-zoom-fit"),

    modeIndicator: document.getElementById("mode-indicator"),
    gatedNotice: document.getElementById("gated-notice"),
    fieldsTableWrap: document.getElementById("fields-table-wrap"),
    lineItemsWrap: document.getElementById("line-items-wrap"),

    actionsCard: document.getElementById("actions-card"),
    inputReviewer: document.getElementById("input-reviewer"),
    inputNote: document.getElementById("input-note"),
    formError: document.getElementById("form-error"),
    actionButtons: document.getElementById("action-buttons"),
    btnApprove: document.getElementById("btn-action-approve"),
    btnCorrect: document.getElementById("btn-action-correct"),
    btnReject: document.getElementById("btn-action-reject"),
    correctModeBar: document.getElementById("correct-mode-bar"),
    btnSubmitCorrect: document.getElementById("btn-submit-correct"),
    btnCancelCorrect: document.getElementById("btn-cancel-correct"),
    confirmPanel: document.getElementById("confirm-panel"),
    confirmTitle: document.getElementById("confirm-title"),
    confirmSummary: document.getElementById("confirm-summary"),
    confirmChanges: document.getElementById("confirm-changes"),
    btnConfirmSubmit: document.getElementById("btn-confirm-submit"),
    btnConfirmCancel: document.getElementById("btn-confirm-cancel"),

    viewHistory: document.getElementById("view-history"),
    historyContainer: document.getElementById("history-container"),
    btnRefreshHistory: document.getElementById("btn-refresh-history"),
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatWait(seconds) {
    if (seconds === null || seconds === undefined) return "—";
    if (seconds < 60) return seconds + "s";
    const mins = Math.floor(seconds / 60);
    if (mins < 60) return mins + "m";
    const hrs = Math.floor(mins / 60);
    const remMins = mins % 60;
    return hrs + "h " + remMins + "m";
  }

  function formatDocType(docType) {
    if (docType === "claim_summary") return "Claim Summary";
    if (docType === "remittance_advice") return "Remittance Advice";
    if (docType === "unreadable") return "Unreadable Scan";
    return String(docType || "Unknown");
  }

  function formatStatusLabel(status) {
    const labels = {
      pending: "Pending review",
      approved: "Approved",
      corrected: "Corrected",
      rejected: "Rejected",
      completed: "Completed",
    };
    return labels[status] || String(status || "Unknown");
  }

  function makeStatusPill(status) {
    return el("span", "status-pill status-" + (status || "pending"), formatStatusLabel(status));
  }

  function makeFlagBadges(criticalCount, minorCount) {
    const wrap = el("span", "flag-group");
    if (criticalCount > 0) {
      wrap.appendChild(el("span", "badge badge-critical", criticalCount + " critical"));
    }
    if (minorCount > 0) {
      wrap.appendChild(el("span", "badge badge-minor", minorCount + " minor"));
    }
    if (criticalCount === 0 && minorCount === 0) {
      wrap.appendChild(el("span", "badge badge-neutral", "0 flags"));
    }
    return wrap;
  }

  function valuesAgree(fieldName, a, b) {
    if (a === null || a === undefined) {
      return b === null || b === undefined;
    }
    if (b === null || b === undefined) return false;
    if (FLOAT_FIELDS.has(fieldName)) {
      const na = Number(a);
      const nb = Number(b);
      if (!Number.isNaN(na) && !Number.isNaN(nb)) {
        return Math.round(na * 100) === Math.round(nb * 100);
      }
    }
    if (typeof a === "string" && typeof b === "string") {
      return a.trim() === b.trim();
    }
    return a === b;
  }

  function isMoneyField(fieldName) {
    if (!fieldName) return false;
    return (
      fieldName === "total" ||
      fieldName === "amount" ||
      fieldName.endsWith(".total") ||
      fieldName.endsWith(".amount")
    );
  }

  function formatDisplayValue(fieldName, value) {
    if (value === null || value === undefined) return "not extracted";
    if (isMoneyField(fieldName)) {
      const num = Number(value);
      if (!Number.isNaN(num) && Number.isFinite(num)) {
        return CURRENCY_FMT.format(num);
      }
    }
    return String(value);
  }

  function renderValueNode(fieldName, value) {
    if (value === null || value === undefined) {
      return el("span", "not-extracted", "not extracted");
    }
    return el("span", "mono", formatDisplayValue(fieldName, value));
  }

  function makeSideBySideDiff(fieldName, ocrVal, imgVal) {
    const wrap = el("div", "side-by-side-diff");

    const ocrSlot = el("div", "diff-slot");
    ocrSlot.appendChild(el("span", "diff-path-label", "OCR"));
    ocrSlot.appendChild(renderValueNode(fieldName, ocrVal));
    wrap.appendChild(ocrSlot);

    const imgSlot = el("div", "diff-slot");
    imgSlot.appendChild(el("span", "diff-path-label", "Image"));
    imgSlot.appendChild(renderValueNode(fieldName, imgVal));
    wrap.appendChild(imgSlot);

    return wrap;
  }

  function formatReasonForDisplay(reason) {
    const text = String(reason || "");
    const match = text.match(/^(total|amount on line \d+):\s*OCR path says\s+([^,]+),\s*image path says\s+(.+)$/i);
    if (!match) return text;
    const prefix = match[1];
    const fmtSide = (raw) => {
      const trimmed = raw.trim();
      if (trimmed === "None" || trimmed === "null") return "not extracted";
      const n = Number(trimmed);
      if (!Number.isNaN(n) && Number.isFinite(n)) return CURRENCY_FMT.format(n);
      return trimmed;
    };
    return prefix + ": OCR path says " + fmtSide(match[2]) + ", image path says " + fmtSide(match[3]);
  }

  function makeTimestampNode(isoString) {
    const timeEl = el("time", "exact-timestamp");
    if (!isoString) {
      timeEl.textContent = "—";
      return timeEl;
    }
    const raw = String(isoString);
    timeEl.setAttribute("datetime", raw);
    timeEl.title = raw;
    const parsed = new Date(raw);
    timeEl.textContent = Number.isNaN(parsed.getTime()) ? raw : LOCAL_TIME_FMT.format(parsed);
    return timeEl;
  }

  function showNotice(msg) {
    if (!msg) {
      els.globalNotice.classList.add("hidden");
      els.globalNotice.textContent = "";
      return;
    }
    els.globalNotice.textContent = msg;
    els.globalNotice.classList.remove("hidden");
  }

  function showFormError(msg) {
    if (!msg) {
      els.formError.classList.add("hidden");
      els.formError.textContent = "";
      return;
    }
    els.formError.textContent = msg;
    els.formError.classList.remove("hidden");
  }

  function setView(viewName) {
    state.view = viewName;
    els.viewQueue.classList.toggle("hidden", viewName !== "queue");
    els.viewReview.classList.toggle("hidden", viewName !== "review");
    els.viewHistory.classList.toggle("hidden", viewName !== "history");

    els.navQueue.classList.toggle("active", viewName === "queue" || viewName === "review");
    els.navHistory.classList.toggle("active", viewName === "history");
    if (viewName === "history") {
      els.navHistory.setAttribute("aria-current", "page");
      els.navQueue.removeAttribute("aria-current");
    } else {
      els.navQueue.setAttribute("aria-current", "page");
      els.navHistory.removeAttribute("aria-current");
    }
  }

  async function apiGet(url) {
    const resp = await fetch(url, { headers: { Accept: "application/json" } });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.detail || "Request failed (" + resp.status + ")");
    }
    return data;
  }

  async function loadQueue(keepNotice) {
    if (!keepNotice) showNotice("");
    const data = await apiGet("/api/queue");
    state.queueData = data;
    els.dbLabel.textContent = "Store: " + (data.db_name || "");
    els.navQueueCount.textContent = String(data.pending_count);
    els.navHistoryCount.textContent = String(data.history_count);
    renderQueue(data);
  }

  function renderQueue(data) {
    els.queueContainer.replaceChildren();

    if (!data.documents || data.documents.length === 0) {
      const box = el("div", "empty-state");
      box.appendChild(el("h3", "", "No documents waiting for review"));
      box.appendChild(
        el(
          "p",
          "subtitle",
          "All paused documents have been cleared. Check History to inspect past decisions."
        )
      );
      els.queueContainer.appendChild(box);
      return;
    }

    const table = el("table", "data-table");
    const thead = document.createElement("thead");
    const headRow = document.createElement("tr");
    ["Document ID", "Type", "Review Status", "Extraction Flags", "Waiting", "Action"].forEach((h) => {
      headRow.appendChild(el("th", "", h));
    });
    thead.appendChild(headRow);
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    data.documents.forEach((doc) => {
      const tr = document.createElement("tr");

      tr.appendChild(el("td", "mono", doc.doc_id));
      tr.appendChild(el("td", "", formatDocType(doc.document_type)));

      const statusTd = document.createElement("td");
      statusTd.appendChild(makeStatusPill(doc.review_status));
      tr.appendChild(statusTd);

      const flagsTd = document.createElement("td");
      flagsTd.appendChild(makeFlagBadges(doc.critical_count, doc.minor_count));
      if (doc.ocr_gated) {
        const gatedBadge = el("span", "badge badge-critical", "scan not readable");
        gatedBadge.style.marginLeft = "0.4rem";
        flagsTd.appendChild(gatedBadge);
      }
      tr.appendChild(flagsTd);

      tr.appendChild(el("td", "mono", formatWait(doc.waiting_seconds)));

      const actionTd = document.createElement("td");
      const openBtn = el("button", "btn btn-primary btn-small", "Review");
      openBtn.type = "button";
      openBtn.addEventListener("click", () => openDocument(doc.doc_id));
      actionTd.appendChild(openBtn);
      tr.appendChild(actionTd);

      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    els.queueContainer.appendChild(table);
  }

  function applyZoom() {
    if (state.zoomMode === "fit") {
      els.scanImage.classList.add("fit");
      els.scanImage.style.width = "";
      els.zoomLevel.textContent = "Zoom: Fit";
      els.btnZoomFit.setAttribute("aria-pressed", "true");
      els.btnZoom100.setAttribute("aria-pressed", "false");
    } else {
      els.scanImage.classList.remove("fit");
      els.scanImage.style.width = state.zoomMode + "%";
      els.zoomLevel.textContent = "Zoom: " + state.zoomMode + "%";
      els.btnZoomFit.setAttribute("aria-pressed", "false");
      els.btnZoom100.setAttribute("aria-pressed", state.zoomMode === 100 ? "true" : "false");
    }
  }

  async function openDocument(docId) {
    showFormError("");
    state.editMode = false;
    state.pendingAction = null;
    state.topChoices = {};
    state.lineChoices = {};
    state.expandedLineEdits = new Set();
    state.zoomMode = "fit";

    const doc = await apiGet("/api/queue/" + encodeURIComponent(docId));
    state.currentDoc = doc;
    setView("review");
    renderReviewScreen(doc);
  }

  function renderReviewScreen(doc) {
    els.reviewDocTitle.textContent = doc.doc_id;
    els.reviewDocType.textContent = formatDocType(doc.document_type);

    els.reviewStatusPill.className = "status-pill status-" + (doc.review_status || "pending");
    els.reviewStatusPill.textContent = formatStatusLabel(doc.review_status);

    els.reviewFlagBadges.replaceChildren();
    els.reviewFlagBadges.appendChild(makeFlagBadges(doc.critical_count, doc.minor_count));

    if (doc.is_paused) {
      els.reviewWaitTime.textContent = "Waiting: " + formatWait(doc.waiting_seconds);
      els.reviewWaitTime.classList.remove("hidden");
    } else {
      els.reviewWaitTime.classList.add("hidden");
    }

    // Reasons (critical before minor)
    els.reviewReasonsList.replaceChildren();
    if (!doc.reasons || doc.reasons.length === 0) {
      els.reviewReasonsList.appendChild(el("li", "reason-item", "No check flags recorded."));
    } else {
      doc.reasons.forEach((r) => {
        const li = el(
          "li",
          "reason-item " + (r.severity === "critical" ? "reason-critical" : "reason-minor")
        );
        li.appendChild(
          el(
            "span",
            "badge " + (r.severity === "critical" ? "badge-critical" : "badge-minor"),
            r.severity
          )
        );
        if (r.path) {
          li.appendChild(el("span", "meta-chip", r.path));
        }
        li.appendChild(el("span", "", formatReasonForDisplay(r.reason)));
        els.reviewReasonsList.appendChild(li);
      });
    }

    // Latest review banner when already reviewed (never looks pending)
    if (!doc.is_paused && doc.latest_review) {
      els.reviewedBanner.replaceChildren();
      const head = el("strong", "");
      head.appendChild(
        document.createTextNode(
          "Reviewed (" + formatStatusLabel(doc.review_status) + ") by " + doc.latest_review.reviewer + " on "
        )
      );
      head.appendChild(makeTimestampNode(doc.latest_review.reviewed_at));
      els.reviewedBanner.appendChild(head);
      if (doc.latest_review.note) {
        els.reviewedBanner.appendChild(el("p", "", "Note: " + doc.latest_review.note));
      }
      els.reviewedBanner.classList.remove("hidden");
    } else {
      els.reviewedBanner.classList.add("hidden");
    }

    // Scan image
    els.scanImage.src = doc.scan_url;
    els.scanImage.alt = "Scanned billing document " + doc.doc_id;
    applyZoom();

    // Gated OCR notice
    if (doc.ocr_gated) {
      els.gatedNotice.textContent =
        "OCR path stopped by readability gate: scan not readable. No OCR fields were extracted; review using the scan and image-path fields below.";
      els.gatedNotice.classList.remove("hidden");
    } else {
      els.gatedNotice.classList.add("hidden");
    }

    // Action card visibility
    if (doc.is_paused) {
      els.actionsCard.classList.remove("hidden");
      els.inputNote.value = "";
      els.confirmPanel.classList.add("hidden");
      updateActionBars();
    } else {
      els.actionsCard.classList.add("hidden");
    }

    renderFieldsTables(doc);
  }

  function updateActionBars() {
    els.modeIndicator.textContent = state.editMode ? "Editing corrections" : "View mode";
    els.actionButtons.classList.toggle("hidden", state.editMode);
    els.correctModeBar.classList.toggle("hidden", !state.editMode);
  }

  function makeDisagreeChoices(groupName, fieldName, legendText, ocrVal, imgVal, storeMap, key) {
    const fieldset = el("fieldset", "choice-group");
    fieldset.appendChild(el("legend", "", legendText || "Choose value (nothing preselected)"));

    const existing = storeMap[key] || { mode: null, customValue: "" };

    function addRadio(modeValue, labelText, disabled) {
      const label = el("label", "choice-option");
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = groupName;
      radio.value = modeValue;
      radio.checked = existing.mode === modeValue;
      radio.disabled = Boolean(disabled);
      radio.addEventListener("change", () => {
        storeMap[key] = { mode: modeValue, customValue: customInput.value || "" };
        if (customInput) {
          customInput.classList.toggle("hidden", modeValue !== "custom");
          if (modeValue === "custom") customInput.focus();
        }
      });
      label.appendChild(radio);
      label.appendChild(el("span", "", labelText));
      fieldset.appendChild(label);
    }

    const ocrDisplay = formatDisplayValue(fieldName, ocrVal);
    const imgDisplay = formatDisplayValue(fieldName, imgVal);

    addRadio("ocr", "Use OCR: " + ocrDisplay, false);
    addRadio("image", "Use Image: " + imgDisplay, false);
    addRadio("custom", "Type another value", false);

    const customInput = document.createElement("input");
    customInput.type = "text";
    customInput.className = "inline-edit-input" + (existing.mode === "custom" ? "" : " hidden");
    customInput.placeholder = isMoneyField(fieldName) ? "Enter amount (e.g. 8946.75)" : "Enter corrected value";
    customInput.value = existing.customValue || "";
    customInput.setAttribute("aria-label", "Custom value for " + key);
    customInput.addEventListener("input", () => {
      storeMap[key] = { mode: "custom", customValue: customInput.value };
    });
    fieldset.appendChild(customInput);

    return fieldset;
  }

  function makeAgreeEditor(fieldName, labelText, currentVal, storeMap, key) {
    const wrap = el("div", "agree-edit-wrap");
    const existing = storeMap[key];
    const toggleBtn = el(
      "button",
      "btn btn-small btn-secondary",
      existing && existing.mode === "custom" ? "Clear edit" : "Edit"
    );
    toggleBtn.type = "button";

    const input = document.createElement("input");
    input.type = "text";
    input.className =
      "inline-edit-input" + (existing && existing.mode === "custom" ? "" : " hidden");
    input.placeholder =
      "Override " + labelText + " (current: " + formatDisplayValue(fieldName, currentVal) + ")";
    input.value = existing && existing.mode === "custom" ? existing.customValue : "";
    input.setAttribute("aria-label", "Override value for " + labelText);

    toggleBtn.addEventListener("click", () => {
      if (input.classList.contains("hidden")) {
        input.classList.remove("hidden");
        toggleBtn.textContent = "Clear edit";
        storeMap[key] = { mode: "custom", customValue: input.value };
        input.focus();
      } else {
        input.classList.add("hidden");
        input.value = "";
        delete storeMap[key];
        toggleBtn.textContent = "Edit";
      }
    });

    input.addEventListener("input", () => {
      storeMap[key] = { mode: "custom", customValue: input.value };
    });

    wrap.appendChild(toggleBtn);
    wrap.appendChild(input);
    return wrap;
  }

  function renderFieldsTables(doc) {
    els.fieldsTableWrap.replaceChildren();
    els.lineItemsWrap.replaceChildren();

    const ocrExt = doc.ocr_gated ? null : doc.ocr_extraction;
    const imgExt = doc.image_extraction;
    const topFields = doc.top_fields || [];

    // Compact top-level fields table: agreed values appear once; only disagreements show OCR vs Image side by side.
    const table = el("table", "data-table compact-table");
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    hr.appendChild(el("th", "", "Field"));
    hr.appendChild(el("th", "", doc.ocr_gated ? "Image Path Value" : "Extracted Value"));
    if (state.editMode) {
      hr.appendChild(el("th", "", "Correction"));
    }
    thead.appendChild(hr);
    table.appendChild(thead);

    const tbody = document.createElement("tbody");
    topFields.forEach((fname) => {
      const ocrVal = ocrExt ? ocrExt[fname] : null;
      const imgVal = imgExt ? imgExt[fname] : null;
      const disagrees = !doc.ocr_gated && ocrExt && imgExt && !valuesAgree(fname, ocrVal, imgVal);
      const agreedVal = imgExt ? imgVal : ocrVal;

      const tr = document.createElement("tr");
      if (disagrees) tr.className = "row-disagree";

      const labelTd = el("td", "field-label-cell");
      labelTd.appendChild(el("span", "", FIELD_LABELS[fname] || fname));
      if (disagrees) {
        labelTd.appendChild(el("span", "disagree-tag", "disagreement"));
      }
      tr.appendChild(labelTd);

      const valTd = document.createElement("td");
      if (disagrees) {
        valTd.appendChild(makeSideBySideDiff(fname, ocrVal, imgVal));
      } else {
        valTd.appendChild(renderValueNode(fname, agreedVal));
      }
      tr.appendChild(valTd);

      if (state.editMode) {
        const editTd = document.createElement("td");
        if (disagrees) {
          editTd.appendChild(
            makeDisagreeChoices(
              "top_" + fname,
              fname,
              "Choose value (nothing preselected)",
              ocrVal,
              imgVal,
              state.topChoices,
              fname
            )
          );
        } else {
          editTd.appendChild(
            makeAgreeEditor(fname, FIELD_LABELS[fname] || fname, agreedVal, state.topChoices, fname)
          );
        }
        tr.appendChild(editTd);
      }

      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    els.fieldsTableWrap.appendChild(table);

    // Compact single-table Line Items: one row per line item.
    const ocrItems = ocrExt && Array.isArray(ocrExt.line_items) ? ocrExt.line_items : [];
    const imgItems = imgExt && Array.isArray(imgExt.line_items) ? imgExt.line_items : [];
    const maxLines = Math.max(ocrItems.length, imgItems.length);

    if (maxLines === 0) {
      els.lineItemsWrap.appendChild(el("p", "subtitle", "No line items extracted."));
      return;
    }

    const colSpan = state.editMode ? 6 : 5;
    const lt = el("table", "data-table compact-table line-table");
    const lhead = document.createElement("thead");
    const lhr = document.createElement("tr");
    lhr.appendChild(el("th", "", "#"));
    lhr.appendChild(el("th", "", "Rev Code"));
    lhr.appendChild(el("th", "", "Description"));
    lhr.appendChild(el("th", "num-col", "Units"));
    lhr.appendChild(el("th", "num-col", "Amount"));
    if (state.editMode) {
      lhr.appendChild(el("th", "", "Edit"));
    }
    lhead.appendChild(lhr);
    lt.appendChild(lhead);

    const lbody = document.createElement("tbody");
    for (let idx = 0; idx < maxLines; idx++) {
      const oItem = ocrItems[idx] || null;
      const iItem = imgItems[idx] || null;
      const disagreeingFields = [];
      const agreeingFields = [];

      const tr = document.createElement("tr");
      tr.appendChild(el("td", "mono", String(idx + 1)));

      LINE_ITEM_FIELDS.forEach((lf) => {
        const ov = oItem ? oItem[lf] : null;
        const iv = iItem ? iItem[lf] : null;
        const disagrees = !doc.ocr_gated && ocrExt && imgExt && !valuesAgree(lf, ov, iv);
        const agreedVal = iItem ? iv : ov;

        const td = document.createElement("td");
        if (lf === "units" || lf === "amount") {
          td.classList.add("num-col");
        }
        if (disagrees) {
          disagreeingFields.push({ field: lf, ocrVal: ov, imgVal: iv });
          td.classList.add("cell-disagree");
          td.appendChild(makeSideBySideDiff(lf, ov, iv));
        } else {
          agreeingFields.push({ field: lf, currentVal: agreedVal });
          td.appendChild(renderValueNode(lf, agreedVal));
        }
        tr.appendChild(td);
      });

      if (state.editMode) {
        const actionTd = document.createElement("td");
        if (agreeingFields.length > 0) {
          const isOpen = state.expandedLineEdits.has(idx);
          const btn = el("button", "btn btn-small btn-secondary", isOpen ? "Done" : "Edit");
          btn.type = "button";
          btn.setAttribute("aria-label", (isOpen ? "Close editor for" : "Edit agreeing fields on") + " line " + (idx + 1));
          btn.addEventListener("click", () => {
            if (state.expandedLineEdits.has(idx)) {
              state.expandedLineEdits.delete(idx);
            } else {
              state.expandedLineEdits.add(idx);
            }
            renderFieldsTables(doc);
          });
          actionTd.appendChild(btn);
        }
        tr.appendChild(actionTd);
      }

      lbody.appendChild(tr);

      // In Correct mode, show the three unpreselected choices for each disagreeing cell on this line
      if (state.editMode && disagreeingFields.length > 0) {
        const resolveTr = el("tr", "line-resolve-row");
        const resolveTd = document.createElement("td");
        resolveTd.colSpan = colSpan;
        const grid = el("div", "line-resolve-grid");
        disagreeingFields.forEach((d) => {
          const choiceKey = idx + "." + d.field;
          const legend =
            "Line " +
            (idx + 1) +
            " " +
            (FIELD_LABELS[d.field] || d.field) +
            " (nothing preselected)";
          grid.appendChild(
            makeDisagreeChoices(
              "line_" + idx + "_" + d.field,
              d.field,
              legend,
              d.ocrVal,
              d.imgVal,
              state.lineChoices,
              choiceKey
            )
          );
        });
        resolveTd.appendChild(grid);
        resolveTr.appendChild(resolveTd);
        lbody.appendChild(resolveTr);
      }

      // Optional inline editor for agreeing fields on this line when toggled open
      if (state.editMode && state.expandedLineEdits.has(idx) && agreeingFields.length > 0) {
        const editTr = el("tr", "line-edit-row");
        const editTd = document.createElement("td");
        editTd.colSpan = colSpan;
        const grid = el("div", "line-edit-grid");
        agreeingFields.forEach((af) => {
          const choiceKey = idx + "." + af.field;
          const existing = state.lineChoices[choiceKey];
          const fieldWrap = el("div", "line-edit-field");
          const inputId = "edit-line-" + idx + "-" + af.field;
          const lbl = el(
            "label",
            "",
            "Line " + (idx + 1) + " " + (FIELD_LABELS[af.field] || af.field)
          );
          lbl.setAttribute("for", inputId);
          const inp = document.createElement("input");
          inp.id = inputId;
          inp.type = "text";
          inp.className = "inline-edit-input";
          inp.placeholder = "Current: " + formatDisplayValue(af.field, af.currentVal);
          inp.value = existing && existing.mode === "custom" ? existing.customValue : "";
          inp.addEventListener("input", () => {
            if (inp.value.trim() === "") {
              delete state.lineChoices[choiceKey];
            } else {
              state.lineChoices[choiceKey] = { mode: "custom", customValue: inp.value };
            }
          });
          fieldWrap.appendChild(lbl);
          fieldWrap.appendChild(inp);
          grid.appendChild(fieldWrap);
        });
        editTd.appendChild(grid);
        editTr.appendChild(editTd);
        lbody.appendChild(editTr);
      }
    }
    lt.appendChild(lbody);
    els.lineItemsWrap.appendChild(lt);
  }

  function parseTypedInput(fieldName, rawText) {
    const trimmed = String(rawText).trim();
    if (trimmed === "") return null;
    if (INT_FIELDS.has(fieldName)) {
      if (/^-?\d+$/.test(trimmed)) return Number.parseInt(trimmed, 10);
      return trimmed; // let API return clear 422 type error
    }
    if (FLOAT_FIELDS.has(fieldName)) {
      const cleaned = trimmed.replace(/[$,]/g, "");
      if (/^-?\d+(\.\d+)?$/.test(cleaned)) return Number.parseFloat(cleaned);
      return trimmed; // let API return clear 422 type error
    }
    return trimmed;
  }

  function collectCorrections(doc) {
    const corrected = {};
    const ocrExt = doc.ocr_gated ? null : doc.ocr_extraction;
    const imgExt = doc.image_extraction;

    Object.entries(state.topChoices).forEach(([fname, choice]) => {
      if (!choice || !choice.mode) return;
      if (choice.mode === "ocr") {
        corrected[fname] = ocrExt ? ocrExt[fname] : null;
      } else if (choice.mode === "image") {
        corrected[fname] = imgExt ? imgExt[fname] : null;
      } else if (choice.mode === "custom") {
        if (String(choice.customValue || "").trim() === "") return;
        corrected[fname] = parseTypedInput(fname, choice.customValue);
      }
    });

    const editedLineKeys = Object.entries(state.lineChoices).filter(([, c]) => {
      if (!c || !c.mode) return false;
      if (c.mode === "custom") return String(c.customValue || "").trim() !== "";
      return true;
    });

    if (editedLineKeys.length > 0) {
      const baseItems =
        (imgExt && Array.isArray(imgExt.line_items) ? imgExt.line_items : null) ||
        (ocrExt && Array.isArray(ocrExt.line_items) ? ocrExt.line_items : []);
      const ocrItems = ocrExt && Array.isArray(ocrExt.line_items) ? ocrExt.line_items : [];
      const imgItems = imgExt && Array.isArray(imgExt.line_items) ? imgExt.line_items : [];
      const maxLines = Math.max(ocrItems.length, imgItems.length);
      const mergedItems = [];
      for (let i = 0; i < maxLines; i++) {
        const src = baseItems[i] || ocrItems[i] || imgItems[i] || {};
        mergedItems.push({
          revenue_code: src.revenue_code ?? null,
          description: src.description ?? null,
          units: src.units ?? null,
          amount: src.amount ?? null,
        });
      }
      editedLineKeys.forEach(([key, choice]) => {
        const parts = key.split(".");
        const idx = Number.parseInt(parts[0], 10);
        const lf = parts[1];
        if (choice.mode === "ocr") {
          mergedItems[idx][lf] = ocrItems[idx] ? ocrItems[idx][lf] : null;
        } else if (choice.mode === "image") {
          mergedItems[idx][lf] = imgItems[idx] ? imgItems[idx][lf] : null;
        } else if (choice.mode === "custom") {
          mergedItems[idx][lf] = parseTypedInput(lf, choice.customValue);
        }
      });
      corrected.line_items = mergedItems;
    }

    return corrected;
  }

  function openConfirmation(decision) {
    showFormError("");
    const note = els.inputNote.value.trim();
    const reviewer = els.inputReviewer.value.trim() || "reviewer";
    let corrected = null;

    if (decision === "correct") {
      corrected = collectCorrections(state.currentDoc);
      if (Object.keys(corrected).length === 0) {
        showFormError("Select or enter at least one field correction before submitting.");
        return;
      }
      if (!note) {
        showFormError("A note is required when submitting a correction.");
        els.inputNote.focus();
        return;
      }
    }

    state.pendingAction = { decision, corrected, note, reviewer };
    els.confirmTitle.textContent = "Confirm " + decision.toUpperCase() + " for " + state.currentDoc.doc_id;
    els.confirmSummary.textContent =
      "Decision: " +
      decision +
      " | Reviewer: " +
      reviewer +
      (note ? " | Note: " + note : " | (no note)");

    els.confirmChanges.replaceChildren();
    if (corrected) {
      Object.entries(corrected).forEach(([k, v]) => {
        if (k === "line_items" && Array.isArray(v)) {
          Object.entries(state.lineChoices).forEach(([ckey, choice]) => {
            if (!choice || !choice.mode) return;
            if (choice.mode === "custom" && String(choice.customValue || "").trim() === "") return;
            const parts = ckey.split(".");
            const idx = Number.parseInt(parts[0], 10);
            const lf = parts[1];
            const val = v[idx] ? v[idx][lf] : null;
            els.confirmChanges.appendChild(
              el("li", "mono", "line_items[" + (idx + 1) + "]." + lf + " = " + formatDisplayValue(lf, val))
            );
          });
        } else {
          els.confirmChanges.appendChild(
            el("li", "mono", k + " = " + formatDisplayValue(k, v))
          );
        }
      });
    }
    els.confirmPanel.classList.remove("hidden");
    els.btnConfirmSubmit.focus();
  }

  async function submitConfirmedDecision() {
    if (!state.pendingAction || !state.currentDoc) return;
    showFormError("");
    els.btnConfirmSubmit.disabled = true;

    try {
      const resp = await fetch(
        "/api/reviews/" + encodeURIComponent(state.currentDoc.doc_id) + "/decision",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", Accept: "application/json" },
          body: JSON.stringify(state.pendingAction),
        }
      );
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        showFormError(data.detail || "Decision failed (" + resp.status + ")");
        els.confirmPanel.classList.add("hidden");
        return;
      }

      const doneMsg =
        data.doc_id +
        " marked " +
        data.status +
        " (" +
        data.remaining_count +
        " remaining in queue).";
      showNotice(doneMsg);
      await loadQueue(true);

      if (data.next_doc_id) {
        await openDocument(data.next_doc_id);
      } else {
        setView("queue");
      }
    } catch (err) {
      showFormError(String(err.message || err));
    } finally {
      els.btnConfirmSubmit.disabled = false;
    }
  }

  async function loadHistory() {
    const data = await apiGet("/api/reviews");
    els.navHistoryCount.textContent = String(data.count);
    if (typeof data.pending_count === "number") {
      els.navQueueCount.textContent = String(data.pending_count);
    }
    renderHistory(data);
  }

  function renderHistory(data) {
    els.historyContainer.replaceChildren();
    if (!data.reviews || data.reviews.length === 0) {
      const empty = el("div", "empty-state");
      empty.appendChild(el("h3", "", "No review decisions yet"));
      empty.appendChild(
        el("p", "subtitle", "Completed approvals, corrections, and rejections will appear here.")
      );
      els.historyContainer.appendChild(empty);
      return;
    }

    data.reviews.forEach((item) => {
      const card = el("article", "history-card");

      const header = el("div", "history-card-header");
      const left = el("div", "review-title-group");
      left.appendChild(el("strong", "mono", item.doc_id));
      left.appendChild(el("span", "meta-chip", formatDocType(item.document_type)));
      left.appendChild(makeStatusPill(item.review_status));
      if (item.extraction_flags) {
        left.appendChild(
          makeFlagBadges(
            item.extraction_flags.critical_count,
            item.extraction_flags.minor_count
          )
        );
      }
      header.appendChild(left);

      const inspectBtn = el("button", "btn btn-secondary btn-small", "Inspect");
      inspectBtn.type = "button";
      inspectBtn.addEventListener("click", () => openDocument(item.doc_id));
      header.appendChild(inspectBtn);
      card.appendChild(header);

      const metaP = el("p", "history-meta");
      metaP.appendChild(document.createTextNode("Reviewer: " + item.reviewer + " | Reviewed: "));
      metaP.appendChild(makeTimestampNode(item.reviewed_at));
      card.appendChild(metaP);

      if (item.note) {
        const noteP = el("p", "");
        noteP.appendChild(el("strong", "", "Note: "));
        noteP.appendChild(document.createTextNode(item.note));
        card.appendChild(noteP);
      }

      if (item.changes && item.changes.length > 0) {
        const ul = el("ul", "changes-list");
        item.changes.forEach((ch) => {
          const li = el("li", "mono");
          const ocrTxt = formatDisplayValue(ch.field, ch.ocr_value);
          const imgTxt = formatDisplayValue(ch.field, ch.image_value);
          const corrTxt = formatDisplayValue(ch.field, ch.corrected_value);
          li.textContent =
            ch.field +
            ": OCR=" +
            ocrTxt +
            ", Image=" +
            imgTxt +
            " -> Corrected=" +
            corrTxt;
          ul.appendChild(li);
        });
        card.appendChild(ul);
      }

      els.historyContainer.appendChild(card);
    });
  }

  // Event wiring
  els.navQueue.addEventListener("click", async () => {
    setView("queue");
    await loadQueue();
  });

  els.navHistory.addEventListener("click", async () => {
    setView("history");
    await loadHistory();
  });

  els.btnRefreshQueue.addEventListener("click", () => loadQueue());
  els.btnRefreshHistory.addEventListener("click", () => loadHistory());

  els.btnBackQueue.addEventListener("click", async () => {
    setView("queue");
    await loadQueue(true);
  });

  els.btnZoomIn.addEventListener("click", () => {
    state.zoomMode = state.zoomMode === "fit" ? 125 : Math.min(300, state.zoomMode + 25);
    applyZoom();
  });

  els.btnZoomOut.addEventListener("click", () => {
    state.zoomMode = state.zoomMode === "fit" ? 75 : Math.max(50, state.zoomMode - 25);
    applyZoom();
  });

  els.btnZoom100.addEventListener("click", () => {
    state.zoomMode = 100;
    applyZoom();
  });

  els.btnZoomFit.addEventListener("click", () => {
    state.zoomMode = "fit";
    applyZoom();
  });

  els.btnApprove.addEventListener("click", () => openConfirmation("approve"));
  els.btnReject.addEventListener("click", () => openConfirmation("reject"));

  els.btnCorrect.addEventListener("click", () => {
    showFormError("");
    state.editMode = true;
    state.topChoices = {};
    state.lineChoices = {};
    state.expandedLineEdits = new Set();
    els.confirmPanel.classList.add("hidden");
    updateActionBars();
    renderFieldsTables(state.currentDoc);
  });

  els.btnCancelCorrect.addEventListener("click", () => {
    showFormError("");
    state.editMode = false;
    state.topChoices = {};
    state.lineChoices = {};
    state.expandedLineEdits = new Set();
    els.confirmPanel.classList.add("hidden");
    updateActionBars();
    renderFieldsTables(state.currentDoc);
  });

  els.btnSubmitCorrect.addEventListener("click", () => openConfirmation("correct"));
  els.btnConfirmCancel.addEventListener("click", () => {
    state.pendingAction = null;
    els.confirmPanel.classList.add("hidden");
  });
  els.btnConfirmSubmit.addEventListener("click", () => submitConfirmedDecision());

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && !els.confirmPanel.classList.contains("hidden")) {
      state.pendingAction = null;
      els.confirmPanel.classList.add("hidden");
    }
  });

  // Initial load
  loadQueue().catch((err) => showNotice("Error loading queue: " + err.message));
})();
