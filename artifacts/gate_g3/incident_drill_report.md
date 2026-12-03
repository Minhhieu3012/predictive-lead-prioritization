# Báo cáo Diễn tập Ứng phó Sự cố 4 Giờ (`DRILL-20261203T222311`)

- **Phân loại:** `DIỄN TẬP (is_drill = true)` — tách biệt hoàn toàn với sự cố sản xuất thật.
- **Mã sự cố giả lập (`incident_id`):** `1` | **Mức độ:** `HIGH` | **Mã khóa:** `HOLD_STALE_DATA`
- **Người kích hoạt:** `admin_sprint5` | **Đạt SLA 4 giờ:** `True`
- **SHA-256 JSON Report:** `07dda90b5c8aba8d9d15ff4d0c8ccdfa5ff661372509dab1fb5327ff7a9abc3b`

## Diễn biến 3 giai đoạn chuẩn SEC 08
1. **Giờ 0–1 (Khoanh vùng):** Kích hoạt `HOLD_STALE_DATA` khóa API/export lúc `2026-12-03T22:23:11+07:00`.
2. **Giờ 1–2 (Chốt log & Chặn):** Bảo toàn `1` dòng `security_audit_logs` và chặn khẩn cấp tài khoản diễn tập `ACCT-DRILL-SEC08` lúc `2026-12-03T23:53:11+07:00`.
3. **Giờ 2–4 (Thông báo & Báo cáo):** Ghi nhận thông báo Purchaser lúc `2026-12-04T01:08:11+07:00` (hạn chót `2026-12-04T02:23:11+07:00` — đạt SLA `<= 4h`).

## Trạng thái mở khóa sau diễn tập: `RESOLVED`

## Ranh giới SLA 2h vs 4h & Ô chờ Gate G2 dữ liệu thật (SEC 03 / SEC 04 / SEC 08)
- **SLA 2h nội bộ:** Giờ 0–1 khóa API/export (`HOLD_STALE_DATA`), Giờ 1–2 chốt `security_audit_logs`, block tài khoản & cảnh báo Delivery Lead/Admin.
- **SLA 4h hợp đồng:** Báo cáo chính thức cho SongNhat (Purchaser) trong `<= 4h`.
- **Cloud VN & Subprocessor thực tế:** Lưu trữ 100% tại VN; tên nhà cung cấp/region `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]`.
- **Đầu mối SongNhat:** Privacy & Security Owners + Purchaser Sponsor / Sales Owner (`OFFICIAL_EMAIL` + hotline); liên hệ cụ thể `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]`.
