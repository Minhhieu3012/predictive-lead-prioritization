# Hồ sơ Bằng chứng Thí điểm & Nghiệm thu Gate G3 / Gate G4 (`PLPT-81` / `DEL 03` / `Annex F`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Tệp bằng chứng JSON liên kết:** [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
* **Phạm vi dữ liệu hiện tại:** `SYNTHETIC` (phục vụ kiểm chứng kỹ thuật học thuật & sẵn sàng vận hành; **chưa** thay thế đánh giá hiệu quả doanh thu thực tế hoặc bằng chứng vận hành trên dữ liệu địa phương được phép của SongNhat theo `Part 8` & `Part 13`).

---

## 1. Phân tách rành mạch Gate G3 và Gate G4

| Cổng kiểm soát | Mục tiêu & Phạm vi nghiệm thu | Tiêu chí cốt lõi |
| :--- | :--- | :--- |
| **Gate G3 — Nghiệm thu Kỹ thuật & Thí điểm có Giám sát** | Chứng minh hệ thống vận hành ổn định, an toàn, đúng SLA kỹ thuật và sẵn sàng theo dõi nhãn chín 60 ngày trên dữ liệu địa phương được phép (`Part 8`, `Part 10`). | - `40/40` Control Fixtures đạt (`gate_g1_controls_status: PASSED`).<br>- Hiệu năng Workspace `p95 <= 3.0s` với 5 phiên đồng thời (`OPS 03`), phân trang đầy đủ cho cohort lớn.<br>- Batch scoring `<= 15 phút` cho tối đa `5.000` hồ sơ (`OPS 02`), chế độ phục vụ mặc định `RULES_BASELINE`, `auto_retrain_enabled = false` (`OPS 06`).<br>- **Tối thiểu 20 ngày làm việc vận hành Pilot có giám sát trên dữ liệu địa phương được phép của SongNhat** (mục tiêu giảm công sức `>= 20%`, không tệ hơn đúng hạn hợp đồng) & theo dõi drift / biến động mùa vụ-kênh hằng ngày (`OPS 06`). |
| **Gate G4 — Khôi phục, Thoát Hệ thống & Bàn giao Vận hành** | Chứng minh SongNhat có thể tự vận hành, khôi phục sau sự cố mà không tái xuất hiện dữ liệu bị chặn/xóa, và thoát hệ thống không khóa chặt nhà cung cấp (`SEC 07`, `OPS 07`, `OPS 08`). | - Mục tiêu sẵn sàng **99.5%** (`08:00–17:00` giờ VN), sao lưu WAL-safe xoay vòng **35 ngày**, diễn tập khôi phục thực tế đạt **`RTO <= 4 giờ`**, **`RPO <= 24 giờ`** (`POST /api/v1/ops/recovery-drill`).<br>- Khóa API phục vụ (`HTTP 503`) và **chạy lại toàn bộ `blocked_accounts` & `deletion_withdrawal_logs` trước khi mở khóa API** (`SEC 07` / `OPS 07`, hoàn thiện vận hành ở Sprint 5, `WP 06`, tuần 10–12).<br>- Xuất dữ liệu trung lập UTF-8 CSV/JSON kèm `export_manifest.json` và kiểm chứng 100% checksum bằng `verify_bundle_with_neutral_reader()` (`OPS 08`). |

---

## 2. Giải trình Minh bạch Dữ liệu Pilot `2/20` Ngày Demo vs. `20/20` Ngày Tự động (`Part 8`, `Part 10`, `Part 13`)

> [!IMPORTANT]
> **Phân định rạch ròi giữa Kiểm chứng Kỹ thuật (`TECHNICAL_PIPELINE_VERIFICATION_ONLY`) và Bằng chứng Nghiệm thu Gate G3 trên Dữ liệu Địa phương (`Part 8`, `Part 10`, `Part 13`):**
>
> 1. **Hiện trạng `2/20` ngày làm việc demo trong `data/songnhat.db`:** Dữ liệu mẫu trong `data/songnhat.db` (phản ánh trong `pilot_20bd_summary` của [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json): `observed_business_days = 2/20`, `min_20bd_met = false`, `baseline_on_time_rate = null / PENDING_REAL_PILOT_BASELINE`) **chỉ là dữ liệu minh họa kiểm chứng kỹ thuật cho pipeline lưu nhật ký vận hành**.
> 2. **Kịch bản đủ `20/20` ngày làm việc trong kiểm thử tự động (`tests/workspace_pilot/test_plpt57_pilot_and_perf.py`):** Test `test_plpt57_pilot_20_business_days_effort_telemetry` mô phỏng đủ `20/20` ngày làm việc (`min_20bd_met = true`, `effort_reduction_pct = 41.67% > 20%`, `due_date_non_inferior = true`) **chỉ nhằm kiểm chứng kỹ thuật cho pipeline nhật ký (`pilot_effort_logs`, `pilot_assignments`, `exposure_logs`) và độ chính xác của công thức tính toán công sức (`summarize_pilot_20bd()`)**.
> 3. **Điều kiện bắt buộc để nghiệm thu Gate G3 (`Part 8` & `Part 13`):** Theo **`Part 8`**, nghiệm thu vận hành thực tế tại Gate G3 **bắt buộc có tối thiểu `20` ngày làm việc vận hành có giám sát trên dữ liệu địa phương được phép của SongNhat** (kèm `baseline_on_time_rate` thật của SongNhat, sau đó tiếp tục theo dõi đủ 60 ngày nhãn chín theo `Part 10` và [`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md)). Theo quy định nghiêm ngặt của **`Part 13`**, **kiểm thử tự động, dữ liệu giả lập hay kịch bản demo tuyệt đối không thay thế được bằng chứng vận hành trên dữ liệu địa phương được phép của SongNhat**.

---

## 3. Rà soát Đặc trưng & Biến Đại diện Loại trừ (`SEC 05` — Part 7)

1. **Nguyên tắc chỉ dùng các đặc trưng có lý giải (*Feature Justification*):**
   - Toàn bộ đầu vào cho Rules Engine và ứng viên ML chỉ được lấy từ tập đặc trưng pre-`t0` có lý giải nghiệp vụ hợp lệ (`APPROVED_FEATURE_DICTIONARY <= 30` cột tại [`src/features/pre_t0_store.py`](../../src/features/pre_t0_store.py) và bảng `feature_justification_table` trong [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py)).
   - Tuyệt đối loại trừ mọi PII trực tiếp (`contact_phone_DO_NOT_USE`, họ tên, email, free-text), biến rò rỉ hậu `t0` (`*_DO_NOT_USE`) và loại `account_key` khỏi tập predictor (`SEC 02`, `MOD 04`).
2. **Rà soát 4 nhóm biến đại diện loại trừ tiềm ẩn theo Part 7:**
   - Thực thi tự động bởi [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py) và đối chiếu 6 bảng độ phủ dữ liệu trong [`docs/discovery/del_01_go_addendum.md`](../discovery/del_01_go_addendum.md) (Phần 2), bao quát đầy đủ 4 nhóm biến đại diện tiềm ẩn (cùng phân tách dòng sản phẩm `product_family`):
     1. **Địa lý:** `region_at_t0` (`North`, `Central`, `South`).
     2. **Quy mô doanh nghiệp & dải giá trị:** `estimated_value_band_at_t0` kết hợp ngành nghề/quy mô hoạt động `industry_at_t0` (và `product_family`).
     3. **Kênh tiếp nhận:** `enquiry_channel_at_t0` / `source` (`Website`, `Email`, `Trade Fair`, `Referral`, `Phone`).
     4. **Trạng thái tài khoản lịch sử:** Tài khoản mới (`new`: `prior == 0`) vs. Tài khoản cũ (`returning`: `prior > 0`) — không diễn giải `prior == 0` là nhu cầu thấp.
   - So sánh định lượng giữa các phân khúc vận hành hợp lệ theo 3 chỉ số bắt buộc: **tỷ lệ thiếu dữ liệu (`feature_missingness_pct`)**, **độ bao phủ điểm (`score_coverage_pct`)** và **tỷ lệ đạt chuẩn chín 60 ngày (`positive_yield_pct`)**. Các phân khúc có cỡ mẫu nhỏ (`< 40 POSITIVE`), độ bao phủ `< 90%` hoặc tăng thiếu dữ liệu `>= 10 pp` bị tự động gắn cờ rà soát giữ/đưa về `RULES_BASELINE`.
   - Khẳng định ranh giới diễn giải: số liệu phản ánh *historical selection & attention bias*, không mang tính nhân quả và **không đưa ra tuyên bố công bằng thiếu căn cứ** (`no_unsupported_fairness_claim = true`).
3. **Bổ sung khép kín từ Sprint 4 sang Sprint 5:**
   - Từ nền kiểm soát PII & giám sát thiếu dữ liệu ở Sprint 4, Sprint 5 đã khép kín đầy đủ phân tích tự động `SEC 05` trong [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py) (gồm `industry_at_t0` và `feature_justification_table`), tích hợp vào [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) và khóa điều kiện phải chạy lại trên dữ liệu `REAL` tại Gate G1/G3.

---

## 4. Mục tiêu Sẵn sàng, Sao lưu & Diễn tập Khôi phục (`SEC 07`, `OPS 07` — Part 7 & Annex D)

- **Mục tiêu SLA & Phục hồi:** Sẵn sàng **`99.5%`** trong khung `08:00–17:00` giờ Việt Nam (`AVAILABILITY_TARGET_PCT = 99.5`), **`RTO <= 4 giờ`**, **`RPO <= 24 giờ`**, lưu trữ bản sao lưu SQLite WAL-safe kèm mã băm SHA-256 xoay vòng **`35 ngày`** ([`src/ops/backup_restore.py`](../../src/ops/backup_restore.py)).
- **Quy trình diễn tập khôi phục thực tế & Replay bắt buộc:** Khi chạy `restore_backup_with_restriction_replay()` hoặc `POST /api/v1/ops/recovery-drill`, hệ thống tự động khóa API phục vụ (`HOLD_RESTORE_IN_PROGRESS` -> `HTTP 503`), xác minh SHA-256, khôi phục cơ sở dữ liệu, **chạy lại toàn bộ lệnh hạn chế (`blocked_accounts`) và xóa/rút lại (`deletion_withdrawal_logs`) trước khi mở khóa API phục vụ**, ghi vết vào `recovery_audit_logs` và xác nhận `0` hồ sơ bị chặn/xóa tái xuất hiện.
- **Lộ trình hoàn thiện vận hành (`Sprint 5`, `WP 06`, tuần 10–12):** Chuyển tiếp từ khung sao lưu/xóa Sprint 4 sang hoàn thiện diễn tập khôi phục tự động và biên bản kiểm chứng trong **Sprint 5 (WP 06, tuần 10–12)**, đồng thời yêu cầu lặp lại diễn tập thực tế trên hạ tầng Cloud VN sản xuất trước khi ký đóng Gate G4 (chi tiết quy trình thao tác tại [`docs/handover/operations_runbook.md`](../handover/operations_runbook.md)).

---

## 5. Ranh giới diễn giải kết quả trên dữ liệu `SYNTHETIC`

1. Mọi chỉ số độ chính xác, giảm công sức thử nghiệm hoặc độ trễ đo được trong bản đóng gói này được sinh từ **dữ liệu giả lập `SYNTHETIC`** (`scripts/dev/generate_synthetic_data.py`).
2. Cải thiện thứ hạng ngoại tuyến (offline lift) **không** đồng nghĩa quan hệ nhân quả về doanh thu bán hàng (`causal revenue`).
3. Trước khi chuyển sang `REAL` và mở rộng đầu tư, bắt buộc hoàn tất 4 điều kiện tiên quyết vận hành thực tế tại SongNhat (chi tiết tại [`gate_g1_g3_operational_limitations.md`](gate_g1_g3_operational_limitations.md) và trường `external_prerequisites_and_limitations` trong [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)):
   - Dữ liệu thật (`REAL`) chín 60 ngày đạt sàn tối thiểu (`>= 1.000` train `>= 100P/100N`; `>= 200` test nối tiếp `>= 40P/40N`) — hiện khóa cứng `FALLBACK_RULES_BASELINE` trên `SYNTHETIC_ONLY`.
   - Đủ `>= 20 ngày làm việc` Pilot vận hành thực tế trên dữ liệu địa phương được phép sau Gate G2 kèm `baseline_on_time_rate` thật để đo `effort_reduction_pct >= 20%` và `due_date_non_inferior` (`PENDING_REAL_PILOT_BASELINE`), sau đó hoàn tất theo dõi 60 ngày theo [`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md).
   - Chữ ký hoàn tất đào tạo 20 nhân sự SongNhat ([`gate_g2_user_training_signoff.md`](../../artifacts/gate_g2/gate_g2_user_training_signoff.md)) và phê duyệt Pháp lý nội bộ SongNhat ([`vietnam_compliance_and_subprocessor_dossier.md`](vietnam_compliance_and_subprocessor_dossier.md)).
   - Triển khai hạ tầng Cloud vùng Việt Nam, danh sách Subprocessor thực tế và khóa bí mật `SESSION_SECRET_KEY` sản xuất khi SongNhat ký hợp đồng hạ tầng.

---

## 6. Annex F — Hồ sơ Quyết định Triển khai (*Deployment Decision Record*)

Mục này tổng hợp các chốt kiểm soát bắt buộc của **Annex F** phục vụ quyết định triển khai có kiểm soát tại SongNhat:

### 6.1. Phạm vi Kiểm soát Phân quyền RBAC (`SEC 01`, `OPS 03`) trên 5 Bề mặt & Phân trang

Hệ thống cưỡng chế xác thực phiên HMAC-SHA256 (`HTTP 401` cho Direct URL và phiên hết hạn, tối đa 5 phiên đồng thời / `HTTP 429` trên danh bạ 20 tài khoản) và kiểm soát phân quyền fail-closed trên **đầy đủ 5 bề mặt tài nguyên + phân trang**:

| STT | Bề mặt kiểm soát (`SEC 01` / `OPS 03`) | Cơ chế thực thi & Kiểm thử bắt buộc |
| :-: | :--- | :--- |
| **1** | **Hàng đợi (`Queue` — `active`, `unscored`, `quarantine`)** | Lọc fail-closed theo `team_id` & `assigned_accounts` chống IDOR (`HTTP 403` khi truy cập/thao tác ngoài phạm vi); không ẩn hồ sơ ngoài `Top-K` (`include_overflow=true`). |
| **2** | **Giải thích (`Explanations` — `contributing_factors`)** | Bảo vệ bằng quyền `explanations:read`; vai trò không có quyền bị tước bỏ trường `contributing_factors`; hiển thị tối đa 3 yếu tố nguồn hợp lệ tại `t0` mang tính phi nhân quả (`MOD 06`). |
| **3** | **Xuất dữ liệu (`Exports`)** | Khóa chặt endpoint xuất nhật ký & gói thoát (`/api/v1/admin/audit-logs/export`, [`src/ops/portable_exit.py`](../../src/ops/portable_exit.py)); chặn `HTTP 401` Direct URL và `HTTP 403` đối với `SALES_READER`, `SUPERVISOR`, `DATA_STEWARD`. |
| **4** | **Tập huấn luyện (`Training Datasets`)** | Bảo vệ bằng quyền `training_data:read` (`/api/v1/training/dataset/metadata`); chặn tuyệt đối `HTTP 403` đối với `SALES_READER` và `SUPERVISOR`. |
| **5** | **Nhật ký kiểm toán (`Audit Logs`)** | Bảo vệ quyền xem/xuất `security_audit_logs`, redact preview đối với vai trò không được phép; ghi vết đầy đủ sự kiện đăng nhập, chặn khẩn cấp, khóa sự cố, ghi chú mùa vụ/kênh (`POST /api/v1/monitoring/context-notes`) và diễn tập khôi phục. |
| **6** | **Phân trang (`Pagination`) cho cohort lớn (`OPS 03`)** | Hỗ trợ `page`, `limit`, `total_pages` trên hàng đợi lớn (`>= 1.000` hồ sơ) đảm bảo `p95 <= 3.0s` với 5 phiên đồng thời (`0` lỗi `HTTP 503`, kiểm chứng trong `tests/workspace_pilot/test_plpt57_pilot_and_perf.py` và `tests/security_ops/test_plpt76_incident_and_audit.py`). |

### 6.2. Quy trình Xử lý Quyền Chủ thể Dữ liệu (*Rights Handling* — `SEC 07`)

1. **Tiếp nhận yêu cầu:** Chủ sở hữu Pháp lý/Dữ liệu SongNhat (`Data Controller`) tiếp nhận và xác thực yêu cầu rút lại đồng ý, phản đối xử lý, hạn chế hoặc xóa dữ liệu của chủ thể dữ liệu.
2. **Ghi lệnh hạn chế & xóa có vết kiểm toán:** Ghi vào bảng **`blocked_accounts`** và **`deletion_withdrawal_logs`** (đầy đủ `enquiry_id`/`account_key`, lý do, người yêu cầu, thời điểm `UTC+7`) kèm ghi `security_audit_logs`.
3. **Chặn lập tức trên hàng đợi & Xóa bảng vận hành:** `queue_service.py` loại ngay hồ sơ/tài khoản khỏi mọi lượt truy vấn hàng đợi tiếp theo; xóa dữ liệu tương ứng trên `raw_enquiries`, `clean_enquiries` và thu hồi bản xuất thô liên quan theo Annex C (đồng thời áp dụng 2 lưu ý giới hạn `USR 07`/`OPS 05` về độ trễ CRM nguồn và màn hình đang mở).
4. **Tái áp dụng bắt buộc khi khôi phục sao lưu (`OPS 07`):** Mọi thao tác khôi phục từ bản sao lưu xoay vòng 35 ngày đều khóa API (`HTTP 503`) và chạy lại toàn bộ `blocked_accounts` & `deletion_withdrawal_logs` trước khi mở khóa phục vụ.

### 6.3. Tác động lên Mô hình Đã Huấn luyện (`SEC 07` & `OPS 06`)

| Nguyên tắc kiểm soát | Quy định triển khai bắt buộc |
| :--- | :--- |
| **(i) Không lưu PII trong trọng số mô hình (`no_pii_in_model_weights`)** | Mô hình chỉ huấn luyện trên đặc trưng bảng pre-`t0` đã khử toàn bộ PII trực tiếp (`SEC 02`, loại `account_key` khỏi predictor). Đồng thời công bố trung thực giới hạn không cam kết *perfect machine unlearning* trên trọng số thống kê tổng hợp của artifact đã huấn luyện. |
| **(ii) Chặn hiển thị ngay ở tầng phục vụ/chấm điểm (`immediate_serving_suppression`)** | Các bản ghi/tài khoản nằm trong `blocked_accounts` hoặc `deletion_withdrawal_logs` bị chặn ngay ở tầng phục vụ hàng đợi và lớp chấm điểm (không hiển thị cho người dùng bất kể trạng thái artifact mô hình). |
| **(iii) Tuân thủ `OPS 06` — Không tự động huấn luyện lại (`no_auto_retrain`)** | Khóa cứng `auto_retrain_enabled = false`; yêu cầu xóa/rút lại dữ liệu tuyệt đối không kích hoạt huấn luyện lại tự động ngoài tầm kiểm soát. |
| **(iv) Đánh giá có kiểm soát bởi `Model Reviewer` & `Administrator` (`governed_manual_retrain_or_fallback_rules_baseline`)** | Nếu khối lượng xóa/rút lại dữ liệu ảnh hưởng đáng kể tới tập huấn luyện hoặc chất lượng phân hạng (hoặc theo chỉ thị pháp lý của `Data Controller`), `Model Reviewer` độc lập và `Administrator` tiến hành đánh giá có kiểm soát để quyết định: (a) **khóa ngay về `FALLBACK_RULES_BASELINE`** (`POST /api/v1/shadow/fallback`) và thu hồi artifact cũ, hoặc (b) **huấn luyện lại thủ công** trên tập dữ liệu sạch đã loại bản ghi bị xóa kèm **tái duyệt đầy đủ Gate G1** trước khi mở lại. |

### 6.4. Khuyến nghị Quyết định Triển khai Hiện hành

- **Chế độ phục vụ hiện hành được phép:** **`RULES_BASELINE` (`FALLBACK_RULES_BASELINE`)** — sẵn sàng kỹ thuật trên dữ liệu `SYNTHETIC_ONLY`.
- **Trạng thái nhánh `PREDICTIVE_ML`:** **ĐÓNG / CHƯA PHÊ DUYỆT** cho đến khi SongNhat hoàn tất đủ 4 điều kiện tiên quyết thực tế (Mục 5), chạy lại `SEC 05` & `Gate G1` trên dữ liệu `REAL` chín 60 ngày và ký duyệt đầy đủ các cổng `G0 -> G1 -> G2 -> G3 -> G4`.
