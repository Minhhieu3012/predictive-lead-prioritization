# Sổ tay Vận hành & Khôi phục Hệ thống (`PLPT-93` / `DEL 04` / `OPS 07`)

* **Khung giờ vận hành chuẩn:** `08:00 – 17:00` (giờ Việt Nam, `UTC+7`), Thứ Hai – Thứ Sáu (trừ ngày lễ trong `src/config/vn_holidays.py`).
* **Mục tiêu sẵn sàng (SLA):** `99.5%` trong giờ làm việc `08:00 – 17:00` VN (`RTO <= 4 giờ`, `RPO <= 24 giờ`).

---

## 1. Quy trình vận hành hằng ngày (08:00 – 17:00 giờ VN)

1. **08:00 – 08:30 (Nạp dữ liệu & Kiểm tra độ tươi):**
   - Data Steward chạy `py -m src.ingest.csv_validator` và `py -m src.ingest.deduplicator` từ `enquiries_snapshot.csv` & `outcome_events.csv`.
   - Kiểm tra hàng đợi `Quarantine` và `steward_review_queue`.
   - Nếu dữ liệu nguồn cũ hơn `24 giờ`, hệ thống tự động khóa hàng đợi với trạng thái `HOLD_STALE_DATA`.
2. **08:30 – 16:30 (Phục vụ Sales & Giám sát Drift):**
   - Kiểm tra `GET /api/v1/monitoring/drift`: xác nhận `score_coverage_pct >= 90%`, không có cảnh báo thiếu dữ liệu tăng `>= 10 pp`, và `auto_retrain_enabled = false`.
   - Theo dõi `GET /api/v1/admin/security-readiness` và `GET /api/v1/admin/incident-hold`.
3. **16:30 – 17:00 (Sao lưu xoay vòng 35 ngày):**
   - Administrator chạy `create_sqlite_backup("data/songnhat.db", "data/backups")` để tạo bản sao lưu WAL-safe kèm SHA-256 và tự động dọn bản quá `35 ngày` theo Annex C.

---

## 2. Quy trình Rollback & Ứng phó sự cố 4 giờ (`SEC 08`)

1. **Rollback về Rules Baseline:** Nếu phát hiện sai lệch điểm số hoặc drift vượt ngưỡng, Model Reviewer gọi `POST /api/v1/shadow/fallback` để ép chế độ phục vụ về `RULES_BASELINE`.
2. **Diễn tập / Kích hoạt khóa sự cố 4 giờ (`HOLD_STALE_DATA`):**
   - **Giờ 0–1:** Gọi `POST /api/v1/admin/incident-hold` (`action="activate"`) hoặc `POST /api/v1/admin/incident-drill` (gắn cờ `is_drill=true` khi diễn tập).
   - **Giờ 1–2:** Chốt `GET /api/v1/admin/audit-logs/export` và chặn khẩn cấp tài khoản/hồ sơ liên quan (`POST /api/v1/workspace/block`).
   - **Giờ 2–4:** Gửi thông báo Purchaser qua `action="notify"` và xuất `incident_drill_report.json/.md`.

---

## 3. Chặn khẩn cấp & Kiểm soát hạn chế (`USR 07` / `OPS 05`)

- **Chặn khẩn cấp tại chỗ (*Local Emergency Block*):** `SUPERVISOR` (trong phạm vi `team_id`/`assigned_accounts` được gán) hoặc `ADMINISTRATOR` gọi `POST /api/v1/workspace/block` (hoặc `POST /api/block`). Giao dịch được commit ngay vào bảng `blocked_accounts` trước khi trả phản hồi (kèm trường `limitation_notice`) và loại hồ sơ/tài khoản lập tức khỏi các lượt truy vấn hàng đợi tiếp theo.
- **Các cơ chế khóa kiểm soát khác (`OPS 05`):**
  - Tự động khóa ghi (`HOLD_STALE_DATA`, HTTP `423`) khi dữ liệu nguồn cũ hơn `24 giờ` hoặc đang bật khóa sự cố.
  - Tự động khóa API (`HOLD_RESTORE_IN_PROGRESS`, HTTP `503`) trong quá trình khôi phục bản sao lưu và replay danh sách chặn/xóa.

> **Lưu ý giới hạn vận hành Chặn khẩn cấp (`USR 07` / `OPS 05` — RFP Trang 7 & Trang 22):**
> 1. **Thay đổi quyền liên hệ trên CRM nguồn:** Thay đổi quyền liên hệ trên CRM nguồn chưa được hệ thống biết trước khi nạp CSV hằng ngày hoặc có thông báo cục bộ (*Source CRM changes are unknown until import or local notification*). Khi nhận thông báo thay đổi ngoài chu kỳ nạp CSV hằng ngày, đội vận hành phải kích hoạt chặn khẩn cấp cục bộ ngay và cập nhật đồng bộ trên CRM nguồn để kỳ nạp kế tiếp nhất quán.
> 2. **Dữ liệu đang mở hoặc đã xem/sao chép trước lúc chặn:** Dữ liệu đang mở trên màn hình (*active view*) hoặc đã được nhân viên xem/sao chép trước lúc chặn không thể thu hồi chắc chắn (*Previously seen or copied data / active view limits cannot be recalled reliably*). Sau khi chặn khẩn cấp, `SUPERVISOR` cần thông báo trực tiếp cho nhân sự phụ trách dừng liên hệ nếu hồ sơ có thể đã được mở xem trước thời điểm chặn.
>
> *Thuật ngữ và phạm vi giới hạn này đồng bộ với [user_guide_5_roles.md](./user_guide_5_roles.md) và [rfp_requirement_compliance_matrix.md](../governance/rfp_requirement_compliance_matrix.md).*

---

## 4. Quy trình Khôi phục & Giới hạn SEC 07 (`OPS 07`)

- Khi khôi phục (`restore_backup_with_restriction_replay()` hoặc `POST /api/v1/ops/recovery-drill`), hệ thống tự động khóa API (`HOLD_RESTORE_IN_PROGRESS` / HTTP `503`), kiểm tra SHA-256, chạy lại toàn bộ `blocked_accounts` & `deletion_withdrawal_logs`, ghi `recovery_audit_logs`, rồi mới mở lại quyền truy cập.
- **Giới hạn bắt buộc (`SEC 07`):** Hệ thống không cam kết xóa tuyệt đối dữ liệu khỏi artifact mô hình đã huấn luyện (*no perfect machine unlearning*). Khi có yêu cầu xóa dữ liệu chủ thể, phải đồng bộ xóa trên bảng vận hành và đánh giá thu hồi artifact ML nếu cần.
