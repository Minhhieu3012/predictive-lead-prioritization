# Hướng dẫn Vận hành Theo 5 Vai trò RBAC (`PLPT-93` / `DEL 04` / Part 9)

Hệ thống áp dụng xác thực phiên HMAC-SHA256 (`POST /auth/login`), giới hạn tối đa **5 phiên đồng thời** trên danh bạ **20 tài khoản nội bộ**, chặn tuyệt đối Direct URL và header `X-User-Role` thô.

---

## 0. Nguyên tắc Diễn giải Điểm số & Ranh giới Quyền hạn Bắt buộc (`MOD 05`, `USR 04`, `USR 05`, Gate G2)

> **Đồng bộ 100% với Biên bản Xác nhận Đào tạo Gate G2 ([`gate_g2_user_training_signoff.md`](../../artifacts/gate_g2/gate_g2_user_training_signoff.md)):** Mọi người dùng trong 5 vai trò RBAC bắt buộc nắm vững sự khác biệt giữa 3 khái niệm hiển thị trên Workspace và ranh giới quyền hạn nghiệp vụ trước khi thao tác:

### A. Phân biệt Thứ hạng ưu tiên (`Ordinal Rank`), Xác suất (`Probability`) và Điểm quy tắc (`Rules Score`)

| Khái niệm hiển thị | Bản chất kỹ thuật & Ý nghĩa sử dụng | Cảnh báo chống hiểu sai |
| :--- | :--- | :--- |
| **Thứ hạng ưu tiên (`Ordinal Rank` — `model_rank` / `final_work_order`)** | Vị trí sắp xếp tương đối (`#1, #2, ...`) trong danh sách hồ sơ của ngày làm việc theo công suất `K` (`final_work_order` đã áp đặt tầng bắt buộc `TIER_0` và suất khám phá 10% lên trên `model_rank`). | Thứ hạng ưu tiên **chỉ dùng để sắp thứ tự rà soát nội bộ**; **không** phải xác suất chốt đơn tuyệt đối và **không** chứng minh quan hệ nhân quả về doanh thu (*offline lift != causal revenue*). |
| **Xác suất hiệu chuẩn (`Probability` — chỉ bật nếu qua Gate G1 `REAL`)** | Ước lượng xác suất đạt chuẩn Rubric trong đúng khung **60 ngày dương lịch**, chỉ được phép hiển thị khi mô hình vượt qua Gate G1 trên dữ liệu thật và kèm kiểm định hiệu chuẩn (`Brier skill` & `reliability plots`). | Khi hệ thống đang ở chế độ `RULES_BASELINE`, **không hiển thị** xác suất chốt đơn; không tự quy đổi thứ hạng hoặc điểm quy tắc sang phần trăm `%` cơ hội thắng. |
| **Điểm quy tắc (`Rules Score` — đơn vị `points`, thang `0–100`)** | Điểm tổng hợp minh bạch từ 4 tiêu chí nghiệp vụ (`product_fit`, `spec_completeness`, `enquiry_age`, `sla_urgency`, phiên bản `rules-baseline-v1.0.0`), luôn là đường ray mặc định & fallback an toàn. | Điểm `80` nghĩa là **80 điểm quy tắc** (*80 points*), **TUYỆT ĐỐI KHÔNG** có nghĩa là `80%` xác suất chốt đơn hay `80%` cơ hội thắng. |

### B. Ranh giới Quyền hạn & Nghĩa vụ Xác minh Quyền Liên hệ Gốc (`USR 04`, `USR 05`)

1. **Hệ thống KHÔNG cấp quyền nghiệp vụ hay thương mại:** Thứ hạng ưu tiên, điểm quy tắc hoặc xác suất **KHÔNG cấp quyền định giá, KHÔNG cấp quyền phê duyệt tín dụng, KHÔNG cấp quyền ký hợp đồng và KHÔNG cấp quyền liên hệ khách hàng**. Hệ thống chỉ là công cụ hỗ trợ ra quyết định nội bộ (*Human-in-the-loop*), tuyệt đối không tự động gọi điện/nhắn tin/gửi email hay ghi đè CRM gốc.
2. **Bắt buộc tự kiểm tra quyền liên hệ gốc (*Authoritative Contact Permission*) trên CRM:** Trước khi thực hiện bất kỳ thao tác liên hệ khách hàng nào (kể cả khi hồ sơ đứng vị trí `#1` trên hàng đợi), nhân viên Kinh doanh **bắt buộc tự kiểm tra lý do xếp hạng, thông tin còn thiếu và xác minh quyền liên hệ gốc hợp pháp trên hệ thống CRM chuẩn của SongNhat**, sau đó mới xác nhận cờ `contact_permission_verified = true` trên Workspace.
3. **Xử lý `Unscored`, `Overdue 2BD`, `Override` và `HOLD_STALE_DATA`:**
   - Không tự ý bỏ qua hồ sơ `unscored` hoặc hồ sơ nằm ngoài `Top-K` (`include_overflow=true`).
   - `SUPERVISOR` rà soát mọi hồ sơ quá hạn `2 ngày làm việc` (`is_overdue_2bd`) chưa có lần duyệt đầu tiên.
   - Ghi đè thứ tự (`OVERRIDE_PRIORITY`) bắt buộc chọn mã lý do & giải trình; nhật ký ghi đè (`staff_override_logs`) chỉ là phản hồi vận hành, **không bao giờ** được dùng làm nhãn huấn luyện (`USR 06`).
   - Khi phát hiện yêu cầu ngừng liên hệ hoặc sự cố dữ liệu quá hạn 24 giờ (`HOLD_STALE_DATA`), thực hiện chặn khẩn cấp tại chỗ và báo cáo theo quy trình sự cố **4 giờ trôi qua (`SEC 08`)**.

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
  - Ghi nhận biến động mùa vụ hoặc thay đổi kênh tiếp nhận (`OPS 06`) qua `POST /api/v1/monitoring/context-notes` và kiểm tra tỷ trọng kênh tại `GET /api/v1/monitoring/drift` (hệ thống luôn khóa cứng `auto_retrain_enabled = false`).
- **Giới hạn:** Không được chỉnh sửa đặc trưng sau `t0_time` hoặc sửa nhãn tương lai; không được xuất nhật ký bảo mật (`HTTP 403`).

## 4. `MODEL_REVIEWER` (Kiểm định Mô hình)
- **Phạm vi dữ liệu:** Toàn cục cho tác vụ kiểm toán mô hình & giám sát.
- **Thao tác chính:**
  - Kiểm định rò rỉ dữ liệu, rà soát báo cáo Gate G1/G3 (`GET /api/v1/shadow/summary`) và rà soát phân khúc `SEC 05`.
  - Theo dõi drift, tỷ trọng kênh (`CHANNEL_MIX_SHIFT >= 10 pp`) và bối cảnh mùa vụ hằng ngày (`GET /api/v1/monitoring/drift`), ghi chú biến động mùa vụ/kênh (`POST /api/v1/monitoring/context-notes`), ép quay về `RULES_BASELINE` (`POST /api/v1/shadow/fallback`).
  - Xuất nhật ký kiểm toán bảo mật (`GET /api/v1/admin/audit-logs/export`).
- **Giới hạn:** Độc lập với đội Sales; không tự ý bật `auto_retrain_enabled`.

## 5. `ADMINISTRATOR` (Quản trị Hệ thống)
- **Phạm vi dữ liệu:** Toàn cục cho quản trị hệ thống, bảo mật và vận hành.
- **Thao tác chính:**
  - Cấp/thu hồi tài khoản nội bộ (`POST /admin/accounts`, giới hạn 20 người dùng) và thu hồi phiên.
  - Chạy diễn tập sự cố 4 giờ (`POST /api/v1/admin/incident-drill`), xuất audit log (`GET /api/v1/admin/audit-logs/export`), ghi nhận sự kiện mùa vụ/kênh (`POST /api/v1/monitoring/context-notes`).
  - Sao lưu xoay vòng 35 ngày, diễn tập khôi phục replay (`POST /api/v1/ops/recovery-drill` với `RTO <= 4h`, `RPO <= 24h`, sẵn sàng `99.5%`) và xuất gói thoát hệ thống (`src/ops/portable_exit.py`).

---

## 6. Ghi nhận Biến động Mùa vụ/Kênh (`OPS 06`) & Quy trình Phân loại Thủ công Dự phòng (`Part 9` & Annex D)

### A. Ghi nhận Biến động Mùa vụ và Kênh tiếp nhận (`OPS 06`)
- Khi phát sinh mùa cao điểm (Tết Nguyên Đán, cuối quý, hội chợ triển lãm) hoặc thay đổi kênh tiếp nhận (`Website`, `Email`, `Phone`, `Trade Fair`, `Referral`, `Zalo`), các vai trò **`DATA_STEWARD`**, **`MODEL_REVIEWER`** hoặc **`ADMINISTRATOR`** kiểm tra cảnh báo trên `GET /api/v1/monitoring/drift` và ghi chú ngữ cảnh chính thức qua `POST /api/v1/monitoring/context-notes` (`SALES_READER` và `SUPERVISOR` báo cho `DATA_STEWARD`/`MODEL_REVIEWER` để ghi nhận, không trực tiếp ghi vào endpoint này — trả `HTTP 403`).
- **Khóa cứng `auto_retrain_enabled = false`:** Mọi cảnh báo biến động mùa vụ/kênh không bao giờ kích hoạt tự động huấn luyện lại mô hình.

### B. Quy trình Phân loại Thủ công Dự phòng & Xử lý Dịch vụ Khẩn cấp (`Part 9` & chú thích Annex D)
- **Khi nào áp dụng:** Ngay khi hệ thống AI-02 bị gián đoạn, đang khóa sự cố **`INCIDENT_HOLD` (4 giờ)**, khóa dữ liệu cũ quá 24 giờ (`HOLD_STALE_DATA` / `HTTP 423`), hoặc đang khóa khôi phục bản sao lưu (**`HOLD_RESTORE_IN_PROGRESS` / `HTTP 503`**).
- **Hành động bắt buộc của `SALES_READER` & `SUPERVISOR`:**
  1. Chuyển ngay sang **phân loại thủ công (*manual triage*) trực tiếp trên CRM/ERP nguồn** và các kênh tiếp nhận gốc, **không chờ hệ thống AI-02 mở lại**.
  2. **Xử lý ngay mọi yêu cầu dịch vụ/khẩn cấp (`TIER_0` / `urgent`, thay thế khẩn cấp, hồ sơ sát hạn hợp đồng)** theo đúng SLA hiện hữu của SongNhat.
  3. Vẫn bắt buộc tự kiểm tra quyền liên hệ gốc hợp pháp trên CRM trước khi liên hệ khách hàng và ghi lại các hồ sơ đã xử lý/ngừng liên hệ.
- **Đối chiếu đồng bộ lại khi dịch vụ khôi phục:**
  1. `ADMINISTRATOR` thông báo dịch vụ đã mở khóa và ổn định; `DATA_STEWARD` nạp bản xuất CSV mới nhất từ CRM nguồn (không ghi đè trạng thái mới hơn theo `DAT 07`).
  2. `SUPERVISOR` và `SALES_READER` đối chiếu các hồ sơ đã xử lý thủ công (cập nhật trạng thái rà soát hoặc thực hiện chặn khẩn cấp `POST /api/v1/workspace/block` nếu có yêu cầu rút đồng ý phát sinh trong thời gian gián đoạn) để đồng bộ 100% giữa CRM nguồn và hàng đợi AI-02 (chi tiết tại [operations_runbook.md](./operations_runbook.md) Mục 6).
