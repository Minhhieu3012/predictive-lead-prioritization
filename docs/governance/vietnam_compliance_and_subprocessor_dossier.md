# Hồ sơ Tuân thủ Pháp lý Việt Nam & Nhà thầu phụ (`PLPT-89` / `SEC 03`, `SEC 04`, `VN 05`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Căn cứ đối chiếu:**
  * [`docs/discovery/us_04_bao_mat_va_phap_ly_vietnam.md`](../discovery/us_04_bao_mat_va_phap_ly_vietnam.md)
  * [`artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md`](../../artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md)
* **Trạng thái:** `ĐÃ CHỐT QUY TẮC NỀN TẢNG (v1.0.0-handover) — Ô ĐỊNH DANH THỰC TẾ CHỜ MỞ GATE G2 DỮ LIỆU THẬT`

---

## 1. Ma trận Phân định Vai trò Pháp lý (`SEC 03`, Luật 91/2025/QH15 & NĐ 356/2025/ND-CP)

| Vai trò pháp lý | Chủ thể đảm nhiệm | Nghĩa vụ & Giới hạn bắt buộc |
| :--- | :--- | :--- |
| **Bên kiểm soát dữ liệu (`Data Controller`)** | **SongNhat (Purchaser)** | Quyết định mục đích, phạm vi, căn cứ pháp lý xử lý dữ liệu B2B; thực hiện quyền/nghĩa vụ đối với chủ thể dữ liệu và phê duyệt bằng văn bản trước khi dùng dữ liệu thật. |
| **Bên xử lý dữ liệu (`Data Processor`)** | **Team triển khai (Team 08)** & hạ tầng lưu trữ được phê duyệt | Chỉ xử lý dữ liệu theo đúng chỉ dẫn bằng văn bản của SongNhat; nghiêm cấm tái sử dụng dữ liệu cho mục đích khác hoặc huấn luyện AI công cộng. |

---

## 2. Điều kiện Lưu trữ tại Việt Nam & Lưu ý Miễn trừ Pháp lý (`SEC 03`, `SEC 04`)

1. **Lưu trữ & xử lý 100% tại Việt Nam:** Toàn bộ dữ liệu vận hành (`data/songnhat.db`), nhật ký kiểm toán (`security_audit_logs`), bản sao lưu xoay vòng 35 ngày (`data/backups/`) và bản xuất trung lập bắt buộc lưu trữ, xử lý và sao lưu **100% trong lãnh thổ Việt Nam**; nghiêm cấm chuyển dữ liệu xuyên biên giới và nghiêm cấm sử dụng LLM/AI ngoài cho lõi chấm điểm.
2. **Không tự động miễn trừ nghĩa vụ pháp lý:** Dù hệ thống chỉ phục vụ sắp xếp thứ tự nội bộ B2B (`Human-in-the-loop`, không dùng LLM/GenAI, không thuộc nhóm AI rủi ro cao theo QĐ 33/2026/QĐ-TTg) và đặt máy chủ tại Việt Nam, việc sử dụng nội bộ **không tự thân miễn trừ** nghĩa vụ tuân thủ Luật 91/2025/QH15, Luật 134/2025/QH15 và Luật 116/2025/QH15. Chủ sở hữu Pháp lý & Bảo mật SongNhat vẫn phải ký duyệt chính thức trước khi nạp dữ liệu `REAL`.
3. **Giới hạn xóa dữ liệu (`SEC 07`):** Khi có yêu cầu xóa/rút đồng ý, hệ thống xóa trên bảng vận hành và tái áp dụng qua `restore_backup_with_restriction_replay()`, nhưng không cam kết *machine unlearning* tuyệt đối trên artifact mô hình đã huấn luyện.

---

## 3. Các quy tắc đã chốt & Ô thông tin chờ mở Gate G2 dữ liệu thật (`SEC 03`, `SEC 04`, `SEC 08`, Part 9)

| Hạng mục | Quy tắc đã chốt (Sprint 5) | Ô thông tin thực tế |
| :--- | :--- | :--- |
| **Sự cố dữ liệu / kiểm soát chấm điểm nghiêm trọng (`SEC 08` — RFP Trang 9)** | Hạn thông báo chính thức cho **SongNhat (Purchaser)** trong **`<= 4 giờ trôi qua` (*elapsed hours*)** kể từ lúc nhận biết sự cố (kết hợp kiểm soát khoanh vùng & chốt nhật ký nội bộ trong Giờ 0–2: Giờ 0–1 khóa API/export bằng `HOLD_STALE_DATA`; Giờ 1–2 chốt `security_audit_logs`, block tài khoản liên quan và cảnh báo Delivery Lead/Admin; diễn tập gắn cờ `is_drill = true`). | Đã áp dụng chuẩn trong [`src/security/incident_hold.py`](../../src/security/incident_hold.py) & diễn tập tại [`artifacts/gate_g3/incident_drill_report.md`](../../artifacts/gate_g3/incident_drill_report.md). |
| **Lỗi vận hành nghiêm trọng trong sản xuất (Part 9 — RFP Trang 11 / `DEL 06`)** | Áp dụng cho hỗ trợ vận hành sản xuất trong khung giờ **`08:00–17:00` giờ Việt Nam** các ngày làm việc thỏa thuận: xác nhận (*acknowledge*) trong **`<= 2 giờ làm việc` (*covered hours*)** và mục tiêu khoanh vùng (*containment*) trong **`<= 4 giờ làm việc` (*covered hours*)** — tách biệt hoàn toàn với đồng hồ *elapsed hours* của `SEC 08`. | Khung hỗ trợ & SLA sẵn sàng 99.5% ghi tại [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md); chốt điều khoản hợp đồng trước Production. |
| **Hạ tầng Cloud Việt Nam & Subprocessor (`SEC 04`)** | Khóa nguyên tắc lưu trữ, xử lý và sao lưu **100% tại Việt Nam**, cấm chuyển dữ liệu xuyên biên giới và cấm dùng LLM/AI ngoài cho lõi chấm điểm. | **Tên nhà cung cấp Cloud / Region VN & danh sách Subprocessor thực tế:** `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]` |
| **Đầu mối nhận thông báo sự cố phía SongNhat (`SEC 08`)** | Chốt theo vai trò **Privacy & Security Owners + Purchaser Sponsor / Sales Owner**, kênh liên hệ `OFFICIAL_EMAIL` + hotline khẩn cấp. | **Họ tên & liên hệ cụ thể:** `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]` |
