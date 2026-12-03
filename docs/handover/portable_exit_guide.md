# Hướng dẫn Thoát Hệ thống Trung lập (`PLPT-93` / `OPS 08` / `DEL 04`)

Tài liệu này hướng dẫn SongNhat xuất toàn bộ dữ liệu sạch, cấu trúc bảng (SQL + JSON) và cấu hình Rules/Model ra định dạng trung lập UTF-8 CSV/JSON bằng một lệnh duy nhất, đảm bảo không bị khóa chặt nhà cung cấp (*no vendor lock-in*).

---

## 1. Lệnh xuất gói thoát hệ thống (1 lệnh)

```powershell
py -c "from src.ops.portable_exit import export_portable_exit_bundle; print(export_portable_exit_bundle('data/songnhat.db', 'artifacts/exit_bundle'))"
```

Gói xuất tạo ra tại thư mục đích gồm:
- Các bảng sạch định dạng UTF-8 CSV (`clean_enquiries.csv`, `raw_outcomes.csv`, `merge_audit_log.csv`, `blocked_accounts.csv`, `deletion_withdrawal_logs.csv`, `staff_review_logs.csv`, `staff_override_logs.csv`, `shadow_score_logs.csv`, `recovery_audit_logs.csv`) — **tự động loại bỏ mọi cột `*_DO_NOT_USE`**.
- `schema.sql` và `schema_ddl.json`: toàn bộ câu lệnh DDL tạo bảng SQLite.
- `rules_and_model_manifest.json`: thông số Rules Baseline và manifest ứng viên ML.
- `export_manifest.json` (kèm bản tương thích `exit_manifest.json`): danh sách file, `row_count` và `sha256` từng file.

---

## 2. Kiểm chứng độc lập chỉ dùng thư viện chuẩn Python (`OPS 08`)

```powershell
py -c "from src.ops.portable_exit import verify_bundle_with_neutral_reader; print(verify_bundle_with_neutral_reader('artifacts/exit_bundle'))"
```

Hàm `verify_bundle_with_neutral_reader()` chỉ sử dụng thư viện chuẩn Python (`csv`, `json`, `hashlib`, `pathlib`) để xác nhận:
1. Toàn bộ file tiếng Việt UTF-8 đọc sạch, không lỗi mã hóa.
2. Số dòng thực tế khớp 100% với `export_manifest.json`.
3. Giá trị băm `SHA-256` của từng file khớp 100%.
