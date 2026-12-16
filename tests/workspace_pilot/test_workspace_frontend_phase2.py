"""TDD tests cho Frontend Phase 2 (Hang muc 2.1 & 2.3): tach nut review, tu dong effort/exposure, overdue toan cohort & export."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import textwrap

PROJECT_ROOT = Path(__file__).resolve().parents[2]
APP_JS_PATH = PROJECT_ROOT / "frontend" / "app.js"
INDEX_HTML_PATH = PROJECT_ROOT / "frontend" / "index.html"


def _run_app_js_scenario(scenario_js: str) -> dict:
    """Chay truc tiep frontend/app.js bang Node voi mock DOM gon gang va tra ve JSON ket qua."""
    harness = textwrap.dedent(
        r"""
        const fs = require("fs");
        const vm = require("vm");

        const APP_JS = fs.readFileSync(process.env.APP_JS_PATH, "utf8");

        class FakeClassList {
          constructor(el) {
            this.el = el;
            this._set = new Set();
          }
          _syncFromClassName(cn) {
            this._set = new Set(String(cn || "").split(/\s+/).filter(Boolean));
          }
          _syncToClassName() {
            this.el._className = Array.from(this._set).join(" ");
          }
          add(...cls) {
            cls.forEach((c) => this._set.add(c));
            this._syncToClassName();
          }
          remove(...cls) {
            cls.forEach((c) => this._set.delete(c));
            this._syncToClassName();
          }
          toggle(c, force) {
            if (force === undefined) {
              if (this._set.has(c)) this._set.delete(c);
              else this._set.add(c);
            } else if (force) {
              this._set.add(c);
            } else {
              this._set.delete(c);
            }
            this._syncToClassName();
          }
          contains(c) {
            return this._set.has(c);
          }
        }

        class FakeElement {
          constructor(tagName, id = "") {
            this.tagName = String(tagName || "div").toUpperCase();
            this.id = id;
            this.type = "";
            this._className = "";
            this.classList = new FakeClassList(this);
            this.textContent = "";
            this.innerHTML = "";
            this.value = "";
            this.placeholder = "";
            this.checked = false;
            this.disabled = false;
            this.colSpan = 1;
            this.href = "";
            this.download = "";
            this.style = {};
            this.dataset = {};
            this.attributes = {};
            this.children = [];
            this.listeners = {};
            this.parentNode = null;
            this.focusCount = 0;
            this._open = false;
          }
          get open() {
            return Boolean(this._open);
          }
          set open(v) {
            this._open = Boolean(v);
            if (this._open) this.attributes.open = "";
            else delete this.attributes.open;
          }
          get className() {
            return this._className;
          }
          set className(v) {
            this._className = String(v || "");
            this.classList._syncFromClassName(this._className);
          }
          setAttribute(name, value) {
            this.attributes[String(name)] = String(value);
          }
          getAttribute(name) {
            const key = String(name);
            return Object.prototype.hasOwnProperty.call(this.attributes, key) ? this.attributes[key] : null;
          }
          removeAttribute(name) {
            delete this.attributes[String(name)];
          }
          appendChild(node) {
            if (node && node.isFragment) {
              for (const ch of node.children) {
                ch.parentNode = this;
                this.children.push(ch);
              }
              node.children = [];
            } else if (node) {
              node.parentNode = this;
              this.children.push(node);
            }
            return node;
          }
          append(...nodes) {
            for (const n of nodes) this.appendChild(n);
          }
          replaceChildren(...nodes) {
            this.children = [];
            this.append(...nodes);
          }
          addEventListener(evt, fn) {
            if (!this.listeners[evt]) this.listeners[evt] = [];
            this.listeners[evt].push(fn);
          }
          async dispatch(evt, extraEvent = {}) {
            const fns = this.listeners[evt] || [];
            for (const fn of fns) {
              await fn({ target: this, preventDefault() {}, ...extraEvent });
            }
          }
          click() {
            if (this.tagName === "A" && this.download) {
              globalDownloads.push({ href: this.href, download: this.download });
            }
            return this.dispatch("click");
          }
          focus() {
            this.focusCount += 1;
          }
          remove() {
            if (this.parentNode) {
              this.parentNode.children = this.parentNode.children.filter((c) => c !== this);
            }
          }
          _allDescendants(acc = []) {
            for (const ch of this.children) {
              if (ch && ch.tagName) {
                acc.push(ch);
                ch._allDescendants(acc);
              }
            }
            return acc;
          }
          querySelectorAll(sel) {
            const all = this._allDescendants([]);
            if (sel === "tr") return all.filter((e) => e.tagName === "TR");
            if (sel === "button") return all.filter((e) => e.tagName === "BUTTON");
            if (sel === "details") return all.filter((e) => e.tagName === "DETAILS");
            if (sel === "summary") return all.filter((e) => e.tagName === "SUMMARY");
            if (sel === "input[type='checkbox']") {
              return all.filter((e) => e.tagName === "INPUT" && e.type === "checkbox");
            }
            if (sel.startsWith(".")) {
              const cls = sel.slice(1);
              return all.filter((e) => e.classList.contains(cls));
            }
            return [];
          }
          querySelector(sel) {
            return this.querySelectorAll(sel)[0] || null;
          }
        }

        const globalDownloads = [];

        function createMockEnv({
          role = "SALES_READER",
          userId = "sales_01",
          token = "tok_test",
          fetchHandler,
          promptValues = [],
          initialTheme = null,
        }) {
          const elementsById = new Map();
          const allIds = [
            "login-screen", "workspace-screen", "login-msg", "login-role", "login-userid", "login-password",
            "btn-login", "btn-logout", "current-role",
            "btn-theme-toggle", "theme-toggle-label",
            "ops-tabs-group", "tab-btn-pipeline", "tab-btn-gate-g1", "tab-btn-sprint4", "tab-btn-sprint5",
            "queue-toolbar", "queue-card", "monitoring-panel", "pipeline-panel", "gate-g1-panel", "sprint4-panel", "sprint5-panel",
            "search-query", "overflow-toggle", "btn-search", "btn-refresh", "btn-submit-block",
            "btn-toggle-block", "block-panel-body",
            "btn-export-queue-csv", "btn-export-queue-json",
            "scoring-mode", "version-meta", "source-cutoff", "cohort-id", "capacity-k", "explore-count",
            "overdue-count", "unscored-count", "quarantine-count", "age-hours",
            "tech-meta-details",
            "status-badge", "stale-banner", "overload-banner",
            "supervisor-aging-panel", "supervisor-aging-details", "supervisor-aging-summary", "supervisor-aging-badge-count", "supervisor-aging-list",
            "queue-body", "pagination-info", "pagination-summary", "btn-prev-page", "btn-next-page", "page-limit-select",
            "enquiry_id", "account_key", "reason", "action-msg",
            "pilot-telemetry-summary", "pilot-progress-bar", "pilot-progress-fill", "pilot-progress-pct",
            "override-modal", "ov-enquiry-label", "override-reason-code", "override-quick-chips", "override-justification", "override-modal-error",
            "btn-ov-cancel", "btn-ov-submit",
            "note-modal", "note-modal-title", "note-modal-enquiry-label", "note-modal-input-label",
            "note-quick-chips", "note-modal-input", "note-modal-error", "btn-note-cancel", "btn-note-submit",
            "monitoring-meta", "monitoring-alerts", "monitoring-visuals", "monitoring-body"
          ];
          for (const id of allIds) {
            const tag = id.startsWith("btn-")
              ? "button"
              : id === "queue-body" || id === "monitoring-body"
                ? "tbody"
                : id === "note-modal-input"
                  ? "textarea"
                  : id.endsWith("-details")
                    ? "details"
                    : id.endsWith("-summary")
                      ? "summary"
                      : "div";
            elementsById.set(id, new FakeElement(tag, id));
          }
          elementsById.get("overflow-toggle").value = "false";
          elementsById.get("override-reason-code").value = "CUSTOMER_URGENT_CALLBACK";
          elementsById.get("page-limit-select").value = "50";
          elementsById.get("block-panel-body").className = "block-panel-body is-collapsed";
          elementsById.get("btn-toggle-block").setAttribute("aria-expanded", "false");
          elementsById.get("btn-toggle-block").textContent = "Mở biểu mẫu chặn";
          elementsById.get("btn-theme-toggle").setAttribute("aria-pressed", "false");
          elementsById.get("theme-toggle-label").textContent = "Chế độ tối";

          const tabBtns = ["active", "unscored", "quarantine", "monitoring"].map((v) => {
            const b = new FakeElement("button");
            b.className = v === "active" ? "tab-btn active" : "tab-btn";
            b.dataset.view = v;
            return b;
          });

          const storage = new Map();
          if (role) storage.set("sn_role", role);
          if (userId) storage.set("sn_user_id", userId);
          if (token) storage.set("sn_token", token);

          const sessionStorage = {
            getItem: (k) => (storage.has(k) ? storage.get(k) : null),
            setItem: (k, v) => storage.set(k, String(v)),
            removeItem: (k) => storage.delete(k),
            clear: () => storage.clear(),
          };

          const localStore = new Map();
          if (initialTheme !== null) localStore.set("sn_theme", String(initialTheme));
          const localStorage = {
            getItem: (k) => (localStore.has(k) ? localStore.get(k) : null),
            setItem: (k, v) => localStore.set(k, String(v)),
            removeItem: (k) => localStore.delete(k),
            clear: () => localStore.clear(),
          };

          const fetchLog = [];
          const promptLog = [];
          let promptIdx = 0;

          const docElement = new FakeElement("html");
          docElement.setAttribute("data-theme", "light");
          const docListeners = {};

          const document = {
            documentElement: docElement,
            getElementById: (id) => elementsById.get(id) || null,
            createElement: (tag) => new FakeElement(tag),
            createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
            createDocumentFragment: () => ({
              isFragment: true,
              children: [],
              appendChild(n) {
                this.children.push(n);
                return n;
              },
            }),
            querySelectorAll: (sel) => (sel === ".tab-btn" ? tabBtns : []),
            addEventListener: (evt, fn) => {
              if (!docListeners[evt]) docListeners[evt] = [];
              docListeners[evt].push(fn);
            },
            dispatch: async (evt, extraEvent = {}) => {
              const fns = docListeners[evt] || [];
              for (const fn of fns) {
                await fn({ target: document, preventDefault() {}, ...extraEvent });
              }
            },
            body: new FakeElement("body"),
          };

          const createdBlobs = [];
          const revokedUrls = [];

          const windowObj = {
            location: { protocol: "http:", port: "8000", origin: "http://127.0.0.1:8000" },
            scrollY: 0,
            scrollTo: () => {},
            prompt: (msg) => {
              promptLog.push(msg);
              const val = promptIdx < promptValues.length ? promptValues[promptIdx] : null;
              promptIdx += 1;
              return val;
            },
          };

          let nowMs = 1000;
          const performanceObj = {
            now: () => {
              nowMs += 2500;
              return nowMs;
            },
          };

          const fetchFn = async (url, options = {}) => {
            const method = (options.method || "GET").toUpperCase();
            let parsedBody = null;
            if (options.body) {
              try {
                parsedBody = JSON.parse(options.body);
              } catch (_) {
                parsedBody = options.body;
              }
            }
            const entry = { url, method, headers: options.headers || {}, body: parsedBody };
            fetchLog.push(entry);
            const resp = await fetchHandler(url, options, entry);
            const status = resp.status ?? 200;
            const ok = status >= 200 && status < 300;
            const textVal =
              typeof resp.text === "string"
                ? resp.text
                : JSON.stringify(resp.json !== undefined ? resp.json : {});
            return {
              ok,
              status,
              headers: {
                get: (k) => (resp.headers && resp.headers[String(k).toLowerCase()]) || null,
              },
              json: async () => (resp.json !== undefined ? resp.json : JSON.parse(textVal)),
              text: async () => textVal,
              blob: async () => ({ _text: textVal }),
            };
          };

          class FakeBlob {
            constructor(parts, opts = {}) {
              this.parts = parts;
              this.type = opts.type || "";
            }
          }

          const URLObj = {
            createObjectURL: (blob) => {
              const u = `blob:mock-${createdBlobs.length + 1}`;
              createdBlobs.push({ url: u, blob });
              return u;
            },
            revokeObjectURL: (u) => {
              revokedUrls.push(u);
            },
          };

          const ctx = vm.createContext({
            window: windowObj,
            document,
            sessionStorage,
            localStorage,
            performance: performanceObj,
            fetch: fetchFn,
            URLSearchParams,
            URL: URLObj,
            Blob: FakeBlob,
            console,
            setTimeout,
            clearTimeout,
          });
          ctx.globalThis = ctx;

          vm.runInContext(APP_JS, ctx, { filename: "frontend/app.js" });

          const flush = () => new Promise((resolve) => setTimeout(resolve, 25));

          return {
            ctx,
            document,
            elementsById,
            tabBtns,
            localStorage,
            fetchLog,
            promptLog,
            createdBlobs,
            revokedUrls,
            downloads: globalDownloads,
            flush,
          };
        }

        (async () => {
          const result = await (async () => {
            __SCENARIO__
          })();
          process.stdout.write(JSON.stringify(result));
        })().catch((err) => {
          console.error(err && err.stack ? err.stack : String(err));
          process.exit(1);
        });
        """
    ).replace("__SCENARIO__", scenario_js)

    proc = subprocess.run(
        ["node", "-e", harness],
        env={**os.environ, "APP_JS_PATH": str(APP_JS_PATH)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, f"Node harness failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout)


def test_index_html_contains_workspace_export_buttons():
    html = INDEX_HTML_PATH.read_text(encoding="utf-8")
    assert 'id="btn-export-queue-csv"' in html
    assert 'id="btn-export-queue-json"' in html
    assert "Xuất CSV hàng đợi" in html
    assert "Xuất JSON hàng đợi" in html


def test_accept_sends_contact_attempted_false_and_records_pilot_effort():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          capacity_k: 25,
          exploration_slots_allocated: 1,
          overdue_2bd_count: 0,
          overdue_2bd_items: [],
          unscored_count: 0,
          quarantine_count: 0,
          snapshot_age_hours: 1.0,
          total: 1,
          total_pages: 1,
          items: [
            {
              enquiry_id: "SN-1001",
              account_key: "ACCT-1001",
              model_rank: 3,
              final_work_order: 1,
              scoring_mode: "RULES_BASELINE",
              rule_score: 88,
              product_family: "Motor_DongCo",
              is_overdue_2bd: false,
            },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/workspace/review")) return { status: 200, json: { status: "RECORDED" } };
            if (url.includes("/pilot/effort")) return { status: 200, json: { ok: true } };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            if (url.includes("/pilot/telemetry")) return { status: 200, json: { observed_business_days: 1, effort_reduction_pct: 25, effort_target_20pct_met: true, exposure_logs_count: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        const baseCount = env.fetchLog.length;
        const row = env.elementsById.get("queue-body").children[0];
        const cb = row.querySelector("input[type='checkbox']");
        cb.checked = true;
        await cb.dispatch("change");
        const acceptBtn = row.querySelectorAll("button").find((b) => b.textContent.trim() === "ACCEPT");
        await acceptBtn.click();
        await env.flush();
        return {
          afterCalls: env.fetchLog.slice(baseCount),
          msg: env.elementsById.get("action-msg").textContent,
        };
        """
    )
    calls = result["afterCalls"]
    review_idx = next(i for i, c in enumerate(calls) if "/api/v1/workspace/review" in c["url"])
    effort_idx = next(i for i, c in enumerate(calls) if "/pilot/effort" in c["url"])
    reload_idx = next(i for i, c in enumerate(calls) if "/api/v1/workspace/queue" in c["url"])

    review_body = calls[review_idx]["body"]
    assert review_body == {
        "enquiry_id": "SN-1001",
        "decision_type": "ACCEPT_PRIORITY",
        "contact_permission_verified": True,
        "contact_attempted": False,
        "review_completed": True,
    }

    effort_body = calls[effort_idx]["body"]
    assert review_idx < effort_idx < reload_idx
    assert effort_body["enquiry_id"] == "SN-1001"
    assert effort_body["account_key"] == "ACCT-1001"
    assert effort_body["enquiries_reviewed"] == 1
    assert effort_body["queue_prep_minutes"] == 0.5
    assert effort_body["override_count"] == 0
    assert effort_body["model_rank"] == 3
    assert effort_body["scoring_mode"] == "RULES_BASELINE"
    assert effort_body["triage_duration_seconds"] >= 1
    assert "due_total" not in effort_body


def test_override_submit_records_pilot_effort_with_override_count_1():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "FALLBACK_RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [
            {
              enquiry_id: "SN-2002",
              account_key: "ACCT-2002",
              model_rank: 7,
              final_work_order: 2,
              scoring_mode: "FALLBACK_RULES_BASELINE",
              rule_score: 72,
            },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/workspace/override")) return { status: 200, json: { status: "RECORDED" } };
            if (url.includes("/pilot/effort")) return { status: 200, json: { ok: true } };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        const baseCount = env.fetchLog.length;
        const row = env.elementsById.get("queue-body").children[0];
        const cb = row.querySelector("input[type='checkbox']");
        cb.checked = true;
        await cb.dispatch("change");
        const ovBtn = row.querySelectorAll("button").find((b) => b.textContent.trim() === "OVERRIDE");
        await ovBtn.click();
        env.elementsById.get("override-reason-code").value = "CUSTOMER_URGENT_CALLBACK";
        env.elementsById.get("override-justification").value = "Khach goi gap trong ngay";
        await env.elementsById.get("btn-ov-submit").click();
        await env.flush();
        return {
          afterCalls: env.fetchLog.slice(baseCount),
        };
        """
    )
    calls = result["afterCalls"]
    ov_idx = next(i for i, c in enumerate(calls) if "/api/v1/workspace/override" in c["url"])
    effort_idx = next(i for i, c in enumerate(calls) if "/pilot/effort" in c["url"])
    reload_idx = next(i for i, c in enumerate(calls) if "/api/v1/workspace/queue" in c["url"])

    assert ov_idx < effort_idx < reload_idx
    effort_body = calls[effort_idx]["body"]
    assert effort_body["enquiry_id"] == "SN-2002"
    assert effort_body["account_key"] == "ACCT-2002"
    assert effort_body["override_count"] == 1
    assert effort_body["model_rank"] == 7
    assert effort_body["scoring_mode"] == "FALLBACK_RULES_BASELINE"
    assert "due_total" not in effort_body


def test_contact_attempt_and_qualification_and_local_close_buttons():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [
            {
              enquiry_id: "SN-3003",
              account_key: "ACCT-3003",
              model_rank: 1,
              final_work_order: 1,
              scoring_mode: "RULES_BASELINE",
              rule_score: 95,
              contributing_factors: [
                { factor: "Khach hang quen", feature: "repeat_flag", permitted_value: "Yes", source_timestamp: "2026-11-22T08:00:00+07:00" }
              ],
            },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/workspace/review")) return { status: 200, json: { status: "RECORDED" } };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const firstRow = env.elementsById.get("queue-body").children[0];
        const primaryGroup = firstRow.querySelector(".action-group-primary");
        const secondaryGroup = firstRow.querySelector(".action-group-secondary");
        const scoreCell = firstRow.querySelector(".cell-score");
        const factorList = firstRow.querySelector(".factor-list");
        const groupedStructure = {
          hasActionStack: Boolean(firstRow.querySelector(".action-stack")),
          primaryLabels: primaryGroup ? primaryGroup.querySelectorAll("button").map((b) => b.textContent.trim()) : [],
          secondaryLabels: secondaryGroup ? secondaryGroup.querySelectorAll("button").map((b) => b.textContent.trim()) : [],
          hasRankCell: Boolean(firstRow.querySelector(".cell-rank")),
          hasOrderCell: Boolean(firstRow.querySelector(".cell-order")),
          hasLeadCell: Boolean(firstRow.querySelector(".cell-lead")),
          hasScoreCell: Boolean(scoreCell),
          hasSlaCell: Boolean(firstRow.querySelector(".cell-sla")),
          hasFactorsCell: Boolean(firstRow.querySelector(".cell-factors")),
          hasActionsCell: Boolean(firstRow.querySelector(".cell-actions")),
          hasFactorItems: Boolean(factorList && factorList.querySelectorAll(".factor-item").length === 1),
          scoreHasPercent: scoreCell ? scoreCell.textContent.includes("%") : null,
        };

        const getRowButtons = () => env.elementsById.get("queue-body").children[0].querySelectorAll("button");
        const initialContactBtn = getRowButtons().find((b) => b.textContent.trim() === "Liên hệ");
        const initialQualBtn = getRowButtons().find((b) => b.textContent.trim() === "Ghi chú Qual.");
        const initialCloseBtn = getRowButtons().find((b) => b.textContent.trim() === "Đóng cục bộ");

        const initialDisabled = {
          contact: initialContactBtn ? initialContactBtn.disabled : null,
          qual: initialQualBtn ? initialQualBtn.disabled : null,
          close: initialCloseBtn ? initialCloseBtn.disabled : null,
        };

        const noteModal = env.elementsById.get("note-modal");
        const noteInput = env.elementsById.get("note-modal-input");
        const noteError = env.elementsById.get("note-modal-error");
        const noteSubmit = env.elementsById.get("btn-note-submit");

        // 1) Click Ghi chu Qual. (khong can tick consent) -> mo #note-modal, kiem tra validate rong
        await initialQualBtn.click();
        const qualModalOpened = noteModal.style.display === "flex";
        const qualEnquiryLabel = env.elementsById.get("note-modal-enquiry-label").textContent;
        noteInput.value = "   ";
        await noteSubmit.click();
        await env.flush();
        const emptyQualValidation = {
          stillOpen: noteModal.style.display === "flex",
          errorText: noteError.textContent,
          reviewCountAfterEmpty: env.fetchLog.filter((c) => c.url.includes("/api/v1/workspace/review")).length,
        };

        noteInput.value = "Da xac nhan thong so bien tan 15kW";
        await noteSubmit.click();
        await env.flush();
        const qualModalClosedAfterSubmit = noteModal.style.display === "none";

        // 2) Click Dong cuc bo (khong can tick consent) -> mo #note-modal -> submit
        const closeBtnAfterQual = getRowButtons().find((b) => b.textContent.trim() === "Đóng cục bộ");
        await closeBtnAfterQual.click();
        const closeModalOpened = noteModal.style.display === "flex";
        noteInput.value = "Khach huy yeu cau noi bo";
        await noteSubmit.click();
        await env.flush();
        const closeModalClosedAfterSubmit = noteModal.style.display === "none";

        // 3) Tick consent -> nut Lien he bat len -> click Lien he
        const rowNow = env.elementsById.get("queue-body").children[0];
        const cb = rowNow.querySelector("input[type='checkbox']");
        cb.checked = true;
        await cb.dispatch("change");
        const contactBtnEnabled = getRowButtons().find((b) => b.textContent.trim() === "Liên hệ");
        const enabledAfterConsent = !contactBtnEnabled.disabled;
        await contactBtnEnabled.click();
        await env.flush();

        return {
          groupedStructure,
          initialDisabled,
          promptCount: env.promptLog.length,
          qualModalOpened,
          qualEnquiryLabel,
          emptyQualValidation,
          qualModalClosedAfterSubmit,
          closeModalOpened,
          closeModalClosedAfterSubmit,
          enabledAfterConsent,
          reviewCalls: env.fetchLog
            .filter((c) => c.url.includes("/api/v1/workspace/review"))
            .map((c) => c.body),
        };
        """
    )
    assert result["groupedStructure"] == {
        "hasActionStack": True,
        "primaryLabels": ["ACCEPT", "Liên hệ", "OVERRIDE"],
        "secondaryLabels": ["Ghi chú Qual.", "Đóng cục bộ"],
        "hasRankCell": True,
        "hasOrderCell": True,
        "hasLeadCell": True,
        "hasScoreCell": True,
        "hasSlaCell": True,
        "hasFactorsCell": True,
        "hasActionsCell": True,
        "hasFactorItems": True,
        "scoreHasPercent": False,
    }
    assert result["initialDisabled"] == {"contact": True, "qual": False, "close": False}
    assert result["promptCount"] == 0
    assert result["qualModalOpened"] is True
    assert "SN-3003" in result["qualEnquiryLabel"]
    assert result["emptyQualValidation"]["stillOpen"] is True
    assert result["emptyQualValidation"]["errorText"].strip() != ""
    assert result["emptyQualValidation"]["reviewCountAfterEmpty"] == 0
    assert result["qualModalClosedAfterSubmit"] is True
    assert result["closeModalOpened"] is True
    assert result["closeModalClosedAfterSubmit"] is True
    assert result["enabledAfterConsent"] is True
    assert result["reviewCalls"] == [
        {
            "enquiry_id": "SN-3003",
            "decision_type": "QUALIFICATION_NOTE",
            "next_step_note": "Da xac nhan thong so bien tan 15kW",
            "contact_attempted": False,
            "review_completed": True,
        },
        {
            "enquiry_id": "SN-3003",
            "decision_type": "LOCAL_CLOSE",
            "next_step_note": "Khach huy yeu cau noi bo",
            "contact_attempted": False,
            "review_completed": True,
        },
        {
            "enquiry_id": "SN-3003",
            "decision_type": "CONTACT_ATTEMPT",
            "contact_permission_verified": True,
            "contact_attempted": True,
            "review_completed": True,
        },
    ]


def test_load_queue_logs_exposure_once_and_renders_full_cohort_overdue_items():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          overdue_2bd_count: 2,
          overdue_2bd_items: [
            { enquiry_id: "SN-9001", account_key: "ACCT-9001", owner: "Sales Team" },
            { enquiry_id: "SN-9002", account_key: "ACCT-9002", owner: "Sales Team" },
          ],
          total: 1,
          total_pages: 2,
          items: [
            {
              enquiry_id: "SN-1001",
              account_key: "ACCT-1001",
              model_rank: 4,
              final_work_order: 1,
              scoring_mode: "RULES_BASELINE",
              rule_score: 85,
              is_overdue_2bd: false,
            },
          ],
        };
        const env = createMockEnv({
          role: "SUPERVISOR",
          userId: "sup_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        // Goi loadQueue lan 2 voi cung tap du lieu -> khong duoc gui trung exposure
        await env.ctx.loadQueue();
        await env.flush();

        return {
          exposureCalls: env.fetchLog.filter((c) => c.url.includes("/api/v1/pilot/exposure")),
          agingDisplay: env.elementsById.get("supervisor-aging-panel").style.display,
          agingText: env.elementsById.get("supervisor-aging-list").textContent,
        };
        """
    )
    assert len(result["exposureCalls"]) == 1
    assert result["exposureCalls"][0]["method"] == "POST"
    assert result["exposureCalls"][0]["body"] == {
        "items": [
            {
                "enquiry_id": "SN-1001",
                "account_key": "ACCT-1001",
                "scoring_mode": "RULES_BASELINE",
                "model_rank": 4,
            }
        ]
    }
    assert result["agingDisplay"] == "block"
    assert "2" in result["agingText"]
    assert "SN-9001" in result["agingText"]
    assert "SN-9002" in result["agingText"]


def test_export_buttons_call_export_api_and_lock_for_data_steward():
    sales_res = _run_app_js_scenario(
        r"""
        const queueResp = { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] };
        let exportCallNum = 0;
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/workspace/export")) {
              exportCallNum += 1;
              if (exportCallNum === 1) return { status: 200, text: "enquiry_id,account_key\nSN-1,ACCT-1\n" };
              if (exportCallNum === 2) return { status: 200, text: '{"items":[]}' };
              return { status: 503, json: { detail: "HOLD_STALE_DATA: Khong duoc xuat du lieu cu." } };
            }
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        env.elementsById.get("search-query").value = "dong co";
        env.elementsById.get("overflow-toggle").value = "true";

        const csvBtn = env.elementsById.get("btn-export-queue-csv");
        const jsonBtn = env.elementsById.get("btn-export-queue-json");
        await csvBtn.click();
        await env.flush();
        await jsonBtn.click();
        await env.flush();
        // Lan 3 gia lap 503 stale data
        await csvBtn.click();
        await env.flush();

        return {
          csvDisabled: csvBtn.disabled,
          jsonDisabled: jsonBtn.disabled,
          exportCalls: env.fetchLog.filter((c) => c.url.includes("/api/v1/workspace/export")),
          downloads: env.downloads,
          lastMsgClass: env.elementsById.get("action-msg").className,
          lastMsgText: env.elementsById.get("action-msg").textContent,
        };
        """
    )
    assert sales_res["csvDisabled"] is False
    assert sales_res["jsonDisabled"] is False
    assert len(sales_res["exportCalls"]) == 3
    assert "format=csv" in sales_res["exportCalls"][0]["url"]
    assert "view=active" in sales_res["exportCalls"][0]["url"]
    assert "include_overflow=true" in sales_res["exportCalls"][0]["url"]
    assert "q=dong+co" in sales_res["exportCalls"][0]["url"] or "q=dong%20co" in sales_res["exportCalls"][0]["url"]
    assert sales_res["exportCalls"][0]["headers"]["Authorization"] == "Bearer tok_test"
    assert "format=json" in sales_res["exportCalls"][1]["url"]
    assert len(sales_res["downloads"]) == 2
    assert sales_res["downloads"][0]["download"].endswith(".csv")
    assert sales_res["downloads"][1]["download"].endswith(".json")
    assert sales_res["lastMsgClass"] == "msg err"
    assert "HOLD_STALE_DATA" in sales_res["lastMsgText"]

    steward_res = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [{ enquiry_id: "SN-1", account_key: "ACCT-1", model_rank: 1, final_work_order: 1 }],
        };
        const env = createMockEnv({
          role: "DATA_STEWARD",
          userId: "steward_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        if (typeof env.ctx.handleExportWorkspaceQueue === "function") {
          await env.ctx.handleExportWorkspaceQueue("csv");
          await env.flush();
        }
        return {
          csvDisabled: env.elementsById.get("btn-export-queue-csv").disabled,
          jsonDisabled: env.elementsById.get("btn-export-queue-json").disabled,
          csvDisplay: env.elementsById.get("btn-export-queue-csv").style.display,
          jsonDisplay: env.elementsById.get("btn-export-queue-json").style.display,
          exportCalls: env.fetchLog.filter((c) => c.url.includes("/api/v1/workspace/export")),
          exposureCalls: env.fetchLog.filter((c) => c.url.includes("/api/v1/pilot/exposure")),
        };
        """
    )
    assert steward_res["csvDisabled"] is True
    assert steward_res["jsonDisabled"] is True
    assert steward_res["csvDisplay"] == "none"
    assert steward_res["jsonDisplay"] == "none"
    assert steward_res["exportCalls"] == []
    assert steward_res["exposureCalls"] == []

    reviewer_res = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [{ enquiry_id: "SN-2", account_key: "ACCT-2", model_rank: 1, final_work_order: 1 }],
        };
        const env = createMockEnv({
          role: "MODEL_REVIEWER",
          userId: "reviewer_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        return {
          csvDisabled: env.elementsById.get("btn-export-queue-csv").disabled,
          jsonDisabled: env.elementsById.get("btn-export-queue-json").disabled,
          exposureCalls: env.fetchLog.filter((c) => c.url.includes("/api/v1/pilot/exposure")),
        };
        """
    )
    assert reviewer_res["csvDisabled"] is True
    assert reviewer_res["jsonDisabled"] is True
    assert reviewer_res["exposureCalls"] == []


def test_supervisor_aging_falls_back_to_current_items_when_overdue_items_field_missing():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          overdue_2bd_count: 1,
          total: 1,
          total_pages: 1,
          items: [
            {
              enquiry_id: "SN-7777",
              account_key: "ACCT-7777",
              model_rank: 1,
              final_work_order: 1,
              scoring_mode: "RULES_BASELINE",
              is_overdue_2bd: true,
            },
          ],
        };
        const env = createMockEnv({
          role: "ADMINISTRATOR",
          userId: "admin_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        return {
          agingDisplay: env.elementsById.get("supervisor-aging-panel").style.display,
          agingText: env.elementsById.get("supervisor-aging-list").textContent,
        };
        """
    )
    assert result["agingDisplay"] == "block"
    assert "SN-7777" in result["agingText"]
    assert "1" in result["agingText"]


def test_theme_toggle_persists_preference_and_updates_aria():
    result = _run_app_js_scenario(
        r"""
        const emptyQueue = { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] };
        const handler = async (url) => {
          if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: emptyQueue };
          return { status: 200, json: {} };
        };

        const env1 = createMockEnv({ role: "SALES_READER", fetchHandler: handler });
        await env1.flush();
        const btn1 = env1.elementsById.get("btn-theme-toggle");
        const label1 = env1.elementsById.get("theme-toggle-label");
        const initial = {
          themeAttr: env1.document.documentElement.getAttribute("data-theme"),
          ariaPressed: btn1.getAttribute("aria-pressed"),
          label: label1.textContent,
          saved: env1.localStorage.getItem("sn_theme"),
        };

        await btn1.click();
        const afterDark = {
          themeAttr: env1.document.documentElement.getAttribute("data-theme"),
          ariaPressed: btn1.getAttribute("aria-pressed"),
          label: label1.textContent,
          saved: env1.localStorage.getItem("sn_theme"),
        };

        await btn1.click();
        const afterLight = {
          themeAttr: env1.document.documentElement.getAttribute("data-theme"),
          ariaPressed: btn1.getAttribute("aria-pressed"),
          label: label1.textContent,
          saved: env1.localStorage.getItem("sn_theme"),
        };

        const env2 = createMockEnv({ role: "SALES_READER", initialTheme: "dark", fetchHandler: handler });
        await env2.flush();
        const restoredDark = {
          themeAttr: env2.document.documentElement.getAttribute("data-theme"),
          ariaPressed: env2.elementsById.get("btn-theme-toggle").getAttribute("aria-pressed"),
          label: env2.elementsById.get("theme-toggle-label").textContent,
        };

        return { initial, afterDark, afterLight, restoredDark };
        """
    )
    assert result["initial"] == {
        "themeAttr": "light",
        "ariaPressed": "false",
        "label": "Chế độ tối",
        "saved": None,
    }
    assert result["afterDark"] == {
        "themeAttr": "dark",
        "ariaPressed": "true",
        "label": "Chế độ sáng",
        "saved": "dark",
    }
    assert result["afterLight"] == {
        "themeAttr": "light",
        "ariaPressed": "false",
        "label": "Chế độ tối",
        "saved": "light",
    }
    assert result["restoredDark"] == {
        "themeAttr": "dark",
        "ariaPressed": "true",
        "label": "Chế độ sáng",
    }


def test_block_panel_collapsible_toggle_and_auto_expand_on_error():
    result = _run_app_js_scenario(
        r"""
        const emptyQueue = { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] };
        const env = createMockEnv({
          role: "SUPERVISOR",
          userId: "sup_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: emptyQueue };
            if (url.includes("/api/block")) return { status: 400, json: { detail: "Khong hop le" } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const btnToggle = env.elementsById.get("btn-toggle-block");
        const body = env.elementsById.get("block-panel-body");

        const snap = () => ({
          collapsed: body.classList.contains("is-collapsed"),
          ariaExpanded: btnToggle.getAttribute("aria-expanded"),
          text: btnToggle.textContent,
        });

        const initial = snap();
        await btnToggle.click();
        const expanded = snap();
        await btnToggle.click();
        const recollapsed = snap();

        // Submit empty while collapsed -> auto-expands so validation inputs are visible
        env.elementsById.get("enquiry_id").value = "";
        env.elementsById.get("account_key").value = "";
        await env.elementsById.get("btn-submit-block").click();
        await env.flush();
        const afterValidationErr = snap();

        // Collapse again and simulate API error -> auto-expands
        await btnToggle.click();
        env.elementsById.get("enquiry_id").value = "SN-9999";
        await env.elementsById.get("btn-submit-block").click();
        await env.flush();
        const afterApiErr = snap();

        return { initial, expanded, recollapsed, afterValidationErr, afterApiErr };
        """
    )
    assert result["initial"] == {
        "collapsed": True,
        "ariaExpanded": "false",
        "text": "Mở biểu mẫu chặn",
    }
    assert result["expanded"] == {
        "collapsed": False,
        "ariaExpanded": "true",
        "text": "Thu gọn biểu mẫu",
    }
    assert result["recollapsed"] == {
        "collapsed": True,
        "ariaExpanded": "false",
        "text": "Mở biểu mẫu chặn",
    }
    assert result["afterValidationErr"]["collapsed"] is False
    assert result["afterValidationErr"]["ariaExpanded"] == "true"
    assert result["afterApiErr"]["collapsed"] is False
    assert result["afterApiErr"]["ariaExpanded"] == "true"


def test_modals_inline_validation_escape_key_and_backdrop_close():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [
            { enquiry_id: "SN-4004", account_key: "ACCT-4004", model_rank: 2, final_work_order: 1, rule_score: 80 },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const row = env.elementsById.get("queue-body").children[0];
        const cb = row.querySelector("input[type='checkbox']");
        cb.checked = true;
        await cb.dispatch("change");

        const ovModal = env.elementsById.get("override-modal");
        const ovJust = env.elementsById.get("override-justification");
        const ovErr = env.elementsById.get("override-modal-error");
        const ovBtn = row.querySelectorAll("button").find((b) => b.textContent.trim() === "OVERRIDE");
        await ovBtn.click();
        const ovFocusOnOpen = ovJust.focusCount;

        // Empty justification -> inline error & keeps modal open
        ovJust.value = "   ";
        await env.elementsById.get("btn-ov-submit").click();
        const ovEmptyCheck = {
          display: ovModal.style.display,
          errorText: ovErr.textContent,
          actionMsgClass: env.elementsById.get("action-msg").className,
        };

        // Escape closes override modal
        await env.document.dispatch("keydown", { key: "Escape" });
        const ovDisplayAfterEsc = ovModal.style.display;

        // Backdrop click closes override modal
        await ovBtn.click();
        await ovModal.dispatch("click", { target: ovModal });
        const ovDisplayAfterBackdrop = ovModal.style.display;

        // Escape & backdrop click close note modal
        const noteModal = env.elementsById.get("note-modal");
        const noteInput = env.elementsById.get("note-modal-input");
        const qualBtn = row.querySelectorAll("button").find((b) => b.textContent.trim() === "Ghi chú Qual.");
        await qualBtn.click();
        const noteFocusOnOpen = noteInput.focusCount;
        await env.document.dispatch("keydown", { key: "Escape" });
        const noteDisplayAfterEsc = noteModal.style.display;

        await qualBtn.click();
        await noteModal.dispatch("click", { target: noteModal });
        const noteDisplayAfterBackdrop = noteModal.style.display;

        await qualBtn.click();
        await env.elementsById.get("btn-note-cancel").click();
        const noteDisplayAfterCancel = noteModal.style.display;

        return {
          ovFocusOnOpen,
          ovEmptyCheck,
          ovDisplayAfterEsc,
          ovDisplayAfterBackdrop,
          noteFocusOnOpen,
          noteDisplayAfterEsc,
          noteDisplayAfterBackdrop,
          noteDisplayAfterCancel,
          writeCalls: env.fetchLog.filter((c) => c.url.includes("/override") || c.url.includes("/review")).length,
        };
        """
    )
    assert result["ovFocusOnOpen"] >= 1
    assert result["ovEmptyCheck"]["display"] == "flex"
    assert result["ovEmptyCheck"]["errorText"].strip() != ""
    assert result["ovEmptyCheck"]["actionMsgClass"] == "msg err"
    assert result["ovDisplayAfterEsc"] == "none"
    assert result["ovDisplayAfterBackdrop"] == "none"
    assert result["noteFocusOnOpen"] >= 1
    assert result["noteDisplayAfterEsc"] == "none"
    assert result["noteDisplayAfterBackdrop"] == "none"
    assert result["noteDisplayAfterCancel"] == "none"
    assert result["writeCalls"] == 0


def test_pilot_progress_bar_and_monitoring_drift_visuals_without_inline_colors():
    result = _run_app_js_scenario(
        r"""
        let telemetryResp = {
          observed_business_days: 10,
          effort_reduction_pct: 12,
          effort_target_20pct_met: false,
          exposure_logs_count: 15,
        };
        const driftResp = {
          daily_volume: 120,
          score_coverage_pct: 86.5,
          ranking_drift_status: "DEFERRED_UNTIL_60D_MATURITY",
          mature_60d_status: { immature_excluded_count: 40 },
          auto_retrain_enabled: false,
          source_mix_pct: { Web: 60, Email: 40 },
          alerts: [{ detail: "Missingness spike" }],
          missingness_pct: { "spec<script>": 24.0, product_family: 3.0 },
          missingness_delta_pp: { "spec<script>": 12.5, product_family: 1.5 },
        };
        const env = createMockEnv({
          role: "SUPERVISOR",
          userId: "sup_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) {
              return { status: 200, json: { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] } };
            }
            if (url.includes("/pilot/telemetry")) return { status: 200, json: telemetryResp };
            if (url.includes("/api/v1/monitoring/drift")) return { status: 200, json: driftResp };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const fillEl = env.elementsById.get("pilot-progress-fill");
        const pctEl = env.elementsById.get("pilot-progress-pct");
        const sumEl = env.elementsById.get("pilot-telemetry-summary");
        const pilotMid = {
          width: fillEl.style.width,
          hasWarn: fillEl.classList.contains("progress-fill-warn"),
          hasOk: fillEl.classList.contains("progress-fill-ok"),
          pctText: pctEl.textContent,
          summary: sumEl.textContent,
        };

        telemetryResp = {
          observed_business_days: 20,
          effort_reduction_pct: 24,
          effort_target_20pct_met: true,
          exposure_logs_count: 88,
        };
        await env.ctx.loadPilotTelemetry();
        const pilotDone = {
          width: fillEl.style.width,
          hasWarn: fillEl.classList.contains("progress-fill-warn"),
          hasOk: fillEl.classList.contains("progress-fill-ok"),
          pctText: pctEl.textContent,
        };

        // Switch to monitoring tab
        const monTab = env.tabBtns.find((b) => b.dataset.view === "monitoring");
        await monTab.click();
        await env.flush();

        const monRows = env.elementsById.get("monitoring-body").children;
        const spikeRow = monRows[0];
        const normalRow = monRows[1];
        const visualsHtml = env.elementsById.get("monitoring-visuals").innerHTML;

        return {
          pilotMid,
          pilotDone,
          spikeHasClass: spikeRow ? spikeRow.classList.contains("row-drift-spike") : false,
          spikeBgStyle: spikeRow ? spikeRow.style.backgroundColor || "" : "",
          spikeColorStyle: spikeRow ? spikeRow.style.color || "" : "",
          normalHasClass: normalRow ? normalRow.classList.contains("row-drift-spike") : true,
          visualsHtml,
        };
        """
    )
    assert result["pilotMid"]["width"] == "50%"
    assert result["pilotMid"]["hasWarn"] is True
    assert result["pilotMid"]["hasOk"] is False
    assert result["pilotMid"]["pctText"] == "10 / 20 ngày"
    assert "Ngày làm việc: 10/20" in result["pilotMid"]["summary"]

    assert result["pilotDone"]["width"] == "100%"
    assert result["pilotDone"]["hasOk"] is True
    assert result["pilotDone"]["hasWarn"] is False
    assert result["pilotDone"]["pctText"] == "20 / 20 ngày"

    assert result["spikeHasClass"] is True
    assert result["spikeBgStyle"] == ""
    assert result["spikeColorStyle"] == ""
    assert result["normalHasClass"] is False
    assert "metric-bar-card" in result["visualsHtml"]
    assert "progress-fill-danger" in result["visualsHtml"]
    assert "spec&lt;script&gt;" in result["visualsHtml"]
    assert "<script>" not in result["visualsHtml"]


def test_navigation_rbac_toolbar_visibility_search_enter_and_empty_state():
    result = _run_app_js_scenario(
        r"""
        const emptyQueue = { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] };
        let sawLoadingRow = false;
        let salesEnvRef = null;
        const handler = async (url) => {
          if (url.includes("/api/v1/workspace/queue")) {
            if (salesEnvRef) {
              const firstTr = salesEnvRef.elementsById.get("queue-body").children[0];
              if (firstTr && firstTr.classList.contains("loading-state")) {
                sawLoadingRow = true;
              }
            }
            return { status: 200, json: emptyQueue };
          }
          if (url.includes("/api/v1/monitoring/drift")) {
            return { status: 200, json: { daily_volume: 5, score_coverage_pct: 95, missingness_pct: {}, missingness_delta_pp: {}, alerts: [] } };
          }
          return { status: 200, json: {} };
        };

        const salesEnv = createMockEnv({ role: "SALES_READER", fetchHandler: handler });
        salesEnvRef = salesEnv;
        await salesEnv.flush();
        await salesEnv.ctx.loadQueue();
        await salesEnv.flush();

        const salesOpsDisplay = salesEnv.elementsById.get("ops-tabs-group").style.display || "";
        const toolbarOnActive = salesEnv.elementsById.get("queue-toolbar").style.display || "";
        const emptyRow = salesEnv.elementsById.get("queue-body").children[0];
        const hasEmptyStateClass = emptyRow ? emptyRow.classList.contains("empty-state") : false;

        // Press Enter in search-query triggers search (page=1) while IME composing is ignored
        const searchInput = salesEnv.elementsById.get("search-query");
        searchInput.value = "bien tan";
        const callsBeforeSearch = salesEnv.fetchLog.length;
        await searchInput.dispatch("keydown", { key: "Enter", isComposing: true });
        await salesEnv.flush();
        const callsAfterComposing = salesEnv.fetchLog.length;

        await searchInput.dispatch("keydown", { key: "Enter", isComposing: false });
        await salesEnv.flush();
        const searchCalls = salesEnv.fetchLog
          .slice(callsAfterComposing)
          .filter((c) => c.url.includes("/api/v1/workspace/queue"));

        // Switch to monitoring -> hides queue-toolbar; back to active -> shows queue-toolbar
        const monTab = salesEnv.tabBtns.find((b) => b.dataset.view === "monitoring");
        await monTab.click();
        await salesEnv.flush();
        const toolbarOnMonitoring = salesEnv.elementsById.get("queue-toolbar").style.display || "";

        const activeTab = salesEnv.tabBtns.find((b) => b.dataset.view === "active");
        await activeTab.click();
        await salesEnv.flush();
        const toolbarBackOnActive = salesEnv.elementsById.get("queue-toolbar").style.display || "";

        const adminEnv = createMockEnv({ role: "ADMINISTRATOR", userId: "admin_01", fetchHandler: handler });
        await adminEnv.flush();
        const adminOpsDisplay = adminEnv.elementsById.get("ops-tabs-group").style.display || "";

        return {
          sawLoadingRow,
          salesOpsDisplay,
          adminOpsDisplay,
          toolbarOnActive,
          toolbarOnMonitoring,
          toolbarBackOnActive,
          hasEmptyStateClass,
          composingIgnored: callsAfterComposing === callsBeforeSearch,
          searchUrl: searchCalls[0] ? searchCalls[0].url : "",
        };
        """
    )
    assert result["sawLoadingRow"] is True
    assert result["salesOpsDisplay"] == "none"
    assert result["adminOpsDisplay"] != "none"
    assert result["toolbarOnActive"] != "none"
    assert result["toolbarOnMonitoring"] == "none"
    assert result["toolbarBackOnActive"] != "none"
    assert result["hasEmptyStateClass"] is True
    assert result["composingIgnored"] is True
    assert "page=1" in result["searchUrl"]
    assert "q=bien+tan" in result["searchUrl"] or "q=bien%20tan" in result["searchUrl"]


def test_app_js_null_safe_when_optional_dom_and_storage_missing():
    result = _run_app_js_scenario(
        r"""
        const legacyIds = [
          "login-screen", "workspace-screen", "login-msg", "login-role", "login-userid",
          "btn-login", "btn-logout", "current-role",
          "queue-card", "monitoring-panel",
          "search-query", "overflow-toggle", "btn-search", "btn-refresh", "btn-submit-block",
          "scoring-mode", "cohort-id", "capacity-k", "explore-count",
          "overdue-count", "quarantine-count", "age-hours",
          "status-badge", "stale-banner", "overload-banner",
          "supervisor-aging-panel", "supervisor-aging-list",
          "queue-body", "enquiry_id", "account_key", "reason", "action-msg",
          "override-modal", "ov-enquiry-label", "override-reason-code", "override-justification",
          "btn-ov-cancel", "btn-ov-submit",
          "monitoring-meta", "monitoring-alerts", "monitoring-body"
        ];
        const map = new Map();
        for (const id of legacyIds) map.set(id, new FakeElement("div", id));
        map.get("overflow-toggle").value = "false";
        const store = new Map([["sn_role", "SALES_READER"], ["sn_user_id", "sales_01"], ["sn_token", "tok"]]);
        const minimalDoc = {
          getElementById: (id) => map.get(id) || null,
          createElement: (tag) => new FakeElement(tag),
          createTextNode: (t) => ({ nodeType: 3, textContent: String(t) }),
          createDocumentFragment: () => ({ isFragment: true, children: [], appendChild(n) { this.children.push(n); return n; } }),
          querySelectorAll: () => [],
          body: new FakeElement("body"),
        };
        const ctx = vm.createContext({
          window: { location: { protocol: "http:", port: "8000", origin: "http://127.0.0.1:8000" }, scrollY: 0, scrollTo: () => {} },
          document: minimalDoc,
          sessionStorage: { getItem: (k) => store.get(k) || null, setItem: (k, v) => store.set(k, v), removeItem: (k) => store.delete(k), clear: () => store.clear() },
          performance: { now: () => 1000 },
          fetch: async () => ({ ok: true, status: 200, json: async () => ({ status: "OK", cohort_id: "2026-11-22", items: [] }), text: async () => "{}" }),
          URLSearchParams,
          console,
          setTimeout,
          clearTimeout,
        });
        ctx.globalThis = ctx;
        vm.runInContext(APP_JS, ctx, { filename: "frontend/app.js" });
        await new Promise((r) => setTimeout(r, 25));
        return {
          statusBadge: map.get("status-badge").textContent,
          rowCount: map.get("queue-body").children.length,
        };
        """
    )
    assert result["statusBadge"] == "OK"
    assert result["rowCount"] == 1


def test_score_breakdown_renders_in_queue_row_and_omits_when_redacted_or_empty():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 3,
          total_pages: 1,
          items: [
            {
              enquiry_id: "SN-5001",
              account_key: "ACCT-5001",
              model_rank: 1,
              final_work_order: 1,
              scoring_mode: "RULES_BASELINE",
              rule_version: "rules-baseline-v1.0.0",
              source_cutoff: "2026-11-22T08:00:00+07:00",
              rule_score: 100,
              score_breakdown: [
                { key: "product_fit", label: "Sản phẩm", points: 30, max_points: 30 },
                { key: "spec_completeness", label: "Thông số", points: 25, max_points: 25 },
                { key: "sla_urgency", label: "Hạn HĐ", points: 25, max_points: 25 },
                { key: "enquiry_age", label: "Tuổi hồ sơ", points: 20, max_points: 20 },
              ],
              contributing_factors: [
                {
                  factor: "Nhóm sản phẩm chủ lực: Biến tần (Drive_BienTan) (+30đ)",
                  feature: "product_family",
                  permitted_value: "Drive_BienTan",
                  source_timestamp: "2026-11-22T08:00:00+07:00",
                },
              ],
              non_causal_disclaimer: "Điểm ưu tiên chỉ mang tính hỗ trợ sắp xếp, không phải xác suất thắng đơn hay quan hệ nhân quả.",
            },
            {
              enquiry_id: "SN-5002",
              account_key: "ACCT-5002",
              model_rank: 2,
              final_work_order: 2,
              scoring_mode: "RULES_BASELINE",
              rule_score: 65,
              score_breakdown: [],
              explanations_redacted: true,
              contributing_factors: [],
            },
            {
              enquiry_id: "SN-5003",
              account_key: "ACCT-5003",
              model_rank: 3,
              final_work_order: 3,
              scoring_mode: "RULES_BASELINE",
              rule_score: 50,
            },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 3 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const rows = env.elementsById.get("queue-body").children;
        const collectText = (node) => {
          if (!node) return "";
          if (node.nodeType === 3) return node.textContent || "";
          return [node.textContent || "", ...(node.children || []).map(collectText)].join(" ");
        };
        const r1 = rows[0];
        const r2 = rows[1];
        const r3 = rows[2];
        const r1ScoreCell = r1.querySelector(".cell-score");
        const r1Breakdown = r1.querySelector(".score-breakdown");
        const r1AuditDetails = r1.querySelector(".row-audit-details");
        const r1FactorsText = collectText(r1.querySelector(".cell-factors"));

        return {
          r1BreakdownText: r1Breakdown ? r1Breakdown.textContent : null,
          r1ScoreTextHasPercent: collectText(r1ScoreCell).includes("%"),
          r1HasAuditDetails: Boolean(r1AuditDetails),
          r1AuditOpen: r1AuditDetails ? r1AuditDetails.open : null,
          r1AuditText: collectText(r1AuditDetails),
          r1HasPerRowDisclaimer: r1FactorsText.includes("không phải xác suất thắng đơn"),
          r2HasBreakdown: Boolean(r2.querySelector(".score-breakdown")),
          r3HasBreakdown: Boolean(r3.querySelector(".score-breakdown")),
        };
        """
    )
    assert result["r1BreakdownText"] == "SP 30 + TS 25 + Hạn 25 + Tuổi 20"
    assert result["r1ScoreTextHasPercent"] is False
    assert result["r1HasAuditDetails"] is True
    assert result["r1AuditOpen"] is False
    assert "rules-baseline-v1.0.0" in result["r1AuditText"]
    assert "Drive_BienTan" in result["r1AuditText"]
    assert "Mốc nguồn:" in result["r1AuditText"]
    assert result["r1HasPerRowDisclaimer"] is False
    assert result["r2HasBreakdown"] is False
    assert result["r3HasBreakdown"] is False


def test_quick_reason_chips_in_note_and_override_modals_fill_input_and_clear_error():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          total: 1,
          total_pages: 1,
          items: [
            { enquiry_id: "SN-6001", account_key: "ACCT-6001", model_rank: 1, final_work_order: 1, rule_score: 90 },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const row = env.elementsById.get("queue-body").children[0];
        const rowBtns = row.querySelectorAll("button");
        const qualBtn = rowBtns.find((b) => b.textContent.trim() === "Ghi chú Qual.");
        const closeBtn = rowBtns.find((b) => b.textContent.trim() === "Đóng cục bộ");
        const ovBtn = rowBtns.find((b) => b.textContent.trim() === "OVERRIDE");
        const noteChipsBox = env.elementsById.get("note-quick-chips");
        const noteInput = env.elementsById.get("note-modal-input");
        const noteErr = env.elementsById.get("note-modal-error");
        const ovChipsBox = env.elementsById.get("override-quick-chips");
        const ovInput = env.elementsById.get("override-justification");
        const ovErr = env.elementsById.get("override-modal-error");

        // 1) QUALIFICATION_NOTE chips
        await qualBtn.click();
        const qualChips = noteChipsBox.querySelectorAll("button").map((b) => b.textContent.trim());
        await env.elementsById.get("btn-note-submit").click();
        const noteErrBeforeChip = noteErr.textContent;
        const focusBeforeNoteChip = noteInput.focusCount;
        await noteChipsBox.querySelectorAll("button")[0].click();
        const qualAfterChip = {
          value: noteInput.value,
          error: noteErr.textContent,
          ariaInvalid: noteInput.getAttribute("aria-invalid"),
          focusIncreased: noteInput.focusCount > focusBeforeNoteChip,
        };
        await env.elementsById.get("btn-note-cancel").click();

        // 2) LOCAL_CLOSE chips
        await closeBtn.click();
        const closeChips = noteChipsBox.querySelectorAll("button").map((b) => b.textContent.trim());
        await noteChipsBox.querySelectorAll("button")[0].click();
        const closeValueAfterChip = noteInput.value;
        await env.elementsById.get("btn-note-cancel").click();

        // 3) OVERRIDE chips
        const cb = row.querySelector("input[type='checkbox']");
        cb.checked = true;
        await cb.dispatch("change");
        await ovBtn.click();
        const ovChips = ovChipsBox.querySelectorAll("button").map((b) => b.textContent.trim());
        await env.elementsById.get("btn-ov-submit").click();
        const ovErrBeforeChip = ovErr.textContent;
        const focusBeforeOvChip = ovInput.focusCount;
        await ovChipsBox.querySelectorAll("button")[0].click();
        const ovAfterChip = {
          value: ovInput.value,
          error: ovErr.textContent,
          ariaInvalid: ovInput.getAttribute("aria-invalid"),
          focusIncreased: ovInput.focusCount > focusBeforeOvChip,
        };

        return {
          qualChips,
          noteErrBeforeChip,
          qualAfterChip,
          closeChips,
          closeValueAfterChip,
          ovChips,
          ovErrBeforeChip,
          ovAfterChip,
        };
        """
    )
    assert result["qualChips"] == [
        "Đã xác nhận thông số kỹ thuật",
        "Chờ khách bổ sung bản vẽ/công suất",
        "Đã gửi báo giá sơ bộ",
        "Khách hẹn gọi lại",
    ]
    assert result["noteErrBeforeChip"].strip() != ""
    assert result["qualAfterChip"] == {
        "value": "Đã xác nhận thông số kỹ thuật",
        "error": "",
        "ariaInvalid": None,
        "focusIncreased": True,
    }
    assert result["closeChips"] == [
        "Khách hủy yêu cầu",
        "Đã xử lý qua kênh khác",
        "Trùng hồ sơ đã báo giá",
        "Ngoài phạm vi sản phẩm",
    ]
    assert result["closeValueAfterChip"] == "Khách hủy yêu cầu"
    assert result["ovChips"] == [
        "Khách gọi gấp trong ngày",
        "Đơn hàng dự án đang triển khai",
        "Cần làm rõ thông số kỹ thuật gấp",
    ]
    assert result["ovErrBeforeChip"].strip() != ""
    assert result["ovAfterChip"] == {
        "value": "Khách gọi gấp trong ngày",
        "error": "",
        "ariaInvalid": None,
        "focusIncreased": True,
    }


def test_tech_meta_details_collapsed_for_sales_and_open_for_ops_roles():
    result = _run_app_js_scenario(
        r"""
        const emptyQueue = { status: "OK", cohort_id: "2026-11-22", scoring_mode: "RULES_BASELINE", total: 0, total_pages: 0, items: [] };
        const handler = async (url) => {
          if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: emptyQueue };
          return { status: 200, json: {} };
        };
        const salesEnv = createMockEnv({ role: "SALES_READER", userId: "sales_01", fetchHandler: handler });
        const supEnv = createMockEnv({ role: "SUPERVISOR", userId: "sup_01", fetchHandler: handler });
        const adminEnv = createMockEnv({ role: "ADMINISTRATOR", userId: "admin_01", fetchHandler: handler });
        await salesEnv.flush();
        await supEnv.flush();
        await adminEnv.flush();
        return {
          salesOpen: salesEnv.elementsById.get("tech-meta-details").open,
          supOpen: supEnv.elementsById.get("tech-meta-details").open,
          adminOpen: adminEnv.elementsById.get("tech-meta-details").open,
        };
        """
    )
    assert result == {"salesOpen": False, "supOpen": True, "adminOpen": True}


def test_supervisor_aging_details_collapsed_by_default_and_polish_html_contracts():
    result = _run_app_js_scenario(
        r"""
        const queueResp = {
          status: "OK",
          cohort_id: "2026-11-22",
          scoring_mode: "RULES_BASELINE",
          overdue_2bd_count: 2,
          overdue_2bd_items: [
            { enquiry_id: "SN-9001", account_key: "ACCT-9001" },
            { enquiry_id: "SN-9002", account_key: "ACCT-9002" },
          ],
          total: 0,
          total_pages: 0,
          items: [],
        };
        const env = createMockEnv({
          role: "SUPERVISOR",
          userId: "sup_01",
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            return { status: 200, json: {} };
          },
        });
        await env.flush();
        return {
          agingDisplay: env.elementsById.get("supervisor-aging-panel").style.display,
          detailsOpen: env.elementsById.get("supervisor-aging-details").open,
          badgeCount: env.elementsById.get("supervisor-aging-badge-count").textContent,
          agingText: env.elementsById.get("supervisor-aging-list").textContent,
        };
        """
    )
    assert result["agingDisplay"] == "block"
    assert result["detailsOpen"] is False
    assert result["badgeCount"] == "2"
    assert "SN-9001" in result["agingText"] and "SN-9002" in result["agingText"]

    html = INDEX_HTML_PATH.read_text(encoding="utf-8")
    assert "Đăng nhập theo vai trò được cấp để xem danh sách ưu tiên hôm nay." in html
    assert 'class="login-tech-note"' in html
    assert "Hỗ trợ sắp xếp ưu tiên yêu cầu báo giá B2B" in html
    assert 'id="tech-meta-details"' in html
    assert '<details id="supervisor-aging-details" class="supervisor-aging-details">' in html
    assert 'id="supervisor-aging-badge-count"' in html
    assert 'id="note-quick-chips"' in html
    assert 'id="override-quick-chips"' in html
    for hdr in (
        ">Hạng</th>",
        ">Thứ tự xử lý</th>",
        ">Kỳ &amp; Phụ trách</th>",
        ">Hồ sơ &amp; Sản phẩm</th>",
        ">Điểm ưu tiên (phi %)</th>",
        ">SLA &amp; Độ tươi</th>",
        ">Lý do ưu tiên (tối đa 3)</th>",
        ">Thao tác</th>",
    ):
        assert hdr in html



