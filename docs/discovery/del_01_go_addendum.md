# Phụ lục Chuẩn hóa Hồ sơ DEL 01 & Cổng Quyết định Gate G0 (`PLPT-77` / `PLPT-78`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Phạm vi tài liệu:** Phụ lục bổ sung chính thức cho gói bàn giao **DEL 01 (Discovery & Scope Lock)** nhằm khớp 100% câu chữ và yêu cầu kiểm soát của `SongNhat_Vietnam_Predictive_Lead_Prioritization_RFP.pdf` (28 trang — Mục 2, 6, 8, 9, 11, 12, 14 & Phụ lục A–G), đồng bộ cùng 5 tài liệu nền tảng [`us_01`](./us_01_dinh_nghia_thoi_gian_va_cong_suat.md) – [`us_05`](./us_05_ho_so_quyet_dinh_go.md).
* **Trạng thái dữ liệu hiện hành:** `SYNTHETIC_ONLY` (số liệu thống kê `DAT 08` tại Phần 2 được trích xuất trực tiếp từ tập CSV và SQLite hiện hành phục vụ kiểm chứng kỹ thuật cho bản đóng gói `v1.0.0-handover`; **không** thay thế kết quả đo đạc trên dữ liệu CRM thật của SongNhat).
* **Liên kết Ma trận Tuân thủ RFP:** [`docs/governance/rfp_requirement_compliance_matrix.md`](../governance/rfp_requirement_compliance_matrix.md)

---

## Phần 1 — Ma trận Chủ sở hữu phía SongNhat tách biệt khỏi 5 Vai trò RBAC (`RFP Mục 11`, `Mục 2`, `VN 04`, `SEC 01`)

RFP SongNhat yêu cầu phân tách rạch ròi giữa **vai trò quản trị & ký duyệt trách nhiệm giải trình phía tổ chức (Governance Owners — RFP Mục 11)** với **vai trò phân quyền truy cập kỹ thuật trong hệ thống (RBAC Roles — `SEC 01`)**, nhằm bảo đảm tính độc lập đánh giá/phê duyệt và tránh xung đột lợi ích (*Segregation of Duties*).

### Bảng 1A — 6 Vai trò Quản trị & Vận hành theo RFP Mục 11, Trách nhiệm Ký cổng `G0–G4` & Ước tính Giờ công phía Purchaser

| STT | Vai trò Quản trị (RFP Mục 11) | Chủ thể đảm nhiệm | Trách nhiệm cốt lõi | Quyền ký cổng `G0–G4` | Ước tính giờ công đóng góp phía Purchaser (`Purchaser hours`) |
| :-: | :--- | :--- | :--- | :---: | :--- |
| **1** | **`Purchaser Sponsor`** *(Nhà tài trợ / Chủ đầu tư)* | Ban Lãnh đạo / Đại diện SongNhat *(đích danh khi mở G0)* | Phê duyệt phạm vi 1 phân khúc, ngân sách/TCO, phân bổ nhân lực nội bộ, quyết định tiếp tục/dừng dự án và nghiệm thu thương mại. | **Ký `G0`, `G3`, `G4`** *(phê duyệt tài trợ & thương mại)* | **~8–12 giờ** trong 12 tuần (họp chốt G0, rà soát G1–G3, nghiệm thu G4) + **~1–2 giờ/tháng** rà soát điều hành sau go-live. |
| **2** | **`Sales Owner`** *(Chủ sở hữu Kinh doanh)* | Quản lý Kinh doanh SongNhat *(đích danh khi mở G0)* | Xác nhận nút thắt công suất CRM thật, chốt phân khúc áp dụng, ký duyệt bộ Rubric 3 điều kiện, xác định công suất `K` thực tế, bảo trợ đào tạo 20 nhân sự và thí điểm 20 ngày làm việc. | **Ký `G0`, `G2`, `G3`** *(đồng ký Rubric, đào tạo & kết quả Pilot)* | **~24–36 giờ** trong 12 tuần: kiểm toán kết quả & chuẩn hóa Rubric (`8–12h`), xác nhận nút thắt & `K` (`4–6h`), đào tạo & giám sát Pilot 20BD (`12–18h`) + **~2 giờ/tháng** rà soát hàng đợi/override & nhãn 60 ngày. |
| **3** | **`Data Steward`** *(Quản trị Dữ liệu)* | Chuyên viên Dữ liệu / CRM SongNhat *(phối hợp Data Engineer Team 08)* | Tái tạo lịch sử CRM (`t0_time`, ánh xạ `account_key`/`enquiry_id`), xuất nạp 2 file CSV hằng ngày, xử lý `Quarantine` & `steward_review_queue`, đối soát bằng chứng nhãn 60 ngày và hiệu chỉnh nhãn có phiên bản. | **Ký `G0`, `G1` (đối soát dữ liệu), `G4` (thoát dữ liệu)** | **~40–60 giờ** trong 12 tuần: tái tạo dữ liệu lịch sử & làm sạch ID (`16–24h`), gắn nhãn & đối soát bằng chứng lịch sử (`16–24h`), vận hành nạp CSV & xử lý ngoại lệ trong Pilot (`8–12h`) + **~4 giờ/tháng** (mức Rules Annex E: ~15 phút/ngày làm việc) hoặc **~6–8 giờ/tháng** (nếu mở ML + theo dõi nhãn 60 ngày). |
| **4** | **`Model Reviewer` độc lập** *(Thẩm định Mô hình độc lập)* | Chuyên gia Thẩm định Độc lập *(tách khỏi người huấn luyện & đội Sales)* | Phê duyệt từ điển đặc trưng (`APPROVED_FEATURE_DICTIONARY`), kiểm định chống rò rỉ hậu `t0`, thẩm định đánh giá theo thời gian (`1.000/200`, `40/40 CF`, `Precision@K >= 1.20x`, 95% CI > 0), phê duyệt hoặc ép fallback về `RULES_BASELINE`, kiểm tra `SEC 05` & drift 60 ngày. | **Ký `G0` (tiêu chuẩn dữ liệu), `G1` (bắt buộc), `G3` (đánh giá Pilot/drift)** | **~16–24 giờ** trong 12 tuần: duyệt từ điển biến & thiết kế đánh giá (`4–6h`), kiểm toán rò rỉ/40 CF & kết quả Gate G1 (`8–12h`), rà soát giám sát drift & phân khúc `SEC 05` (`4–6h`) + **~2–4 giờ/tháng** rà soát định kỳ sau 60 ngày. |
| **5** | **`Privacy & Security Owners`** *(Pháp lý & An ninh thông tin)* | Phụ trách Pháp lý / Bảo vệ Dữ liệu & CNTT SongNhat *(đích danh khi mở G0/G2)* | Phê duyệt mục đích hợp pháp (`Data Controller` theo Luật `91/2025/QH15`), ký xác nhận phân loại AI (Luật `134/2025/QH15`, QĐ `33/2026/QĐ-TTg`), duyệt hạ tầng Cloud VN & Subprocessor (`SEC 04`), phê duyệt lịch lưu giữ Annex C, quy trình sự cố 4h (`SEC 08`) và yêu cầu xóa `SEC 07`. | **Ký `G0` (phạm vi pháp lý), `G2` (bắt buộc trước dữ liệu thật), `G4` (xóa/khôi phục)** | **~12–18 giờ** trong 12 tuần: rà soát pháp lý & tối thiểu hóa PII (`4–6h`), thẩm định hạ tầng VN/RBAC/secrets & ký Gate G2 (`6–8h`), kiểm chứng diễn tập 4h & replay xóa `SEC 07` (`2–4h`) + **~1–2 giờ/tháng** rà soát nhật ký kiểm toán. |
| **6** | **`Supplier Team` (Team 08)** | **Delivery Lead / PO & SM:** Phan Minh Hiếu, Lại Đức Thành<br>**Lead Dev / Architecture:** Nguyễn Tuấn Du<br>**Data / Modeling / Application / QA-Ops Engineers:** Nguyễn Tuấn Kiệt, Phạm Nguyễn Gia Khang, Đoàn Trần Nguyên Khang, Trần Quốc Khánh, Nguyễn Tấn Tài, Đặng Nguyễn Mạnh Huỳnh | Đảm nhiệm trọn gói 5 vai trò kỹ thuật theo RFP Mục 11:<br>• **Delivery Lead:** quản trị tiến độ, rủi ro, hồ sơ bàn giao DEL 01–06.<br>• **Data Engineer:** pipeline CSV/SQLite, khử trùng lặp, `pre_t0_store`, Quarantine.<br>• **Modeling Engineer:** Rules Engine, ứng viên Logistic Regression/Decision Tree, Shadow Scoring, temporal benchmark.<br>• **Application Engineer:** FastAPI, Workspace 3 tab, RBAC 5 vai trò, Audit/Incident API.<br>• **QA/Ops Lead:** 40 Control Fixtures, kiểm tải `p95 <= 3.0s`, backup/replay 35 ngày, diễn tập sự cố 4h, Portable Exit. | **Xác nhận bàn giao kỹ thuật tại `G0`–`G4`** *(không có quyền tự ký duyệt chấp nhận thay Purchaser hay thay `Model Reviewer` độc lập)* | **0 giờ** *(nằm trong phạm vi giờ công phía Nhà cung cấp; tổng giờ công đối ứng phía Purchaser ước tính **~100–150 giờ** trong 12 tuần triển khai và **~4–12 giờ/tháng** vận hành/rà soát tùy tuyến Rules hay ML)*. |

> *Ghi chú đối chiếu Annex E:* Trong kịch bản tuyến **Rules Baseline** (Annex E), chi phí nội bộ ban đầu của SongNhat được ước tính tham chiếu `6 triệu VND` (~40 giờ nội bộ ở mức 150.000đ/giờ) và `4 giờ/tháng` (`0,6 triệu VND/tháng`) kiểm tra vận hành; nếu mở rộng sang tuyến **Predictive ML**, tổng khối lượng giờ công phía Purchaser cho tái tạo dữ liệu, kiểm toán nhãn 60 ngày, thẩm định độc lập và rà soát tháng sẽ cao hơn đáng kể và phải được **Purchaser Sponsor** cam kết năng lực nội bộ trước Gate G0.

---

### Bảng 1B — 5 Vai trò RBAC Hệ thống (`SEC 01`), Ánh xạ Governance Owner & Nguyên tắc Chống Xung đột Lợi ích

Quy mô vận hành chuẩn của hệ thống: tối đa **20 người dùng định danh** (*named users*) và **5 phiên đăng nhập đồng thời** (*concurrent sessions*, cưỡng chế HTTP `429` trong [`src/security/auth.py`](../../src/security/auth.py), đối chiếu danh bạ [`artifacts/gate_g2/pilot_20_accounts_directory.json`](../../artifacts/gate_g2/pilot_20_accounts_directory.json)).

| Vai trò RBAC (`SEC 01`) | Phân bổ 20 tài khoản mẫu | Phạm vi dữ liệu & Quyền hạn chính trong hệ thống | Governance Owner tương ứng (RFP Mục 11) | Nguyên tắc Chống Xung đột Lợi ích (*Segregation of Duties*) |
| :--- | :---: | :--- | :--- | :--- |
| **`SALES_READER`** | **12 tài khoản**<br>(`TEAM-NORTH`: 4, `TEAM-CENTRAL`: 3, `TEAM-SOUTH`: 5) | Chỉ đọc hàng đợi thuộc `team_id` & `assigned_accounts` được gán; xem tối đa 3 yếu tố đóng góp phi nhân quả; xác minh quyền liên hệ & ghi nhận review/override có lý do. Không xem dữ liệu huấn luyện thô, không chặn/xóa, không xuất audit log. | Thành viên thuộc quyền quản lý của **`Sales Owner`** | **Cấm kiêm nhiệm `MODEL_REVIEWER` hoặc `DATA_STEWARD`** (tránh tự sửa đặc trưng/nhãn hoặc tự duyệt mô hình phục vụ đội mình). |
| **`SUPERVISOR`** | **3 tài khoản**<br>(`sup_north_01`, `sup_central_01`, `sup_south_01`) | Theo dõi cảnh báo quá hạn **2 ngày làm việc**, thống kê tỷ lệ ghi đè theo đội, thực hiện **Chặn khẩn cấp** (`POST /api/v1/workspace/block`) và kích hoạt khóa sự cố `HOLD_STALE_DATA`. Không sửa ngược `t0_time`, không quản trị tài khoản hay chạy backup/restore. | **`Sales Owner`** hoặc Trưởng nhóm do `Sales Owner` ủy quyền | **Cấm kiêm nhiệm `MODEL_REVIEWER`**; không có quyền tự thay đổi trọng số Rules hay mở khóa `PREDICTIVE_ML`. |
| **`DATA_STEWARD`** | **2 tài khoản**<br>(`steward_01`, `steward_02` — `GLOBAL`) | Chạy nạp 2 file CSV hằng ngày, xử lý dòng lỗi `Quarantine` và hàng đợi rà soát gộp trùng (`steward_review_queue`), cập nhật hiệu chỉnh nhãn có phiên bản. Không sửa đặc trưng hậu `t0_time`, không tự ghi đè hàng đợi Sales. | **`Data Steward`** *(phía SongNhat)* | **Cấm kiêm nhiệm `SALES_READER`/`SUPERVISOR`** trên cùng tập khách hàng và không tự ý duyệt phát hành ML thay `Model Reviewer`. |
| **`MODEL_REVIEWER`** | **2 tài khoản**<br>(`reviewer_01`, `reviewer_02` — `GLOBAL`) | Xem báo cáo Gate G1/Shadow (`GET /api/v1/shadow/summary`), theo dõi drift/coverage hằng ngày (`GET /api/v1/monitoring/drift`), kích hoạt ép quay về `RULES_BASELINE` (`POST /api/v1/shadow/fallback`), xuất nhật ký kiểm toán bảo mật. Không được bật `auto_retrain_enabled`. | **`Model Reviewer` độc lập** *(và đại diện `Privacy & Security Owners` khi kiểm toán log)* | **Bắt buộc độc lập 100%** với `Modeling Engineer` (Team 08) và `Sales Owner`/`SUPERVISOR`. Mọi gộp vai trò hành chính tại SongNhat phải bảo toàn nguyên tắc: ***combined roles must preserve independent evaluation and approval***. |
| **`ADMINISTRATOR`** | **1 tài khoản**<br>(`admin_01` — `GLOBAL`) | Quản lý danh bạ 20 tài khoản & thu hồi phiên, cấu hình bí mật (`ENV_MODE`/`SESSION_SECRET_KEY`), vận hành sao lưu 35 ngày / diễn tập khôi phục replay (`POST /api/v1/ops/recovery-drill`), diễn tập sự cố 4 giờ và chạy xuất gói thoát trung lập (`portable_exit.py`). | IT vận hành phối hợp **`Privacy & Security Owners`** & `QA/Ops Lead` (trong thời gian chuyển giao) | **Cấm tự thay đổi công thức nghiệp vụ, Rubric hoặc duyệt pháp lý** nếu chưa có chữ ký của `Sales Owner`, `Model Reviewer` và `Privacy & Security Owners`. |

> **Lưu ý quản trị:** `Purchaser Sponsor` và `Privacy & Security Owners` là các vai trò **phê duyệt quản trị & pháp lý ngoài hệ thống tác nghiệp hằng ngày** (không cần cấp tài khoản thao tác hàng đợi bán hàng; khi cần kiểm toán nhật ký bảo mật sẽ nhận bản xuất có SHA-256 từ `MODEL_REVIEWER`/`ADMINISTRATOR`).

---

## Phần 2 — Hồ sơ Độ phủ Dữ liệu & Công bố Sai lệch Chọn mẫu (`DAT 08`, `SEC 05`, `MOD 04`)

### 2.1. Nguồn trích xuất & Minh bạch Đối chiếu 3 Artifact JSON Hiện hành

> [!IMPORTANT]
> **Minh bạch nguồn số liệu (`SYNTHETIC_ONLY`):** Toàn bộ 6 bảng số liệu `DAT 08` dưới đây được trích xuất trực tiếp (chỉ đọc) từ tập CSV đầu vào (`data/raw/enquiries_snapshot.csv`: **1.260 dòng**, `data/raw/outcome_events.csv`: **1.260 dòng** -> **1.250 hợp lệ + 10 Quarantine `ERR-0001..0010`**) và cơ sở dữ liệu SQLite hiện hành (`data/songnhat.db`: `raw_enquiries` **1.250**, `raw_outcomes` **1.250**, `clean_enquiries` **1.212**, `merge_audit_log` **38**, `steward_review_queue` **39**), đồng thời đã được tự động hóa đồng bộ vào [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py) và hồ sơ [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) (`gate-g3-g4-v1.2.0`).

Đối chiếu đồng thời 3 artifact JSON hiện hành trong kho mã nguồn:
1. **[`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) (`gate-g3-g4-v1.2.0`):** `control_fixtures_passed = 40/40`, `active_serving_mode = "RULES_BASELINE"`, `auto_retrain_enabled = false`, `pilot_20bd_summary.observed_business_days = 2` (`2/20` ngày demo phân loại rõ là `TECHNICAL_PIPELINE_VERIFICATION_ONLY` theo Part 8/13), `table_isolation.outcome_events_count = 1250`, `drift_monitoring.snapshots_recorded = 11` (bản mới nhất ghi nhận `daily_volume = 1.212`, `score_coverage_pct = 69,97%`, `unscored_count = 364`, `investigation_triggered = 1` do `LOW_COVERAGE < 90%`), `recovery_drills_recorded = 1` (`RTO = 0.0571s`, `availability_target_pct = 99.5%`), `neutral_reader_verified = true` (xác minh thực tế 9 bảng / 3.456 bản ghi), và đã nhúng đầy đủ `sec_05_exclusionary_proxy_review` (6 nhóm proxy + `feature_justification_table`).
2. **[`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json) (`gate-g1-eval-v1.1.0`):** Với `training_cutoff_t0 = 2026-08-31T23:59:59+07:00` (khớp [`manifest.json`](../../artifacts/models/plpt-logreg-v1.0.0/manifest.json) và [`sealed_cohort_locks.json`](../../artifacts/gate_g1/sealed_cohort_locks.json)), tập huấn luyện có `1.162` hồ sơ chín (`192 POS / 970 NEG`, `TRAIN_FLOOR_VERIFIED: true`); sau cutoff chỉ còn **50 bản ghi `OPEN_24H`** (`SN-1201..SN-1250`, SHA-256 fingerprint: `3363339bb3a57fdaa871f8132467c6371aded758331be6b75213a15d883644f9`). Do `unknown_immature = 50` (`outcome_coverage_pct = 0,0%`), `selected_count = 42`, `precision_at_k_conservative = 0,0`, `precision_at_k_upper_bound = 1,0`, `precision_at_k_lift = null`, dual conservative bootstrap (`time_block_ci` & `account_cluster_ci`), `CONCENTRATED_MISSING_LABELS_OK: false` -> `failed_criteria = [G1-C4, G1-C5, G1-C6, G1-C7, CONCENTRATED_MISSING_LABELS_OK, REAL_DATA_VERIFIED]`, quyết định khóa cứng **`FALLBACK_RULES_BASELINE`** (`active_serving_mode = RULES_BASELINE`).
3. **[`artifacts/reference/drift_reference_baseline.json`](../../artifacts/reference/drift_reference_baseline.json):** (`plpt58-drift-ref-v1.0.0`, `SYNTHETIC_BASELINE_PENDING_REAL_G0`) đặt `reference_missingness_pct = 0,0%` cho 8 cột giám sát OPS-06; ngưỡng cảnh báo tăng tỷ lệ thiếu `+10,0 pp`, `min_score_coverage_pct = 90,0%`, `mature_horizon_days = 60`, `auto_retrain_allowed = false`.

---

### 2.2. Bộ 6 Bảng Thống kê Độ phủ Dữ liệu `DAT 08` (Trích xuất chính xác từ CSV & SQLite `SYNTHETIC_ONLY`)

#### Bảng 2.1 — Đối soát tổng quan & phân tách cohort (`SYNTHETIC_ONLY`)

| Cohort | Khoảng thời gian `t0_time` (UTC+7) | Raw CSV | Quarantine | Hợp lệ (`raw_enquiries`) | Tỷ trọng hợp lệ | Gộp trùng (`merge_audit_log`) | Clean (`clean_enquiries`) | Tỷ trọng Clean | Hợp lệ: `POS` / `NEG` / `Unknown` | Độ phủ chín (Hợp lệ) | Tỷ lệ `POS` chín (Hợp lệ) | Clean: `POS` / `NEG` / `Unknown` | Độ phủ chín (Clean) | Tỷ lệ `POS` chín (Clean) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: |
| `TRAINING_CANDIDATE` | `2025-01-01` – `2025-05-31` | 1.000 | 0 | 1.000 | 80,00% | 36 | 964 | 79,54% | 150 / 850 / 0 | 100,00% | 15,00% | 142 / 822 / 0 | 100,00% | 14,73% |
| `SEALED_LATER_TEST` | `2025-09-01` – `2026-01-28` | 200 | 0 | 200 | 16,00% | 2 | 198 | 16,34% | 50 / 150 / 0 | 100,00% | 25,00% | 50 / 148 / 0 | 100,00% | 25,25% |
| `OPEN_24H` | `2026-11-27` (`01:08`–`23:08`) | 50 | 0 | 50 | 4,00% | 0 | 50 | 4,13% | 0 / 0 / 50 | 0,00% | N/A | 0 / 0 / 50 | 0,00% | N/A |
| `QUARANTINE_TEST` (`ERR-0001..0010`) | Thiếu / sai định dạng `t0_time` | 10 | 10 | 0 | 0,00% | 0 | 0 | 0,00% | — *(CSV gốc: 0 / 0 / 10)* | — | — | — | — | — |
| **Tổng cộng** | — | **1.260** | **10** | **1.250** | **100,00%** | **38** | **1.212** | **100,00%\*** | **200 / 1.000 / 50** | **96,00%** | **16,67%** | **192 / 970 / 50** | **95,87%** | **16,52%** |

> *Ghi chú kiểm soát toán học:* `1.260 - 10 (Quarantine: 5 thiếu t0_time ERR-0001..0005, 5 sai định dạng ERR-0006..0010) = 1.250 hợp lệ`; `1.250 - 38 (gộp trùng: 36 TRAINING_CANDIDATE [8 POS, 28 NEG] + 2 SEALED_LATER_TEST [0 POS, 2 NEG]) = 1.212 clean`. Số `account_key` duy nhất: `652` (CSV raw) / `642` (hợp lệ & clean). Có `39` cặp xung đột chưa tự gộp nằm tại `steward_review_queue` chờ `DATA_STEWARD` (`33` xung đột `is_urgent_replacement`, `6` xung đột `spec_completeness` Full vs Minimal). Trong `38` dòng bị gộp có `5` dòng `POSITIVE` gộp vào bản ghi gốc có nhãn `NEGATIVE` trên `raw_outcomes` (cần quy tắc kế thừa/đồng bộ nhãn sau gộp trên dữ liệu CRM thật). `\*` Tổng 3 tỷ trọng Clean làm tròn 2 chữ số là `79,54% + 16,34% + 4,13% = 100,01%` do làm tròn (tổng chính xác = `100,00%`).

#### Bảng 2.2 — Tỷ lệ thiếu dữ liệu (`missingness %`) theo cột & đối chiếu `drift_reference_baseline.json`

| Cột dữ liệu | Nhóm cột | Thiếu trên 1.250 hợp lệ | `missingness %` (1.250) | Thiếu trên 1.212 Clean | `missingness %` (1.212) | Mốc `drift_reference_baseline.json` | Chênh lệch (`pp`) | Ghi chú chất lượng / OPS-06 |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `product_family` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt (`< +10 pp`) |
| `spec_completeness` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Không null, nhưng **`Minimal` chiếm `375/1.250` (`30,00%`) và `364/1.212` (`30,03%`)** -> `score_coverage_pct = 70,00%` (hợp lệ) / **`69,97%`** (clean), **dưới ngưỡng `90,0%`** (`LOW_COVERAGE`) |
| `is_urgent_replacement` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt (`Normal`: 667/650; `Urgent`: 583/562) |
| `contract_due_date` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt (100% đúng định dạng ISO ngày) |
| `industry_at_t0` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt |
| `enquiry_channel_at_t0` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt |
| `region_at_t0` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt |
| `estimated_value_band_at_t0` | Giám sát OPS-06 | 0 | 0,00% | 0 | 0,00% | 0,00% | 0,00 | Đạt |
| `account_age_days_at_t0` | Đặc trưng pre-`t0` | 0 | 0,00% | 0 | 0,00% | *Chưa có trong mốc 8 cột* | N/A | Đề xuất bổ sung vào mốc thật sau G0 |
| `prior_purchase_count_at_t0` | Đặc trưng pre-`t0` | 0 | 0,00% | 0 | 0,00% | *Chưa có trong mốc 8 cột* | N/A | Đề xuất bổ sung vào mốc thật sau G0 |
| `source` | Metadata kênh nguồn | 0 | 0,00% | 0 | 0,00% | *Chưa có trong mốc 8 cột* | N/A | Theo dõi `source_mix_pct` trong OPS-06 |
| `feature_event_time` | Dấu thời gian pre-`t0` | 0 | 0,00% | 0 | 0,00% | *Chưa có trong mốc 8 cột* | N/A | `0` vi phạm `feature_event_time > t0_time` |
| `feature_available_at` | Dấu thời gian pre-`t0` | 0 | 0,00% | 0 | 0,00% | *Chưa có trong mốc 8 cột* | N/A | `0` vi phạm `feature_available_at > t0_time` |

> *Ghi chú các cột bổ trợ:* Trên CSV gốc 1.260 dòng, `t0_time` thiếu `5` (`0,40%`) và sai định dạng `5` (`0,40%`) -> đã cách ly toàn bộ vào Quarantine nên đạt `0,00%` trên 1.250/1.212; cột `project_ref_code` mở rộng trong SQLite hiện trống `100,00%` (chưa có trong CSV nguồn); 3 cột cấm `*_DO_NOT_USE` (`contact_phone_DO_NOT_USE`, `latest_quote_value_post_t0_DO_NOT_USE`, `latest_quote_available_at_DO_NOT_USE` — 2 cột hậu `t0` chỉ có giá trị ở đúng `200` dòng `POSITIVE`) đã bị tước bỏ 100% trước khi nạp DB (`SEC 02`, `SEC 05`).

#### Bảng 2.3A — Cơ cấu theo `source` (nguồn tạo hồ sơ)

| `source` | Hợp lệ (1.250): Số dòng | Tỷ trọng (1.250) | `POS` / `NEG` / `Unk` (1.250) | `positive_rate_mature` (1.250) | Clean (1.212): Số dòng | Tỷ trọng (1.212) | `POS` / `NEG` / `Unk` (1.212) | `positive_rate_mature` (1.212) |
| :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: |
| `Referral` | 329 | 26,32% | 56 / 261 / 12 | 17,67% | 314 | 25,91% | 55 / 247 / 12 | 18,21% |
| `Trade Fair` | 318 | 25,44% | 48 / 260 / 10 | 15,58% | 315 | 25,99% | 48 / 257 / 10 | 15,74% |
| `Website` | 310 | 24,80% | 52 / 241 / 17 | 17,75% | 301 | 24,83% | 47 / 237 / 17 | 16,55% |
| `Direct Sales` | 293 | 23,44% | 44 / 238 / 11 | 15,60% | 282 | 23,27% | 42 / 229 / 11 | 15,50% |
| **Tổng cộng** | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |

#### Bảng 2.3B — Cơ cấu theo `enquiry_channel_at_t0` (kênh tiếp nhận tại `t0`)

| `enquiry_channel_at_t0` | Hợp lệ (1.250): Số dòng | Tỷ trọng (1.250) | `POS` / `NEG` / `Unk` (1.250) | `positive_rate_mature` (1.250) | Clean (1.212): Số dòng | Tỷ trọng (1.212) | `POS` / `NEG` / `Unk` (1.212) | `positive_rate_mature` (1.212) |
| :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: |
| `Website` | 270 | 21,60% | 57 / 202 / 11 | 22,01% | 264 | 21,78% | 55 / 198 / 11 | 21,74% |
| `Email` | 251 | 20,08% | 54 / 190 / 7 | 22,13% | 242 | 19,97% | 52 / 183 / 7 | 22,13% |
| `Trade Fair` | 249 | 19,92% | 36 / 204 / 9 | 15,00% | 239 | 19,72% | 34 / 196 / 9 | 14,78% |
| `Referral` | 240 | 19,20% | 27 / 196 / 17 | 12,11% | 235 | 19,39% | 26 / 192 / 17 | 11,93% |
| `Phone` | 240 | 19,20% | 26 / 208 / 6 | 11,11% | 232 | 19,14% | 25 / 201 / 6 | 11,06% |
| **Tổng cộng** | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |

> *Ghi chú sai lệch kênh (`DAT 08`):* `source` và `enquiry_channel_at_t0` chỉ trùng giá trị ở `197/1.250` (`15,76%`) và `191/1.212` (`15,76%`). Trên `enquiry_channel_at_t0`, chênh lệch tỷ lệ `POSITIVE` chín lên tới **`11,02 pp`** (hợp lệ) / **`11,07 pp`** (clean) giữa `Email` (`22,13%`) & `Website` (`21,74%` clean) với `Phone` (`11,06%` clean) & `Referral` (`11,93%` clean) — phản ánh sai lệch tạo mẫu trong `scripts/dev/generate_synthetic_data.py` (`40` bản ghi `SN-0001..0040` cài sẵn cho kiểm thử gộp trùng đều gán `POSITIVE` và chỉ nhận kênh `Website`/`Email`).

#### Bảng 2.4 — Cơ cấu theo dòng sản phẩm (`product_family`)

| `product_family` | Hợp lệ (1.250): Số dòng | Tỷ trọng (1.250) | `POS` / `NEG` / `Unk` (1.250) | `positive_rate_mature` (1.250) | Clean (1.212): Số dòng | Tỷ trọng (1.212) | `POS` / `NEG` / `Unk` (1.212) | `positive_rate_mature` (1.212) |
| :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: |
| `Drive_BienTan` | 418 | 33,44% | 73 / 331 / 14 | 18,07% | 408 | 33,66% | 70 / 324 / 14 | 17,77% |
| `Motor_DongCo` | 417 | 33,36% | 62 / 336 / 19 | 15,58% | 403 | 33,25% | 60 / 324 / 19 | 15,62% |
| `Transmission_HopSo` | 415 | 33,20% | 65 / 333 / 17 | 16,33% | 401 | 33,09% | 62 / 322 / 17 | 16,15% |
| **Tổng cộng** | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |

#### Bảng 2.5 — Phân tách Tài khoản mới (`prior_purchase_count_at_t0 == 0`) vs. Tài khoản cũ (`prior_purchase_count_at_t0 > 0`) & đối chiếu Gate G1

| Phân khúc tài khoản | Hợp lệ (1.250): Hồ sơ | `account_key` duy nhất (1.250) | Tỷ trọng (1.250) | `POS` / `NEG` / `Unk` (1.250) | `positive_rate_mature` (1.250) | Clean (1.212): Hồ sơ | `account_key` duy nhất (1.212) | Tỷ trọng (1.212) | `POS` / `NEG` / `Unk` (1.212) | `positive_rate_mature` (1.212) | Gate G1 `segment_breakdown` (`Precision@K` Rules / ML) |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: |
| Tài khoản mới (`prior == 0`) | 235 | 206 | 18,80% | 36 / 184 / 15 | 16,36% | 227 | 202 | 18,73% | 35 / 177 / 15 | 16,51% | `0,0000` / `0,0000` |
| Tài khoản cũ (`prior > 0`) | 1.015 | 578 | 81,20% | 164 / 816 / 35 | 16,73% | 985 | 575 | 81,27% | 157 / 793 / 35 | 16,53% | `0,0000` / `0,0000` |
| **Tổng cộng** | **1.250** | **642\*** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **642\*** | **100,00%** | **192 / 970 / 50** | **16,52%** | **FALLBACK `RULES_BASELINE`** |

> *Chi tiết theo cohort (Clean 1.212 / Hợp lệ 1.250):*
> - `TRAINING_CANDIDATE`: Mới `177` (`24 POS / 153 NEG`, `13,56%`) [Hợp lệ `185`: `25/160`, `13,51%`] | Cũ `787` (`118 POS / 669 NEG`, `14,99%`) [Hợp lệ `815`: `125/690`, `15,34%`].
> - `SEALED_LATER_TEST`: Mới `35` (`11 POS / 24 NEG`, `31,43%` — **cỡ mẫu rất nhỏ, `< 40 POS`**) [Hợp lệ `35`: giống hệt] | Cũ `163` (`39 POS / 124 NEG`, `23,93%`) [Hợp lệ `165`: `39/126`, `23,64%`].
> - `OPEN_24H`: Mới `15` (`15 Unknown`) | Cũ `35` (`35 Unknown`) — đây chính là 50 hồ sơ nằm sau `training_cutoff_t0 = 2026-08-31` trong [`gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json) khiến `Precision@K` cả 2 phân khúc đều bằng `0,0`.
> - `\*` Có `142` `account_key` (trên 1.250) và `135` `account_key` (trên 1.212) xuất hiện ở cả hai trạng thái `prior == 0` và `prior > 0` (`206 + 578 - 142 = 642`; `202 + 575 - 135 = 642`) do dữ liệu giả lập sinh ngẫu nhiên theo dòng; trên dữ liệu CRM thật bắt buộc kiểm tra tính đơn điệu không giảm của `prior_purchase_count_at_t0` theo thời gian `t0`.

#### Bảng 2.6 — Phân tích phân khúc phục vụ `SEC 05` & `DAT 08` (`region_at_t0`, `estimated_value_band_at_t0`, `industry_at_t0`)

| Chiều phân khúc | Giá trị phân khúc | Hợp lệ (1.250): Số dòng | Tỷ trọng (1.250) | `POS` / `NEG` / `Unk` (1.250) | `positive_rate_mature` (1.250) | Clean (1.212): Số dòng | Tỷ trọng (1.212) | `POS` / `NEG` / `Unk` (1.212) | `positive_rate_mature` (1.212) |
| :--- | :--- | ---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: |
| **`region_at_t0`** | `North` | 424 | 33,92% | 68 / 336 / 20 | 16,83% | 408 | 33,66% | 66 / 322 / 20 | 17,01% |
| *(Biên độ: 0,59 pp hợp lệ / 2,15 pp clean)* | `Central` | 414 | 33,12% | 65 / 334 / 15 | 16,29% | 403 | 33,25% | 59 / 329 / 15 | 15,21% |
| | `South` | 412 | 32,96% | 67 / 330 / 15 | 16,88% | 401 | 33,09% | 67 / 319 / 15 | 17,36% |
| **Tổng `region_at_t0`** | — | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |
| **`estimated_value_band_at_t0`** | `Under_50M` | 345 | 27,60% | 57 / 272 / 16 | 17,33% | 337 | 27,81% | 57 / 264 / 16 | 17,76% |
| *(Biên độ: 1,45 pp hợp lệ / 2,32 pp clean)* | `50M_200M` | 308 | 24,64% | 48 / 247 / 13 | 16,27% | 302 | 24,92% | 46 / 243 / 13 | 15,92% |
| | `200M_500M` | 290 | 23,20% | 48 / 232 / 10 | 17,14% | 277 | 22,85% | 45 / 222 / 10 | 16,85% |
| | `Over_500M` | 307 | 24,56% | 47 / 249 / 11 | 15,88% | 296 | 24,42% | 44 / 241 / 11 | 15,44% |
| **Tổng `estimated_value_band_at_t0`** | — | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |
| **`industry_at_t0`** | `Food Processing` | 267 | 21,36% | 47 / 209 / 11 | 18,36% | 260 | 21,45% | 45 / 204 / 11 | 18,07% |
| *(Biên độ: 5,45 pp hợp lệ / 4,96 pp clean)* | `Manufacturing` | 261 | 20,88% | 34 / 217 / 10 | 13,55% | 254 | 20,96% | 33 / 211 / 10 | 13,52% |
| | `Logistics` | 255 | 20,40% | 41 / 207 / 7 | 16,53% | 250 | 20,63% | 39 / 204 / 7 | 16,05% |
| | `Construction` | 234 | 18,72% | 36 / 188 / 10 | 16,07% | 225 | 18,56% | 36 / 179 / 10 | 16,74% |
| | `Packaging` | 233 | 18,64% | 42 / 179 / 12 | 19,00% | 223 | 18,40% | 39 / 172 / 12 | 18,48% |
| **Tổng `industry_at_t0`** | — | **1.250** | **100,00%** | **200 / 1.000 / 50** | **16,67%** | **1.212** | **100,00%** | **192 / 970 / 50** | **16,52%** |

> *Hàm ý `SEC 05` & `DAT 08` trên tập kiểm thử hiện hành:* Phân bố theo `region_at_t0` và `estimated_value_band_at_t0` đồng đều (biên độ chênh `<= 2,32 pp` trên clean), trong khi `industry_at_t0` có biên độ `4,96 pp` clean (`Manufacturing` `13,52%` thấp nhất vs `Packaging` `18,48%` cao nhất) và **4/5 ngành trên tập clean (`Manufacturing` 33, `Construction` 36, `Logistics` 39, `Packaging` 39) có số `POSITIVE` dưới ngưỡng 40**. Kết hợp với tỷ lệ `spec_completeness = Minimal` chiếm `30,03%` (khiến độ bao phủ chấm điểm chỉ đạt `69,97% < 90%`) và chênh lệch `11,07 pp` theo kênh `enquiry_channel_at_t0`, các chỉ báo này minh họa rõ tại sao mọi quyết định mở ML phải chạy lại toàn bộ 6 bảng `DAT 08` trên dữ liệu CRM thật của SongNhat.

---

### 2.3. Công bố Bắt buộc về Sai lệch Chọn mẫu Lịch sử (*Historical Selection / Attention Bias*) & Quy định Hạn chế Phân khúc (`DAT 08`, `SEC 05`, `MOD 04`)

1. **Bản chất của sai lệch chọn mẫu / phân bổ sự chú ý lịch sử (*Historical Selection & Attention Bias*):**
   * Trong vận hành CRM thực tế trước khi triển khai hệ thống, nhân viên Sales không dành sự chú ý đồng đều hay ngẫu nhiên cho mọi hồ sơ hỏi mua hàng. Những hồ sơ đến từ khách hàng quen thuộc (`prior_purchase_count_at_t0 > 0`), kênh quen xử lý (`Direct Sales`/`Email`), khu vực gần hoặc quy mô giá trị dễ nhìn thường được gọi lại sớm và theo sát nhiều hơn, từ đó có xác suất thu thập đủ 3 bằng chứng Rubric cao hơn. Ngược lại, các tài khoản mới (`prior == 0`), kênh mới hoặc yêu cầu có thông số ban đầu chưa đầy đủ thường ít được gọi lại hơn và dễ rơi vào `NEGATIVE` hoặc `Unknown` sau 60 ngày.
2. **Ranh giới diễn giải mô hình (*Observed Qualification Patterns* != *Latent Demand* / *Causal Effect*):**
   * Mọi mô hình xếp hạng (kể cả Logistic Regression hay Decision Tree sau khi qua Gate G1) chỉ học và ước lượng **mẫu thẩm định quan sát được trong lịch sử (*observed qualification patterns*)** dưới chính sách phân bổ sự chú ý trước đây của đội Sales.
   * Điểm số và thứ hạng **tuyệt đối không** đại diện cho **nhu cầu tiềm ẩn thực sự của khách hàng (*latent demand*)** và **không** chứng minh **tác động nhân quả của cuộc gọi hay thao tác chăm sóc (*causal effect of sales outreach*)**.
3. **Biện pháp kiểm soát & Quy định Bắt buộc đưa về `RULES_BASELINE`:**
   * **Khám phá ngẫu nhiên 10% (`USR 02` — RFP Trang 7):** Dành cố định **10%** suất tùy chọn trong `K` (với cơ chế cộng dồn phần lẻ `carry_in_tenths` trong [`src/services/queue_service.py`](../../src/services/queue_service.py)) cho các hồ sơ hợp lệ xếp hạng thấp hơn để liên tục thu thập quan sát ít thiên lệch hơn.
   * **Không phạt khách hàng mới (`MOD 04` / `Annex B`):** Cấm suy diễn `prior_purchase_count_at_t0 == 0` hoặc `NULL` là nhu cầu thấp (`account_history_status = NO_PRIOR_ENQUIRY_OBSERVED` trong [`src/features/pre_t0_store.py`](../../src/features/pre_t0_store.py)); bắt buộc báo cáo riêng `new_accounts` vs `returning_accounts` tại Gate G1.
   * **Quy định bắt buộc hạn chế / fallback `RULES_BASELINE` (`DAT 08` / `SEC 05`):** Bất kỳ phân khúc nào (theo dòng sản phẩm, tài khoản mới/cũ, khu vực, dải giá trị, ngành nghề hoặc kênh nguồn) có **cỡ mẫu không đủ** (ví dụ `< 40 POSITIVE` trên tập đánh giá), **thiếu nhãn tập trung** (*concentrated missing/unverified outcomes*, độ phủ `< 90%`), hoặc **tỷ lệ thiếu dữ liệu tăng `>= 10 pp`** đều **bắt buộc bị loại khỏi phạm vi phát hành ML và giữ/đưa về `RULES_BASELINE`** cho đến khi dữ liệu thật được củng cố và `Model Reviewer` phê duyệt lại; đồng thời **không đưa ra các tuyên bố công bằng thiếu căn cứ (*avoid unsupported fairness claims*)** ngoài các chỉ số tỷ lệ thiếu dữ liệu, độ bao phủ và tỷ lệ đạt chuẩn (`yield` / `positive_rate_mature`) quan sát được trên từng phân khúc.

---

## Phần 3 — Giả định Nút thắt Công suất & Quy trình Xác minh Cổng G0 (`RFP Mục 2, 14, Annex A Figure 2`)

### 3.1. Phân tách Rạch ròi Giả định Tham chiếu Đấu thầu vs. Bằng chứng CRM Thật Cần Đo đạc

| Thông số vận hành | Giả định tham chiếu đấu thầu (*Illustrative Bid Assumptions* — RFP Annex E) | Bản chất & Giới hạn | Bằng chứng CRM thật bắt buộc đo đạc trước Gate G0 / Mở rộng |
| :--- | :--- | :--- | :--- |
| **Lưu lượng yêu cầu mới** | `~500 hồ sơ / tháng` (`~25 hồ sơ / ngày làm việc`) | Chỉ là mốc minh họa để tính toán so sánh kinh tế 3 tuyến | Khối lượng enquiry hợp lệ thực tế 6–12 tháng gần nhất sau khi khử trùng lặp đa kênh `(account_key, product_family)`. |
| **Công suất xử lý hàng ngày `K`** | `K = 25 hồ sơ / ngày` cho 20 Sales (5 phiên đồng thời) | Tham số khởi tạo mặc định (`DAILY_CAPACITY_K=25`), chưa phải cam kết thực tế | Công suất thực tế thống nhất bằng văn bản cùng **`Sales Owner`** dựa trên số ngày làm việc thực tế và tỷ lệ `TIER_0`. |
| **Thời gian phân loại / hồ sơ** | Giảm từ **`6 phút` -> `3 phút`** (tiết kiệm `25 giờ/tháng`) | Kịch bản giả định để minh họa lợi ích công suất (`3,75 triệu VND/tháng`) | Đo thời gian chuẩn bị & phân loại hàng đợi thực tế (*baseline time study*) trước và trong Pilot 20 ngày làm việc (`PLPT-57`). |
| **Dữ liệu lịch sử `t0` & nhãn 60 ngày** | Tập kiểm thử `1.000` train / `200` test / `50` mở (`SYNTHETIC_ONLY`) | Chỉ dùng kiểm chứng kỹ thuật pipeline & 40 Control Fixtures | Trích xuất CRM thật được `Data Steward` & `Model Reviewer` kiểm toán: `>= 1.000` train (`>= 100 POS/100 NEG`) và `>= 200` test độc lập chín 60 ngày (`>= 40 POS/40 NEG`), 0 rò rỉ hậu `t0`. |

---

### 3.1b. Kiểm kê Nguồn & Quyền sử dụng Dữ liệu (*Data & rights inventory* — RFP Trang 4, `SEC 02`, `SEC 03`)

| Nguồn dữ liệu ứng viên | Dữ liệu cốt lõi được phép trích xuất | Chủ sở hữu dữ liệu (SongNhat) | Căn cứ quyền sử dụng hợp pháp & Giới hạn bắt buộc (`SEC 02`, `SEC 03`) |
| :--- | :--- | :--- | :--- |
| **`enquiries_snapshot.csv`** *(xuất hằng ngày từ CRM / tổng hợp đa kênh)* | Hồ sơ hỏi mua hàng B2B có cấu trúc tại mốc `t0_time` (`enquiry_id`, `account_key`, `t0_time`, `product_family`, `spec_completeness`, `is_urgent_replacement`, `contract_due_date` và các đặc trưng pre-`t0` đã phê duyệt). | `Sales Owner` & `Data Steward` | **`Data Controller` SongNhat** phê duyệt phạm vi trích xuất nội bộ bằng văn bản theo `SEC 03` (Luật `91/2025/QH15`); đã tước bỏ 100% PII và trường văn bản tự do (*free-text*) theo tường lửa `SEC 02`. |
| **`outcome_events.csv`** *(xuất kết quả thẩm định 60 ngày)* | Bằng chứng 3 điều kiện Rubric (`business_need_confirmed`, `product_fit_confirmed`, `agreed_next_step_confirmed`), ngày xác nhận kết quả và trạng thái 3 giá trị (`POSITIVE` / `NEGATIVE` / `Unknown`) có phiên bản. | `Sales Owner` & `Data Steward` | **`Data Controller` SongNhat** phê duyệt phục vụ đối soát kết quả thẩm định nội bộ và đánh giá ngoại tuyến (`SEC 03`); cấm tái sử dụng ngoài mục đích hỗ trợ xếp hạng ưu tiên B2B. |
| **Nhật ký CRM & kênh tiếp nhận nội bộ (`CRM / Email / Web / Zalo / Direct Sales`)** | Dấu thời gian tiếp nhận gốc `t0_time`, nhật ký thay đổi trạng thái/đặc trưng theo thời gian, bằng chứng kiểm toán Rubric 3 điều kiện và trạng thái quyền liên hệ hợp pháp nguồn chuẩn. | `Sales Owner`, `Data Steward` & `Privacy & Security Owners` | Chỉ trích xuất các trường B2B nội bộ nằm trong phạm vi `Data Controller` SongNhat phê duyệt theo `SEC 03`; **tuyệt đối không sử dụng nguồn dữ liệu bên ngoài, không thu thập/cào web công khai và không mua hồ sơ cá nhân (*no purchased personal profiles / external data brokers*)**. |

> [!IMPORTANT]
> **Nguyên tắc bắt buộc về tái tạo lịch sử (`RFP Trang 4`):** **Giá trị CRM hiện tại không thể dùng để suy ngược lịch sử tại mốc `t0` (*Current CRM values cannot reconstruct history*).** Nếu CRM của SongNhat chỉ lưu giá trị ghi đè mới nhất mà không lưu lịch sử trạng thái/đặc trưng đúng thời điểm `t0` (ví dụ `industry_at_t0`, `region_at_t0`, `estimated_value_band_at_t0`, `prior_purchase_count_at_t0`, `spec_completeness`), thì dữ liệu lịch sử không đủ điều kiện huấn luyện mô hình và **bắt buộc đi theo Nhánh 2** (triển khai `RULES_BASELINE` kết hợp thu thập snapshot tiến tới từ ngày vận hành).

---

### 3.2. Checklist Xác minh Nút thắt Thực tế tại Cổng Gate G0

| STT | Hạng mục xác minh tại Gate G0 | Phương pháp đo đạc trên CRM / Vận hành thật của SongNhat | Ngưỡng xác nhận | Chủ trì xác minh |
| :-: | :--- | :--- | :--- | :--- |
| **G0-01** | **Lượng enquiry thực tế sau khử trùng lặp** | Trích xuất lịch sử 6–12 tháng gần nhất từ các kênh (Email, Web, Zalo, Phone, Direct Sales) và chạy `csv_validator.py` + `deduplicator.py`. | Khối lượng đủ lớn vượt khả năng đọc-duyệt thủ công nhanh của đội Sales trong khung sáng `08:00–10:00`. | `Data Steward` & `Sales Owner` |
| **G0-02** | **Tồn đọng chưa rà soát `> 2 ngày làm việc (2BD)`** | Đo số lượng và tỷ lệ yêu cầu hợp lệ chờ quá `2BD` (theo lịch lễ VN `vn_holidays.py`) chưa có thao tác thẩm định đầu tiên. | Tồn tại tồn đọng lặp lại `> 2BD` gây chậm phản hồi khách hàng. | `Sales Owner` |
| **G0-03** | **Thời gian gom & phân loại hàng đợi thủ công** | Bấm giờ / nhật ký công việc trong 5–10 ngày làm việc của mẫu nhân viên Sales & Supervisor cho việc lọc trùng, tìm đơn gấp, sắp thứ tự gọi. | Công sức chuẩn bị/phân loại thủ công đủ lớn để mục tiêu giảm `>= 20%` mang lại giá trị vận hành thực tế. | `Sales Owner` & `Delivery Lead` |
| **G0-04** | **SLA phản hồi hiện hành & Tỷ lệ trễ hạn hợp đồng** | Đối chiếu thời gian phản hồi thực tế với cam kết `contract_due_date` và ca thay thế khẩn cấp (`is_urgent_replacement`). | Có rủi ro hoặc phát sinh trễ SLA / sót ca khẩn cấp do lẫn trong hàng đợi thủ công. | `Sales Owner` |
| **G0-05** | **Khả năng tái tạo `t0_time` & độ chín nhãn 60 ngày** | Chạy kiểm toán `scripts/audit/us_03_check.py` và lập lại 6 bảng `DAT 08` trên trích xuất CRM thật; kiểm tra khả năng lưu lịch sử đặc trưng đúng mốc `t0` (không suy ngược từ giá trị CRM hiện tại). | Tái tạo được `t0_time` & đặc trưng pre-`t0` không rò rỉ hậu `t0` **VÀ** đủ `>= 1.000/200` mẫu chín 60 ngày (độ phủ `>= 90%`) nếu xét mở nhánh ML. | `Data Steward` & `Model Reviewer` |
| **G0-06** | **Kiểm toán mẫu nhãn lịch sử (*Label sample audit* — RFP Trang 5, 8, 14)** | Chọn mẫu đại diện hồ sơ lịch sử để **`Data Steward`** và **`Sales Owner`** cùng đối soát trực tiếp bằng chứng 3 điều kiện Rubric (`business_need_confirmed`, `product_fit_confirmed`, `agreed_next_step_confirmed`) trên nhật ký CRM/Email/báo giá. | Nhãn lịch sử khớp bằng chứng thực tế của 3 điều kiện Rubric; **giữ nguyên toàn bộ các ca `Unknown` trong báo cáo** (tuyệt đối **cấm loại bỏ** khỏi mẫu số hay **ép thành `NEGATIVE`**). | `Data Steward` & `Sales Owner` |

---

### 3.3. Ma trận 3 Nhánh Quyết định Cổng Gate G0 (`RFP Mục 14` & `Annex A Figure 2`)

| Nhánh Quyết định Gate G0 | Điều kiện kích hoạt dựa trên Checklist G0-01..G0-06 | Hành động triển khai tương ứng | Tác động Ngân sách & Phạm vi |
| :--- | :--- | :--- | :--- |
| **Nhánh 1 — Dừng dự án (*Stop / Do Not Proceed*)** | **Không có nút thắt công suất thật** (Sales xử lý hết enquiry trong ngày, không tồn đọng `> 2BD`, thời gian phân loại thấp, không sót ca khẩn/SLA — không đạt G0-01..G0-04). | **Dừng ngay sau DEL 01 / Gate G0.** Bàn giao báo cáo Discovery & bài học chuẩn hóa CRM; không mở Sprint 2–5. | Chỉ thanh toán phần Discovery theo đơn đặt hàng riêng có trần chi phí (`DEL 01 / G0`); tránh toàn bộ chi phí đầu tư triển khai & định phí không cần thiết. |
| **Nhánh 2 — Chỉ triển khai Rules Baseline + Thu thập Snapshot tiến tới (*Rules-Only + Prospective Collection*)** | **Có nút thắt công suất thật** (đạt G0-01..G0-04), **NHƯNG dữ liệu lịch sử chưa đủ chuẩn** (không đạt G0-05 hoặc G0-06: không tái tạo được `t0_time`/đặc trưng đúng mốc `t0` vì giá trị CRM hiện tại không thể suy ngược lịch sử, không đạt kiểm toán mẫu nhãn lịch sử, thiếu bằng chứng Rubric 3 điều kiện, thiếu nhãn chín 60 ngày hoặc `< 1.000/200` mẫu). | Triển khai tuyến **Rules Baseline** (khử trùng lặp, `TIER_0`, công suất `K`, cảnh báo quá hạn 2BD, RBAC 5 vai trò, khóa 24h) **đồng thời bật thu thập snapshot tiến tới (`t0_time` & nhãn 60 ngày)** để tích lũy dữ liệu sạch cho chu kỳ sau. | Áp dụng khung chi phí tuyến **Rules thuần túy** (`39tr` đầu tư / `1,6tr/tháng` tham chiếu Annex E); **chưa** chi phần tăng thêm `+102tr` của ML. |
| **Nhánh 3 — Triển khai Rules-First + Nhánh ML có Điều kiện (*Rules-First + Conditional ML Track*)** | **Đạt đồng thời cả 2 điều kiện:** xác nhận **có nút thắt công suất thật** (G0-01..G0-04) **VÀ** dữ liệu lịch sử CRM thật đạt chuẩn `t0` + nhãn chín 60 ngày + vượt qua kiểm toán mẫu nhãn lịch sử với các ca `Unknown` được giữ nguyên trong báo cáo (G0-05 & G0-06). | Đưa **Rules Baseline** làm đường ray phục vụ mặc định, đồng thời huấn luyện & kiểm định ứng viên ML ngoại tuyến qua **Gate G1** (`40/40 CF`, `Precision@K >= 1.20x`, 95% CI > 0, `Model Reviewer` ký). Nếu không đạt G1, tự động khóa **`FALLBACK_RULES_BASELINE`**. | Giải ngân theo từng cổng G0–G4; chỉ cân nhắc bật phục vụ `PREDICTIVE_ML` khi vượt qua G1 và kinh tế đạt ngưỡng Phần 4. |

---

## Phần 4 — Đối chiếu 3 Tuyến Chi phí, Hoàn vốn & Điều khoản Thương mại (`RFP Annex E`, `Mục 12 DEL 05/06`, `Mục 14`, `Annex G`)

### 4.1. Bảng Đối chiếu 3 Tuyến Giải pháp (Dựa trên Kịch bản Tham chiếu Annex E RFP — Đơn vị: triệu VND, chưa VAT)

| Hạng mục so sánh | Tuyến 1: **Rules Baseline thuần túy** *(Bắt buộc nền tảng)* | Tuyến 2: **Cấu hình CRM sẵn có** *(Configured CRM: MISA Agentwork / Dynamics 365 / HubSpot)* | Tuyến 3: **Predictive ML tùy biến** *(Mở rộng trên nền Rules)* |
| :--- | :--- | :--- | :--- |
| **Đầu tư ban đầu (*Upfront*)** | **`39 triệu VND`**<br>*(30tr nhà cung cấp + 6tr nội bộ SongNhat + 3tr chi phí 3 tháng chờ/đồng bộ)* | Phí thiết lập/cấu hình workflow & tích hợp ban đầu + phí bản quyền năm đầu cho 20 người dùng *(biến động mạnh theo gói Enterprise/AI add-on của từng hãng)* | **`141 triệu VND`**<br>*(tăng thêm **`+102 triệu VND`** so với tuyến Rules)* |
| **Định phí vận hành hằng tháng (*Recurring*)** | **`1,6 triệu VND / tháng`**<br>*(1,0tr hạ tầng VN + 0,6tr cho 4 giờ/tháng kiểm tra nội bộ)* | Phí license SaaS định kỳ theo user/tháng cho 20 tài khoản + phí add-on lưu trữ/AI + chi phí bảo trì cấu hình *(tăng theo số user & chu kỳ gia hạn)* | **`4,2 triệu VND / tháng`**<br>*(tăng thêm **`+2,6 triệu VND / tháng`** so với tuyến Rules)* |
| **Giá trị tiết kiệm thời gian công suất** *(500 đơn/tháng, 6->3 phút = 25h × 150k/h)* | **`3,75 triệu VND / tháng`**<br>-> Lợi ích công suất ròng: **`+2,15 triệu VND / tháng`** | Tương đương Rules nếu cấu hình được hàng đợi sạch (`<= 3,75tr/tháng`), nhưng dễ bị ăn mòn bởi phí bản quyền hằng tháng. | **`3,75 triệu VND / tháng`** *(không giả định tiết kiệm thêm thời gian so với Rules)*<br>-> **Lỗ ròng thuần công suất: `-0,45 triệu VND / tháng`** *(không bao giờ tự hoàn vốn bằng tiết kiệm thời gian)* |
| **Điểm hòa vốn / Ngưỡng khối lượng thuần công suất** | Hoàn vốn sau **`~21,1 tháng`** kể từ khởi động *(3 tháng triển khai + `39 / 2,15 = 18,14` tháng vận hành)* | Phụ thuộc giá license thực tế; rủi ro chi phí dài hạn vượt lợi ích nếu chỉ dùng cho 1 phân khúc nhỏ. | • Hòa vốn định phí vận hành (`4,2tr/tháng`): **`560 đơn / tháng`**<br>• Hoàn vốn **24 tháng** thuần công suất (`3 tháng` triển khai + `21 tháng` vận hành): **`~1.456 đơn / tháng`** |
| **Ngưỡng đóng góp thực hiện tăng thêm cho hoàn vốn 24 tháng** *(sau giá vốn, chiết khấu, trả hàng & chi phí tăng thêm)* | Không yêu cầu tăng thêm doanh thu để hoàn vốn theo giả định 500 đơn/tháng. | Cần cộng bù chi phí license định kỳ & chi phí chuyển đổi nếu rời bỏ CRM. | • Toàn dự án Predictive ML: **`>= 7,165 triệu VND / tháng`** *(`141 / 21 + 0,45 = 7,1643`)*<br>• Phần tăng thêm ML so với Rules: **`>= 7,458 triệu VND / tháng`** *(`102 / 21 + 2,6 = 7,4571`)* |
| **Độ nhạy thời gian hoàn vốn (phần tăng thêm ML so với Rules)** | Không áp dụng | Không áp dụng | • Kịch bản tích cực (**`8 triệu VND / tháng`** đóng góp tăng thêm): `3 + 102 / (8 - 2,6)` = **`~21,9 tháng`**<br>• Kịch bản thận trọng (**`4 triệu VND / tháng`** đóng góp tăng thêm): `3 + 102 / (4 - 2,6)` = **`~75,9 tháng`** *(> 6,3 năm — không hấp dẫn)* |
| **Mức độ đáp ứng Kiểm soát Kỹ thuật & Pháp lý RFP** | **Cao (100% kiểm soát):** khóa `t0`, khung 60 ngày, 10% exploration, 40/40 Control Fixtures, lưu trữ 100% tại VN, `0 VND` license lõi, Portable Exit 1 lệnh. | **Giới hạn lớn:** khó khóa cứng `t0_time` bất biến & chống rò rỉ hậu `t0`; khó tách nhãn 60 ngày 3 trạng thái khỏi CRM stage; không hỗ trợ sẵn 40 Control Fixtures & 10% exploration fractional carry; **rủi ro khóa nhà cung cấp (*vendor lock-in*)** khi rời bỏ & rủi ro lưu trữ cloud ngoài VN (`SEC 04`). | **Cao nếu vượt Gate G1:** giữ nguyên toàn bộ chốt an toàn của Rules + thêm tín hiệu xếp hạng bảng minh bạch (LogReg/Decision Tree) và fallback tự động về `RULES_BASELINE`. |

---

### 4.2. Các Tuyên bố Thương mại, TCO 3 Năm & Tiến độ Thanh toán Bắt buộc (`RFP Mục 12, 14, Annex E, Annex G`)

1. **Tuyên bố bắt buộc về Giá trị Công suất & Offline Lift:**
   * **Giá trị công suất != tiền mặt:** Mức tiết kiệm `25 giờ/tháng` (`3,75 triệu VND/tháng` quy đổi theo chi phí công) **không phải là dòng tiền mặt tiết kiệm thực tế** trừ khi SongNhat thực sự cắt giảm chi phí nhân sự/tăng ca hoặc tái phân bổ thời gian giải phóng vào hoạt động tạo đóng góp thương mại đo lường được.
   * **Offline Lift != Doanh thu / ROI:** Cải thiện `Precision@K` trên dữ liệu lịch sử ngoại tuyến chỉ phản ánh tương quan với mẫu thẩm định quá khứ (*historical qualification association*), **không** chứng minh doanh thu tăng thêm nhân quả (*causal sales uplift*) và không bảo đảm đạt ngưỡng `>= 7,458 triệu VND/tháng` trên thực tế.
2. **Báo giá tách dòng 6 khoản mục & Tổng TCO 3 năm (36 tháng) bằng VND kèm Thuế VAT (`DEL 05` / `Part 11`):**
   * Toàn bộ số liệu Annex E ở Bảng 4.1 là **mô hình số học tham chiếu đấu thầu (chưa bao gồm VAT)**, không phải báo giá hợp đồng cố định hay cam kết ROI. Bảng tách dòng chuẩn hóa 6 khoản mục bắt buộc (`Discovery có trần`, `Rules thuần túy`, `Chi phí tái tạo dữ liệu`, `Phần tăng thêm Predictive`, `Giờ công phía Purchaser`, `Tổng TCO 3 năm bằng VND trước & sau VAT`) đồng bộ trực tiếp với [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md):

| Khoản mục tách dòng (`DEL 05` / `Part 11` — khớp Annex E) | Tuyến 1: **Rules-Only** (VND) | Tuyến 2: **Configured CRM** (20 users, VND) | Tuyến 3: **Rules + Predictive ML** (VND) |
| :--- | ---: | :--- | ---: |
| **Gói Discovery có trần (`DEL 01 / Gate G0`)** | `12.000.000` | `12.000.000` | `12.000.000` |
| **Triển khai Rules / Cấu hình CRM ban đầu** | `18.000.000` | `40.000.000 – 100.000.000` | `18.000.000` |
| **Chi phí tái tạo & chuẩn hóa dữ liệu (`Data reconstruction`)** | `0` *(trong `30tr` Rules)* | Tùy phạm vi migration CRM | `24.000.000` *(tái tạo `t0` & nhãn 60d)* |
| **Chi phí phát triển & kiểm định Predictive ML tăng thêm** | `0` | N/A *(tùy add-on AI của hãng)* | `66.000.000` *(tổng nhà cung cấp `120tr`)* |
| **Quy đổi giờ công nội bộ phía Purchaser (`Owner hours`, 3 năm)** | `27.600.000` *(40h đầu + 4h/th)* | `>= 27.600.000` | `55.200.000` *(80h đầu + 8h/th)* |
| **Hạ tầng Cloud VN & vận hành ngoài (3th đầu + 36th vận hành)** | `39.000.000` *(`3tr + 36×1tr`)* | `180.000.000 – 1.080.000.000` | `117.000.000` *(`9tr + 36×3tr`, không GPU/LLM)* |
| **Tổng TCO 3 năm (Prelaunch + 36 tháng — chưa VAT)** | **`96.600.000`** | **`232.000.000 – 1.192.000.000+`** | **`292.200.000`** *(+`195,6tr` vs Rules)* |
| **Thuế VAT tham chiếu (`10%` trên dịch vụ/hạ tầng ngoài)** | `6.900.000` | `10%` theo hóa đơn hãng | `23.700.000` |
| **TỔNG TCO 3 NĂM (ĐÃ GỒM VAT THAM CHIẾU)** | **`103.500.000 VND`** | **`255.200.000 – 1.311.200.000+ VND`** | **`315.900.000 VND`** |

   * *Ghi chú thuế VAT & SLA:* Dịch vụ phần mềm có thể thuộc diện không chịu VAT theo Luật Thuế GTGT VN, còn dịch vụ hạ tầng/tư vấn chịu `10%` (hoặc `8%` theo Nghị quyết giảm VAT hiện hành tại thời điểm ký phụ lục); SLA sẵn sàng **99.5%** (`08:00–17:00` VN) và Checklist xóa `SEC 07` chi tiết tại [`del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md).
3. **Tiến độ Thanh toán Thương mại theo RFP Mục 12 (Trang 14):**
   * **Giai đoạn Discovery (`DEL 01 / Gate G0`):** Có thể tách thành **đơn đặt hàng riêng có trần chi phí (*separate capped work order*)**; nếu SongNhat chọn Nhánh 1 (*Dừng dự án*) tại Gate G0, hợp đồng kết thúc sạch sau khi nghiệm thu `DEL 01` mà không phát sinh cam kết triển khai tiếp theo.
   * **Phạm vi triển khai đã phê duyệt sau Gate G0 (`20% / 30% / 30% / 20%`):** Chia thành **4 mốc thanh toán** gắn liền với các mốc chấp thuận & bàn giao cụ thể:

| Mốc thanh toán | Tỷ lệ | Mốc chấp thuận / Bàn giao theo RFP Mục 12 (Trang 14) | Nguyên tắc nghiệm thu thanh toán |
| :---: | :---: | :--- | :--- |
| **Mốc 1** | **20%** | **Chấp thuận thiết kế (*Design acceptance*)** | Phê duyệt thiết kế chi tiết kiến trúc, từ điển dữ liệu/đặc trưng, luật hàng đợi `K` & kế hoạch kiểm soát cho phạm vi triển khai đã chốt sau G0. |
| **Mốc 2** | **30%** | **Bàn giao đánh giá ngoại tuyến (*Offline delivery / Gate G1*)** | Bàn giao Rules-First MVP (`DEL 02`), đạt 40/40 Control Fixtures, RBAC 5 vai trò và báo cáo đánh giá độc lập ngoại tuyến Gate G1 (dù kết quả mở ML hay khóa `RULES_BASELINE`). |
| **Mốc 3** | **30%** | **Bàn giao bằng chứng sử dụng có giám sát (*Supervised evidence delivery / Gate G3*)** | Hoàn tất kiểm duyệt Gate G2, thí điểm có giám sát tối thiểu 20 ngày làm việc (`DEL 03`), đạt SLA kỹ thuật (`p95 <= 3.0s`, batch `<= 15 phút`), giám sát drift & kế hoạch theo dõi nhãn chín 60 ngày. |
| **Mốc 4** | **20%** | **Bàn giao vận hành cuối (*Handover / Gate G4*)** | Hoàn tất diễn tập sao lưu 35 ngày / khôi phục `RTO <= 4h`, `RPO <= 24h` kèm replay chặn/xóa `SEC 07`, kiểm chứng thoát hệ thống trung lập UTF-8 và bàn giao trọn bộ `DEL 04`–`DEL 06`. |

> *Điều khoản tách bạch rủi ro mô hình:* Nghiệm thu cả 4 mốc triển khai gắn với **tiêu chí thiết kế, bàn giao kỹ thuật và bằng chứng kiểm soát vận hành**, **không** ép buộc mô hình ML phải thắng Rules ở Gate G1 (việc hệ thống tự động khóa `FALLBACK_RULES_BASELINE` khi dữ liệu thật không đủ tín hiệu là một kiểm soát thành công theo đúng RFP).

---

## Phần 5 — Bản đồ Khép kín Sprint 1 -> Sprint 5 (Xác nhận không cần sửa code Sprint 1)

Phụ lục này hoàn thiện các yêu cầu quản trị, thống kê `DAT 08` và đối chiếu kinh tế cho gói **DEL 01 / Gate G0** mà **không cần chỉnh sửa ngược mã nguồn lịch sử Sprint 1**, vì toàn bộ các chốt kỹ thuật được đặc tả tại Sprint 1 (`us_01`–`us_05`) đã được hiện thực hóa và kiểm thử tự động khép kín xuyên suốt Sprint 2–5:

| Hạng mục kỹ thuật / kiểm soát đặt ra từ Discovery (Sprint 1) | Sprint hoàn thiện | Mã nguồn & Tài liệu thực thi hiện hành | Bằng chứng kiểm thử / Artifact xác nhận |
| :--- | :---: | :--- | :--- |
| **Ngưỡng dữ liệu `1.000 / 200` chín 60 ngày & tách thời gian bất biến** | Sprint 1 & 3 | [`scripts/audit/us_03_check.py`](../../scripts/audit/us_03_check.py), [`src/evaluation/temporal_benchmark.py`](../../src/evaluation/temporal_benchmark.py), [`src/evaluation/gate_g1_decider.py`](../../src/evaluation/gate_g1_decider.py) | [`artifacts/gate_g1/sealed_cohort_locks.json`](../../artifacts/gate_g1/sealed_cohort_locks.json), [`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json), [`tests/ml_shadow/test_sprint3_ml_eval.py`](../../tests/ml_shadow/test_sprint3_ml_eval.py) |
| **Phân bổ công suất `K`, ưu tiên `TIER_0` & `10% exploration` (fractional carry)** | Sprint 2 & 3 | [`src/services/queue_service.py`](../../src/services/queue_service.py), [`src/rules/rules_engine.py`](../../src/rules/rules_engine.py), [`docs/specs/PO-Decisions-Daily-Lead-Workspace.md`](../specs/PO-Decisions-Daily-Lead-Workspace.md) | `CF-25`, `CF-26` trong [`control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json); [`tests/workspace_pilot/test_sprint3_workspace.py`](../../tests/workspace_pilot/test_sprint3_workspace.py) |
| **Cảnh báo quá hạn `2 ngày làm việc (2BD)` theo lịch lễ Việt Nam** | Sprint 3 | [`src/config/vn_holidays.py`](../../src/config/vn_holidays.py), [`src/services/queue_service.py`](../../src/services/queue_service.py) | `CF-27`, `CF-39` trong [`control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json); [`tests/workspace_pilot/test_sprint3_workspace.py`](../../tests/workspace_pilot/test_sprint3_workspace.py) |
| **Khóa dữ liệu cũ `> 24h` (`HOLD_STALE_DATA` & HTTP 423)** | Sprint 2 & 3 | [`src/services/queue_service.py`](../../src/services/queue_service.py), [`src/api/main.py`](../../src/api/main.py) | `CF-33` trong [`control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json); [`tests/core_pipeline/test_plpt17_blocking.py`](../../tests/core_pipeline/test_plpt17_blocking.py) |
| **Ứng phó sự cố (tách bạch 2 ngưỡng SLA & diễn tập `is_drill`):**<br>• **`SEC 08` (RFP Trang 9 — Sự cố dữ liệu / kiểm soát chấm điểm nghiêm trọng):** thông báo chính thức cho Purchaser trong **`<= 4 giờ trôi qua` (*elapsed hours*)** kể từ lúc nhận biết (kết hợp quy trình khoanh vùng & chốt nhật ký nội bộ trong Giờ 0–2).<br>• **Part 9 (RFP Trang 11 — Lỗi vận hành nghiêm trọng trong sản xuất):** xác nhận (*acknowledge*) trong **`<= 2 giờ làm việc` (*covered hours*)** và mục tiêu khoanh vùng (*containment*) trong **`<= 4 giờ làm việc`** trong khung hỗ trợ **`08:00–17:00` giờ Việt Nam** các ngày làm việc thỏa thuận. | Sprint 4 & 5 | [`src/security/incident_hold.py`](../../src/security/incident_hold.py), [`src/api/main.py`](../../src/api/main.py), [`docs/governance/vietnam_compliance_and_subprocessor_dossier.md`](../governance/vietnam_compliance_and_subprocessor_dossier.md) | [`artifacts/gate_g3/incident_drill_report.json`](../../artifacts/gate_g3/incident_drill_report.json), [`artifacts/gate_g3/incident_drill_report.md`](../../artifacts/gate_g3/incident_drill_report.md), [`tests/security_ops/test_plpt76_incident_and_audit.py`](../../tests/security_ops/test_plpt76_incident_and_audit.py) |
| **Lịch lưu giữ Annex C (`SEC 04` / `SEC 07`) & Công bố Nhà cung cấp/Subprocessors (`SEC 04`):** raw exports **30 ngày**, queue/audit logs **12 tháng**, **ảnh chụp quyết định hỏi hàng (*enquiry decision snapshots*) 24 tháng**, backup xoay vòng **35 ngày** (`SLA 99.5%`, `RTO 4h`, `RPO 24h`, replay chặn/xóa); danh sách đủ 9/9 hạng mục địa điểm xử lý/lưu trữ/hỗ trợ/sao lưu/subprocessors & điều kiện xuyên biên giới (`SEC 04`). *(Lưu ý bắt buộc: **các mốc Annex C là mốc vận hành đề xuất, không phải thời hạn luật định — proposed operational limits, not statutory retention periods**, phải trình Legal & Records Owners của SongNhat phê duyệt chính thức trước khi nạp dữ liệu thật)* | Sprint 5 | [`src/ops/backup_restore.py`](../../src/ops/backup_restore.py), [`docs/handover/operations_runbook.md`](../handover/operations_runbook.md), [`docs/governance/vietnam_compliance_and_subprocessor_dossier.md`](../governance/vietnam_compliance_and_subprocessor_dossier.md) *(Bảng Công bố `SEC 04` đủ 9/9 hạng mục)* | `CF-36` trong [`control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json); [`tests/security_ops/test_plpt75_backup_replay.py`](../../tests/security_ops/test_plpt75_backup_replay.py); [`tests/security_ops/test_sprint5_hardening.py`](../../tests/security_ops/test_sprint5_hardening.py); [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) (`sec_04_providers_and_subprocessors`) |
| **Kiểm soát `SEC 05` — Rà soát biến đại diện có nguy cơ loại trừ (*Feature review / exclusionary proxies* — RFP Trang 9):** rà soát 6 nhóm biến đại diện có nguy cơ loại trừ (`region_at_t0` địa lý, `estimated_value_band_at_t0` & `industry_at_t0` quy mô/ngành, kênh nguồn `source`/`enquiry_channel_at_t0`, dòng sản phẩm `product_family`, trạng thái tài khoản mới vs. cũ `prior_purchase_count_at_t0`), bảng lý giải đặc trưng (`feature_justification_table`: 13 đặc trưng pre-`t0` có căn cứ / 7 nhóm PII & rò rỉ bị loại), so sánh tỷ lệ thiếu dữ liệu, độ bao phủ và tỷ lệ đạt chuẩn (`yield` / `positive_rate_mature`) theo phân khúc, và **không tuyên bố công bằng thiếu căn cứ (*avoid unsupported fairness claims*)** | Sprint 1, 3–5 | Phần 2 (Bảng 2.3–2.6 & Mục 2.3) của phụ lục này; [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py), [`src/features/pre_t0_store.py`](../../src/features/pre_t0_store.py), [`src/monitoring/drift_monitor.py`](../../src/monitoring/drift_monitor.py), [`scripts/audit/generate_gate_g3_dossier.py`](../../scripts/audit/generate_gate_g3_dossier.py) | Bảng 2.3–2.6 (`SYNTHETIC_ONLY`), [`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json), [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) (`sec_05_exclusionary_proxy_review` tách biệt hoàn toàn khỏi `security_and_ops_controls_checklist`), [`tests/security_ops/test_sec05_proxy_review.py`](../../tests/security_ops/test_sec05_proxy_review.py), [`tests/security_ops/test_plpt78_gate_g3_g4_dossier.py`](../../tests/security_ops/test_plpt78_gate_g3_g4_dossier.py) |
| **Khung `DEL 05 / DEL 06` (TCO 3 năm, SLA 99.5%, Checklist xóa `SEC 07`) & Portable Exit** | Sprint 5 | [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md), [`docs/handover/portable_exit_guide.md`](../handover/portable_exit_guide.md), [`src/ops/portable_exit.py`](../../src/ops/portable_exit.py) | [`tests/security_ops/test_plpt77_handover_exit.py`](../../tests/security_ops/test_plpt77_handover_exit.py); [`tests/security_ops/test_plpt58_drift_and_ops.py`](../../tests/security_ops/test_plpt58_drift_and_ops.py) |
