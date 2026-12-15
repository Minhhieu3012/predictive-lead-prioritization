# Kế hoạch Theo dõi Kết quả Chín 60 Ngày (`PLPT-80` / `DEL 03` / `OPS 08`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Tài liệu gốc đối chiếu:** RFP Mục 2, Mục 8 (`DEL 03`), Mục 10 (`OPS 08`), [`docs/discovery/us_01_dinh_nghia_thoi_gian_va_cong_suat.md`](../discovery/us_01_dinh_nghia_thoi_gian_va_cong_suat.md)
* **Mốc neo cửa sổ theo dõi bắt buộc (RFP §2 & §10):** **60 ngày dương lịch kể từ mốc `t0_time` của hồ sơ cuối cùng được đưa vào pilot (`last_enrolled_enquiry_t0 + 60 calendar days`) cộng thời gian đối soát đã thống nhất** giữa `Sales Owner`, `Data Steward` và `Model Reviewer` (không tính chung chung "60 ngày sau ngày kết thúc pilot" nếu vẫn còn hồ sơ mới nạp vào cuối giai đoạn thí điểm).

---

## 1. Chủ sở hữu & Nguồn kinh phí theo dõi 60 ngày (`OPS 08`)

| Hạng mục quản trị | Đơn vị / Vai trò phụ trách | Trách nhiệm chính |
| :--- | :--- | :--- |
| **Chủ sở hữu dữ liệu & nghiệp vụ (Business Owner)** | **Product Owner / Sales Owner & Sales Supervisor (SongNhat)** | Đảm bảo đội Sales cập nhật đầy đủ `outcome_events.csv` (trạng thái `POSITIVE` / `NEGATIVE` / `Unknown` kèm 3 điều kiện Rubric có bằng chứng) đúng hạn đủ 60 ngày dương lịch kể từ `t0_time` của từng hồ sơ cho tới hồ sơ cuối cùng (`last_enrolled_enquiry_t0`). |
| **Chủ sở hữu kỹ thuật & kiểm toán nhãn** | **Data Steward & Model Reviewer độc lập (SongNhat / Team 08)** | Chạy [`scripts/audit/us_03_check.py`](../../scripts/audit/us_03_check.py), [`src/ingest/csv_validator.py`](../../src/ingest/csv_validator.py) và [`src/ingest/outcome_maturity.py`](../../src/ingest/outcome_maturity.py) hằng tuần để kiểm định Rubric 3/3 và tách nhãn chín (`>= 60 ngày` từ `t0_time`) khỏi nhãn chưa chín. |
| **Nguồn kinh phí vận hành theo dõi** | **Ngân sách vận hành Pilot / Bảo trì nội bộ SongNhat (`DEL 05`)** | Chi phí rà soát định kỳ ~15 phút/ngày trong khung `08:00–17:00` giờ Việt Nam (`~4–8 giờ/tháng` theo tuyến Rules hay ML trong `DEL 05`, không phát sinh chi phí GPU hay API LLM bên ngoài). |

---

## 2. Nguyên tắc khóa cohort & cấm tự động huấn luyện lại (`OPS 08`)

1. **Khóa hủy / khóa ghi đè cohort cũ:** Mọi cohort đã đóng dấu trong [`artifacts/gate_g1/sealed_cohort_locks.json`](../../artifacts/gate_g1/sealed_cohort_locks.json) và bảng `pilot_assignments` (phân nhóm cố định theo `account_key`) được **giữ nguyên bất biến** để đối chiếu sau mốc `last_enrolled_enquiry_t0 + 60 ngày`; nghiêm cấm xóa, trộn chéo hoặc sửa ngược nhãn quá khứ của cohort cũ.
2. **Tách biệt nhãn chưa chín (`< 60 ngày` kể từ `t0_time`):** Theo [`src/monitoring/drift_monitor.py`](../../src/monitoring/drift_monitor.py) (`assess_mature_ranking_drift`), mọi hồ sơ chưa đủ 60 ngày dương lịch kể từ `t0_time` (bao gồm các hồ sơ vừa đưa vào cuối giai đoạn thí điểm 20 ngày làm việc) luôn ở trạng thái `DEFERRED_UNTIL_60D_MATURITY`, không bị ép thành `NEGATIVE` và không được dùng để kết luận hiệu quả mô hình.
3. **Cấm tự động retrain (`auto_retrain_enabled = false`):** Hệ thống khóa cứng `auto_retrain_enabled = false` trên `GET /api/v1/monitoring/drift`. Mọi đề xuất huấn luyện lại mô hình chỉ được xem xét sau khi hoàn tất toàn bộ cửa sổ **`last_enrolled_enquiry_t0 + 60 ngày` + thời gian đối soát đã thống nhất** và có biên bản phê duyệt chính thức của **`Model Reviewer` độc lập** + **`Sales Owner` / `Purchaser Sponsor` SongNhat** qua Gate G1/G3.

---

## 3. Lịch mốc theo dõi neo từ `last_enrolled_enquiry_t0` (RFP §2 & §10)

> **Quy tắc tính mốc:** Gọi `last_enrolled_enquiry_t0` là mốc `t0_time` (`UTC+7`) của **hồ sơ cuối cùng được đưa vào pilot** (chốt vào ngày làm việc cuối của giai đoạn thí điểm tối thiểu 20 ngày làm việc). Toàn bộ cohort pilot chỉ được coi là chín nhãn hoàn toàn tại thời điểm **`last_enrolled_enquiry_t0 + 60 ngày dương lịch`**, cộng thêm **thời gian đối soát đã thống nhất** (mặc định `5–7 ngày làm việc` trừ khi `Sales Owner` & `Data Steward` chốt mốc khác bằng văn bản tại Gate G3) để xác nhận bằng chứng Rubric 3/3 cuối cùng.

| Mốc thời gian (neo theo `last_enrolled_enquiry_t0`) | Hoạt động kiểm tra | Đầu ra bắt buộc |
| :--- | :--- | :--- |
| **Ngày cuối Pilot (`T_end = last_enrolled_enquiry_t0`)** | Đóng danh sách cohort thí điểm (`pilot_assignments`), ghi nhận chính thức ngày giờ `last_enrolled_enquiry_t0` (`UTC+7`) và số lượng hồ sơ chưa chín (`DEFERRED_UNTIL_60D_MATURITY`) trong biên bản Gate G3. | Bản chốt `last_enrolled_enquiry_t0` & tổng số hồ sơ cohort Pilot |
| **`last_enrolled_enquiry_t0` +15, +30, +45 ngày dương lịch** | Kiểm tra định kỳ tỷ lệ cập nhật `outcome_events.csv` (kiểm định Rubric 3/3 trên CSV ingest), độ bao phủ chấm điểm (`>= 90%`), biến động thiếu dữ liệu (`< +10 pp`) và tỷ lệ hồ sơ đã đủ 60 ngày theo từng lát cắt tuần. | Nhật ký `daily_drift_snapshots` & báo cáo tiến độ độ chín nhãn |
| **`last_enrolled_enquiry_t0` +60 ngày dương lịch (`last_enrolled_enquiry_t0 + 60 ngày`, đủ độ chín nhãn 100% cohort Pilot)** | Đóng cửa sổ quan sát 60 ngày cho hồ sơ cuối cùng được đưa vào pilot; kiểm tra tỷ lệ `POSITIVE` / `NEGATIVE` / `Unknown` (`observer_coverage = Complete/FULL`), cấm ép `Unknown` thành `NEGATIVE`. | Ảnh chụp dữ liệu kết quả 60 ngày đã khóa phiên bản |
| **Thời gian đối soát đã thống nhất (sau `last_enrolled_enquiry_t0 + 60 ngày`) & Quyết định `OPS 08`** | `Data Steward` & `Sales Owner` đối soát bằng chứng Rubric cuối cùng; `Model Reviewer` độc lập chạy `assess_mature_ranking_drift()` và [`scripts/audit/run_gate_g1_eval.py`](../../scripts/audit/run_gate_g1_eval.py) trên toàn bộ cohort đã chín; họp cùng `Purchaser Sponsor` quyết định giữ `RULES_BASELINE` hay mở đánh giá nâng cấp có kiểm soát (`auto_retrain_enabled = false`). | Báo cáo đối chiếu nhãn chín 60 ngày & **Biên bản quyết định `OPS 08`** |
