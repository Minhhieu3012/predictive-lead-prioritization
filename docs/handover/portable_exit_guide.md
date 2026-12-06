# Hướng dẫn Thoát Hệ thống Trung lập & Công bố Phụ thuộc (`PLPT-93` / `Part 6` / `OPS 08` / `DEL 04` / `DEL 06`)

Tài liệu này hướng dẫn SongNhat xuất toàn bộ dữ liệu sạch, cấu trúc bảng (SQL + JSON) và cấu hình Rules/Model ra định dạng trung lập UTF-8 CSV/JSON bằng một lệnh duy nhất, đồng thời công bố đầy đủ phụ thuộc phần mềm/hạ tầng và phương án thay thế khi thoát theo `Part 6` & `DEL 06`, đảm bảo **không bị khóa chặt nhà cung cấp (*no vendor lock-in*)**.

---

## 1. Lệnh xuất gói thoát hệ thống (1 lệnh)

```powershell
py -c "from src.ops.portable_exit import export_portable_exit_bundle; print(export_portable_exit_bundle('data/songnhat.db', 'artifacts/exit_bundle'))"
```

Gói xuất tạo ra tại thư mục đích (triển khai trong [`src/ops/portable_exit.py`](../../src/ops/portable_exit.py)) gồm:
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

---

## 3. Công bố Phụ thuộc Độc quyền & Phương án Thay thế khi Thoát (*Proprietary Dependencies & Exit Alternatives* — `Part 6`, `DEL 06`)

> [!IMPORTANT]
> **Xác nhận `0` phụ thuộc độc quyền trong mã nguồn lõi (`proprietary_core_dependencies_count = 0`):** Toàn bộ mã nguồn lõi, pipeline nạp/làm sạch dữ liệu, Rules Engine, nhánh ứng viên Predictive ML (thuần CPU), API Workspace và bộ kiểm thử của SongNhat AI-02 được xây dựng **100% trên ngăn xếp mã nguồn mở và chuẩn web mở với `0 VND` chi phí bản quyền phần mềm lõi** — không sử dụng bất kỳ SDK SaaS đóng, cơ sở dữ liệu thương mại độc quyền, nền tảng GPU/CUDA độc quyền hay API LLM/GenAI bên thứ ba nào (đối chiếu [`requirements.txt`](../../requirements.txt) và [`pyproject.toml`](../../pyproject.toml)).

### 3.1. Bảng Công bố Toàn bộ Ngăn xếp Lõi (*Core Open-Source Stack* — `0` Phụ thuộc Độc quyền)

| STT | Thành phần / Thư viện lõi | Phiên bản yêu cầu | Giấy phép (*License*) | Vai trò trong hệ thống SongNhat AI-02 | Phụ thuộc độc quyền | Chi phí bản quyền |
| :-: | :--- | :--- | :--- | :--- | :---: | :---: |
| **1** | **Python** | `>= 3.11` | **PSF** (*Python Software Foundation License*) | Ngôn ngữ runtime chính cho toàn bộ backend, pipeline và bộ công cụ thoát trung lập (`stdlib-only`). | **Không (`0`)** | `0 VND` |
| **2** | **FastAPI** | `>= 0.110.0` | **MIT** | Khung REST API phục vụ Workspace, xác thực phiên HMAC-SHA256, RBAC 5 vai trò & Audit API ([`src/api/main.py`](../../src/api/main.py)). | **Không (`0`)** | `0 VND` |
| **3** | **Uvicorn** | `>= 0.29.0` | **BSD-3** (*BSD-3-Clause*) | Máy chủ ứng dụng ASGI chạy thuần CPU, nhẹ và độc lập nền tảng hạ tầng. | **Không (`0`)** | `0 VND` |
| **4** | **Pandas** | `>= 2.2.0` | **BSD-3** (*BSD-3-Clause*) | Kiểm định schema 2 file CSV, khử trùng lặp, tổng hợp độ phủ và xuất gói thoát UTF-8 CSV. | **Không (`0`)** | `0 VND` |
| **5** | **NumPy** | `>= 1.26.0` | **BSD-3** (*BSD-3-Clause*) | Tính toán ma trận, xây dựng đặc trưng pre-`t0` và huấn luyện ứng viên mô hình thuần CPU. | **Không (`0`)** | `0 VND` |
| **6** | **SciPy** | `>= 1.11.0` | **BSD-3** (*BSD-3-Clause*) | Tối ưu hóa L-BFGS-B (`train_candidates.py`) và thống kê đánh giá ngoại tuyến Gate G1. | **Không (`0`)** | `0 VND` |
| **7** | **HTTPX** | `>= 0.27.0` | **BSD-3** (*BSD-3-Clause*) | HTTP client chuẩn mở phục vụ kiểm thử tích hợp API tự động. | **Không (`0`)** | `0 VND` |
| **8** | **Pytest** | `>= 8.0.0` | **MIT** | Bộ khung chạy kiểm thử tự động & 40 Control Fixtures (`tests/`). | **Không (`0`)** | `0 VND` |
| **9** | **SQLite (`sqlite3`)** | Tích hợp Python stdlib | **Public Domain** | Cơ sở dữ liệu quan hệ đơn tệp chế độ WAL (`data/songnhat.db`), sao lưu WAL-safe 35 ngày. | **Không (`0`)** | `0 VND` |
| **10** | **Frontend Vanilla HTML / CSS / JS** | Chuẩn web mở (`frontend/index.html`, `app.js`, `styles.css`, `pipeline.js`, `gate_g1.js`, `sprint4.js`) | **Chuẩn mở W3C / ECMAScript** *(mã nguồn dự án bàn giao trọn vẹn cho SongNhat)* | Giao diện Workspace 5 vai trò & bảng giám sát chạy trực tiếp trên trình duyệt, không phụ thuộc CDN trả phí hay framework thương mại. | **Không (`0`)** | `0 VND` |

### 3.2. Công bố Phụ thuộc Hạ tầng / Vận hành Ngoài Lõi & Phương án Thay thế khi Thoát (*Exit Alternatives*)

Mặc dù mã nguồn lõi có **`0` phụ thuộc bản quyền độc quyền**, vận hành thực tế vẫn sử dụng các thành phần hạ tầng và nguồn dữ liệu bên ngoài lõi. Bảng dưới đây công bố minh bạch từng phụ thuộc ngoài lõi và **phương án thay thế cụ thể khi SongNhat chuyển đổi hoặc thoát hệ thống**:

| STT | Phụ thuộc ngoài lõi (Hạ tầng / Vận hành) | Bản chất & Phạm vi phụ thuộc | Phương án Thay thế khi Thoát (*Exit Alternatives* — Không khóa nhà cung cấp) | Tài liệu / Tạo tác hỗ trợ thoát |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Hạ tầng Cloud VN hosting VM** *(Compute, SSD Storage & kho Backup nội địa VN — `SEC 04`)* | Máy chủ ảo Linux/Windows đặt 100% tại Việt Nam để chạy tiến trình Uvicorn/FastAPI, lưu `data/songnhat.db` và bản sao lưu xoay vòng 35 ngày. **Không sử dụng dịch vụ PaaS/Serverless/AI API độc quyền của hãng Cloud.** | **Di chuyển nguyên trạng sang bất kỳ Linux VM hoặc máy chủ vật lý on-premise nào đặt tại Việt Nam** (Viettel IDC, VNPT Cloud, FPT Cloud, CMC Cloud hoặc phòng máy nội bộ SongNhat): cài Python `>= 3.11`, khôi phục mã nguồn từ kho lưu trữ bàn giao và nạp dữ liệu từ gói thoát trung lập UTF-8 CSV/JSON. | [`requirements.txt`](../../requirements.txt), [`pyproject.toml`](../../pyproject.toml), [`vietnam_compliance_and_subprocessor_dossier.md`](../governance/vietnam_compliance_and_subprocessor_dossier.md) |
| **2** | **Cơ sở dữ liệu cục bộ (`SQLite`) khi mở rộng hoặc chuyển đổi hệ quản trị** | Hệ thống đóng gói gọn nhẹ trên tệp SQLite WAL đơn tệp cho quy mô 20 người dùng / 5 phiên đồng thời / tối đa 200.000 lượt đánh giá/tháng. | **Chuyển đổi trực tiếp sang PostgreSQL, MySQL/MariaDB hoặc SQL Server** bằng chính bộ **`schema.sql`**, **`schema_ddl.json`** và 9 tệp UTF-8 CSV kèm mã băm SHA-256 trong gói thoát (`export_portable_exit_bundle()`), đọc xác minh độc lập qua `verify_bundle_with_neutral_reader()` mà không cần công cụ chuyển đổi độc quyền. | [`src/ops/portable_exit.py`](../../src/ops/portable_exit.py) (`schema.sql`, `schema_ddl.json`, `export_manifest.json`) |
| **3** | **CRM / ERP nguồn xuất cặp tệp CSV (`enquiries_snapshot.csv` & `outcome_events.csv`)** | Tích hợp lỏng thông qua hợp đồng 2 tệp UTF-8 CSV định kỳ (22 cột hồ sơ & 14 cột kết quả) — không gắn chặt vào API đóng hay plugin độc quyền của một nhà cung cấp CRM duy nhất. | **Giữ nguyên vận hành trên CRM hiện hữu hoặc thay thế bằng bất kỳ CRM nội địa/quốc tế nào** (MISA, FastWork, Dynamics 365, HubSpot, ERP tự xây) chỉ cần giữ nguyên ánh xạ cột xuất CSV theo đặc tả; toàn bộ dữ liệu sạch, nhật ký gộp trùng (`merge_audit_log.csv`) và lệnh chặn (`blocked_accounts.csv`) đều có thể nhập ngược về CRM đích. | [`us_03_cau_truc_2_file_csv.md`](../discovery/us_03_cau_truc_2_file_csv.md), `clean_enquiries.csv`, `blocked_accounts.csv` |
| **4** | **Mô hình xếp hạng tùy chỉnh (`Predictive ML` artifact — nếu được mở sau Gate G1)** | Mô hình bảng minh bạch (`plpt-logreg-v1.0.0` / Decision Tree) lưu trọng số, cấu hình tiền xử lý và ngưỡng cắt dưới dạng JSON chuẩn mở (`manifest.json` & `rules_and_model_manifest.json`). | **Thay thế tức thời bằng `RULES_BASELINE`** (`POST /api/v1/shadow/fallback` hoặc triển khai lại 4 luật cộng điểm tường minh từ `rules_and_model_manifest.json` ngay trong báo cáo BI/Excel/SQL nội bộ) **hoặc chuyển sang cấu hình hàng đợi trực tiếp trên CRM nội địa** mà không bị lệ thuộc vào nhà cung cấp phát triển ML. | `rules_and_model_manifest.json`, [`src/rules/rules_engine.py`](../../src/rules/rules_engine.py) |
| **5** | **Thiết bị vận hành, Reverse Proxy & Chứng chỉ TLS/Mạng nội bộ** | Máy chủ reverse proxy HTTPS, chứng chỉ TLS cho truy cập nội bộ SongNhat, VPN/tường lửa văn phòng và máy tính nhân viên truy cập Workspace. | **Thay thế tự do bằng bất kỳ reverse proxy mã nguồn mở nào** (Nginx, Caddy, HAProxy) và chứng chỉ chuẩn X.509/ACME (Let's Encrypt hoặc CA nội địa VN); người dùng cuối chỉ cần trình duyệt chuẩn (Chrome/Edge/Firefox) và không phải cài đặt phần mềm client độc quyền. | [`operations_runbook.md`](./operations_runbook.md), [`del05_del06_tco_sla_and_deletion_checklist.md`](./del05_del06_tco_sla_and_deletion_checklist.md) |

> *Tài liệu liên kết đồng bộ:* [del05_del06_tco_sla_and_deletion_checklist.md](./del05_del06_tco_sla_and_deletion_checklist.md) (Chi phí xuất dữ liệu `0 VND` & TCO 3 năm), [operations_runbook.md](./operations_runbook.md) (Sổ tay vận hành & khôi phục) và [pilot_evidence_and_gate_g3_g4_dossier.md](../governance/pilot_evidence_and_gate_g3_g4_dossier.md) (Hồ sơ Gate G3/G4).
