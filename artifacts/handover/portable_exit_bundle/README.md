# Portable Exit Bundle (`OPS 08` / `DEL 04`)

Thư mục này là nơi sinh **gói thoát/bàn giao hệ thống định dạng trung lập** (UTF-8 CSV + `schema.sql` + `schema_ddl.json` + `rules_and_model_manifest.json` + `export_manifest.json` kèm mã băm SHA-256) khi vận hành hoặc khi kết thúc hợp đồng.

## Vì sao không commit gói thoát lên Git?

- `.gitignore` chặn toàn bộ `*.csv` và `artifacts/handover/portable_exit_bundle/*` (chỉ giữ lại `README.md`) nhằm **tránh lộ dữ liệu khách hàng/vận hành thật** và **tránh lệch checksum** (nếu chỉ commit `export_manifest.json` mà thiếu 9 tệp CSV thì `verify_bundle_with_neutral_reader` sẽ báo `MISSING:*.csv`).
- Khi cần bàn giao hoặc kiểm chứng độc lập, Administrator sinh trực tiếp gói thoát mới nhất từ cơ sở dữ liệu vận hành (`data/songnhat.db`).

## 1. Sinh gói thoát bằng 1 lệnh

### Cách A — Chạy trực tiếp bằng Python CLI

```bash
python -c "from src.ops.portable_exit import export_portable_exit_bundle; print(export_portable_exit_bundle('data/songnhat.db', 'artifacts/handover/portable_exit_bundle'))"
```

### Cách B — Gọi API vận hành (quyền `ADMINISTRATOR` / `ops:exit_export`)

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/ops/portable-exit" \
  -H "Authorization: Bearer <ADMIN_JWT_TOKEN>" \
  -H "Content-Type: application/json" \
  -d "{}"
```

*(API tự động kiểm tra khóa phục hồi/độ tươi dữ liệu, xuất gói vào `artifacts/handover/portable_exit_bundle/`, chạy trình đọc kiểm chứng trung lập và ghi nhật ký vào `security_audit_logs`.)*

## 2. Kiểm chứng độc lập bằng Neutral Reader (chỉ dùng Python stdlib)

`verify_bundle_with_neutral_reader` chỉ dùng thư viện chuẩn Python (`csv`, `hashlib`, `json`, `pathlib`) — không phụ thuộc `pandas`, `FastAPI` hay `SQLite` — để xác minh 100% SHA-256, số dòng từng bảng và đọc sạch UTF-8 tiếng Việt:

```bash
python -c "from src.ops.portable_exit import verify_bundle_with_neutral_reader; print(verify_bundle_with_neutral_reader('artifacts/handover/portable_exit_bundle'))"
```

Kết quả đạt chuẩn khi trả về `"verified": True`, `"checksum_mismatches": []` và `"row_count_mismatches": []`.
