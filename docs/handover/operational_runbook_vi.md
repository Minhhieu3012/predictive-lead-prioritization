# Sổ Tay Vận Hành Hệ Thống (`08:00–17:00` Giờ Việt Nam)

## 1. Khung Giờ Hỗ Trợ & Thực Thi Batch Hằng Ngày
- **Giờ hỗ trợ chuẩn:** `08:00–17:00` giờ Việt Nam (GMT+7), các ngày làm việc thỏa thuận.
- **Quy trình batch hằng ngày:** Chạy kiểm tra đầu ca (`08:00`), xác thực dữ liệu CSV đầu vào, đối soát khử trùng lặp (`deduplication`), kiểm tra `RULES_BASELINE` và artifact ML trong `artifacts/models/`, đối chiếu cấu hình biến môi trường theo `.env.example` và đường dẫn `scripts/dev/`, `scripts/audit/`.

## 2. Xử Lý Dữ Liệu Cũ (`Stale-Data Hold`) & Chuyển Về `RULES_BASELINE`
- Khi phát hiện dữ liệu đầu vào bị trễ/cũ (`stale data`), đưa hệ thống về trạng thái **hold**, ghi log sự cố và báo ngay cho `DATA_STEWARD` cùng `SUPERVISOR` để rà soát nguồn dữ liệu trước khi mở lại hàng đợi.
- Khi mô hình ML gặp sự cố hoặc không đạt điều kiện sử dụng, chuyển an toàn sang **`RULES_BASELINE`** và kiểm tra lại file manifest/artifact trong `artifacts/models/`.

## 3. Liên Tục Khẩn Cấp (`TIER_0`) Khi Gián Đoạn Hệ Thống
- Khi xảy ra sự cố gián đoạn nghiêm trọng (`TIER_0`), kích hoạt ngay quy trình xử lý thủ công ưu tiên theo danh sách khách hàng/lead khẩn cấp, đảm bảo vận hành liên tục và không trì hoãn xử lý yêu cầu gấp.
- Tham chiếu mục tiêu SLA (`DEL 06`): Availability `99.5%`, sự cố nghiêm trọng `2h` tiếp nhận / `4h` khắc phục, `RTO <= 4h`, `RPO <= 24h`.

## 4. Quy Tắc Xóa Dữ Liệu & Xử Lý Artifact (`SEC 07`)
- Dọn sạch artifact tạm/cục bộ (`structure.txt`, `.vscode/` bị bỏ qua qua `.gitignore`) và mọi thao tác xóa dữ liệu hoặc thu hồi bản sao phải tuân thủ quy tắc bảo mật `SEC 07`, có ghi nhận kiểm toán đầy đủ.
- Khi có yêu cầu hạn chế hoặc xóa dữ liệu, phải ghi nhận sự kiện vào ledger tương ứng (`blocked_accounts`, `deletion_withdrawal_logs`) để có thể đối soát và replay sau khi khôi phục backup.
-  Sau khi khôi phục backup, replay các sự kiện BLOCK/DELETE có trong hai ledger nguồn; xác minh database diễn tập không còn bản ghi thuộc phạm vi các sự kiện đã replay xuất hiện trở lại.
- Không cam kết xóa tuyệt đối ảnh hưởng của dữ liệu khỏi trọng số hoặc artifact mô hình đã huấn luyện (*perfect machine unlearning*). Phải đánh giá artifact liên quan và quyết định thu hồi, thay thế hoặc huấn luyện lại theo phê duyệt phù hợp.

## 5. Diễn Tập Khôi Phục Backup (`PLPT-85` / `PLPT-86`)

### 5.1. Điều kiện và quyền thực hiện
- Chỉ tài khoản có vai trò `ADMINISTRATOR` được gọi API `POST /api/v1/ops/recovery-drill`.
- Backup phải nằm trong `data/backups/`; API chỉ nhận tên file, không nhận đường dẫn tùy ý.
- Phải cung cấp SHA-256 mong đợi để xác minh tính toàn vẹn của backup.
- Database nguồn phải có đủ hai ledger `blocked_accounts` và `deletion_withdrawal_logs`. Nếu thiếu ledger, API trả về `409 LEDGER_NOT_READY`; không tự tạo ledger rỗng để thay thế dữ liệu lịch sử.

### 5.2. Thực hiện và xác minh
- Mỗi lần diễn tập sử dụng một database đích riêng trong `data/recovery_drills/`; không ghi đè hoặc chỉnh sửa database nguồn.
- Khôi phục snapshot, replay các sự kiện BLOCK/DELETE từ hai ledger, sau đó xác minh số bản ghi được replay và số bản ghi tái xuất hiện (*resurfacing records*).
- Ghi kết quả vào `recovery_audit_logs`, bao gồm thời điểm diễn tập, người thực hiện, checksum, thời gian RTO, tuổi backup/RPO, số lượng sự kiện replay và trạng thái xác minh.
- Mục tiêu: `RTO <= 4 giờ`, `RPO <= 24 giờ`. Chỉ release maintenance hold của database diễn tập khi cả hai mục tiêu SLA đều đạt và quá trình xác minh hoàn tất.
- Nếu RTO/RPO không đạt hoặc RPO không xác định được, giữ maintenance hold trên database diễn tập và ghi nhận trạng thái tương ứng trong audit log.

### 5.3. Giới hạn xác minh và báo cáo
- Phạm vi xác minh chỉ bao gồm các sự kiện có trong hai ledger nguồn được đọc tại thời điểm diễn tập; không tuyên bố đã xác minh toàn bộ lịch sử nếu chưa có bằng chứng đầy đủ.
- `serving_endpoints_unlocked` chỉ phản ánh trạng thái maintenance hold của database diễn tập, không xác nhận trạng thái endpoint production.
- Không sử dụng kết quả recovery drill để tuyên bố đã đạt *perfect machine unlearning* hoặc đã xóa tuyệt đối dữ liệu khỏi mọi artifact mô hình đã huấn luyện.
- Lưu lại `drill_id`, kết quả API và bản ghi audit làm bằng chứng kiểm thử; báo cáo rõ mọi ledger còn thiếu hoặc giới hạn dữ liệu lịch sử.