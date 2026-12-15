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
            this.checked = false;
            this.disabled = false;
            this.colSpan = 1;
            this.href = "";
            this.download = "";
            this.style = {};
            this.dataset = {};
            this.children = [];
            this.listeners = {};
            this.parentNode = null;
          }
          get className() {
            return this._className;
          }
          set className(v) {
            this._className = String(v || "");
            this.classList._syncFromClassName(this._className);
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
          async dispatch(evt) {
            const fns = this.listeners[evt] || [];
            for (const fn of fns) {
              await fn({ target: this, preventDefault() {} });
            }
          }
          click() {
            if (this.tagName === "A" && this.download) {
              globalDownloads.push({ href: this.href, download: this.download });
            }
            return this.dispatch("click");
          }
          focus() {}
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

        function createMockEnv({ role = "SALES_READER", userId = "sales_01", token = "tok_test", fetchHandler, promptValues = [] }) {
          const elementsById = new Map();
          const allIds = [
            "login-screen", "workspace-screen", "login-msg", "login-role", "login-userid", "login-password",
            "btn-login", "btn-logout", "current-role",
            "tab-btn-pipeline", "tab-btn-gate-g1", "tab-btn-sprint4", "tab-btn-sprint5",
            "queue-card", "monitoring-panel", "pipeline-panel", "gate-g1-panel", "sprint4-panel", "sprint5-panel",
            "search-query", "overflow-toggle", "btn-search", "btn-refresh", "btn-submit-block",
            "btn-export-queue-csv", "btn-export-queue-json",
            "scoring-mode", "version-meta", "source-cutoff", "cohort-id", "capacity-k", "explore-count",
            "overdue-count", "unscored-count", "quarantine-count", "age-hours",
            "status-badge", "stale-banner", "overload-banner",
            "supervisor-aging-panel", "supervisor-aging-list",
            "queue-body", "pagination-info", "pagination-summary", "btn-prev-page", "btn-next-page", "page-limit-select",
            "enquiry_id", "account_key", "reason", "action-msg", "pilot-telemetry-summary",
            "override-modal", "ov-enquiry-label", "override-reason-code", "override-justification",
            "btn-ov-cancel", "btn-ov-submit",
            "monitoring-meta", "monitoring-alerts", "monitoring-body"
          ];
          for (const id of allIds) {
            const tag = id.startsWith("btn-") ? "button" : id === "queue-body" ? "tbody" : "div";
            elementsById.set(id, new FakeElement(tag, id));
          }
          elementsById.get("overflow-toggle").value = "false";
          elementsById.get("override-reason-code").value = "CUSTOMER_URGENT_CALLBACK";
          elementsById.get("page-limit-select").value = "50";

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

          const fetchLog = [];
          const promptLog = [];
          let promptIdx = 0;

          const document = {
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
            },
          ],
        };
        const env = createMockEnv({
          role: "SALES_READER",
          promptValues: [
            "Da xac nhan thong so bien tan 15kW",
            "Khach huy yeu cau noi bo",
          ],
          fetchHandler: async (url) => {
            if (url.includes("/api/v1/workspace/queue")) return { status: 200, json: queueResp };
            if (url.includes("/api/v1/workspace/review")) return { status: 200, json: { status: "RECORDED" } };
            if (url.includes("/api/v1/pilot/exposure")) return { status: 200, json: { logged: 1 } };
            return { status: 200, json: {} };
          },
        });
        await env.flush();

        const getRowButtons = () => env.elementsById.get("queue-body").children[0].querySelectorAll("button");
        const initialContactBtn = getRowButtons().find((b) => b.textContent.trim() === "Liên hệ");
        const initialQualBtn = getRowButtons().find((b) => b.textContent.trim() === "Ghi chú Qual.");
        const initialCloseBtn = getRowButtons().find((b) => b.textContent.trim() === "Đóng cục bộ");

        const initialDisabled = {
          contact: initialContactBtn ? initialContactBtn.disabled : null,
          qual: initialQualBtn ? initialQualBtn.disabled : null,
          close: initialCloseBtn ? initialCloseBtn.disabled : null,
        };

        // 1) Click Ghi chu Qual. (khong can tick consent)
        await initialQualBtn.click();
        await env.flush();

        // 2) Click Dong cuc bo (khong can tick consent)
        const closeBtnAfterQual = getRowButtons().find((b) => b.textContent.trim() === "Đóng cục bộ");
        await closeBtnAfterQual.click();
        await env.flush();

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
          initialDisabled,
          enabledAfterConsent,
          reviewCalls: env.fetchLog
            .filter((c) => c.url.includes("/api/v1/workspace/review"))
            .map((c) => c.body),
        };
        """
    )
    assert result["initialDisabled"] == {"contact": True, "qual": False, "close": False}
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
