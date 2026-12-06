# Hướng dẫn Vận hành Theo 5 Vai trò RBAC (`PLPT-93` / `DEL 04` / Part 9)

Hệ thống áp dụng xác thực phiên HMAC-SHA256 (`POST /auth/login`), giới hạn tối đa **5 phiên đồng thời** trên danh bạ **20 tài khoản nội bộ**, chặn tuyệt đối Direct URL và header `X-User-Role` thô.

---

## 1. `SALES_READER` (Nhân viên Kinh doanh)
- **Phạm vi dữ liệu:** Chỉ xem các hồ sơ thuộc `team_id` và `assigned_accounts` được gán.
- **Thao tác chính:**
  - Xem hàng đợi ưu tiên theo công suất `K` (`GET /api/v1/workspace/queue`) và tối đa 3 yếu tố đóng góp phi nhân quả.
  - Xác minh quyền liên hệ trước khi bấm `ACCEPT` (`POST /api/v1/workspace/review`) hoặc ghi đè thứ tự kèm lý do (`POST /api/v1/workspace/override`).
- **Giới hạn:** Không được xem dữ liệu thô huấn luyện, không được chặn/xóa hồ sơ, không được xuất audit log.

## 2. `SUPERVISOR` (Trưởng nhóm Kinh doanh)
- **Phạm vi dữ liệu:** Chỉ xem và thao tác trong `team_id` / `assigned_accounts` được gán.
- **Thao tác chính:**
  - Theo dõi cảnh báo hồ sơ quá hạn `2 ngày làm việc`, thống kê ghi đè (`override`).
  - Thực hiện **Chặn khẩn cấp** hồ sơ/tài khoản (`POST /api/v1/workspace/block` / `POST /api/block`, có trả kèm trường `limitation_notice`) và kích hoạt khóa sự cố (`POST /api/v1/admin/incident-hold`).
- **Giới hạn:** Không được sửa ngược `t0_time`, không được quản lý tài khoản hay chạy backup/restore.

> **Lưu ý giới hạn vận hành Chặn khẩn cấp (`USR 07` / `OPS 05` — RFP Trang 7 & Trang 22):**
> 1. **Thay đổi quyền liên hệ trên CRM nguồn:** Thay đổi quyền liên hệ trên CRM nguồn chưa được hệ thống biết trước khi nạp CSV hằng ngày hoặc có thông báo cục bộ (*Source CRM changes are unknown until import or local notification*). Nhân viên vẫn phải xác minh quyền liên hệ hợp pháp từ nguồn chuẩn trước khi hành động và báo ngay `SUPERVISOR`/`ADMINISTRATOR` thực hiện chặn cục bộ khi có yêu cầu khẩn cấp.
> 2. **Dữ liệu đang mở hoặc đã xem/sao chép trước lúc chặn:** Thao tác chặn khẩn cấp loại hồ sơ/tài khoản ngay lập tức khỏi các lượt phục vụ hàng đợi tiếp theo, nhưng dữ liệu đang mở trên màn hình (*active view*) hoặc đã được nhân viên xem/sao chép trước lúc chặn không thể thu hồi chắc chắn (*Previously seen or copied data / active view limits cannot be recalled reliably*).
>
> *Đồng bộ với quy trình vận hành tại [operations_runbook.md](./operations_runbook.md) và Ma trận Tuân thủ RFP tại [rfp_requirement_compliance_matrix.md](../governance/rfp_requirement_compliance_matrix.md).*

## 3. `DATA_STEWARD` (Quản trị Dữ liệu)
- **Phạm vi dữ liệu:** Toàn cục cho tác vụ nạp và làm sạch dữ liệu.
- **Thao tác chính:**
  - Nạp 2 file CSV chuẩn hằng ngày (`enquiries_snapshot.csv` 22 cột, `outcome_events.csv` 14 cột).
  - Xử lý các dòng lỗi trong `data/quarantine/` và hàng đợi rà soát gộp trùng (`steward_review_queue`).
- **Giới hạn:** Không được chỉnh sửa đặc trưng sau `t0_time` hoặc sửa nhãn tương lai.

## 4. `MODEL_REVIEWER` (Kiểm định Mô hình)
- **Phạm vi dữ liệu:** Toàn cục cho tác vụ kiểm toán mô hình & giám sát.
- **Thao tác chính:**
  - Kiểm định rò rỉ dữ liệu, rà soát báo cáo Gate G1/G3 (`GET /api/v1/shadow/summary`).
  - Theo dõi drift hằng ngày (`GET /api/v1/monitoring/drift`), ép quay về `RULES_BASELINE` (`POST /api/v1/shadow/fallback`).
  - Xuất nhật ký kiểm toán bảo mật (`GET /api/v1/admin/audit-logs/export`).
- **Giới hạn:** Độc lập với đội Sales; không tự ý bật `auto_retrain_enabled`.

## 5. `ADMINISTRATOR` (Quản trị Hệ thống)
- **Phạm vi dữ liệu:** Toàn cục cho quản trị hệ thống, bảo mật và vận hành.
- **Thao tác chính:**
  - Cấp/thu hồi tài khoản nội bộ (`POST /admin/accounts`, giới hạn 20 người dùng) và thu hồi phiên.
  - Chạy diễn tập sự cố 4 giờ (`POST /api/v1/admin/incident-drill`), xuất audit log (`GET /api/v1/admin/audit-logs/export`).
  - Sao lưu 35 ngày, diễn tập khôi phục replay (`POST /api/v1/ops/recovery-drill`) và xuất gói thoát hệ thống (`src/ops/portable_exit.py`).
