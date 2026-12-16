/* SongNhat AI-02 | Sales Workspace Client Logic (PLPT-24 / PLPT-25) */

const API_BASE =
  window.location.protocol.startsWith("http") && window.location.port === "8000"
    ? window.location.origin
    : "http://127.0.0.1:8000";

const WORKSPACE_ACTION_ROLES = ["SALES_READER", "SUPERVISOR", "ADMINISTRATOR"];
const QUEUE_VIEWS = new Set(["active", "unscored", "quarantine"]);
const SCORE_BREAKDOWN_SHORT_LABELS = {
  product_fit: "SP",
  spec_completeness: "TS",
  sla_urgency: "Hạn",
  enquiry_age: "Tuổi",
};
const NOTE_QUICK_REASONS = {
  QUALIFICATION_NOTE: [
    "Đã xác nhận thông số kỹ thuật",
    "Chờ khách bổ sung bản vẽ/công suất",
    "Đã gửi báo giá sơ bộ",
    "Khách hẹn gọi lại",
  ],
  LOCAL_CLOSE: [
    "Khách hủy yêu cầu",
    "Đã xử lý qua kênh khác",
    "Trùng hồ sơ đã báo giá",
    "Ngoài phạm vi sản phẩm",
  ],
};
const OVERRIDE_QUICK_REASONS = [
  "Khách gọi gấp trong ngày",
  "Đơn hàng dự án đang triển khai",
  "Cần làm rõ thông số kỹ thuật gấp",
];
let currentView = "active";
let currentPage = 1;
let pageLimit = 50;
let totalPages = 1;
let currentTheme = "light";
let pendingOverrideEnqId = "";
let pendingOverrideRow = null;
let pendingOverrideOpener = null;
let pendingNoteState = null;
let triageStartMs = performance.now();
const sentExposureKeys = new Set();

function getSavedTheme() {
  try {
    if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.getItem === "function") {
      return localStorage.getItem("sn_theme") === "dark" ? "dark" : "light";
    }
  } catch (_) {}
  return "light";
}

function saveTheme(theme) {
  try {
    if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.setItem === "function") {
      localStorage.setItem("sn_theme", theme);
    }
  } catch (_) {}
}

function applyTheme(theme) {
  const normalized = theme === "dark" ? "dark" : "light";
  currentTheme = normalized;
  if (typeof document !== "undefined" && document.documentElement) {
    if (typeof document.documentElement.setAttribute === "function") {
      document.documentElement.setAttribute("data-theme", normalized);
    }
    if (document.documentElement.dataset) {
      document.documentElement.dataset.theme = normalized;
    }
  }
  const toggleBtn = document.getElementById("btn-theme-toggle");
  if (toggleBtn && typeof toggleBtn.setAttribute === "function") {
    toggleBtn.setAttribute("aria-pressed", normalized === "dark" ? "true" : "false");
  }
  const labelEl = document.getElementById("theme-toggle-label");
  if (labelEl) {
    labelEl.textContent = normalized === "dark" ? "Chế độ sáng" : "Chế độ tối";
  }
}

function setBlockPanelExpanded(expanded) {
  const bodyEl = document.getElementById("block-panel-body");
  if (bodyEl && bodyEl.classList) {
    bodyEl.classList.toggle("is-collapsed", !expanded);
  }
  const toggleBtn = document.getElementById("btn-toggle-block");
  if (toggleBtn) {
    if (typeof toggleBtn.setAttribute === "function") {
      toggleBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    }
    toggleBtn.textContent = expanded ? "Thu gọn biểu mẫu" : "Mở biểu mẫu chặn";
  }
}

function syncQueueToolbarVisibility(view) {
  const toolbar = document.getElementById("queue-toolbar");
  if (!toolbar) return;
  toolbar.style.display = QUEUE_VIEWS.has(view) ? "" : "none";
}

function setFieldInlineError(errElId, inputElId, msg) {
  const errEl = document.getElementById(errElId);
  const inputEl = document.getElementById(inputElId);
  if (errEl) {
    errEl.textContent = msg || "";
    if (errEl.style) {
      errEl.style.display = msg ? "block" : "none";
    }
  }
  if (inputEl && typeof inputEl.setAttribute === "function") {
    if (msg) {
      inputEl.setAttribute("aria-invalid", "true");
    } else if (typeof inputEl.removeAttribute === "function") {
      inputEl.removeAttribute("aria-invalid");
    }
  }
}

function formatScoreBreakdown(breakdown) {
  if (!Array.isArray(breakdown) || breakdown.length === 0) return null;
  const validItems = breakdown.filter((b) => b && typeof b === "object");
  if (validItems.length === 0) return null;
  const parts = [];
  const fullParts = [];
  for (const item of validItems) {
    const key = String(item.key || "");
    const shortLabel = SCORE_BREAKDOWN_SHORT_LABELS[key] || String(item.label || key || "Mục");
    const fullLabel = String(item.label || shortLabel);
    const pts = Number.isFinite(Number(item.points)) ? Number(item.points) : 0;
    parts.push(`${shortLabel} ${pts}`);
    const maxPts = Number.isFinite(Number(item.max_points)) ? `/${Number(item.max_points)}` : "";
    fullParts.push(`${fullLabel}: ${pts}${maxPts}`);
  }
  return { text: parts.join(" + "), title: fullParts.join(" · ") };
}

function renderQuickChips(containerId, reasons, inputId, errorId) {
  const container = document.getElementById(containerId);
  if (!container) return;
  const chips = (Array.isArray(reasons) ? reasons : []).map((reason) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "quick-chip";
    btn.textContent = String(reason);
    btn.addEventListener("click", () => {
      const inputEl = document.getElementById(inputId);
      if (inputEl) {
        inputEl.value = String(reason);
      }
      setFieldInlineError(errorId, inputId, "");
      if (inputEl && typeof inputEl.focus === "function") {
        inputEl.focus();
      }
    });
    return btn;
  });
  container.replaceChildren(...chips);
}

function stripVietnameseDiacritics(str) {
  return String(str || "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

function getSession() {
  const role = sessionStorage.getItem("sn_role");
  const userId = sessionStorage.getItem("sn_user_id");
  const token = sessionStorage.getItem("sn_token");
  const expired = sessionStorage.getItem("sn_expired") === "true";
  if (!role || !token || expired) return null;
  return { role, userId: userId || "sales_01", token };
}

function showLogin(errMsg = "") {
  document.getElementById("login-screen").style.display = "block";
  document.getElementById("workspace-screen").style.display = "none";
  const msgEl = document.getElementById("login-msg");
  if (errMsg) {
    msgEl.className = "msg err";
    msgEl.textContent = errMsg;
  } else {
    msgEl.className = "msg";
    msgEl.textContent = "";
  }
}

function showWorkspace() {
  const sess = getSession();
  if (!sess) {
    showLogin("Phiên đăng nhập chưa khởi tạo hoặc đã hết hạn (401).");
    return;
  }
  document.getElementById("login-screen").style.display = "none";
  document.getElementById("workspace-screen").style.display = "block";
  document.getElementById("current-role").textContent = sess.role;
  const canSeeOpsTabs = ["DATA_STEWARD", "SUPERVISOR", "MODEL_REVIEWER", "ADMINISTRATOR"].includes(sess.role);
  const opsGroup = document.getElementById("ops-tabs-group");
  if (opsGroup) {
    opsGroup.style.display = canSeeOpsTabs ? "" : "none";
  }
  const techMetaDetails = document.getElementById("tech-meta-details");
  if (techMetaDetails) {
    techMetaDetails.open = canSeeOpsTabs;
  }
  const pipeTab = document.getElementById("tab-btn-pipeline");
  if (pipeTab) {
    pipeTab.style.display = canSeeOpsTabs ? "" : "none";
  }
  const g1Tab = document.getElementById("tab-btn-gate-g1");
  if (g1Tab) {
    g1Tab.style.display = canSeeOpsTabs ? "" : "none";
  }
  const s4Tab = document.getElementById("tab-btn-sprint4");
  if (s4Tab) {
    s4Tab.style.display = canSeeOpsTabs ? "" : "none";
  }
  const s5Tab = document.getElementById("tab-btn-sprint5");
  if (s5Tab) {
    s5Tab.style.display = canSeeOpsTabs ? "" : "none";
  }
  const canExportQueue = WORKSPACE_ACTION_ROLES.includes(sess.role);
  for (const btnId of ["btn-export-queue-csv", "btn-export-queue-json"]) {
    const btn = document.getElementById(btnId);
    if (btn) {
      btn.disabled = !canExportQueue;
      btn.style.display = canExportQueue ? "" : "none";
    }
  }
  if (!canSeeOpsTabs && (currentView === "pipeline" || currentView === "gate_g1" || currentView === "sprint4" || currentView === "sprint5")) {
    currentView = "active";
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === "active"));
  }
  loadQueue();
  loadPilotTelemetry();
}

function showMessage(type, text) {
  const msgEl = document.getElementById("action-msg");
  msgEl.className = `msg ${type}`;
  msgEl.textContent = text;
}

async function apiFetch(path, options = {}) {
  const sess = getSession();
  if (!sess) {
    showLogin("Phiên đăng nhập không hợp lệ (401).");
    throw new Error("Unauthorized");
  }
  const headers = {
    "Content-Type": "application/json",
    Authorization: `Bearer ${sess.token}`,
    ...(options.headers || {}),
  };
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (res.status === 401) {
    sessionStorage.removeItem("sn_role");
    showLogin("Phiên đã hết hạn hoặc truy cập trái phép (HTTP 401). Vui lòng đăng nhập lại.");
    throw new Error("HTTP 401");
  }
  return res;
}

function openOverrideModal(rowOrEnqId, opener = null) {
  const row =
    rowOrEnqId && typeof rowOrEnqId === "object"
      ? rowOrEnqId
      : { enquiry_id: String(rowOrEnqId || ""), account_key: "", model_rank: null, scoring_mode: "RULES_BASELINE" };
  pendingOverrideRow = {
    enquiry_id: row.enquiry_id || "",
    account_key: row.account_key || "",
    model_rank: row.model_rank ?? null,
    scoring_mode: row.scoring_mode || "RULES_BASELINE",
  };
  pendingOverrideEnqId = pendingOverrideRow.enquiry_id;
  pendingOverrideOpener = opener || null;
  const labelEl = document.getElementById("ov-enquiry-label");
  if (labelEl) labelEl.textContent = pendingOverrideEnqId;
  const justEl = document.getElementById("override-justification");
  if (justEl) justEl.value = "";
  renderQuickChips(
    "override-quick-chips",
    OVERRIDE_QUICK_REASONS,
    "override-justification",
    "override-modal-error"
  );
  setFieldInlineError("override-modal-error", "override-justification", "");
  const ovModal = document.getElementById("override-modal");
  if (ovModal) ovModal.style.display = "flex";
  if (justEl && typeof justEl.focus === "function") justEl.focus();
}

function closeOverrideModal() {
  const ovModal = document.getElementById("override-modal");
  if (ovModal) ovModal.style.display = "none";
  setFieldInlineError("override-modal-error", "override-justification", "");
  const opener = pendingOverrideOpener;
  pendingOverrideOpener = null;
  if (opener && typeof opener.focus === "function") opener.focus();
}

function openNoteModal(row, decisionType, opener = null) {
  const isQual = decisionType === "QUALIFICATION_NOTE";
  const enqId = String((row && row.enquiry_id) || "");
  pendingNoteState = {
    enquiry_id: enqId,
    decision_type: isQual ? "QUALIFICATION_NOTE" : "LOCAL_CLOSE",
    opener: opener || null,
  };
  const titleEl = document.getElementById("note-modal-title");
  if (titleEl) {
    titleEl.textContent = isQual ? "Ghi chú Qualification" : "Đóng hồ sơ cục bộ";
  }
  const enqLabelEl = document.getElementById("note-modal-enquiry-label");
  if (enqLabelEl) {
    enqLabelEl.textContent = `Mã hồ sơ: ${enqId}`;
  }
  const inputLabelEl = document.getElementById("note-modal-input-label");
  if (inputLabelEl) {
    inputLabelEl.textContent = isQual
      ? "Nội dung ghi chú qualification (bắt buộc)"
      : "Lý do đóng cục bộ (bắt buộc)";
  }
  const inputEl = document.getElementById("note-modal-input");
  if (inputEl) {
    inputEl.value = "";
    inputEl.placeholder = isQual
      ? "Nhập ghi chú qualification chi tiết..."
      : "Nhập lý do đóng hồ sơ cục bộ...";
  }
  const submitBtn = document.getElementById("btn-note-submit");
  if (submitBtn) {
    submitBtn.textContent = isQual ? "Lưu ghi chú" : "Xác nhận đóng cục bộ";
  }
  renderQuickChips(
    "note-quick-chips",
    NOTE_QUICK_REASONS[isQual ? "QUALIFICATION_NOTE" : "LOCAL_CLOSE"],
    "note-modal-input",
    "note-modal-error"
  );
  setFieldInlineError("note-modal-error", "note-modal-input", "");
  const noteModal = document.getElementById("note-modal");
  if (noteModal) noteModal.style.display = "flex";
  if (inputEl && typeof inputEl.focus === "function") inputEl.focus();
}

function closeNoteModal() {
  const noteModal = document.getElementById("note-modal");
  if (noteModal) noteModal.style.display = "none";
  setFieldInlineError("note-modal-error", "note-modal-input", "");
  const opener = pendingNoteState ? pendingNoteState.opener : null;
  pendingNoteState = null;
  if (opener && typeof opener.focus === "function") opener.focus();
}

function buildQueueRow(row) {
  const tr = document.createElement("tr");
  tr.dataset.enquiryId = String(row.enquiry_id || "");
  tr.dataset.accountKey = String(row.account_key || "");

  if (currentView === "quarantine") {
    const tdQ = document.createElement("td");
    tdQ.colSpan = 8;
    tdQ.textContent = `${row.enquiry_id || "(no-id)"} | ${row.quarantine_source || ""} | Lý do: ${row.quarantine_reason || ""}`;
    tr.appendChild(tdQ);
    return tr;
  }

  const tdModelRank = document.createElement("td");
  tdModelRank.className = "cell-rank mono";
  tdModelRank.textContent = `#${row.model_rank}`;

  const tdWorkOrder = document.createElement("td");
  tdWorkOrder.className = "cell-order";
  const strongOrder = document.createElement("strong");
  strongOrder.className = "mono";
  strongOrder.textContent = `#${row.final_work_order}`;
  tdWorkOrder.appendChild(strongOrder);
  if (
    row.allocation_type === "EXPLORATION_10PCT" ||
    row.allocation_type === "OVERFLOW_OUTSIDE_K" ||
    row.allocation_type === "OVERRIDE_PROMOTED"
  ) {
    const expTag = document.createElement("div");
    expTag.className = row.allocation_type === "OVERFLOW_OUTSIDE_K" ? "badge badge-warn" : "badge badge-info";
    expTag.textContent =
      row.allocation_type === "OVERFLOW_OUTSIDE_K" ? "OVERFLOW_OUTSIDE_K (Ngoài Top-K)" : row.allocation_type;
    tdWorkOrder.appendChild(expTag);
  }

  const tdCohortOwner = document.createElement("td");
  tdCohortOwner.textContent = `${row.cohort_id || "-"} / ${row.owner || "Sales Team"}`;

  const tdLead = document.createElement("td");
  tdLead.className = "cell-lead";
  const leadIdEl = document.createElement("strong");
  leadIdEl.className = "mono";
  leadIdEl.textContent = String(row.enquiry_id || "");
  const acctEl = document.createElement("div");
  acctEl.className = "mono";
  acctEl.textContent = String(row.account_key || "");
  const prodEl = document.createElement("div");
  prodEl.className = "product-family";
  prodEl.textContent = String(row.product_family || "");
  tdLead.append(leadIdEl, acctEl, prodEl);
  if (row.spec_completeness === "Minimal") {
    const minBadge = document.createElement("span");
    minBadge.className = "badge badge-warn";
    minBadge.textContent = "Minimal spec";
    tdLead.appendChild(minBadge);
  }

  const tdScore = document.createElement("td");
  tdScore.className = "cell-score";
  // Tuyệt đối không gắn dấu % vào điểm
  const scoreStrong = document.createElement("strong");
  scoreStrong.className = "score-num mono";
  scoreStrong.textContent = String(row.rule_score ?? "");
  const scoreUnit = document.createElement("span");
  scoreUnit.className = "score-unit";
  scoreUnit.textContent = " điểm";
  tdScore.append(scoreStrong, scoreUnit);
  if (!row.explanations_redacted) {
    const bd = formatScoreBreakdown(row.score_breakdown);
    if (bd) {
      const bdEl = document.createElement("div");
      bdEl.className = "score-breakdown";
      bdEl.textContent = bd.text;
      if (typeof bdEl.setAttribute === "function") {
        bdEl.setAttribute("title", bd.title);
      }
      tdScore.appendChild(bdEl);
    }
  }
  const modeWrap = document.createElement("div");
  const modeSpan = document.createElement("span");
  modeSpan.className = "badge badge-info";
  modeSpan.textContent = String(row.scoring_mode || "RULES_BASELINE");
  modeWrap.appendChild(modeSpan);
  tdScore.appendChild(modeWrap);

  const tdSla = document.createElement("td");
  tdSla.className = "cell-sla";
  const rowAgeDisplay =
    row.snapshot_age_hours != null && Number.isFinite(Number(row.snapshot_age_hours))
      ? Number(row.snapshot_age_hours).toFixed(1)
      : "-";
  tdSla.textContent = `Tuổi snapshot: ${rowAgeDisplay}h | SLA: ${row.sla_due_timestamp || "-"}`;
  if (row.is_urgent) {
    const sp = document.createElement("span");
    sp.className = "tier0";
    sp.textContent = "TIER 0";
    tdSla.appendChild(document.createElement("br"));
    tdSla.appendChild(sp);
  }
  if (row.is_overdue_2bd) {
    const sp2 = document.createElement("span");
    sp2.className = "overdue";
    sp2.textContent = "QUÁ HẠN 2BD";
    tdSla.appendChild(document.createElement("br"));
    tdSla.appendChild(sp2);
  }

  const tdFactors = document.createElement("td");
  tdFactors.className = "cell-factors";
  const auditDetails = document.createElement("details");
  auditDetails.className = "row-audit-details";
  const auditSummary = document.createElement("summary");
  auditSummary.textContent = "Chi tiết nguồn t0";
  const auditBody = document.createElement("div");
  auditBody.className = "row-audit-body";
  const versionDiv = document.createElement("div");
  versionDiv.className = "factor-ts";
  versionDiv.textContent = `Rule: ${row.rule_version || "rules-baseline-v1.0.0"}${row.model_version ? ` | Model: ${row.model_version}` : ""}`;
  const cutoffDiv = document.createElement("div");
  cutoffDiv.className = "factor-ts";
  cutoffDiv.textContent = `Mốc nguồn: ${row.source_cutoff || "-"}`;
  auditBody.append(versionDiv, cutoffDiv);

  if (row.explanations_redacted) {
    const redactedDiv = document.createElement("div");
    redactedDiv.className = "factor-ts";
    redactedDiv.textContent = "Giải thích được ẩn theo phân quyền vai trò (không có quyền explanations:read).";
    tdFactors.appendChild(redactedDiv);
  } else {
    const factors =
      row.contributing_factors || (row.reasons || []).map((r) => ({ factor: r, source_timestamp: row.t0_time }));
    const factorListEl = document.createElement("div");
    factorListEl.className = "factor-list";
    for (const f of factors.slice(0, 3)) {
      const itemEl = document.createElement("div");
      itemEl.className = "factor-item";
      itemEl.textContent = `• ${f.factor}`;
      factorListEl.appendChild(itemEl);

      const pv = document.createElement("div");
      pv.className = "factor-ts";
      const featLabel = f.feature ? `${f.feature} = ` : "";
      pv.textContent = `Giá trị nguồn (t0): ${featLabel}${f.permitted_value ?? "-"}`;
      const ts = document.createElement("div");
      ts.className = "factor-ts";
      ts.textContent = `Nguồn t0: ${f.source_timestamp || row.t0_time || "-"}`;
      auditBody.append(pv, ts);
    }
    tdFactors.appendChild(factorListEl);
  }
  auditDetails.append(auditSummary, auditBody);
  tdFactors.appendChild(auditDetails);

  const tdAction = document.createElement("td");
  tdAction.className = "cell-actions";
  const consentLabel = document.createElement("label");
  consentLabel.className = "consent-box";
  const consentCb = document.createElement("input");
  consentCb.type = "checkbox";
  consentLabel.append(consentCb, document.createTextNode("Đã xác minh quyền liên hệ hợp pháp"));

  const btnAccept = document.createElement("button");
  btnAccept.type = "button";
  btnAccept.className = "btn-primary btn-sm";
  btnAccept.textContent = "ACCEPT";
  btnAccept.disabled = true;

  const btnContact = document.createElement("button");
  btnContact.type = "button";
  btnContact.className = "btn-primary btn-sm";
  btnContact.textContent = "Liên hệ";
  btnContact.disabled = true;

  const btnOverride = document.createElement("button");
  btnOverride.type = "button";
  btnOverride.className = "btn-secondary btn-sm";
  btnOverride.textContent = "OVERRIDE";
  btnOverride.disabled = true;

  const btnQualNote = document.createElement("button");
  btnQualNote.type = "button";
  btnQualNote.className = "btn-secondary btn-sm";
  btnQualNote.textContent = "Ghi chú Qual.";

  const btnLocalClose = document.createElement("button");
  btnLocalClose.type = "button";
  btnLocalClose.className = "btn-secondary btn-sm";
  btnLocalClose.textContent = "Đóng cục bộ";

  consentCb.addEventListener("change", () => {
    btnAccept.disabled = !consentCb.checked;
    btnContact.disabled = !consentCb.checked;
    btnOverride.disabled = !consentCb.checked;
  });

  btnAccept.addEventListener("click", async () => {
    if (!consentCb.checked) {
      showMessage("err", "Vui lòng tick xác nhận quyền liên hệ hợp pháp trước khi ACCEPT.");
      return;
    }
    const resAcc = await apiFetch("/api/v1/workspace/review", {
      method: "POST",
      body: JSON.stringify({
        enquiry_id: row.enquiry_id,
        decision_type: "ACCEPT_PRIORITY",
        contact_permission_verified: true,
        contact_attempted: false,
        review_completed: true,
      }),
    });
    const bodyAcc = await resAcc.json();
    showMessage(
      resAcc.ok ? "ok" : "err",
      resAcc.ok ? `Đã ghi nhận ACCEPT_PRIORITY cho ${row.enquiry_id}` : bodyAcc.detail || "Lỗi"
    );
    if (resAcc.ok) {
      await recordPilotTriageEffort(row.enquiry_id, row.account_key, 0, row.model_rank, row.scoring_mode);
      loadQueue();
    }
  });

  btnContact.addEventListener("click", async () => {
    if (!consentCb.checked) {
      showMessage("err", "Vui lòng tick xác nhận quyền liên hệ hợp pháp trước khi ghi nhận Liên hệ.");
      return;
    }
    const resCt = await apiFetch("/api/v1/workspace/review", {
      method: "POST",
      body: JSON.stringify({
        enquiry_id: row.enquiry_id,
        decision_type: "CONTACT_ATTEMPT",
        contact_permission_verified: true,
        contact_attempted: true,
        review_completed: true,
      }),
    });
    const bodyCt = await resCt.json();
    showMessage(
      resCt.ok ? "ok" : "err",
      resCt.ok ? `Đã ghi nhận CONTACT_ATTEMPT cho ${row.enquiry_id}` : bodyCt.detail || "Lỗi"
    );
    if (resCt.ok) loadQueue();
  });

  btnQualNote.addEventListener("click", () => {
    openNoteModal(row, "QUALIFICATION_NOTE", btnQualNote);
  });

  btnLocalClose.addEventListener("click", () => {
    openNoteModal(row, "LOCAL_CLOSE", btnLocalClose);
  });

  btnOverride.addEventListener("click", () => {
    if (!consentCb.checked) {
      showMessage("err", "Vui lòng tick xác nhận quyền liên hệ hợp pháp trước khi OVERRIDE.");
      return;
    }
    openOverrideModal(row, btnOverride);
  });

  const actionStack = document.createElement("div");
  actionStack.className = "action-stack";
  const primaryGroup = document.createElement("div");
  primaryGroup.className = "action-group action-group-primary";
  primaryGroup.append(btnAccept, btnContact, btnOverride);
  const secondaryGroup = document.createElement("div");
  secondaryGroup.className = "action-group action-group-secondary";
  secondaryGroup.append(btnQualNote, btnLocalClose);
  actionStack.append(consentLabel, primaryGroup, secondaryGroup);
  tdAction.appendChild(actionStack);
  tr.append(tdModelRank, tdWorkOrder, tdCohortOwner, tdLead, tdScore, tdSla, tdFactors, tdAction);
  return tr;
}

function renderQueueStatusRow(tbody, className, text) {
  if (!tbody) return;
  const tr = document.createElement("tr");
  tr.className = className;
  const td = document.createElement("td");
  td.colSpan = 8;
  td.textContent = text;
  tr.appendChild(td);
  tbody.replaceChildren(tr);
}

async function loadQueue() {
  triageStartMs = performance.now();
  syncQueueToolbarVisibility(currentView);
  const queueCard = document.getElementById("queue-card");
  const monPanel = document.getElementById("monitoring-panel");
  const pipePanel = document.getElementById("pipeline-panel");
  const g1Panel = document.getElementById("gate-g1-panel");
  const s4Panel = document.getElementById("sprint4-panel");
  const s5Panel = document.getElementById("sprint5-panel");
  if (currentView === "monitoring") {
    if (pipePanel) pipePanel.style.display = "none";
    if (g1Panel) g1Panel.style.display = "none";
    if (s4Panel) s4Panel.style.display = "none";
    if (s5Panel) s5Panel.style.display = "none";
    await loadMonitoringDrift();
    return;
  }
  if (currentView === "pipeline") {
    if (g1Panel) g1Panel.style.display = "none";
    if (s4Panel) s4Panel.style.display = "none";
    if (s5Panel) s5Panel.style.display = "none";
    if (typeof loadPipelineConsole === "function") {
      await loadPipelineConsole();
    }
    return;
  }
  if (currentView === "gate_g1") {
    if (pipePanel) pipePanel.style.display = "none";
    if (s4Panel) s4Panel.style.display = "none";
    if (s5Panel) s5Panel.style.display = "none";
    if (typeof loadGateG1Console === "function") {
      await loadGateG1Console();
    }
    return;
  }
  if (currentView === "sprint4") {
    if (pipePanel) pipePanel.style.display = "none";
    if (g1Panel) g1Panel.style.display = "none";
    if (s5Panel) s5Panel.style.display = "none";
    if (typeof loadSprint4Console === "function") {
      await loadSprint4Console();
    }
    return;
  }
  if (currentView === "sprint5") {
    if (pipePanel) pipePanel.style.display = "none";
    if (g1Panel) g1Panel.style.display = "none";
    if (s4Panel) s4Panel.style.display = "none";
    if (typeof loadSprint5Console === "function") {
      await loadSprint5Console();
    }
    return;
  }
  if (queueCard && monPanel) {
    queueCard.style.display = "block";
    monPanel.style.display = "none";
  }
  if (pipePanel) {
    pipePanel.style.display = "none";
  }
  if (g1Panel) {
    g1Panel.style.display = "none";
  }
  if (s4Panel) {
    s4Panel.style.display = "none";
  }
  if (s5Panel) {
    s5Panel.style.display = "none";
  }
  const qVal = document.getElementById("search-query").value.trim();
  const incOverflow = document.getElementById("overflow-toggle").value === "true";
  const params = new URLSearchParams({
    view: currentView,
    page: String(currentPage),
    limit: String(pageLimit),
    include_overflow: String(incOverflow),
  });
  if (qVal) params.set("q", qVal);

  const tbody = document.getElementById("queue-body");
  renderQueueStatusRow(tbody, "loading-state", "Đang tải danh sách hàng đợi...");

  try {
    const res = await apiFetch(`/api/v1/workspace/queue?${params.toString()}`);
    const data = await res.json();
    if (!res.ok) {
      renderQueueStatusRow(tbody, "empty-state", data.detail || "Không tải được hàng đợi.");
      showMessage("err", data.detail || "Không tải được hàng đợi.");
      return;
    }

    document.getElementById("scoring-mode").textContent = data.scoring_mode || "RULES_BASELINE";
    const versionMetaEl = document.getElementById("version-meta");
    if (versionMetaEl) {
      const rv = data.rule_version || "rules-baseline-v1.0.0";
      const mv = data.model_version ? ` / ${data.model_version}` : "";
      versionMetaEl.textContent = `${rv}${mv}`;
    }
    const cutoffEl = document.getElementById("source-cutoff");
    if (cutoffEl) {
      cutoffEl.textContent = data.source_cutoff || "-";
    }
    document.getElementById("cohort-id").textContent = data.cohort_id || "-";
    document.getElementById("capacity-k").textContent = data.capacity_k ?? 25;
    document.getElementById("explore-count").textContent = data.exploration_slots_allocated ?? 0;
    document.getElementById("overdue-count").textContent = data.overdue_2bd_count ?? 0;
    const unscoredCountEl = document.getElementById("unscored-count");
    if (unscoredCountEl && data.view !== "quarantine") {
      unscoredCountEl.textContent = data.unscored_count ?? 0;
    }
    document.getElementById("quarantine-count").textContent = data.quarantine_count ?? 0;
    const ageHours = data.snapshot_age_hours;
    document.getElementById("age-hours").textContent =
      ageHours == null ? "Chưa xác định" : `${Number(ageHours).toFixed(1)} giờ`;

    const badge = document.getElementById("status-badge");
    const staleBanner = document.getElementById("stale-banner");
    const overloadBanner = document.getElementById("overload-banner");
    const isHeld = data.status === "HOLD_STALE_DATA" || data.locked === true;
    const isOverloaded = data.status === "CAPACITY_EXCEEDED" || data.is_overloaded === true;

    badge.textContent = data.status;
    badge.className = `badge ${isHeld ? "badge-hold" : isOverloaded ? "badge-warn" : "badge-ok"}`;

    if (isOverloaded) {
      overloadBanner.style.display = "block";
      overloadBanner.textContent =
        "CẢNH BÁO QUÁ TẢI: Số lượng hồ sơ TIER_0 hoặc quá hạn 2 ngày làm việc vượt công suất K.";
    } else {
      overloadBanner.style.display = "none";
    }

    if (isHeld && currentView !== "quarantine") {
      staleBanner.style.display = "block";
      staleBanner.textContent = data.warning || "HOLD_STALE_DATA: Dữ liệu nguồn quá 24 giờ.";
      if (queueCard) queueCard.style.display = "none";
      return;
    }

    staleBanner.style.display = "none";
    if (queueCard) queueCard.style.display = "block";

    const savedScrollY = window.scrollY;
    const frag = document.createDocumentFragment();

    const items = data.items || [];
    const sess = getSession();
    const agingPanel = document.getElementById("supervisor-aging-panel");
    const agingList = document.getElementById("supervisor-aging-list");
    const agingBadgeCount = document.getElementById("supervisor-aging-badge-count");
    const overdueItems = Array.isArray(data.overdue_2bd_items)
      ? data.overdue_2bd_items
      : items.filter((x) => x.is_overdue_2bd);
    const overdueCount = Number(data.overdue_2bd_count ?? overdueItems.length);
    if (
      sess &&
      (sess.role === "SUPERVISOR" || sess.role === "ADMINISTRATOR") &&
      (overdueCount > 0 || overdueItems.length > 0)
    ) {
      agingPanel.style.display = "block";
      if (agingBadgeCount) {
        agingBadgeCount.textContent = String(overdueCount);
      }
      const summaryPrefix = `Tổng ${overdueCount} hồ sơ quá hạn 2BD toàn cohort`;
      agingList.textContent =
        overdueItems.length > 0
          ? `${summaryPrefix}: ${overdueItems.map((x) => `${x.enquiry_id} (${x.account_key || "-"})`).join(", ")}`
          : `${summaryPrefix}.`;
    } else {
      agingPanel.style.display = "none";
      if (agingBadgeCount) {
        agingBadgeCount.textContent = "0";
      }
      agingList.textContent = "";
    }

    if (items.length === 0) {
      const emptyMsg = qVal
        ? `Không tìm thấy hồ sơ nào khớp với từ khóa "${qVal}".`
        : "Không có hồ sơ nào trong danh sách hiện tại.";
      renderQueueStatusRow(tbody, "empty-state", emptyMsg);
    } else {
      for (const row of items) {
        frag.appendChild(buildQueueRow(row));
      }
      if (tbody) tbody.replaceChildren(frag);
    }
    updatePaginationControls(data, items.length);
    window.scrollTo({ top: savedScrollY, behavior: "instant" });
    await recordQueueExposure(items, data.cohort_id, currentView);
  } catch (err) {
    if (String(err.message) !== "HTTP 401" && String(err.message) !== "Unauthorized") {
      renderQueueStatusRow(tbody, "empty-state", `Không kết nối được API tại ${API_BASE}.`);
      showMessage("err", `Không kết nối được API tại ${API_BASE}.`);
    }
  }
}

function updatePaginationControls(data, renderedCount) {
  const pag = data.pagination || {};
  const total = Number(pag.total ?? data.total ?? renderedCount ?? 0);
  const limit = Number(pag.limit ?? data.limit ?? pageLimit);
  const page = Number(pag.page ?? data.page ?? currentPage);
  totalPages = Number(pag.total_pages ?? data.total_pages ?? (total > 0 ? Math.ceil(total / limit) : 0));
  currentPage = Math.max(1, page);

  const displayTotalPages = Math.max(1, totalPages);
  const infoEl = document.getElementById("pagination-info");
  if (infoEl) {
    infoEl.textContent = `Trang ${currentPage} / ${displayTotalPages}`;
  }
  const summaryEl = document.getElementById("pagination-summary");
  if (summaryEl) {
    summaryEl.textContent = `Hiển thị ${renderedCount} / ${total} hồ sơ`;
  }
  const btnPrev = document.getElementById("btn-prev-page");
  if (btnPrev) {
    btnPrev.disabled = currentPage <= 1;
  }
  const btnNext = document.getElementById("btn-next-page");
  if (btnNext) {
    btnNext.disabled = currentPage >= displayTotalPages || totalPages === 0;
  }
}

async function animateAndRemoveBlockedRows(blockedEnqId, blockedAcctKey) {
  const tbody = document.getElementById("queue-body");
  const targets = Array.from(tbody.querySelectorAll("tr")).filter((tr) => {
    const eq = tr.dataset.enquiryId || "";
    const ac = tr.dataset.accountKey || "";
    if (blockedEnqId && eq === blockedEnqId) return true;
    if (!blockedEnqId && blockedAcctKey && ac === blockedAcctKey) return true;
    return false;
  });
  if (targets.length === 0) return;

  for (const tr of targets) {
    tr.classList.add("row-blocking");
  }
  await new Promise((resolve) => setTimeout(resolve, 300));
  for (const tr of targets) {
    tr.remove();
  }
  // Đánh lại số thứ tự hiển thị tạm thời trước khi đồng bộ nền từ API
  Array.from(tbody.querySelectorAll("tr")).forEach((tr, idx) => {
    const orderStrong = tr.querySelector("td:nth-child(2) strong");
    if (orderStrong) orderStrong.textContent = `#${idx + 1}`;
  });
}

async function submitBlock() {
  const enqInput = document.getElementById("enquiry_id");
  const acctInput = document.getElementById("account_key");
  const btnBlock = document.getElementById("btn-submit-block");
  const enquiry_id = enqInput.value.trim();
  const account_key = acctInput.value.trim();
  const reason = document.getElementById("reason").value.trim();
  if (!enquiry_id && !account_key) {
    setBlockPanelExpanded(true);
    showMessage("err", "Vui lòng nhập enquiry_id hoặc account_key.");
    if (enqInput && typeof enqInput.focus === "function") enqInput.focus();
    return;
  }
  btnBlock.disabled = true;
  try {
    const res = await apiFetch("/api/block", {
      method: "POST",
      body: JSON.stringify({ enquiry_id, account_key, reason }),
    });
    const result = await res.json();
    if (!res.ok) {
      setBlockPanelExpanded(true);
      showMessage("err", result.detail || "Chặn thất bại.");
      return;
    }
    showMessage("ok", `Đã chặn thành công: ${result.enquiry_id || result.account_key}`);
    enqInput.value = "";
    acctInput.value = "";
    await animateAndRemoveBlockedRows(result.enquiry_id || "", result.account_key || "");
    await loadQueue();
  } finally {
    btnBlock.disabled = false;
  }
}

function initWorkspaceEvents() {
  applyTheme(getSavedTheme());
  const btnThemeToggle = document.getElementById("btn-theme-toggle");
  if (btnThemeToggle) {
    btnThemeToggle.addEventListener("click", () => {
      const nextTheme = currentTheme === "dark" ? "light" : "dark";
      saveTheme(nextTheme);
      applyTheme(nextTheme);
    });
  }

  const btnToggleBlock = document.getElementById("btn-toggle-block");
  if (btnToggleBlock) {
    btnToggleBlock.addEventListener("click", () => {
      const bodyEl = document.getElementById("block-panel-body");
      const isCollapsed = bodyEl && bodyEl.classList ? bodyEl.classList.contains("is-collapsed") : true;
      setBlockPanelExpanded(isCollapsed);
    });
  }

  const defaultRoleUserIds = {
    SALES_READER: "sales_01",
    SUPERVISOR: "sup_north_01",
    DATA_STEWARD: "steward_01",
    MODEL_REVIEWER: "reviewer_01",
    ADMINISTRATOR: "admin_01",
  };
  const defaultUserIdSet = new Set(Object.values(defaultRoleUserIds));
  const loginRoleEl = document.getElementById("login-role");
  const loginUserIdEl = document.getElementById("login-userid");
  if (loginRoleEl && loginUserIdEl) {
    loginRoleEl.addEventListener("change", () => {
      const cur = loginUserIdEl.value.trim();
      const suggested = defaultRoleUserIds[loginRoleEl.value] || "sales_01";
      loginUserIdEl.placeholder = `Nhập mã người dùng (vd: ${suggested})`;
      if (!cur || defaultUserIdSet.has(cur)) {
        loginUserIdEl.value = suggested;
      }
    });
  }

  document.getElementById("btn-login").addEventListener("click", async () => {
    const role = document.getElementById("login-role").value;
    const userIdInput = document.getElementById("login-userid");
    const userId = (userIdInput ? userIdInput.value : "").trim();
    if (!userId) {
      showLogin("Vui lòng nhập Mã người dùng trước khi đăng nhập.");
      if (userIdInput) userIdInput.focus();
      return;
    }
    const password = document.getElementById("login-password")?.value || "";
    const res = await fetch(`${API_BASE}/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, role, password }),
    });
    const data = await res.json();
    if (!res.ok) {
      showLogin(data.detail || "Đăng nhập thất bại.");
      return;
    }
    sessionStorage.setItem("sn_role", data.role);
    sessionStorage.setItem("sn_user_id", data.user_id);
    sessionStorage.setItem("sn_token", data.token);
    sessionStorage.removeItem("sn_expired");
    showWorkspace();
  });

  document.getElementById("btn-logout").addEventListener("click", async () => {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } catch (_) {}
    sentExposureKeys.clear();
    sessionStorage.clear();
    showLogin("Đã đăng xuất.");
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentView = btn.dataset.view;
      currentPage = 1;
      loadQueue();
    });
  });

  document.getElementById("btn-search").addEventListener("click", () => {
    currentPage = 1;
    loadQueue();
  });
  const searchQueryInput = document.getElementById("search-query");
  if (searchQueryInput) {
    searchQueryInput.addEventListener("keydown", (e) => {
      if (!e || e.key !== "Enter") return;
      if (e.isComposing || e.keyCode === 229) return;
      if (typeof e.preventDefault === "function") e.preventDefault();
      currentPage = 1;
      loadQueue();
    });
  }
  document.getElementById("overflow-toggle").addEventListener("change", () => {
    currentPage = 1;
    loadQueue();
  });
  document.getElementById("btn-refresh").addEventListener("click", loadQueue);
  document.getElementById("btn-submit-block").addEventListener("click", submitBlock);
  const btnExportCsv = document.getElementById("btn-export-queue-csv");
  if (btnExportCsv) {
    btnExportCsv.addEventListener("click", () => handleExportWorkspaceQueue("csv"));
  }
  const btnExportJson = document.getElementById("btn-export-queue-json");
  if (btnExportJson) {
    btnExportJson.addEventListener("click", () => handleExportWorkspaceQueue("json"));
  }

  const btnPrevPage = document.getElementById("btn-prev-page");
  if (btnPrevPage) {
    btnPrevPage.addEventListener("click", () => {
      if (currentPage > 1) {
        currentPage -= 1;
        loadQueue();
      }
    });
  }
  const btnNextPage = document.getElementById("btn-next-page");
  if (btnNextPage) {
    btnNextPage.addEventListener("click", () => {
      if (currentPage < totalPages) {
        currentPage += 1;
        loadQueue();
      }
    });
  }
  const pageLimitSelect = document.getElementById("page-limit-select");
  if (pageLimitSelect) {
    pageLimitSelect.addEventListener("change", () => {
      const parsed = parseInt(pageLimitSelect.value, 10);
      pageLimit = Number.isFinite(parsed) && parsed > 0 ? parsed : 50;
      currentPage = 1;
      loadQueue();
    });
  }

  const ovModal = document.getElementById("override-modal");
  if (ovModal) {
    ovModal.addEventListener("click", (e) => {
      if (e && e.target === ovModal) {
        closeOverrideModal();
      }
    });
  }

  const ovJustInput = document.getElementById("override-justification");
  if (ovJustInput) {
    ovJustInput.addEventListener("input", () => {
      if (ovJustInput.value.trim()) {
        setFieldInlineError("override-modal-error", "override-justification", "");
      }
    });
  }

  document.getElementById("btn-ov-cancel").addEventListener("click", () => {
    closeOverrideModal();
  });

  document.getElementById("btn-ov-submit").addEventListener("click", async () => {
    const code = document.getElementById("override-reason-code").value;
    const justEl = document.getElementById("override-justification");
    const just = (justEl ? justEl.value : "").trim();
    if (!just) {
      const errMsg = "Giải trình nghiệp vụ không được để trống.";
      setFieldInlineError("override-modal-error", "override-justification", errMsg);
      if (justEl && typeof justEl.focus === "function") justEl.focus();
      showMessage("err", errMsg);
      return;
    }
    const targetRow = pendingOverrideRow || {
      enquiry_id: pendingOverrideEnqId,
      account_key: "",
      model_rank: null,
      scoring_mode: "RULES_BASELINE",
    };
    const resOv = await apiFetch("/api/v1/workspace/override", {
      method: "POST",
      body: JSON.stringify({
        enquiry_id: targetRow.enquiry_id,
        override_reason_code: code,
        justification: just,
      }),
    });
    const bodyOv = await resOv.json();
    closeOverrideModal();
    showMessage(
      resOv.ok ? "ok" : "err",
      resOv.ok ? `Đã ghi staff_override_logs (${code}) cho ${targetRow.enquiry_id}` : bodyOv.detail || "Lỗi"
    );
    if (resOv.ok) {
      await recordPilotTriageEffort(
        targetRow.enquiry_id,
        targetRow.account_key,
        1,
        targetRow.model_rank,
        targetRow.scoring_mode
      );
      loadQueue();
    }
  });

  const noteModal = document.getElementById("note-modal");
  if (noteModal) {
    noteModal.addEventListener("click", (e) => {
      if (e && e.target === noteModal) {
        closeNoteModal();
      }
    });
  }

  const noteInputEl = document.getElementById("note-modal-input");
  if (noteInputEl) {
    noteInputEl.addEventListener("input", () => {
      if (noteInputEl.value.trim()) {
        setFieldInlineError("note-modal-error", "note-modal-input", "");
      }
    });
  }

  const btnNoteCancel = document.getElementById("btn-note-cancel");
  if (btnNoteCancel) {
    btnNoteCancel.addEventListener("click", () => {
      closeNoteModal();
    });
  }

  const btnNoteSubmit = document.getElementById("btn-note-submit");
  if (btnNoteSubmit) {
    btnNoteSubmit.addEventListener("click", async () => {
      if (!pendingNoteState) return;
      const inputEl = document.getElementById("note-modal-input");
      const note = (inputEl ? inputEl.value : "").trim();
      const isQual = pendingNoteState.decision_type === "QUALIFICATION_NOTE";
      if (!note) {
        const errMsg = isQual
          ? "Ghi chú qualification không được để trống."
          : "Lý do đóng cục bộ không được để trống.";
        setFieldInlineError("note-modal-error", "note-modal-input", errMsg);
        if (inputEl && typeof inputEl.focus === "function") inputEl.focus();
        showMessage("err", errMsg);
        return;
      }
      const targetState = { ...pendingNoteState };
      btnNoteSubmit.disabled = true;
      try {
        const resNote = await apiFetch("/api/v1/workspace/review", {
          method: "POST",
          body: JSON.stringify({
            enquiry_id: targetState.enquiry_id,
            decision_type: targetState.decision_type,
            next_step_note: note,
            contact_attempted: false,
            review_completed: true,
          }),
        });
        const bodyNote = await resNote.json();
        closeNoteModal();
        showMessage(
          resNote.ok ? "ok" : "err",
          resNote.ok
            ? isQual
              ? `Đã lưu QUALIFICATION_NOTE cho ${targetState.enquiry_id}`
              : `Đã ghi nhận LOCAL_CLOSE cho ${targetState.enquiry_id}`
            : bodyNote.detail || "Lỗi"
        );
        if (resNote.ok) loadQueue();
      } finally {
        btnNoteSubmit.disabled = false;
      }
    });
  }

  if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
    document.addEventListener("keydown", (e) => {
      if (!e || e.key !== "Escape") return;
      const nModal = document.getElementById("note-modal");
      if (nModal && nModal.style && nModal.style.display === "flex") {
        closeNoteModal();
        return;
      }
      const oModal = document.getElementById("override-modal");
      if (oModal && oModal.style && oModal.style.display === "flex") {
        closeOverrideModal();
      }
    });
  }
}

initWorkspaceEvents();
showWorkspace();



async function loadPilotTelemetry() {
  const el = document.getElementById("pilot-telemetry-summary");
  if (!el) return;
  try {
    const res = await apiFetch("/pilot/telemetry");
    if (!res.ok) return;
    const data = await res.json();
    const red = data.effort_reduction_pct !== null ? `${data.effort_reduction_pct}%` : "N/A";
    const targetBadge = data.effort_target_20pct_met ? "ĐẠT (>= 20%)" : "Chưa đạt (< 20%)";
    el.textContent = `Ngày làm việc: ${data.observed_business_days}/20 | Giảm công sức: ${red} (${targetBadge}) | Exposure logs: ${data.exposure_logs_count || 0}`;

    const rawDays = Number(data.observed_business_days ?? 0);
    const days = Number.isFinite(rawDays) && rawDays > 0 ? rawDays : 0;
    const pct = Math.min(100, Math.round((days / 20) * 100));
    const isOk = days >= 20 || Boolean(data.effort_target_20pct_met);
    const fillEl = document.getElementById("pilot-progress-fill");
    if (fillEl) {
      fillEl.style.width = `${pct}%`;
      fillEl.className = `progress-fill ${isOk ? "progress-fill-ok" : "progress-fill-warn"}`;
    }
    const pctEl = document.getElementById("pilot-progress-pct");
    if (pctEl) {
      pctEl.textContent = `${days} / 20 ngày`;
      pctEl.className = `badge ${isOk ? "badge-ok" : "badge-info"}`;
    }
  } catch (_) {}
}

async function recordPilotTriageEffort(enquiryId, accountKey, overrideCount, modelRank, scoringMode) {
  const elapsedSec = Math.max(1, Math.round((performance.now() - triageStartMs) / 1000));
  triageStartMs = performance.now();
  try {
    await apiFetch("/pilot/effort", {
      method: "POST",
      body: JSON.stringify({
        enquiry_id: enquiryId,
        account_key: accountKey || "",
        enquiries_reviewed: 1,
        queue_prep_minutes: 0.5,
        triage_duration_seconds: elapsedSec,
        override_count: overrideCount,
        model_rank: modelRank,
        scoring_mode: scoringMode || "RULES_BASELINE",
      }),
    });
    loadPilotTelemetry();
  } catch (_) {}
}

async function recordQueueExposure(items, cohortId, view) {
  const sess = getSession();
  if (!sess || !WORKSPACE_ACTION_ROLES.includes(sess.role)) return;
  if (view !== "active" && view !== "unscored") return;
  const payloadItems = (items || [])
    .filter((x) => x && x.enquiry_id)
    .map((x) => ({
      enquiry_id: x.enquiry_id,
      account_key: x.account_key || "",
      scoring_mode: x.scoring_mode || "RULES_BASELINE",
      model_rank: x.model_rank ?? null,
    }));
  if (payloadItems.length === 0) return;
  const dedupKey = `${sess.userId}|${cohortId || ""}|${view}|${payloadItems.map((x) => x.enquiry_id).join(",")}`;
  if (sentExposureKeys.has(dedupKey)) return;
  sentExposureKeys.add(dedupKey);
  try {
    const res = await apiFetch("/api/v1/pilot/exposure", {
      method: "POST",
      body: JSON.stringify({ items: payloadItems }),
    });
    if (!res.ok) {
      sentExposureKeys.delete(dedupKey);
    } else {
      loadPilotTelemetry();
    }
  } catch (_) {
    sentExposureKeys.delete(dedupKey);
  }
}

async function handleExportWorkspaceQueue(format) {
  const sess = getSession();
  if (!sess || !WORKSPACE_ACTION_ROLES.includes(sess.role)) {
    showMessage("err", "Vai trò hiện tại không có quyền xuất hàng đợi (HTTP 403).");
    return;
  }
  const fmt = format === "json" ? "json" : "csv";
  const exportView = currentView === "unscored" ? "unscored" : "active";
  const qVal = document.getElementById("search-query").value.trim();
  const incOverflow = document.getElementById("overflow-toggle").value === "true";
  const params = new URLSearchParams({
    format: fmt,
    view: exportView,
    include_overflow: String(incOverflow),
  });
  if (qVal) params.set("q", qVal);

  try {
    const res = await apiFetch(`/api/v1/workspace/export?${params.toString()}`);
    if (!res.ok) {
      let detail = "";
      try {
        const errBody = await res.json();
        detail = errBody.detail || "";
      } catch (_) {}
      if (!detail) {
        detail =
          res.status === 403
            ? "Không có quyền xuất hàng đợi (HTTP 403)."
            : res.status === 503
              ? "Không thể xuất hàng đợi do dữ liệu cũ HOLD_STALE_DATA hoặc đang bảo trì (HTTP 503)."
              : `Xuất hàng đợi thất bại (HTTP ${res.status}).`;
      }
      showMessage("err", detail);
      return;
    }
    const content = await res.text();
    const mimeType = fmt === "json" ? "application/json;charset=utf-8" : "text/csv;charset=utf-8";
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `workspace_queue_${exportView}.${fmt}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    showMessage("ok", `Đã xuất hàng đợi (${fmt.toUpperCase()}) thành công.`);
  } catch (err) {
    if (String(err.message) !== "HTTP 401" && String(err.message) !== "Unauthorized") {
      showMessage("err", `Không thể xuất hàng đợi từ API tại ${API_BASE}.`);
    }
  }
}

async function loadMonitoringDrift() {
  const queueCard = document.getElementById("queue-card");
  const monPanel = document.getElementById("monitoring-panel");
  if (!monPanel || !queueCard) return;
  queueCard.style.display = "none";
  monPanel.style.display = "block";

  const metaEl = document.getElementById("monitoring-meta");
  const alertsEl = document.getElementById("monitoring-alerts");
  const visualsEl = document.getElementById("monitoring-visuals");
  const tbody = document.getElementById("monitoring-body");
  tbody.innerHTML = "";
  if (visualsEl) visualsEl.innerHTML = "";

  const res = await apiFetch("/api/v1/monitoring/drift");
  const data = await res.json();
  if (!res.ok) {
    alertsEl.className = "msg err";
    alertsEl.textContent = data.detail || "Không có quyền xem Monitoring.";
    return;
  }

  const escapeHtml = (value) =>
    String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const mature = data.mature_60d_status || {};
  const rankingStatus = data.ranking_drift_status || mature.ranking_drift_status || "DEFERRED_UNTIL_60D_MATURITY";
  const sourceMixEntries = Object.entries(data.source_mix_pct || {})
    .map(([k, v]) => `${escapeHtml(k)}: ${escapeHtml(v)}%`)
    .join(", ");
  metaEl.innerHTML = `
    <strong>Khối lượng hằng ngày:</strong> ${escapeHtml(data.daily_volume ?? 0)} |
    <strong>Độ bao phủ chấm điểm:</strong> ${escapeHtml(data.score_coverage_pct)}% (Ngưỡng &ge; 90%) |
    <strong>Trạng thái đánh giá xếp hạng:</strong> <code>${escapeHtml(rankingStatus)}</code> (${escapeHtml(mature.immature_excluded_count || 0)} hồ sơ chưa chín 60 ngày) |
    <strong>auto_retrain_enabled:</strong> <code>${escapeHtml(String(data.auto_retrain_enabled))}</code>
    ${sourceMixEntries ? `<div class="factor-ts"><strong>Cơ cấu kênh/nguồn:</strong> ${sourceMixEntries}</div>` : ""}
  `;
  if (data.alerts && data.alerts.length > 0) {
    alertsEl.className = "msg err";
    alertsEl.textContent = data.alerts.map((a) => a.detail).join(" | ");
  } else {
    alertsEl.className = "msg ok";
    alertsEl.textContent = "Không có cảnh báo trôi dạt dữ liệu.";
  }

  const missingMap = data.missingness_pct || {};
  const deltaMap = data.missingness_delta_pp || {};

  if (visualsEl) {
    const rawCov = Number(data.score_coverage_pct ?? 0);
    const covNum = Number.isFinite(rawCov) ? Math.max(0, Math.min(100, rawCov)) : 0;
    const covClass = covNum >= 90 ? "progress-fill-ok" : "progress-fill-danger";
    const cards = [
      `<div class="metric-bar-card">
        <div class="metric-bar-header">
          <span>Độ bao phủ chấm điểm (Ngưỡng &ge; 90%)</span>
          <strong class="mono">${escapeHtml(data.score_coverage_pct ?? 0)}%</strong>
        </div>
        <div class="progress-track" aria-hidden="true">
          <div class="progress-fill ${covClass}" style="width:${covNum}%"></div>
        </div>
      </div>`,
    ];
    Object.keys(missingMap).forEach((col) => {
      const delta = deltaMap[col] !== undefined ? deltaMap[col] : 0;
      const deltaNum = Number(delta) || 0;
      const isSpike = deltaNum >= 10.0;
      const barWidth = Math.max(0, Math.min(100, Math.round((Math.abs(deltaNum) / 20) * 100)));
      const fillCls = isSpike ? "progress-fill-danger" : deltaNum >= 5.0 ? "progress-fill-warn" : "progress-fill-ok";
      const sign = deltaNum >= 0 ? "+" : "";
      cards.push(
        `<div class="metric-bar-card">
          <div class="metric-bar-header">
            <span class="mono">${escapeHtml(col)} (Thiếu: ${escapeHtml(missingMap[col])}%)</span>
            <strong class="mono">${sign}${escapeHtml(delta)} pp</strong>
          </div>
          <div class="progress-track" aria-hidden="true">
            <div class="progress-fill ${fillCls}" style="width:${barWidth}%"></div>
          </div>
        </div>`
      );
    });
    visualsEl.innerHTML = cards.join("");
  }

  Object.keys(missingMap).forEach((col) => {
    const tr = document.createElement("tr");
    const delta = deltaMap[col] !== undefined ? deltaMap[col] : 0;
    const isSpike = delta >= 10.0;
    if (isSpike) {
      tr.classList.add("row-drift-spike");
    }
    tr.innerHTML = `<td class="mono">${escapeHtml(col)}</td><td class="mono">${escapeHtml(missingMap[col])}%</td><td class="mono">${delta >= 0 ? "+" : ""}${escapeHtml(delta)} pp</td><td>${isSpike ? "CẢNH BÁO (&ge; 10 pp)" : "Bình thường"}</td>`;
    tbody.appendChild(tr);
  });
}

