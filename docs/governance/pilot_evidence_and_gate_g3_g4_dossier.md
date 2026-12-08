# Hồ sơ Bằng chứng Thí điểm & Nghiệm thu Gate G3 / Gate G4 (`PLPT-81` / `DEL 03` / `Annex F`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Tệp bằng chứng JSON liên kết:** [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) (`gate-g3-g4-v1.3.0`)
* **Phạm vi dữ liệu hiện tại:** `SYNTHETIC` (phục vụ kiểm chứng kỹ thuật học thuật & sẵn sàng vận hành; **chưa** thay thế đánh giá hiệu quả doanh thu thực tế hoặc bằng chứng vận hành trên dữ liệu địa phương được phép của SongNhat theo `Part 8` & `Part 13`).

---

## 1. Phân tách rành mạch Gate G3 và Gate G4

| Cổng kiểm soát | Mục tiêu & Phạm vi nghiệm thu | Tiêu chí cốt lõi |
| :--- | :--- | :--- |
| **Gate G3 — Nghiệm thu Kỹ thuật & Thí điểm có Giám sát** | Chứng minh hệ thống vận hành ổn định, an toàn, đúng SLA kỹ thuật và sẵn sàng theo dõi nhãn chín 60 ngày trên dữ liệu địa phương được phép (`Part 8`, `Part 10`). | - `40/40` Control Fixtures đạt (`gate_g1_controls_status: PASSED`).<br>- Hiệu năng Workspace `p95 <= 3.0s` với 5 phiên đồng thời (`OPS 03`), phân trang đầy đủ cho cohort lớn.<br>- Batch scoring `<= 15 phút` cho tối đa `5.000` hồ sơ (`OPS 02`), chế độ phục vụ mặc định `RULES_BASELINE`, `auto_retrain_enabled = false` (`OPS 06`).<br>- **Tối thiểu 20 ngày làm việc vận hành Pilot có giám sát trên dữ liệu địa phương được phép của SongNhat** (mục tiêu giảm công sức `>= 20%`, không tệ hơn đúng hạn hợp đồng), ghi nhận tường minh **Trạng thái Kết quả Chưa chín tại Gate G3** (Mục 7) & theo dõi drift / biến động mùa vụ-kênh hằng ngày (`OPS 06`). |
| **Gate G4 — Khôi phục, Thoát Hệ thống & Bàn giao Vận hành** | Chứng minh SongNhat có thể tự vận hành, khôi phục sau sự cố mà không tái xuất hiện dữ liệu bị chặn/xóa, và thoát hệ thống không khóa chặt nhà cung cấp (`SEC 07`, `OPS 07`, `OPS 08`, `Part 6/9/11/12`). | - Mục tiêu sẵn sàng **99.5%** (`08:00–17:00` giờ VN), sao lưu WAL-safe xoay vòng **35 ngày**, diễn tập khôi phục thực tế đạt **`RTO <= 4 giờ`**, **`RPO <= 24 giờ`** (`POST /api/v1/ops/recovery-drill`), kèm **báo cáo gián đoạn nhà cung cấp đầu-cuối** & phân loại thủ công dự phòng ([`operations_runbook.md`](../handover/operations_runbook.md)).<br>- Khóa API phục vụ (`HTTP 503`) và **chạy lại toàn bộ `blocked_accounts` & `deletion_withdrawal_logs` trước khi mở khóa API** (`SEC 07` / `OPS 07`, hoàn thiện vận hành ở Sprint 5, `WP 06`, tuần 10–12).<br>- Xuất dữ liệu trung lập UTF-8 CSV/JSON kèm `export_manifest.json`, kiểm chứng 100% checksum bằng `verify_bundle_with_neutral_reader()` (`OPS 08`) và công bố **`0` phụ thuộc bản quyền độc quyền lõi** kèm phương án thay thế khi thoát ([`portable_exit_guide.md`](../handover/portable_exit_guide.md)). |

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

### 6.3. Tác động lên Mô hình Đã Huấn luyện (`SEC 07`, `OPS 06` & `Annex C` — 3 Cấp độ Quyết định)

| Nguyên tắc kiểm soát | Quy định triển khai bắt buộc |
| :--- | :--- |
| **(i) Không lưu PII trong trọng số mô hình (`no_pii_in_model_weights`)** | Mô hình chỉ huấn luyện trên đặc trưng bảng pre-`t0` đã khử toàn bộ PII trực tiếp (`SEC 02`, loại `account_key` khỏi predictor). Đồng thời công bố trung thực giới hạn không cam kết *perfect machine unlearning* trên trọng số thống kê tổng hợp của artifact đã huấn luyện. |
| **(ii) Cấp độ 1 — Chặn hiển thị ngay ở tầng phục vụ/chấm điểm (`IMMEDIATE_SERVING_SUPPRESSION`)** | Khi yêu cầu xóa/hạn chế đơn lẻ chưa ảnh hưởng đáng kể tới tập huấn luyện (`< 5%` mẫu huấn luyện phân khúc và độ phủ `>= 90%`), hệ thống chặn lập tức bản ghi/tài khoản trong `blocked_accounts` / `deletion_withdrawal_logs` ngay ở tầng phục vụ hàng đợi và lớp chấm điểm (không hiển thị cho người dùng bất kể trạng thái artifact mô hình). |
| **(iii) Cấp độ 2 — Hạn chế sử dụng tạo tác theo phân khúc (`RESTRICT_ARTIFACT_SEGMENT` — *Restricting an Artifact*)** | Khi lệnh xóa/hiệu chỉnh tập trung vào một phân khúc cụ thể hoặc làm giảm độ phủ nhãn xuống `< 90%`, hệ thống khóa phân khúc bị ảnh hưởng quay về phục vụ bằng `RULES_BASELINE` và ghi nhận hạn chế sử dụng artifact cho đến khi dữ liệu sạch được khôi phục. |
| **(iv) Cấp độ 3 — Huấn luyện lại thủ công có duyệt hoặc Thu hồi mô hình (`GOVERNED_MANUAL_RETRAIN_OR_RETIRE_MODEL` — *Retraining* / *Retiring a Model*)** | Tuân thủ cứng `OPS 06` (`auto_retrain_enabled = false`, **tuyệt đối không tự động huấn luyện lại**). Khi khối lượng xóa/hiệu chỉnh vượt ngưỡng trọng yếu (`>= 5%` tập huấn luyện), theo chỉ thị pháp lý bằng văn bản của `Data Controller`, hoặc làm suy giảm chất lượng dưới ngưỡng Gate G1, `Model Reviewer` độc lập và `Administrator` thực hiện đánh giá có kiểm soát để: (a) **huấn luyện lại thủ công (`Governed Manual Retraining`)** trên tập dữ liệu sạch đã loại bản ghi bị xóa kèm **tái duyệt đầy đủ Gate G1**, hoặc (b) **thu hồi/loại bỏ mô hình (`Retiring a Model`)** và khóa ngay về `FALLBACK_RULES_BASELINE` (`POST /api/v1/shadow/fallback`). |

> *Tham chiếu trực tiếp:* Bảng tiêu chí 3 cấp độ quyết định tác động lệnh xóa/hiệu chỉnh lên tạo tác mô hình đã huấn luyện (`retraining` / `restricting an artifact` / `retiring a model`) được chi tiết hóa tại [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md) (Mục 3) và chuẩn hóa máy đọc trong trường `annex_f_deployment_decision.sec_07_rights_handling_and_trained_model_impact.artifact_correction_decision_matrix` của [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json).

### 6.4. Khuyến nghị Quyết định Triển khai Hiện hành

- **Chế độ phục vụ hiện hành được phép:** **`RULES_BASELINE` (`FALLBACK_RULES_BASELINE`)** — sẵn sàng kỹ thuật trên dữ liệu `SYNTHETIC_ONLY`.
- **Trạng thái nhánh `PREDICTIVE_ML`:** **ĐÓNG / CHƯA PHÊ DUYỆT** cho đến khi SongNhat hoàn tất đủ 4 điều kiện tiên quyết thực tế (Mục 5), chạy lại `SEC 05` & `Gate G1` trên dữ liệu `REAL` chín 60 ngày và ký duyệt đầy đủ các cổng `G0 -> G1 -> G2 -> G3 -> G4`.

---

## 7. Trạng thái Kết quả Chưa chín tại Gate G3 (*Unresolved Outcome Maturity Record* — `Gate G3`, `Part 10`, `DAT 04`)

> [!IMPORTANT]
> **Ghi nhận bắt buộc tại Gate G3:** Do dữ liệu hiện hành là tập tổng hợp `SYNTHETIC` và tiến độ dự án được nén lịch trình trước mốc 60 ngày dương lịch vận hành thực tế, toàn bộ kết quả Pilot thực tế (`100%`) và toàn bộ phân vùng `OPEN_24H` (`50/1.212` hồ sơ) đều đang ở trạng thái **chưa chín (`DEFERRED_UNTIL_60D_MATURITY`)**. Tuyệt đối **cấm ép `Unknown` thành `NEGATIVE`** và cấm kết luận hiệu quả xếp hạng/doanh thu trước khi hoàn tất theo dõi đủ 60 ngày dương lịch theo [`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md).

| Phạm vi / Phân vùng dữ liệu | Tổng số hồ sơ | Đã chín 60 ngày (`MATURE`: `POS`/`NEG`) | Chưa chín / `Unknown` (`IMMATURE`) | Tỷ lệ chưa chín | Trạng thái quản trị tại Gate G3 |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **`TRAINING_CANDIDATE` (`SYNTHETIC` DB)** | `964` | `964` (`142 POS` / `822 NEG`) | `0` | `0,00%` | Chỉ dùng kiểm chứng kỹ thuật pipeline trên `SYNTHETIC` |
| **`SEALED_LATER_TEST` (`SYNTHETIC` DB)** | `198` | `198` (`50 POS` / `148 NEG`) | `0` | `0,00%` | Chỉ dùng kiểm chứng kỹ thuật pipeline trên `SYNTHETIC` |
| **`OPEN_24H` (`SYNTHETIC` DB — `SN-1201..SN-1250`)** | **`50`** | `0` | **`50` (`Unknown` / `IMMATURE`)** | **`100,00%`** | **`DEFERRED_UNTIL_60D_MATURITY`** — chưa đủ 60 ngày dương lịch kể từ `t0_time` |
| **Tổng cộng `clean_enquiries` trong `data/songnhat.db`** | **`1.212`** | **`1.162`** (`95,87%`) | **`50` (`50/1.212` = `4,13%`)** | **`4,13%`** | Được trích xuất động vào trường `unresolved_outcome_maturity` của JSON dossier (`v1.3.0`) |
| **Kết quả Pilot vận hành thực tế tại SongNhat (`REAL`)** | **Chờ Pilot thật (`>= 20BD`)** | **`0%`** (`pilot_real_outcomes_mature_60d = false`) | **`100%`** | **`100,00%`** | **`DEFERRED_UNTIL_60D_MATURITY`** — chờ hoàn tất 20 ngày làm việc Pilot trên dữ liệu địa phương được phép & đủ 60 ngày dương lịch theo [`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md) |

---

## 8. Lịch Lưu trữ Đề xuất Annex C & Liên kết Trực tiếp Tài liệu Bàn giao Sprint 5 (`Annex C`, `Part 6/9/11/12`, `DEL 04–06`)

### 8.1. Bảng Lịch Lưu trữ Đề xuất Annex C (*Proposed Operational Limits — Not Statutory Retention Periods*)

> [!WARNING]
> **Trạng thái pháp lý bắt buộc:** Toàn bộ 4 hạn mức trong bảng dưới đây là **mốc vận hành đề xuất (*proposed operational limits, not statutory retention periods*)** được đồng bộ với `ANNEX_C_RETENTION_POLICY` trong [`src/ops/backup_restore.py`](../../src/ops/backup_restore.py) và trường `annex_c_retention_approval` trong [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json). Trạng thái hiện hành: **`CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT`** (`PENDING_OFFICIAL_APPROVAL_BEFORE_REAL_DATA`).

| STT | Hạng mục dữ liệu (`Annex C`) | Mốc lưu trữ đề xuất | Khóa cấu hình trong mã nguồn (`backup_restore.py`) | Tính chất & Trạng thái phê duyệt |
| :-: | :--- | :---: | :--- | :--- |
| **1** | **Dữ liệu staging / Bản xuất thô (`Raw staging / Raw exports`)** | **`30 ngày`** (`30d`) | `raw_exports_retention_days: 30` | Mốc vận hành đề xuất (*not statutory*) — **CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT** |
| **2** | **Nhật ký hàng đợi & kiểm toán (`Queue & audit logs`)** | **`12 tháng`** (`12m`) | `audit_and_queue_logs_retention_months: 12` | Mốc vận hành đề xuất (*not statutory*) — **CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT** |
| **3** | **Ảnh chụp quyết định hồ sơ (`Enquiry decision snapshots`)** | **`24 tháng`** (`24m`) | `enquiry_decision_snapshots: "24 tháng"` | Mốc vận hành đề xuất (*not statutory*) — **CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT** |
| **4** | **Bản sao lưu xoay vòng (`Rolling backups` SQLite WAL-safe)** | **`35 ngày`** (`35d`) | `backup_rotation_days: 35` | Mốc vận hành đề xuất (*not statutory*), tự động dọn quá 35 ngày bởi `prune_expired_backups()` — **CHỜ LEGAL & RECORDS OWNERS SONGNHAT PHÊ DUYỆT CHÍNH THỨC TRƯỚC DỮ LIỆU THẬT** |

### 8.2. Bản đồ Tham chiếu Trực tiếp sang Bộ Bàn giao `docs/handover/` (5 Điểm Sprint 5)

| Hạng mục đối chiếu Sprint 5 | Tóm tắt chốt kiểm soát | Tài liệu bàn giao nguồn trong `docs/handover/` | Trường tương ứng trong `gate_g3_g4_evidence_dossier.json` (`v1.3.0`) |
| :--- | :--- | :--- | :--- |
| **1. Phụ thuộc độc quyền & Phương án thay thế khi thoát (`Part 6`, `DEL 06`, `OPS 08`)** | Công bố **`0` phụ thuộc bản quyền độc quyền lõi** (`100%` open-source stack `0 VND`), liệt kê minh bạch phụ thuộc ngoài lõi (Cloud VN VM, CRM nguồn CSV, thiết bị/TLS) và phương án thay thế không khóa nhà cung cấp. | [`docs/handover/portable_exit_guide.md`](../handover/portable_exit_guide.md) (Mục 3) | `proprietary_dependencies_and_exit_alternatives` |
| **2. Bảng 3 cấp độ quyết định tác động mô hình (`SEC 07`, `Annex C`, `Annex F`)** | Phân định rạch ròi 3 cấp độ khi có yêu cầu xóa/hiệu chỉnh: **Chặn phục vụ ngay (`IMMEDIATE_SERVING_SUPPRESSION`)**, **Hạn chế tạo tác (`RESTRICT_ARTIFACT_SEGMENT`)**, và **Huấn luyện lại thủ công có duyệt / Thu hồi mô hình (`GOVERNED_MANUAL_RETRAIN_OR_RETIRE_MODEL`)** (`auto_retrain_enabled = false`). | [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md) (Mục 3) | `annex_f_deployment_decision.sec_07_rights_handling_and_trained_model_impact.artifact_correction_decision_matrix` |
| **3. Đơn giá theo 7 đơn vị khối lượng, Expected vs. Max, Phê duyệt vượt mức & 5 hạng mục giờ công Purchaser (`Part 11`, `Part 12`, `DEL 05`)** | Tách đủ 7 đơn vị (`row_evaluation`, `rerun`, `failed_import`, `storage`, `initial_training`, `permitted_retraining`, `export`), Expected (~11.000–35.000 lượt/tháng) vs. Max (`200.000` lượt/tháng, `0 VND` token LLM), **bắt buộc phê duyệt bằng văn bản trước vượt mức**, và phân bổ giờ công Purchaser theo 5 hạng mục (`data_reconstruction`, `outcome_audit`, `labeling`, `training`, `monthly_review`). | [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md) (Bảng 2.2 & Bảng 2.3) | `del_05_workload_pricing_and_overage_controls` |
| **4. Báo cáo gián đoạn nhà cung cấp đầu-cuối & Phân loại thủ công dự phòng (`Part 9`, `Annex D`, `OPS 07`)** | Bắt buộc ghi nhận & báo cáo gián đoạn đầu-cuối từ hạ tầng/Cloud/mạng tới ứng dụng (*Report end-to-end provider disruption*) gửi `Purchaser Sponsor` & `Privacy & Security Owners`, song song vận hành Manual Triage & xử lý khẩn cấp liên tục. | [`docs/handover/operations_runbook.md`](../handover/operations_runbook.md) (Mục 6.2) | `part_9_annex_d_manual_triage_and_emergency_continuity` (`end_to_end_provider_disruption_reporting_required: true`) |
| **5. Kết quả chưa chín tại Gate G3 & Lịch lưu trữ đề xuất Annex C (`Gate G3`, `Annex C`)** | Ghi nhận tường minh `50/1.212` `OPEN_24H` `Unknown` + `100%` Pilot thật chưa chín 60 ngày (`DEFERRED_UNTIL_60D_MATURITY`) và lịch lưu trữ 4 mốc (`30d` / `12m` / `24m` / `35d`) chờ Legal & Records Owners phê duyệt trước dữ liệu thật. | [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md) (Mục 4) & [`docs/governance/60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md) | `unresolved_outcome_maturity` & `annex_c_retention_approval` |
