# Hồ sơ Bằng chứng Thí điểm & Nghiệm thu Gate G3 / Gate G4 (`PLPT-81` / `DEL 03`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Tệp bằng chứng JSON liên kết:** [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
* **Phạm vi dữ liệu hiện tại:** `SYNTHETIC` (phục vụ kiểm chứng kỹ thuật học thuật & sẵn sàng vận hành; **chưa** thay thế đánh giá hiệu quả doanh thu thực tế trên dữ liệu `REAL`).

---

## 1. Phân tách rành mạch Gate G3 và Gate G4

| Cổng kiểm soát | Mục tiêu & Phạm vi nghiệm thu | Tiêu chí cốt lõi |
| :--- | :--- | :--- |
| **Gate G3 — Nghiệm thu Kỹ thuật & Thí điểm có Giám sát** | Chứng minh hệ thống vận hành ổn định, an toàn, đúng SLA kỹ thuật và sẵn sàng theo dõi nhãn chín 60 ngày. | - `40/40` Control Fixtures đạt (`gate_g1_controls_status: PASSED`).<br>- Hiệu năng Workspace `p95 <= 3.0s` với 5 phiên đồng thời (`OPS 03`).<br>- Batch scoring `<= 15 phút`, chế độ phục vụ mặc định `RULES_BASELINE`, `auto_retrain_enabled = false`.<br>- Nhật ký pilot 20 ngày làm việc (mục tiêu giảm công sức `>= 20%`, không tệ hơn đúng hạn hợp đồng) & theo dõi drift hằng ngày. |
| **Gate G4 — Khôi phục, Thoát Hệ thống & Bàn giao Vận hành** | Chứng minh SongNhat có thể tự vận hành, khôi phục sau sự cố mà không tái xuất hiện dữ liệu bị chặn/xóa, và thoát hệ thống không khóa chặt nhà cung cấp. | - Sao lưu WAL-safe 35 ngày, diễn tập khôi phục `RTO <= 4h`, `RPO <= 24h` (`POST /api/v1/ops/recovery-drill`).<br>- Tái áp dụng `blocked_accounts` & `deletion_withdrawal_logs` trước khi mở lại API (`SEC 07`).<br>- Xuất dữ liệu trung lập UTF-8 CSV/JSON kèm `export_manifest.json` và kiểm chứng 100% checksum bằng `verify_bundle_with_neutral_reader()` (`OPS 08`). |

---

## 2. Ranh giới diễn giải kết quả trên dữ liệu `SYNTHETIC`

1. Mọi chỉ số độ chính xác, giảm công sức thử nghiệm hoặc độ trễ đo được trong bản đóng gói này được sinh từ **dữ liệu giả lập `SYNTHETIC`** (`scripts/dev/generate_synthetic_data.py`).
2. Cải thiện thứ hạng ngoại tuyến (offline lift) **không** đồng nghĩa quan hệ nhân quả về doanh thu bán hàng (`causal revenue`).
3. Trước khi chuyển sang `REAL` và mở rộng đầu tư, bắt buộc hoàn tất ký duyệt pháp lý Việt Nam (`docs/governance/vietnam_compliance_and_subprocessor_dossier.md`), khóa bí mật `SESSION_SECRET_KEY` thật và thu thập đủ cohort 60 ngày theo [`docs/governance/60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md).
