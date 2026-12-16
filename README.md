# SongNhat AI-02: Predictive Lead Prioritization (PLPT)

[![CI & Gates G0-G4 Verification](https://github.com/Minhhieu3012/predictive-lead-prioritization/actions/workflows/ci-gates-verification.yml/badge.svg?branch=main)](https://github.com/Minhhieu3012/predictive-lead-prioritization/actions/workflows/ci-gates-verification.yml)

Hệ thống hỗ trợ điều phối và xếp hạng ưu tiên yêu cầu hỏi mua hàng B2B (động cơ điện, biến tần, hộp số) cho doanh nghiệp **Song Nhật** (`songnhat.com.vn`), thiết kế theo chuẩn **Production ML / MLOps có quản trị rủi ro (Rules-First Baseline + Conditional Predictive ML sau Gate G1)** đối chiếu toàn bộ 14 phần và Phụ lục A–G của RFP SongNhat.

- **Phiên bản bàn giao:** `v1.2.0-handover` (đóng băng mã nguồn sau nâng cấp kiểm soát RFP Đợt 1–4 và tối ưu UX/UI B2B Sales Workspace Light/Dark) · **Jira Workspace:** [PLPT Backlog](https://mjnkhieu3012.atlassian.net/jira/software/projects/PLPT/boards/34/backlog)
- **Ngôn ngữ & Stack lõi (`0 VND` license):** Python 3.11+, FastAPI, Pandas, NumPy, SciPy, SQLite WAL (`data/songnhat.db`), Vanilla HTML/JS Workspace, Pytest (`216` bài test tự động + `40/40` Control Fixtures).
- **Trạng thái phát hành & Giới hạn (`SYNTHETIC_ONLY`):** Toàn bộ kiểm thử hiện chạy trên tập giả lập **`SYNTHETIC_ONLY`** và khóa cứng **`FALLBACK_RULES_BASELINE` (`RULES_BASELINE`)**; **chưa** thay thế nghiệm thu trên dữ liệu CRM thật của SongNhat. Chuyển sang vận hành thật & mở `PREDICTIVE_ML` yêu cầu hoàn tất lần lượt Gate `G0`–`G4` (dữ liệu thật chín 60 ngày `>= 1.000/200`, Pilot 20 ngày làm việc thật kèm `baseline_on_time_rate`, đào tạo 20 nhân sự, phê duyệt pháp lý VN & hạ tầng Cloud VN/Subprocessor có chữ ký SongNhat — chi tiết tại [`docs/governance/gate_g1_g3_operational_limitations.md`](docs/governance/gate_g1_g3_operational_limitations.md)).
- **Tổng mục lục hồ sơ RFP:** [`docs/README.md`](docs/README.md) · **Ma trận tuân thủ 62 hạng mục (57 mã yêu cầu/gói công việc gồm `WP 01–06` + 5 cổng `G0–G4`):** [`docs/governance/rfp_requirement_compliance_matrix.md`](docs/governance/rfp_requirement_compliance_matrix.md) · **Đối chiếu 22 Story Jira:** [`docs/governance/jira_22_stories_reconciliation.md`](docs/governance/jira_22_stories_reconciliation.md)

---

## 1. Kiến trúc Luồng Dữ liệu, Rules-First & Nhánh ML (RFP Annex A Figures 1–3)

```text
  [1. Daily UTF-8 CSV Exports]
   ├── enquiries_snapshot.csv (22 cột, strip 3 cột *_DO_NOT_USE -> 19 cột sạch)
   └── outcome_events.csv     (14 cột — TÁCH BIỆT HOÀN TOÀN khỏi production scoring)
               │
               ▼
  [2. Ingest, Quarantine & Dedup] (src/ingest/)
   ├── csv_validator.py       -> Kiểm tra schema/manifest/watermark, cưỡng chế Rubric 3/3 + 60d trên CSV ingest, tách data/quarantine/
   ├── deduplicator.py        -> Gộp trùng (account_key, product_family) + lưu bền vững quyết định Data Steward -> clean_enquiries & merge_audit_log
   └── outcome_maturity.py    -> Nhãn chín 60 ngày, đóng sớm/mở lại & hiệu chỉnh có phiên bản (DAT 03–05)
               │
       ┌───────┴───────────────────────────────────────────┐
       ▼                                                   ▼
  [3A. Production Path — RULES-FIRST (Mặc định)]      [3B. Conditional ML Track (Chỉ mở sau Gate G1)]
   ├── src/rules/rules_engine.py (RULE_VERSION)        ├── src/features/pre_t0_store.py (chống rò rỉ hậu t0)
   ├── src/services/queue_service.py                   ├── src/models/train_candidates.py (LogReg/Tree, lọc recorded_at/event_time <= cutoff, model_artifact.json + SHA-256)
   │    • Công suất K + 10% Exploration (carry)        ├── src/models/explainer.py (Top-3 yếu tố phi nhân quả)
   │    • Quá hạn 2BD toàn cohort + ánh xạ owner thực  ├── src/evaluation/ (Dual-Baseline Gate G1: CURRENT_LAWFUL_FIFO vs RULES_BASELINE, Dual Bootstrap)
   │    • Khóa dữ liệu cũ > 24h (HOLD_STALE_DATA)      └── src/models/shadow_runner.py (SHADOW_ONLY, chặn FAILED_PARTIAL)
   └── src/models/serving_router.py ◄──────────────────────┘ (Hỗ trợ live PREDICTIVE_ML sau khi duyệt & xác minh SHA-256; khóa FALLBACK_RULES_BASELINE khi SYNTHETIC/drift/lỗi)
               │
               ▼
  [4. Authorized Staff Workspace & Governance] (src/api/, src/security/, frontend/, scripts/ops/)
   ├── RBAC 5 vai trò (SEC 01) + Tối đa 5 phiên (HTTP 429) + Tách 4 hành động Workspace + Xuất hàng đợi phân quyền (GET /api/v1/workspace/export)
   ├── Sidecar Restriction Journal (restriction_journal.py) + Chặn khẩn cấp (USR 07 / OPS 05) + Khóa sự cố 4 giờ (SEC 08) + Nhắc quyền liên hệ gốc CRM
   ├── Điều phối hằng ngày (scripts/ops/run_daily_ops.py) + Giám sát OPS 06 (+10pp missingness, <90% coverage, mùa vụ/kênh, cấm auto-retrain)
   └── Rà soát proxy SEC 05 + Pilot 20BD theo account_key (PLPT-57) + Sao lưu/Replay 35 ngày (OPS 07) + Portable Exit (OPS 08)
```

> **Nguyên tắc bất biến (Part 6 & Annex A):** Production scoring **tuyệt đối không** đọc bảng `raw_outcomes` làm đặc trưng; thứ hạng ưu tiên là tương quan thẩm định lịch sử, **không** phải xác suất thắng đơn nhân quả và **không** tự động liên hệ, báo giá hay thay đổi CRM gốc.

---

## 2. Cấu trúc thư mục thực tế của dự án

```text
predictive-lead-prioritization/
├── artifacts/                              # Bằng chứng kiểm toán bất biến theo từng Cổng G1–G4 (Model Registry & Audit Store)
│   ├── gate_g1/                            # 40 Control Fixtures, Temporal Benchmark & Single-Use Cohort Lock
│   │   ├── control_fixtures_report.json
│   │   ├── gate_g1_benchmark_report.json   # gate-g1-eval-v1.1.0 (khóa FALLBACK_RULES_BASELINE trên SYNTHETIC)
│   │   └── sealed_cohort_locks.json
│   ├── gate_g2/                            # Danh bạ 20 tài khoản, biên bản đào tạo & phê duyệt pháp lý VN
│   │   ├── README.md
│   │   ├── gate_g2_user_training_signoff.md
│   │   ├── gate_g2_vietnam_legal_signoff.md
│   │   └── pilot_20_accounts_directory.json
│   ├── gate_g3/                            # Hồ sơ tổng hợp Gate G3/G4 & diễn tập sự cố 4 giờ
│   │   ├── README.md
│   │   ├── gate_g3_g4_evidence_dossier.json # gate-g3-g4-v1.3.0 (SEC 04/05/07, OPS 06/07/08, DEL 05/06, Annex C/F)
│   │   ├── incident_drill_report.json
│   │   └── incident_drill_report.md
│   ├── models/
│   │   └── plpt-logreg-v1.0.0/
│   │       ├── manifest.json               # Manifest ứng viên ML (kèm SHA-256 artifact, serving_mode_locked: RULES_BASELINE)
│   │       └── model_artifact.json         # Tạo tác trọng số mô hình kiểm chứng được cho live PREDICTIVE_ML sau Gate G1
│   └── reference/
│       └── drift_reference_baseline.json   # Chuẩn đối chiếu drift hằng ngày (PLPT-58 / OPS-06)
├── data/                                   # Dữ liệu cục bộ/vận hành (chỉ commit .gitkeep; mọi CSV/DB bị .gitignore)
│   ├── raw/                                # enquiries_snapshot.csv (22 cột) & outcome_events.csv (14 cột)
│   ├── quarantine/                         # File lỗi tách riêng (quarantine_rows.csv, quarantine_outcomes.csv)
│   ├── backups/                            # Bản sao lưu SQLite xoay vòng 35 ngày (OPS-07)
│   └── songnhat.db                         # SQLite DB WAL sinh tự động (ignored by Git)
├── docs/                                   # Hồ sơ quản trị & bàn giao bám sát DEL 01 – DEL 06
│   ├── README.md                           # Tổng mục lục phân tầng 4 nhóm tài liệu RFP
│   ├── discovery/                          # Gói bàn giao DEL 01 (Sprint 1: us_01–us_05 & phụ lục G0)
│   │   ├── del_01_go_addendum.md           # Named Owners, 6 bảng DAT 08, nút thắt G0, 3 tuyến Annex E & TCO VAT
│   │   ├── us_01_dinh_nghia_thoi_gian_va_cong_suat.md
│   │   ├── us_02_tieu_chi_rubric_va_trang_thai.md
│   │   ├── us_03_cau_truc_2_file_csv.md
│   │   ├── us_04_bao_mat_va_phap_ly_vietnam.md
│   │   └── us_05_ho_so_quyet_dinh_go.md
│   ├── specs/                              # Quyết định kỹ thuật & đặc tả thiết kế
│   │   ├── PO-Decisions-Daily-Lead-Workspace.md
│   │   └── ML-Pre-T0-Feature-Store-Decisions.md
│   ├── governance/                         # Hồ sơ tuân thủ RFP (62 hạng mục), pháp lý VN, đối chiếu 22 Story Jira & Gate G1–G4
│   │   ├── README.md
│   │   ├── rfp_requirement_compliance_matrix.md
│   │   ├── jira_22_stories_reconciliation.md
│   │   ├── vietnam_compliance_and_subprocessor_dossier.md
│   │   ├── pilot_evidence_and_gate_g3_g4_dossier.md
│   │   ├── gate_g1_g3_operational_limitations.md
│   │   └── 60_day_outcome_followup_plan.md
│   └── handover/                           # Gói bàn giao DEL 04–06 (hướng dẫn 5 vai trò, runbook, TCO, exit)
│       ├── README.md
│       ├── user_guide_5_roles.md
│       ├── operations_runbook.md
│       ├── del05_del06_tco_sla_and_deletion_checklist.md
│       └── portable_exit_guide.md
├── frontend/                               # Giao diện Web Sales Workspace & Bảng điều khiển kiểm chứng Sprint 2–5
│   ├── index.html                          # 8 tab: Active (K), Unscored, Quarantine, Monitoring, Sprint 2, 3, 4, 5
│   ├── app.js                              # Login RBAC, phân trang, giải thích MOD 06, review/override/block, drift
│   ├── pipeline.js                         # Bảng điều khiển trực quan Sprint 2 (Ingest, Dedup, Rules, Block)
│   ├── gate_g1.js                          # Bảng điều khiển trực quan Sprint 3 (Pre-t0, ML Train, Gate G1, 40 CF)
│   ├── sprint4.js                          # Bảng điều khiển trực quan Sprint 4 (RBAC, Incident 4h, Shadow, Pilot 20BD)
│   ├── sprint5.js                          # Bảng điều khiển trực quan Sprint 5 (OPS 07, SEC 08, OPS 08, Gate G3/G4)
│   └── styles.css
├── scripts/
│   ├── dev/                                # [SYNTHETIC_ONLY] Chỉ sinh dữ liệu giả lập kiểm thử, KHÔNG dùng cho dữ liệu thật
│   │   └── generate_synthetic_data.py
│   ├── audit/                              # Script kiểm toán dữ liệu, 40 CF, Gate G1 & sinh hồ sơ Gate G3/G4
│   │   ├── us_03_check.py
│   │   ├── run_control_fixtures.py
│   │   ├── run_gate_g1_eval.py
│   │   └── generate_gate_g3_dossier.py
│   └── ops/                                # Tiện ích vận hành
│       ├── seed_pilot_accounts.py          # Nạp idempotent danh bạ 20 tài khoản từ pilot_20_accounts_directory.json
│       └── run_daily_ops.py                # Tác vụ vận hành hằng ngày (backup 35d -> drift snapshot -> kiểm tra cohort chín 60d)
├── src/
│   ├── api/                                # FastAPI routers (REST API & static Frontend)
│   │   ├── main.py                         # Auth/RBAC, Workspace, Monitoring, Incident 4h, Recovery, Portable Exit
│   │   ├── pipeline_routes.py              # Router Sprint 2 Pipeline Console
│   │   ├── gate_g1_routes.py               # Router Sprint 3 Gate G1 Console
│   │   ├── sprint4_routes.py               # Router Sprint 4 Security & Ops Console
│   │   └── sprint5_routes.py               # Router Sprint 5 Handover & Gate G3/G4 Console
│   ├── config/
│   │   └── vn_holidays.py                  # Lịch ngày làm việc & ngày lễ Việt Nam (UTC+7)
│   ├── ingest/                             # Tầng nạp, kiểm định schema, khử trùng & độ chín nhãn 60 ngày
│   │   ├── csv_validator.py
│   │   ├── deduplicator.py
│   │   └── outcome_maturity.py             # Rubric 60d, đóng sớm (withdrawn/invalid), mở lại & hiệu chỉnh phiên bản
│   ├── features/
│   │   └── pre_t0_store.py                 # Kho đặc trưng pre-t0 chống rò rỉ tương lai & từ điển biến được duyệt
│   ├── rules/                              # Lõi Rules-First (mặc định phục vụ)
│   │   └── rules_engine.py                 # RULE_VERSION, RulesScore (0–100), Tier-0, top-3 factors + permitted_value
│   ├── models/                             # Nhánh ML có điều kiện (chỉ mở sau Gate G1)
│   │   ├── train_candidates.py             # Huấn luyện LogReg / Decision Tree (NumPy/SciPy), giữ tỷ lệ tự nhiên
│   │   ├── explainer.py                    # Giải thích top-3 yếu tố đóng góp phi nhân quả
│   │   ├── shadow_runner.py                # Chấm điểm ngầm SHADOW_ONLY, batch_run_id & phát hiện FAILED_PARTIAL
│   │   └── serving_router.py               # Định tuyến mặc định RULES_BASELINE & tự fallback (G1/drift/FAILED_PARTIAL)
│   ├── evaluation/                         # Đánh giá ngoại tuyến độc lập (Part 8 & Gate G1)
│   │   ├── temporal_benchmark.py           # First selection only, tie-invariant AP, prevalence, concentrated missingness
│   │   ├── paired_bootstrap.py             # Dual conservative paired cluster bootstrap (time-block + account-cluster)
│   │   └── gate_g1_decider.py              # Cổng quyết định Gate G1 (G1-C1..G1-C7, REAL_DATA_VERIFIED, TRAIN_FLOOR)
│   ├── services/
│   │   └── queue_service.py                # Công suất K, 10% exploration carry, overdue 2BD, phân trang & telemetry
│   ├── security/                           # Bảo mật & quản trị truy cập (SEC 01–08)
│   │   ├── auth.py                         # Token ký HMAC, 5 vai trò RBAC, tối đa 5 phiên đồng thời, scope fail-closed
│   │   ├── rbac.py                         # Ma trận quyền (explanations:read, workspace:export, training_data:read, audit:export, exit)
│   │   ├── incident_hold.py                # Chặn khẩn cấp cục bộ (USR 07) & diễn tập/khóa sự cố 4 giờ (SEC 08)
│   │   ├── restriction_journal.py          # Sidecar restriction journal bền vững phục vụ replay block/delete khi restore
│   │   └── contact_restrictions.py         # Bộ lọc thống nhất hồ sơ/tài khoản bị chặn trên hàng đợi & gói thoát
│   ├── monitoring/                         # Giám sát vận hành & rà soát proxy (OPS 06 & SEC 05)
│   │   ├── drift_monitor.py                # +10pp missingness, <90% coverage, CHANNEL_MIX_SHIFT, context notes, cấm auto-retrain
│   │   └── sec05_proxy_review.py           # Rà soát 6 nhóm proxy SEC 05 + bảng lý giải đặc trưng (13 retained / 7 excluded)
│   ├── pilot/
│   │   └── pilot_tracker.py                # Phân bổ cố định theo account_key (0 xung đột) & tự động đo công sức Pilot 20BD
│   └── ops/
│       ├── backup_restore.py               # SLA 99.5%, RTO 4h, RPO 24h, sao lưu 35d, khóa 503 & replay sidecar journal
│       └── portable_exit.py                # Xuất 9 bảng UTF-8 CSV/JSON (lọc bỏ hồ sơ bị chặn) + SHA-256 & neutral reader stdlib
├── tests/                                  # 216 bài pytest tự động + 40/40 Control Fixtures
│   ├── core_pipeline/                      # Pipeline sync, rubric CSV ingest, dedup + steward decisions, outcome_maturity, rules, block, S2 UI
│   ├── workspace_pilot/                    # Workspace actions/export, frontend phase 2, K/10%/2BD/pagination, p95 <= 3.0s, Pilot account-level 20BD
│   ├── ml_shadow/                          # Pre-t0, cutoff observability & model_artifact SHA-256, dual-baseline Gate G1, live PREDICTIVE_ML, Shadow/Fallback, OPS 02
│   ├── security_ops/                       # RBAC 5 roles, Incident 4h, Drift/OPS 06, SEC 05, Backup 35d + replay, Exit, Dossier, Governance 62-item/Jira docs, S4/S5 UI
│   └── control_fixtures/                   # Bộ 40 Control Fixtures (VN 02) & CF-09 Steward Dedup
├── .github/workflows/
│   └── ci-gates-verification.yml           # CI 4 jobs song song (G0–G4 & gitleaks) trên main & integration
├── .env.example                            # Mẫu biến môi trường (ENV_MODE, DATABASE_PATH, SESSION_SECRET_KEY, ...)
├── .gitignore                              # Chặn tuyệt đối .env thật, DB SQLite, CSV dữ liệu thật & quarantine
├── .pre-commit-config.yaml                 # Hook gitleaks + chặn commit file .env thật
├── pyproject.toml                          # Khai báo chuẩn PEP 621 & cấu hình pytest
├── requirements.txt
└── README.md
```

---

## 3. Quy ước dữ liệu & Các chốt kiểm soát khóa cứng

1. **Chuẩn 2 file CSV, Rubric 60d trên Ingest & Tường lửa PII (`DAT 01–07`, `SEC 02`):**
   - `enquiries_snapshot.csv` gồm **22 cột** (UTF-8, chuẩn tên cột `contract_due_date`). Khi nạp SQLite, hệ thống kiểm tra manifest/watermark nguồn, tự loại bỏ 3 cột `*_DO_NOT_USE` (PII & trường hậu `t0`), còn lại **19 cột** sạch; bản ghi trễ (`extraction_time` cũ hơn) bị từ chối ghi đè trạng thái mới hơn (`DAT 07`).
   - `outcome_events.csv` gồm **14 cột** (`POSITIVE` / `NEGATIVE` / `Unknown`), tách biệt khỏi production scoring (`Part 6`), **cưỡng chế trực tiếp Rubric 3/3 + cửa sổ 60 ngày ngay trên luồng CSV ingest** (`csv_validator.py`), hỗ trợ đóng sớm (`withdrawn`/`invalid`), mở lại cùng nhu cầu và hiệu chỉnh nhãn có phiên bản (`outcome_label_revisions`).
2. **Khử trùng lặp, Steward Decisions & Hàng đợi Workspace (`PLPT-15`, `PLPT-16`, `MOD 06–07`, `USR 01–07`):**
   - Gộp trùng đa kênh theo `(account_key, product_family)`, giữ `t0_time` sớm nhất, ghi `merge_audit_log` + `steward_review_queue` và **lưu bền vững quyết định duyệt gộp/tách của Data Steward** không bị ghi đè khi chạy lại deduplicator.
   - **Tier 0 (Khẩn cấp):** `is_urgent_replacement = 'Urgent'` hoặc `contract_due_date` trong `0–7` ngày kể từ `t0_time` luôn được bảo toàn, tuyệt đối không ngẫu nhiên hóa.
   - **Phân bổ công suất `K`, Tách hành động & Xuất phân quyền:** Giữ **10%** slot tùy chọn cho khám phá ngẫu nhiên (*fractional carry*), cảnh báo quá hạn **2 ngày làm việc VN (`overdue_2bd_items` toàn cohort)**, ánh xạ `owner` thực, **tách 4 hành động nhân viên (`ACCEPT_PRIORITY`, `OVERRIDE_PRIORITY`, `MARK_CONTACTED`, `COMPLETE_REVIEW`) kèm tự động ghi telemetry Pilot theo `account_key`**, hỗ trợ xuất hàng đợi phân quyền (`GET /api/v1/workspace/export`), hiển thị đủ `rule_version`/`model_version`, `source_cutoff`, `scoring_mode`, top-3 `contributing_factors` kèm `permitted_value` & timestamp nguồn, đếm `Unscored`/`Quarantine`, phân trang và nhắc kiểm tra quyền liên hệ gốc trên CRM (`Part 5`).
3. **Đánh giá Gate G1 Hai Mốc chuẩn, Bảo mật & Vận hành (`MOD 03/08`, `SEC 01–08`, `OPS 02–08`):**
   - **ML có điều kiện & Gate G1:** Lọc nghiêm ngặt `recorded_at`/`event_time <= cutoff`, lưu tạo tác [`model_artifact.json`](artifacts/models/plpt-logreg-v1.0.0/model_artifact.json) + kiểm chứng SHA-256 với `manifest.json`, đối chiếu đồng thời 2 mốc chuẩn **`CURRENT_LAWFUL_FIFO` vs `RULES_BASELINE`** và chỉ bật live `PREDICTIVE_ML` ordering khi đạt đủ Gate G1 trên dữ liệu thật (hiện khóa cứng `FALLBACK_RULES_BASELINE` trên `SYNTHETIC_ONLY`).
   - **Khóa dữ liệu cũ, Sidecar Journal & Chặn khẩn cấp:** `HOLD_STALE_DATA` (`> 24h`) và chặn khẩn cấp cục bộ (`POST /api/v1/workspace/block`) ghi bền vững vào sidecar restriction journal (`restriction_journal.py`) kèm thông báo giới hạn độ trễ CRM / dữ liệu đã sao chép (`USR 07`, `OPS 05`).
   - **RBAC 5 vai trò & Sự cố 4 giờ:** Chặn Direct URL / phiên hết hạn (`HTTP 401`), khóa phân quyền trên giải thích, xuất dữ liệu (`GET /api/v1/workspace/export`), tập huấn luyện và nhật ký (`HTTP 403`), tối đa 5 phiên đồng thời (`HTTP 429`), khóa sự cố 4 giờ (`SEC 08`).
   - **Điều phối hằng ngày, Giám sát, Sao lưu & Rời bỏ:** Tự động hóa chuỗi vận hành hằng ngày qua `scripts/ops/run_daily_ops.py`; cảnh báo missingness `+10pp`, coverage `< 90%`, `CHANNEL_MIX_SHIFT >= 10pp`, ghi chú mùa vụ/kênh (`OPS 06`, khóa cứng `auto_retrain_enabled = false`); mục tiêu sẵn sàng **99.5%**, `RTO <= 4h`, `RPO <= 24h`, backup **35 ngày** kèm khóa `HTTP 503` & replay sidecar journal (`OPS 07`), xuất gói thoát trung lập UTF-8 đã lọc hồ sơ bị chặn (`OPS 08`), và theo dõi nhãn chín **60 ngày dương lịch kể từ `last_enrolled_enquiry_t0` + thời gian đối soát** ([`60_day_outcome_followup_plan.md`](docs/governance/60_day_outcome_followup_plan.md)).

---

## 4. Hướng dẫn chạy & kiểm thử trên máy cá nhân (Windows)

Mở PowerShell tại thư mục gốc dự án (khuyến nghị kích hoạt `.venv`, hoặc dùng `py`):

```powershell
# 1. Cài đặt môi trường & thư viện (từ pyproject.toml hoặc requirements.txt)
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. [SYNTHETIC_ONLY] Sinh dữ liệu giả lập kiểm thử pipeline cục bộ (KHÔNG dùng cho dữ liệu thật)
python scripts/dev/generate_synthetic_data.py

# 3. Chạy pipeline nạp CSV, gộp trùng & (tùy chọn) nạp danh bạ 20 tài khoản Pilot mẫu
python -m src.ingest.csv_validator
python -m src.ingest.deduplicator
python scripts/ops/seed_pilot_accounts.py --db data/songnhat.db

# 4. Chạy kiểm toán dữ liệu đầu vào (US-03), 40 Control Fixtures & sinh hồ sơ Gate G3/G4
python scripts/audit/us_03_check.py
python scripts/audit/run_control_fixtures.py
python scripts/audit/generate_gate_g3_dossier.py

# 5. Chạy toàn bộ bộ kiểm thử tự động (216 tests + 40/40 Control Fixtures trên dữ liệu SYNTHETIC_ONLY)
python -m pytest -q

# 6. Khởi động FastAPI server & giao diện Sales Workspace
python -m uvicorn src.api.main:app --reload
```

- **Giao diện Sales Workspace & Sprint 2–5 Consoles:** `http://127.0.0.1:8000/`
- **Tài liệu API tương tác (Swagger UI):** `http://127.0.0.1:8000/docs`
