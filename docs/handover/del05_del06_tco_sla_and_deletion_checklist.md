# Khung DEL 05 / DEL 06: Chi phí Vận hành (TCO 3 năm), SLA 99.5% & Checklist Xóa Dữ liệu (`PLPT-93`)

---

## 1. Khung năng lực & SLA vận hành (`DEL 05`)

| Thông số vận hành | Ngưỡng cam kết | Ghi chú kỹ thuật |
| :--- | :--- | :--- |
| **Lưu lượng thiết kế** | Tối đa **200.000 dòng/tháng** | Batch ingestion + Rules Baseline / Shadow Logistic Regression chạy thuần CPU, không cần GPU. |
| **Độ trễ tương tác** | `p95 <= 3.0 giây` (5 phiên đồng thời) | Đã tối ưu SQLite WAL + index + cache snapshot trong `src/services/queue_service.py`. |
| **Thời gian sẵn sàng (SLA)** | **99.5%** trong khung `08:00 – 17:00` giờ VN | Tương đương tối đa ~1.1 giờ gián đoạn/tháng trong giờ hành chính; `RTO <= 4h`, `RPO <= 24h`. |

---

## 2. Khung TCO 3 năm (`DEL 05`)

| Hạng mục chi phí | Ước tính quy mô | Ghi chú |
| :--- | :--- | :--- |
| **Hạ tầng Cloud tại Việt Nam (VM 2–4 vCPU, 4–8 GB RAM, SSD 50 GB + Backup)** | Chi phí hạ tầng nội địa cố định theo tháng | Lưu trữ 100% tại Việt Nam; không tốn chi phí GPU hay API LLM bên ngoài. |
| **Vận hành & Bảo trì định kỳ (Data Steward / Admin ~15–30 phút/ngày)** | Nhân sự nội bộ SongNhat / Team vận hành | Gồm nạp CSV, kiểm tra drift hằng ngày, xoay vòng backup 35 ngày và diễn tập định kỳ. |
| **Giấy phép phần mềm lõi** | `0 VNĐ` (Open-source stack) | Python, FastAPI, SQLite, Pandas, Scikit-learn, Pytest. |

---

## 3. Checklist Xóa / Rút Đồng ý Dữ liệu Chủ thể (`DEL 06` / `SEC 07`)

1. [ ] Tiếp nhận yêu cầu xóa/hạn chế xử lý từ Chủ sở hữu dữ liệu SongNhat (`Data Controller`).
2. [ ] Ghi nhận lệnh chặn/xóa vào `blocked_accounts` và `deletion_withdrawal_logs` (kèm `enquiry_id` / `account_key`, `reason`, `requested_by`, `requested_at`).
3. [ ] Chạy xóa bản ghi tương ứng trên `raw_enquiries`, `clean_enquiries` và kiểm tra xác nhận biến mất khỏi `GET /api/v1/workspace/queue`.
4. [ ] Xóa bản xuất thô liên quan quá 30 ngày (hoặc thu hồi ngay bản xuất đang lưu giữ theo Annex C).
5. [ ] Kiểm chứng chạy lại `restore_backup_with_restriction_replay()` đảm bảo **0 hồ sơ bị xóa/chặn tái xuất hiện** sau khi khôi phục backup 35 ngày.
6. [ ] Ghi nhận giới hạn `SEC 07`: không cam kết *machine unlearning* tuyệt đối trên artifact mô hình đã huấn luyện trước đó.
