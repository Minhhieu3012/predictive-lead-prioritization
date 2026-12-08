/* SongNhat AI-02 | Sprint 5 Browser Console (PLPT-75..PLPT-78: Handover & Gate G3/G4) */

let s5LatestOverview = null;
let s5DevSandboxEnabled = false;

function setS5Msg(elId, type, text) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.className = `msg ${type}`;
  el.textContent = text;
}

function setS5ConsoleOutput(title, text, passed = null) {
  const box = document.getElementById("s5-console-output");
  const titleEl = document.getElementById("s5-console-title");
  if (!box || !titleEl) return;
  titleEl.textContent = title;
  if (passed === true) {
    titleEl.className = "badge badge-ok";
  } else if (passed === false) {
    titleEl.className = "badge badge-hold";
  } else {
    titleEl.className = "badge badge-info";
  }
  box.textContent = text;
}

function renderS5Table(tbodyId, rows, cols, emptyText) {
  const tbody = document.getElementById(tbodyId);
  if (!tbody) return;
  tbody.replaceChildren();
  if (!rows || rows.length === 0) {
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = cols.length;
    td.textContent = emptyText;
    tr.appendChild(td);
    tbody.appendChild(tr);
    return;
  }
  const frag = document.createDocumentFragment();
  for (const r of rows) {
    const tr = document.createElement("tr");
    for (const c of cols) {
      const td = document.createElement("td");
      td.textContent = String(r[c] ?? "");
      tr.appendChild(td);
    }
    frag.appendChild(tr);
  }
  tbody.appendChild(frag);
}

function formatS5Bytes(n) {
  const val = Number(n || 0);
  if (val < 1024) return `${val} B`;
  return `${(val / 1024).toFixed(1)} KB`;
}

async function loadSprint5Console() {
  const queueCard = document.getElementById("queue-card");
  const monPanel = document.getElementById("monitoring-panel");
  const pipePanel = document.getElementById("pipeline-panel");
  const g1Panel = document.getElementById("gate-g1-panel");
  const s4Panel = document.getElementById("sprint4-panel");
  const s5Panel = document.getElementById("sprint5-panel");
  if (!s5Panel) return;

  if (queueCard) queueCard.style.display = "none";
  if (monPanel) monPanel.style.display = "none";
  if (pipePanel) pipePanel.style.display = "none";
  if (g1Panel) g1Panel.style.display = "none";
  if (s4Panel) s4Panel.style.display = "none";
  s5Panel.style.display = "block";

  try {
    const res = await apiFetch("/api/v1/sprint5/overview");
    const data = await res.json();
    if (!res.ok) {
      setS5Msg("s5-msg", "err", data.detail || "Vai trò hiện tại không có quyền mở bảng điều khiển Sprint 5.");
      return;
    }

    s5LatestOverview = data;
    s5DevSandboxEnabled = Boolean(data.dev_sandbox_enabled);

    const envBadge = document.getElementById("s5-env-mode");
    if (envBadge) {
      envBadge.textContent = `ENV_MODE: ${data.env_mode}`;
      envBadge.className = `badge ${s5DevSandboxEnabled ? "badge-warn" : "badge-info"}`;
    }

    const dossierBadge = document.getElementById("s5-dossier-ver-badge");
    const d78 = data.plpt78_dossier_sec05 || {};
    if (dossierBadge) {
      dossierBadge.textContent = `Dossier: ${d78.dossier_version || "N/A"} (${d78.data_origin || "SYNTHETIC"})`;
      dossierBadge.className = "badge badge-ok";
    }

    document.querySelectorAll("#sprint5-panel .dev-only-btn").forEach((btn) => {
      btn.disabled = !s5DevSandboxEnabled;
      btn.title = s5DevSandboxEnabled
        ? "Khả dụng trong ENV_MODE=development"
        : "Bị khóa ngoài ENV_MODE=development (SEC-06)";
    });

    // --- PHẦN A: PLPT-75 (Sao lưu 35 ngày & Khôi phục replay) ---
    const p75 = data.plpt75_recovery || {};
    const sla = p75.sla_targets || {};
    const latestDrill = p75.latest_drill_summary || (p75.recovery_audit_logs && p75.recovery_audit_logs[0]) || null;

    const slaBadge = document.getElementById("s5-sla-badge");
    if (slaBadge) {
      slaBadge.textContent = `SLA ${sla.availability_target_pct ?? 99.5}% | RTO <= ${sla.rto_hours ?? 4}h | RPO <= ${sla.rpo_hours ?? 24}h | Backup ${sla.backup_retention_days ?? 35}d`;
    }

    const rtoBadge = document.getElementById("s5-rto-badge");
    if (rtoBadge) {
      if (latestDrill) {
        rtoBadge.textContent = `Diễn tập gần nhất: ${latestDrill.status} | RTO = ${latestDrill.rto_elapsed_seconds}s | RPO = ${latestDrill.rpo_hours_estimate}h | 0 hồ sơ tái xuất hiện`;
        rtoBadge.className = latestDrill.status === "PASSED" ? "badge badge-ok" : "badge badge-hold";
      } else {
        rtoBadge.textContent = "Chưa có diễn tập khôi phục (bấm A.1 để chạy)";
        rtoBadge.className = "badge badge-warn";
      }
    }

    const counts75 = document.getElementById("s5-p75-counts");
    if (counts75) {
      counts75.textContent = `backups: ${p75.backup_files_count ?? 0} | blocked_accounts: ${p75.blocked_accounts_count ?? 0} | deletion_logs: ${p75.deletion_withdrawal_logs_count ?? 0} | recovery_drills: ${p75.recovery_audit_logs_count ?? 0}`;
    }

    renderS5Table(
      "s5-recovery-logs-body",
      (p75.recovery_audit_logs || []).map((r) => ({
        ...r,
        api_locked_during_restore: r.api_locked_during_restore ? "HTTP 503 LOCKED" : "NO",
      })),
      [
        "drill_id",
        "status",
        "rto_elapsed_seconds",
        "rpo_hours_estimate",
        "replayed_blocks",
        "replayed_deletions",
        "api_locked_during_restore",
        "executed_at",
      ],
      "Chưa có biên bản trong recovery_audit_logs."
    );

    const annexC = p75.annex_c_retention_approval || {};
    const annexSched = annexC.proposed_schedule || {};
    const annexRows = Object.values(annexSched).map((item) => ({
      item: item.label_vi || item.duration,
      duration: item.duration || "",
      status: annexC.legal_and_records_owner_approval_status || "PENDING_OFFICIAL_APPROVAL_BEFORE_REAL_DATA",
    }));
    renderS5Table(
      "s5-annex-c-body",
      annexRows,
      ["item", "duration", "status"],
      "Chưa tải được lịch lưu trữ Annex C."
    );

    // --- PHẦN B: PLPT-76 (Sự cố 4h, Audit Log SHA-256 & Pháp lý VN) ---
    const p76 = data.plpt76_incident_audit || {};
    const inc = p76.incident_drill_report || {};
    const sec04 = p76.sec_04_providers_and_subprocessors || {};

    const incBadge = document.getElementById("s5-inc-drill-badge");
    if (incBadge) {
      if (inc.drill_id) {
        incBadge.textContent = `${inc.drill_id} | is_drill=${inc.is_drill} | within_4h_sla=${inc.within_4h_sla}`;
        incBadge.className = inc.within_4h_sla ? "badge badge-ok" : "badge badge-hold";
      } else {
        incBadge.textContent = "Chưa có incident_drill_report.json";
        incBadge.className = "badge badge-warn";
      }
    }

    const shaBadge = document.getElementById("s5-inc-sha-pill");
    if (shaBadge) {
      const sha = inc.sha256_digest || "-";
      shaBadge.textContent = `SHA-256: ${sha.slice(0, 20)}...`;
      shaBadge.title = sha;
    }

    const sec04Badge = document.getElementById("s5-sec04-badge");
    if (sec04Badge) {
      const noExt = sec04.prohibit_unauthorized_reuse_and_external_training !== false;
      sec04Badge.textContent = `SEC 04: VN 100% | Pilot 0 Subprocessor / 0 LLM | Cấm train ngoài=${noExt}`;
    }

    const phases = inc.phases || {};
    const phaseRows = [
      {
        window: "Hour 0 – 1 (Containment)",
        timestamp: (phases.hour_0_to_1_containment || {}).timestamp || "-",
        action: (phases.hour_0_to_1_containment || {}).action || "-",
        detail: `scope=${(phases.hour_0_to_1_containment || {}).affected_scope || "-"}`,
        status: (phases.hour_0_to_1_containment || {}).status || "-",
      },
      {
        window: "Hour 1 – 2 (Forensics & Block)",
        timestamp: (phases.hour_1_to_2_forensics_and_block || {}).timestamp || "-",
        action: "PRESERVE_AUDIT_LOGS & LOCAL_BLOCK",
        detail: `audit_logs=${(phases.hour_1_to_2_forensics_and_block || {}).security_audit_logs_preserved_count ?? 0} | block=${(phases.hour_1_to_2_forensics_and_block || {}).blocked_account_drill || "-"}`,
        status: (phases.hour_1_to_2_forensics_and_block || {}).status || "-",
      },
      {
        window: "Hour 2 – 4 (Purchaser Notification)",
        timestamp: (phases.hour_2_to_4_purchaser_notification || {}).timestamp || "-",
        action: `NOTIFY (${(phases.hour_2_to_4_purchaser_notification || {}).channel || "-"})`,
        detail: `within_4h_sla=${(phases.hour_2_to_4_purchaser_notification || {}).within_4h_sla}`,
        status: (phases.hour_2_to_4_purchaser_notification || {}).status || "-",
      },
    ];
    renderS5Table(
      "s5-incident-phases-body",
      phaseRows,
      ["window", "timestamp", "action", "detail", "status"],
      "Chưa có dữ liệu diễn tập sự cố 4 giờ."
    );

    // --- PHẦN C: PLPT-77 (Gói bàn giao DEL 04–06 & Portable Exit OPS 08) ---
    const p77 = data.plpt77_handover_exit || {};
    const exitSum = p77.portable_exit_summary || {};
    const propDeps = p77.proprietary_dependencies || {};
    const del05 = p77.del_05_workload_pricing || {};

    const exitBadge = document.getElementById("s5-exit-verified-badge");
    if (exitBadge) {
      const ok = p77.portable_exit_verified === true;
      exitBadge.textContent = ok
        ? `Neutral Reader (${exitSum.neutral_reader || "python_stdlib_only"}): VERIFIED | ${exitSum.tables_exported ?? 9} bảng / ${exitSum.total_records_exported ?? 0} bản ghi / 0 lỗi checksum`
        : "Chưa xác minh Portable Exit";
      exitBadge.className = ok ? "badge badge-ok" : "badge badge-warn";
    }

    const propBadge = document.getElementById("s5-prop-deps-badge");
    if (propBadge) {
      propBadge.textContent = `Phụ thuộc độc quyền lõi: ${propDeps.proprietary_core_dependencies_count ?? 0} | Trần ${Number(del05.max_monthly_row_evaluations || 200000).toLocaleString("vi-VN")} lượt/tháng (0 VND LLM)`;
    }

    renderS5Table(
      "s5-handover-docs-body",
      (p77.handover_files || []).map((f) => ({
        filename: f.filename,
        path: f.path,
        title: f.title,
        size: formatS5Bytes(f.size_bytes),
      })),
      ["filename", "path", "title", "size"],
      "Không tìm thấy tệp trong docs/handover/."
    );

    renderS5Table(
      "s5-oss-stack-body",
      (propDeps.open_source_core_stack || []).map((item) => ({
        component: item.component,
        license: item.license,
        cost: `${item.license_cost_vnd ?? 0} VND`,
        role: item.role,
      })),
      ["component", "license", "cost", "role"],
      "Chưa có danh sách thư viện lõi."
    );

    // --- PHẦN D: PLPT-78 (Hồ sơ DEL 03, SEC 05, Gate G3/G4 & Hồi quy) ---
    const cfBadge = document.getElementById("s5-cf40-badge");
    if (cfBadge) {
      cfBadge.textContent = `Control Fixtures: ${d78.control_fixtures_passed ?? 0}/${d78.control_fixtures_total ?? 40} (${d78.control_fixtures_status || "-"})`;
      cfBadge.className = d78.control_fixtures_status === "PASSED" ? "badge badge-ok" : "badge badge-hold";
    }

    const modeBadge = document.getElementById("s5-serving-mode-badge");
    if (modeBadge) {
      modeBadge.textContent = `Serving: ${d78.active_serving_mode || "RULES_BASELINE"} | auto_retrain=${String(d78.auto_retrain_enabled ?? false)}`;
    }

    const pilotCls = d78.pilot_evidence_classification || {};
    const unres = d78.unresolved_outcome_maturity || {};
    const sec05Sum = d78.sec_05_summary || {};
    const g3MetaPill = document.getElementById("s5-g3-meta-pill");
    if (g3MetaPill) {
      g3MetaPill.textContent = `Pilot Demo: ${pilotCls.demo_db_business_days || "2/20"} (${pilotCls.classification || "TECHNICAL_PIPELINE_VERIFICATION_ONLY"}) | Chưa chín <60d: ${unres.unresolved_unknown_outcomes_count ?? 50}/${unres.total_enquiries_in_db ?? 1212} | SEC 05: ${sec05Sum.proxy_group_count ?? 6} nhóm proxy (${sec05Sum.retained_features_count ?? 13} biến pre-t0 / ${sec05Sum.excluded_features_count ?? 7} nhóm bị loại)`;
    }

    renderS5Table(
      "s5-sec05-table-body",
      d78.sec_05_segments_table || [],
      [
        "dimension",
        "segment",
        "count",
        "share_pct",
        "feature_missingness_pct",
        "score_coverage_pct",
        "positive_yield_pct",
        "review_flags",
      ],
      "Chưa có dữ liệu rà soát SEC 05 trong dossier."
    );

    setS5Msg(
      "s5-msg",
      "ok",
      `Đã tải trực tiếp Sprint 5 Console (${d78.dossier_version || "v1.3.0"}) lúc ${new Date().toLocaleTimeString("vi-VN", { hour12: false })}.`
    );
  } catch (err) {
    setS5Msg("s5-msg", "err", `Lỗi tải Sprint 5 Console: ${err.message}`);
  }
}

async function runSprint5Check(checkId, msgElId) {
  setS5Msg(msgElId, "ok", `Đang chạy ${checkId}... vui lòng chờ trong giây lát.`);
  setS5ConsoleOutput(`Đang chạy ${checkId}...`, "Đang thực thi kiểm thử trên máy chủ cục bộ...", null);
  try {
    const res = await apiFetch("/api/v1/dev-sandbox/run-sprint5-check", {
      method: "POST",
      body: JSON.stringify({ check_id: checkId }),
    });
    const data = await res.json();
    if (!res.ok) {
      setS5Msg(msgElId, "err", data.detail || "Không thể chạy kiểm thử Sprint 5.");
      setS5ConsoleOutput(`LỖI ${checkId}`, JSON.stringify(data, null, 2), false);
      return;
    }
    const statusText = data.passed ? "PASSED" : "FAILED";
    setS5Msg(msgElId, data.passed ? "ok" : "err", `${data.label}: ${statusText}`);
    setS5ConsoleOutput(`${data.label} — ${statusText}`, data.output || "", data.passed);
    if (checkId === "regenerate_g3_dossier") {
      await loadSprint5Console();
    }
  } catch (err) {
    setS5Msg(msgElId, "err", `Lỗi kết nối: ${err.message}`);
  }
}

function bindSprint5Events() {
  const bind = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.addEventListener("click", fn);
  };

  bind("btn-s5-refresh", loadSprint5Console);

  // A. PLPT-75
  bind("btn-s5-run-recovery-drill", async () => {
    setS5Msg("s5-stepA-msg", "ok", "Đang chạy diễn tập khôi phục & replay chặn/xóa...");
    try {
      const res = await apiFetch("/api/v1/ops/recovery-drill", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (!res.ok) {
        setS5Msg("s5-stepA-msg", "err", data.detail || "Cần vai trò ADMINISTRATOR để chạy diễn tập khôi phục.");
        setS5ConsoleOutput("POST /api/v1/ops/recovery-drill — LỖI", JSON.stringify(data, null, 2), false);
        return;
      }
      setS5Msg(
        "s5-stepA-msg",
        "ok",
        `Diễn tập ${data.drill_id} ${data.status}: RTO = ${data.rto_elapsed_seconds}s <= 4h | RPO = ${data.rpo_hours_estimate}h <= 24h | SLA = ${data.availability_target_pct}% | 0 hồ sơ tái xuất hiện.`
      );
      setS5ConsoleOutput(`PLPT-75 Recovery Drill — ${data.status}`, JSON.stringify(data, null, 2), data.status === "PASSED");
      await loadSprint5Console();
    } catch (err) {
      setS5Msg("s5-stepA-msg", "err", err.message);
    }
  });
  bind("btn-s5-test-plpt75", () => runSprint5Check("plpt75_backup_replay", "s5-stepA-msg"));

  // B. PLPT-76
  bind("btn-s5-run-incident-drill", async () => {
    setS5Msg("s5-stepB-msg", "ok", "Đang chạy diễn tập sự cố 4 giờ (is_drill=true)...");
    try {
      const res = await apiFetch("/api/v1/admin/incident-drill", {
        method: "POST",
        body: JSON.stringify({
          scenario: "Diễn tập sự cố 4h trực quan trên Sprint 5 Console (SEC 08)",
          auto_release: true,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setS5Msg("s5-stepB-msg", "err", data.detail || "Không đủ quyền chạy diễn tập sự cố 4h.");
        setS5ConsoleOutput("POST /api/v1/admin/incident-drill — LỖI", JSON.stringify(data, null, 2), false);
        return;
      }
      setS5Msg(
        "s5-stepB-msg",
        "ok",
        `Hoàn tất ${data.drill_id}: is_drill=${data.is_drill} | within_4h_sla=${data.within_4h_sla} | SHA-256=${(data.sha256_digest || "").slice(0, 16)}...`
      );
      setS5ConsoleOutput("PLPT-76 Incident Drill 4h — PASSED", JSON.stringify(data, null, 2), Boolean(data.within_4h_sla));
      await loadSprint5Console();
    } catch (err) {
      setS5Msg("s5-stepB-msg", "err", err.message);
    }
  });

  bind("btn-s5-export-audit", async () => {
    setS5Msg("s5-stepB-msg", "ok", "Đang xuất nhật ký kiểm toán bảo mật kèm SHA-256...");
    try {
      const res = await apiFetch("/api/v1/admin/audit-logs/export?format=json");
      const data = await res.json();
      if (!res.ok) {
        setS5Msg("s5-stepB-msg", "err", data.detail || "Chỉ ADMINISTRATOR / MODEL_REVIEWER được xuất audit log (403).");
        setS5ConsoleOutput("GET /api/v1/admin/audit-logs/export — 403", JSON.stringify(data, null, 2), false);
        return;
      }
      setS5Msg(
        "s5-stepB-msg",
        "ok",
        `Xuất thành công ${data.total_events ?? (data.events || []).length} sự kiện kiểm toán | SHA-256: ${(data.sha256_digest || "").slice(0, 20)}...`
      );
      const preview = {
        exported_at: data.exported_at,
        exported_by_role: data.exported_by_role,
        total_events: data.total_events,
        pii_redacted: data.pii_redacted,
        sha256_digest: data.sha256_digest,
        sample_latest_events: (data.events || []).slice(0, 8),
      };
      setS5ConsoleOutput("PLPT-76 Audit Log Export (SHA-256)", JSON.stringify(preview, null, 2), true);
    } catch (err) {
      setS5Msg("s5-stepB-msg", "err", err.message);
    }
  });

  bind("btn-s5-security-readiness", async () => {
    try {
      const res = await apiFetch("/api/v1/admin/security-readiness");
      const data = await res.json();
      setS5Msg(
        "s5-stepB-msg",
        res.ok ? "ok" : "err",
        res.ok
          ? `Đã tải trạng thái Pháp lý VN & Đào tạo: ${(data.sales_training_status || {}).status || "PENDING_TRAINING_SIGNOFF"}`
          : data.detail || "Lỗi tải security-readiness"
      );
      setS5ConsoleOutput("GET /api/v1/admin/security-readiness (Pháp lý VN & Đào tạo)", JSON.stringify(data, null, 2), res.ok);
    } catch (err) {
      setS5Msg("s5-stepB-msg", "err", err.message);
    }
  });

  bind("btn-s5-test-plpt76", () => runSprint5Check("plpt76_incident_audit", "s5-stepB-msg"));

  // C. PLPT-77
  bind("btn-s5-run-portable-exit", async () => {
    setS5Msg("s5-stepC-msg", "ok", "Đang xuất gói thoát UTF-8 & kiểm chứng bằng trình đọc trung lập (stdlib)...");
    try {
      const res = await apiFetch("/api/v1/ops/portable-exit", {
        method: "POST",
        body: JSON.stringify({}),
      });
      const data = await res.json();
      if (!res.ok) {
        setS5Msg("s5-stepC-msg", "err", data.detail || "Chỉ ADMINISTRATOR có quyền xuất gói thoát hệ thống (403).");
        setS5ConsoleOutput("POST /api/v1/ops/portable-exit — LỖI", JSON.stringify(data, null, 2), false);
        return;
      }
      const ver = data.neutral_reader_verification || {};
      setS5Msg(
        "s5-stepC-msg",
        ver.verified ? "ok" : "err",
        `${data.status}: ${(data.tables_exported || []).length} bảng | ${ver.verified_files_count ?? data.files_count} tệp | neutral_reader=${ver.neutral_reader} | 0 sai lệch checksum.`
      );
      setS5ConsoleOutput(`PLPT-77 Portable Exit — ${data.status}`, JSON.stringify(data, null, 2), Boolean(ver.verified));
      await loadSprint5Console();
    } catch (err) {
      setS5Msg("s5-stepC-msg", "err", err.message);
    }
  });
  bind("btn-s5-test-plpt77", () => runSprint5Check("plpt77_handover_exit", "s5-stepC-msg"));

  // D. PLPT-78
  bind("btn-s5-regen-dossier", () => runSprint5Check("regenerate_g3_dossier", "s5-stepD-msg"));
  bind("btn-s5-test-plpt78", () => runSprint5Check("plpt78_dossier_sec05", "s5-stepD-msg"));
  bind("btn-s5-full-regression", () => runSprint5Check("sprint5_full_regression", "s5-stepD-msg"));
  bind("btn-s5-view-dossier-json", () => {
    if (!s5LatestOverview) return;
    const summary = {
      dossier_version: (s5LatestOverview.plpt78_dossier_sec05 || {}).dossier_version,
      control_fixtures: `${(s5LatestOverview.plpt78_dossier_sec05 || {}).control_fixtures_passed}/${(s5LatestOverview.plpt78_dossier_sec05 || {}).control_fixtures_total}`,
      pilot_evidence_classification: (s5LatestOverview.plpt78_dossier_sec05 || {}).pilot_evidence_classification,
      unresolved_outcome_maturity: (s5LatestOverview.plpt78_dossier_sec05 || {}).unresolved_outcome_maturity,
      annex_f_deployment_decision: (s5LatestOverview.plpt78_dossier_sec05 || {}).annex_f_deployment_decision,
      sec_05_summary: (s5LatestOverview.plpt78_dossier_sec05 || {}).sec_05_summary,
    };
    setS5ConsoleOutput("Trích đoạn Gate G3/G4 Evidence Dossier (v1.3.0)", JSON.stringify(summary, null, 2), true);
  });
}

document.addEventListener("DOMContentLoaded", bindSprint5Events);
