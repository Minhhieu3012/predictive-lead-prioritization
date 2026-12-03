# Kế hoạch Theo dõi Kết quả Chín 60 Ngày (`PLPT-80` / `DEL 03` / `OPS 08`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Tài liệu gốc đối chiếu:** RFP Mục 8 (`DEL 03`), Mục 10 (`OPS 08`), `docs/discovery/us_01_dinh_nghia_thoi_gian_va_cong_suat.md`

---

## 1. Chủ sở hữu & Nguồn kinh phí theo dõi 60 ngày (`OPS 08`)

| Hạng mục quản trị | Đơn vị / Vai trò phụ trách | Trách nhiệm chính |
| :--- | :--- | :--- |
| **Chủ sở hữu dữ liệu & nghiệp vụ (Business Owner)** | **Product Owner / Sales Supervisor (SongNhat)** | Đảm bảo đội Sales cập nhật `outcome_events.csv` (trạng thái `POSITIVE` / `NEGATIVE` / `Unknown`) đúng hạn sau 60 ngày kể từ `t0_time`. |
| **Chủ sở hữu kỹ thuật & kiểm toán nhãn** | **Data Steward & Model Reviewer (Team 08 / Vận hành)** | Chạy `scripts/audit/us_03_check.py` và `src/ingest/outcome_maturity.py` hằng tuần để tách nhãn chín (`>= 60 ngày`) khỏi nhãn chưa chín. |
| **Nguồn kinh phí vận hành theo dõi** | **Ngân sách vận hành Pilot / Bảo trì nội bộ SongNhat (DEL 05)** | Chi phí rà soát định kỳ 15 phút/ngày trong khung 08:00–17:00 giờ VN (không phát sinh chi phí GPU hay API LLM bên ngoài). |

---

## 2. Nguyên tắc khóa cohort & cấm tự động huấn luyện lại (`OPS 08`)

1. **Khóa hủy / khóa ghi đè cohort cũ:** Mọi cohort đã đóng dấu trong `artifacts/gate_g1/sealed_cohort_locks.json` và `pilot_assignments` được **giữ nguyên bất biến** để đối chiếu sau 60 ngày; nghiêm cấm xóa, trộn chéo hoặc sửa ngược nhãn quá khứ của cohort cũ.
2. **Tách biệt nhãn chưa chín (`< 60 ngày`):** Theo `src/monitoring/drift_monitor.py::assess_mature_ranking_drift`, các hồ sơ chưa đủ 60 ngày lịch kể từ `t0_time` luôn ở trạng thái `DEFERRED_UNTIL_60D_MATURITY` và không được dùng để kết luận hiệu quả mô hình.
3. **Cấm tự động retrain (`auto_retrain_enabled = false`):** Hệ thống khóa cứng `auto_retrain_enabled = false` trên `GET /api/v1/monitoring/drift`. Mọi đề xuất huấn luyện lại mô hình chỉ được xem xét sau khi đủ nhãn chín 60 ngày và có biên bản phê duyệt chính thức của **Model Reviewer** + **Product Owner SongNhat** qua Gate G1/G3.

---

## 3. Lịch mốc theo dõi sau Pilot 20 ngày làm việc

| Mốc thời gian | Hoạt động kiểm tra | Đầu ra bắt buộc |
| :--- | :--- | :--- |
| **Ngày +15, +30, +45 sau Pilot** | Kiểm tra tỷ lệ điền `outcome_events.csv`, độ bao phủ chấm điểm (`>= 90%`) và biến động thiếu dữ liệu (`< 10 pp`). | Log `daily_drift_snapshots` |
| **Ngày +60 (Đủ độ chín nhãn)** | Chạy `assess_mature_ranking_drift()` và `scripts/audit/run_gate_g1_eval.py` trên cohort đã chín hoàn toàn. | Báo cáo đối chiếu nhãn chín 60 ngày |
| **Sau ngày +60** | Họp Model Reviewer & PO SongNhat để quyết định giữ `RULES_BASELINE` hay mở đánh giá nâng cấp có kiểm soát. | Biên bản quyết định OPS 08 |
