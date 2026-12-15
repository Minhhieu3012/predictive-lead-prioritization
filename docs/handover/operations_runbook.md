# Sổ tay Vận hành & Khôi phục Hệ thống (`PLPT-93` / `DEL 04` / `OPS 06` / `OPS 07` / `Part 9`)

* **Khung giờ vận hành chuẩn:** `08:00 – 17:00` (giờ Việt Nam, `UTC+7`), Thứ Hai – Thứ Sáu (trừ ngày lễ trong [`src/config/vn_holidays.py`](../../src/config/vn_holidays.py)).
* **Mục tiêu sẵn sàng (SLA — Part 7 & Annex D):** **`99.5%`** trong giờ làm việc `08:00 – 17:00` giờ Việt Nam (`AVAILABILITY_TARGET_PCT = 99.5`), **`RTO <= 4 giờ`**, **`RPO <= 24 giờ`**, lưu trữ bản sao lưu SQLite WAL-safe xoay vòng **`35 ngày`** ([`src/ops/backup_restore.py`](../../src/ops/backup_restore.py)).

---

## 1. Quy trình vận hành hằng ngày (08:00 – 17:00 giờ VN)

1. **08:00 – 08:30 (Nạp dữ liệu & Kiểm tra độ tươi):**
   - Data Steward chạy `py -m src.ingest.csv_validator` và `py -m src.ingest.deduplicator` từ `enquiries_snapshot.csv` & `outcome_events.csv`.
   - Kiểm tra hàng đợi `Quarantine` và `steward_review_queue`.
   - Nếu dữ liệu nguồn cũ hơn `24 giờ`, hệ thống tự động khóa hàng đợi với trạng thái `HOLD_STALE_DATA` (`HTTP 423`).
2. **08:30 – 16:30 (Phục vụ Sales, Giám sát Drift & Biến động Mùa vụ/Kênh `OPS 06`):**
   - Kiểm tra `GET /api/v1/monitoring/drift`: xác nhận `score_coverage_pct >= 90%`, không có cảnh báo thiếu dữ liệu tăng `>= 10 pp`, theo dõi tỷ trọng kênh (`channel_mix_distribution`, cảnh báo `CHANNEL_MIX_SHIFT >= 10 pp`), bối cảnh mùa vụ/lễ Tết VN (`seasonality_and_channel_context`), và **`auto_retrain_enabled = false`**.
   - Khi có sự kiện mùa vụ hoặc thay đổi kênh tiếp nhận, ghi nhận chính thức qua `POST /api/v1/monitoring/context-notes` (xem Mục 5).
   - Theo dõi `GET /api/v1/admin/security-readiness` và `GET /api/v1/admin/incident-hold`.
3. **16:30 – 17:00 (Sao lưu xoay vòng 35 ngày):**
   - Administrator chạy `create_sqlite_backup("data/songnhat.db", "data/backups")` để tạo bản sao lưu WAL-safe kèm SHA-256 và tự động dọn bản quá `35 ngày` theo Annex C.

### 1.1. Lịch chạy tự động hằng ngày ([`scripts/ops/run_daily_ops.py`](../../scripts/ops/run_daily_ops.py) — `OPS 06` / `OPS 07` / `OPS 08`)

Để tự động hóa đồng bộ 3 tác vụ cuối ngày (sao lưu SQLite WAL-safe + dọn bản sao lưu quá `35 ngày`, chụp & lưu `daily_drift_snapshots`, và kiểm tra trạng thái cohort chín `60 ngày`), Administrator cấu hình lịch chạy lúc **`17:30` Thứ Hai – Thứ Sáu (giờ Việt Nam, `UTC+7`)**:

- **Linux (`crontab -e`):**

```cron
CRON_TZ=Asia/Ho_Chi_Minh
30 17 * * 1-5 cd /opt/songnhat-lead-prioritization && .venv/bin/python -m scripts.ops.run_daily_ops --db-path data/songnhat.db --backup-dir data/backups --output-json data/backups/daily_ops_latest.json >> data/backups/daily_ops.log 2>&1
```

- **Windows Task Scheduler (`schtasks` / PowerShell):**

```powershell
# Tạo tác vụ chạy 17:30 Thứ Hai–Thứ Sáu (chạy trong thư mục repo với .venv)
$action = New-ScheduledTaskAction `
  -Execute "C:\songnhat\predictive-lead-prioritization\.venv\Scripts\python.exe" `
  -Argument "-m scripts.ops.run_daily_ops --db-path data\songnhat.db --backup-dir data\backups --output-json data\backups\daily_ops_latest.json" `
  -WorkingDirectory "C:\songnhat\predictive-lead-prioritization"
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 17:30
Register-ScheduledTask -TaskName "SongNhat-DailyOps-BackupAndDrift" -Action $action -Trigger $trigger -Description "OPS-06/07/08 daily SQLite backup (35d rotation) and drift snapshot"
```

*(Hoặc tạo nhanh bằng `schtasks`: `schtasks /Create /TN "SongNhat-DailyOps-BackupAndDrift" /SC WEEKLY /D MON,TUE,WED,THU,FRI /ST 17:30 /TR "\"C:\songnhat\predictive-lead-prioritization\.venv\Scripts\python.exe\" -m scripts.ops.run_daily_ops --db-path data\songnhat.db --backup-dir data\backups --output-json data\backups\daily_ops_latest.json"`.)*

- **Kiểm tra nhật ký & Xử lý cảnh báo Drift (không tự động retrain):**
  1. Xác nhận mã thoát bằng `0` và tệp `daily_ops_latest.json` cập nhật đúng ngày, `backup.sha256` khác rỗng, `auto_retrain_enabled = false` và `mature_cohort_assessment.auto_retrain_allowed = false`.
  2. Nếu `drift_snapshot.investigation_triggered = true` (tỷ lệ thiếu dữ liệu tăng **`>= +10 pp`**, độ bao phủ **`< 90% coverage`**, khối lượng ngày bằng `0`, hoặc lệch kênh `CHANNEL_MIX_SHIFT >= 10 pp`):
     - **Tuyệt đối không tự động huấn luyện lại mô hình** (`auto_retrain_enabled = false`).
     - `DATA_STEWARD` kiểm tra tệp CSV nguồn và hàng đợi `Quarantine`; ghi nhận bối cảnh mùa vụ/kênh qua `POST /api/v1/monitoring/context-notes` nếu biến động có nguyên nhân nghiệp vụ.
     - `MODEL_REVIEWER` rà soát cảnh báo trong `drift_investigation_alerts`; nếu chất lượng đầu vào suy giảm kéo dài, kích hoạt chuyển về `RULES_BASELINE` qua `POST /api/v1/shadow/fallback` (Mục 2).
     - Chỉ đánh giá trôi dạt chất lượng xếp hạng sau khi cohort đủ `60 ngày` dương lịch (`mature_cohort_assessment.ranking_drift_assessable = true`).

---

## 2. Quy trình Rollback & Ứng phó sự cố 4 giờ (`SEC 08`)

1. **Rollback về Rules Baseline:** Nếu phát hiện sai lệch điểm số hoặc drift vượt ngưỡng, Model Reviewer gọi `POST /api/v1/shadow/fallback` để ép chế độ phục vụ về `RULES_BASELINE`.
2. **Diễn tập / Kích hoạt khóa sự cố 4 giờ (`INCIDENT_HOLD` / `HOLD_STALE_DATA`):**
   - **Giờ 0–1:** Gọi `POST /api/v1/admin/incident-hold` (`action="activate"`) hoặc `POST /api/v1/admin/incident-drill` (gắn cờ `is_drill=true` khi diễn tập). Song song, kích hoạt ngay **quy trình phân loại thủ công dự phòng & xử lý dịch vụ khẩn cấp** cho đội Sales (Mục 6).
   - **Giờ 1–2:** Chốt `GET /api/v1/admin/audit-logs/export` và chặn khẩn cấp tài khoản/hồ sơ liên quan (`POST /api/v1/workspace/block`).
   - **Giờ 2–4:** Gửi thông báo Purchaser qua `action="notify"` trong hạn **`<= 4 giờ trôi qua` (*elapsed hours*)** và xuất `incident_drill_report.json/.md`.

---

## 3. Chặn khẩn cấp & Kiểm soát hạn chế (`USR 07` / `OPS 05`)

- **Chặn khẩn cấp tại chỗ (*Local Emergency Block*):** `SUPERVISOR` (trong phạm vi `team_id`/`assigned_accounts` được gán) hoặc `ADMINISTRATOR` gọi `POST /api/v1/workspace/block` (hoặc `POST /api/block`). Giao dịch được commit ngay vào bảng `blocked_accounts` trước khi trả phản hồi (kèm trường `limitation_notice`) và loại hồ sơ/tài khoản lập tức khỏi các lượt truy vấn hàng đợi tiếp theo.
- **Các cơ chế khóa kiểm soát khác (`OPS 05`):**
  - Tự động khóa ghi (`HOLD_STALE_DATA`, HTTP `423`) khi dữ liệu nguồn cũ hơn `24 giờ` hoặc đang bật khóa sự cố (`INCIDENT_HOLD`).
  - Tự động khóa API (`HOLD_RESTORE_IN_PROGRESS`, HTTP `503`) trong quá trình khôi phục bản sao lưu và replay danh sách chặn/xóa.

> **Lưu ý giới hạn vận hành Chặn khẩn cấp (`USR 07` / `OPS 05` — RFP Trang 7 & Trang 22):**
> 1. **Thay đổi quyền liên hệ trên CRM nguồn:** Thay đổi quyền liên hệ trên CRM nguồn chưa được hệ thống biết trước khi nạp CSV hằng ngày hoặc có thông báo cục bộ (*Source CRM changes are unknown until import or local notification*). Khi nhận thông báo thay đổi ngoài chu kỳ nạp CSV hằng ngày, đội vận hành phải kích hoạt chặn khẩn cấp cục bộ ngay và cập nhật đồng bộ trên CRM nguồn để kỳ nạp kế tiếp nhất quán.
> 2. **Dữ liệu đang mở hoặc đã xem/sao chép trước lúc chặn:** Dữ liệu đang mở trên màn hình (*active view*) hoặc đã được nhân viên xem/sao chép trước lúc chặn không thể thu hồi chắc chắn (*Previously seen or copied data / active view limits cannot be recalled reliably*). Sau khi chặn khẩn cấp, `SUPERVISOR` cần thông báo trực tiếp cho nhân sự phụ trách dừng liên hệ nếu hồ sơ có thể đã được mở xem trước thời điểm chặn.
>
> *Thuật ngữ và phạm vi giới hạn này đồng bộ với [user_guide_5_roles.md](./user_guide_5_roles.md) và [rfp_requirement_compliance_matrix.md](../governance/rfp_requirement_compliance_matrix.md).*

---

## 4. Quy trình Diễn tập Khôi phục Bản sao lưu & Giới hạn `SEC 07` (`OPS 07` — Part 7 & Annex D)

1. **Mục tiêu cam kết bắt buộc:**
   - **Sẵn sàng (SLA):** **`99.5%`** trong khung giờ làm việc `08:00 – 17:00` giờ VN (`AVAILABILITY_TARGET_PCT = 99.5`).
   - **Khôi phục thảm họa:** **`RTO <= 4 giờ`**, **`RPO <= 24 giờ`**, chu kỳ lưu trữ bản sao lưu SQLite WAL-safe xoay vòng **`35 ngày`** kèm mã băm SHA-256.
2. **Quy trình diễn tập & khôi phục thực tế (`restore_backup_with_restriction_replay()` / `POST /api/v1/ops/recovery-drill`):**
   1. **Khóa API phục vụ:** Hệ thống tự động bật trạng thái `HOLD_RESTORE_IN_PROGRESS` (mọi yêu cầu phục vụ trả `HTTP 503`); đội Sales thực hiện phân loại thủ công dự phòng trên CRM nguồn (xem Mục 6).
   2. **Xác minh toàn vẹn SHA-256:** Kiểm tra checksum SHA-256 của tệp sao lưu WAL-safe trước khi khôi phục.
   3. **Khôi phục cơ sở dữ liệu:** Phục hồi bản sao lưu vào đích cô lập (khi diễn tập) hoặc cơ sở dữ liệu phục vụ (khi khôi phục sự cố).
   4. **Chạy lại (Replay) bắt buộc trước khi mở khóa API (`SEC 07` / `OPS 07`):** Giữ và bảo vệ tệp nhật ký `<đường dẫn DB>.restrictions.db` cạnh DB vận hành. Tệp này nằm ngoài bản sao DB và tự động được đọc khi khôi phục vào đường dẫn vận hành cũ. Khi khôi phục trên máy khác, chuyển bản nhật ký còn nguyên vẹn tới cạnh DB đích trước khi chạy. Quản trị viên bổ sung qua `restriction_events` các lệnh xóa hoặc chặn đã được phê duyệt mà nhật ký chưa ghi nhận. Kiểm tra hồ sơ đã chặn hoặc xóa trước khi mở lại công việc của Sales.
   5. **Ghi nhật ký kiểm toán & Mở khóa:** Hệ thống giữ khóa nếu sao chép hoặc replay thất bại. Sau khi xử lý nguyên nhân, chạy lại từ bản sao đã xác minh cùng nhật ký hạn chế. Endpoint diễn tập ghi kết quả vào `recovery_audit_logs`, gồm thời gian xử lý, tuổi bản sao và số bản ghi đã replay.
   6. **Chọn điểm khôi phục:** Diễn tập ưu tiên bản sao có manifest gần nhất của DB vận hành. Dùng `prior_backup_used=true` để xác nhận kết quả RPO dựa trên bản sao đã có trước diễn tập. Khi chưa có bản sao phù hợp, kết quả chỉ kiểm tra luồng sao lưu và khôi phục tức thời.
3. **Lộ trình hoàn thiện vận hành (`Sprint 5`, `WP 06`, tuần 10–12):**
   - Nền tảng sao lưu và nhật ký xóa được thiết lập ở Sprint 4 và chuyển tiếp hoàn thiện quy trình diễn tập khôi phục tự động + kiểm chứng replay tại **Sprint 5 (`WP 06`, tuần 10–12)**; khi lên hạ tầng Cloud VN sản xuất, `ADMINISTRATOR` phải chạy lại diễn tập thực tế trên hạ tầng thật trước khi đóng Gate G4.
4. **Giới hạn & Tác động lên mô hình đã huấn luyện (`SEC 07` / `Annex C` / `Annex F`):**
   - Mô hình chỉ dùng đặc trưng pre-`t0` đã khử PII (không lưu PII trong trọng số), nhưng hệ thống công bố trung thực không cam kết *perfect machine unlearning* trên artifact mô hình đã huấn luyện trước đó.
   - Bản ghi bị hạn chế/xóa bị chặn lập tức ở tầng phục vụ/chấm điểm; hệ thống **không tự động retrain (`auto_retrain_enabled = false`)**. Mọi tác động của lệnh xóa/hiệu chỉnh lên tạo tác mô hình được xử lý theo **Bảng Tiêu chí Quyết định 3 Cấp độ** (`Immediate Serving Suppression` / `Restricting an Artifact` / `Governed Manual Retraining` hoặc `Retiring a Model`) tại [`del05_del06_tco_sla_and_deletion_checklist.md`](./del05_del06_tco_sla_and_deletion_checklist.md) (Mục 3.2).

---

## 5. Quy trình Ghi nhận Biến động Mùa vụ & Kênh tiếp nhận (`OPS 06`)

1. **Giám sát tự động hằng ngày (`GET /api/v1/monitoring/drift`):**
   - Theo dõi `daily_volume`, `missingness_delta` (`>= +10 pp`), `score_coverage_pct` (`< 90%`), phân bố tỷ trọng kênh tiếp nhận (`channel_mix_distribution`), cảnh báo lệch tỷ trọng kênh **`CHANNEL_MIX_SHIFT`** (`>= 10.0 pp` so với baseline), bối cảnh tháng/quý/lễ Tết Việt Nam (`seasonality_and_channel_context`), và lịch sử ghi chú (`seasonality_and_channel_notes`).
   - Đánh giá trôi dạt chất lượng xếp hạng bị hoãn có chủ đích đến khi đủ nhãn chín 60 ngày (`DEFERRED_UNTIL_60D_MATURITY`).
2. **Ghi nhận sự kiện mùa vụ & thay đổi kênh (`POST /api/v1/monitoring/context-notes`):**
   - **Vai trò được phép (RBAC):** Chỉ `DATA_STEWARD`, `MODEL_REVIEWER`, `ADMINISTRATOR` (hệ thống trả `HTTP 401` nếu truy cập Direct URL và `HTTP 403` đối với `SALES_READER` / `SUPERVISOR`).
   - **Khi nào bắt buộc ghi nhận:** Cao điểm mùa vụ (Tết Nguyên Đán, cuối quý/cuối năm tài chính, mùa bảo trì nhà máy, hội chợ triển lãm thương mại), thay đổi hoặc mở/đóng kênh tiếp nhận (`Website`, `Email`, `Phone`, `Trade Fair`, `Referral`, `Zalo`), hoặc chiến dịch marketing làm biến động cơ cấu hồ sơ.
   - **Nội dung ghi nhận (`monitoring_context_notes`):** `note_type` (`SEASONALITY` / `CHANNEL_CHANGE` / `MIXED`), `summary`, `effective_date`, `channel`, `seasonality_tag` — được tự động ghi vết vào `security_audit_logs`.
3. **Khóa cứng cấm tự động huấn luyện lại (`auto_retrain_enabled = false`):**
   - Mọi cảnh báo `CHANNEL_MIX_SHIFT` hoặc ghi chú mùa vụ/kênh chỉ kích hoạt rà soát vận hành của `MODEL_REVIEWER` / `DATA_STEWARD` và (nếu cần) chuyển có kiểm soát về `RULES_BASELINE` (`POST /api/v1/shadow/fallback`). Hệ thống **tuyệt đối không tự động huấn luyện lại mô hình**.

---

## 6. Quy trình Phân loại Thủ công Dự phòng & Xử lý Dịch vụ Khẩn cấp (`Part 9` & Chú thích Annex D)

Hệ thống SongNhat AI-02 chỉ là công cụ hỗ trợ sắp xếp thứ tự nội bộ (*Human-in-the-loop*), **tuyệt đối không được trở thành điểm nghẽn đơn lẻ chặn hoạt động kinh doanh hay xử lý yêu cầu khẩn cấp của khách hàng**.

### 6.1. Điều kiện kích hoạt chế độ dự phòng thủ công
Kích hoạt ngay lập tức khi xảy ra bất kỳ tình huống nào sau đây:
- Hệ thống SongNhat AI-02 tạm ngừng hoạt động hoặc phát sinh gián đoạn từ nhà cung cấp hạ tầng Cloud VN / mạng / chứng chỉ TLS tới ứng dụng.
- Hệ thống đang ở trạng thái khóa sự cố **`INCIDENT_HOLD`** (trong cửa sổ xử lý 4 giờ theo `SEC 08`).
- Hệ thống đang khóa dữ liệu quá hạn 24 giờ (**`HOLD_STALE_DATA` / `HTTP 423`**).
- Hệ thống đang khóa khôi phục bản sao lưu và replay danh sách chặn/xóa (**`HOLD_RESTORE_IN_PROGRESS` / `HTTP 503`**).

### 6.2. Quy trình thực thi trong thời gian gián đoạn
1. **Chuyển ngay sang phân loại thủ công (*Manual Triage*):** `SUPERVISOR` thông báo cho nhóm `SALES_READER` chuyển trực tiếp sang làm việc trên **CRM/ERP nguồn** và các hộp thư/kênh tiếp nhận gốc (`Email`, `Phone`, `Website`, `Zalo`, `Direct Sales`) mà **không chờ hệ thống AI-02 khôi phục**.
2. **Xử lý ngay mọi yêu cầu dịch vụ/khẩn cấp theo SLA hiện hữu:** Mọi yêu cầu khẩn cấp (`TIER_0` / `is_urgent_replacement`, sự cố dừng máy, yêu cầu dịch vụ khẩn, hồ sơ sát hạn hợp đồng `contract_due_date`) phải được ưu tiên tiếp nhận và xử lý ngay lập tức theo đúng SLA dịch vụ hiện hành của SongNhat.
3. **Kiểm tra quyền liên hệ gốc tại CRM:** Trước mọi thao tác liên hệ khách hàng trong chế độ thủ công, nhân viên vẫn bắt buộc kiểm tra trạng thái quyền liên hệ hợp pháp nguồn chuẩn trên CRM gốc và lưu lại hồ sơ đã xử lý/từ chối liên hệ.
4. **Báo cáo gián đoạn đầu-cuối của nhà cung cấp hạ tầng/dịch vụ (*Report end-to-end provider disruption*):** Trong khi duy trì **quy trình phân loại thủ công (*Manual Triage*) và xử lý dịch vụ khẩn cấp hoạt động liên tục không gián đoạn**, `ADMINISTRATOR` (phối hợp đầu mối vận hành nhà cung cấp) bắt buộc lập và gửi **báo cáo gián đoạn đầu-cuối của nhà cung cấp (*end-to-end provider disruption report*)** ghi nhận đầy đủ chuỗi mốc thời gian `UTC+7` từ tầng **hạ tầng / Cloud VN / mạng / chứng chỉ TLS / nhà cung cấp dịch vụ** đến tầng **ứng dụng API & Workspace AI-02** (thời điểm phát hiện, phạm vi ảnh hưởng, mốc xác nhận `<= 2 giờ làm việc` và mục tiêu khoanh vùng `<= 4 giờ làm việc` trong khung `08:00–17:00` giờ VN theo `Part 9`; hoặc hạn thông báo `<= 4 giờ trôi qua` nếu là sự cố dữ liệu/chấm điểm nghiêm trọng theo `SEC 08`), gửi thông báo trực tiếp tới **`Purchaser Sponsor`** và **`Privacy & Security Owners`** (kèm bản sao cho `Sales Owner` để điều phối vận hành) và lưu vết vào `security_audit_logs` để đối chiếu SLA sẵn sàng **`99.5%`**.

### 6.3. Đối chiếu đồng bộ lại khi dịch vụ khôi phục
1. **Xác nhận mở khóa dịch vụ & chốt báo cáo gián đoạn:** `ADMINISTRATOR` xác nhận `GET /api/v1/admin/security-readiness` đạt chuẩn (đã hoàn tất replay `blocked_accounts` & `deletion_withdrawal_logs` nếu phục hồi từ backup), gửi bản chốt thời gian gián đoạn đầu-cuối & nguyên nhân gốc cho **`Purchaser Sponsor`** và **`Privacy & Security Owners`**, đồng thời thông báo gỡ chế độ dự phòng cho `SUPERVISOR` & `DATA_STEWARD`.
2. **Nạp đồng bộ CSV từ CRM nguồn:** `DATA_STEWARD` xuất và nạp cặp tệp `enquiries_snapshot.csv` & `outcome_events.csv` mới nhất (cơ chế nạp tăng trưởng bất biến `DAT 07` đảm bảo không ghi đè trạng thái mới hơn bằng dữ liệu cũ).
3. **Đối chiếu trạng thái xử lý & lệnh chặn phát sinh:** `SUPERVISOR` và `SALES_READER` rà soát các yêu cầu đã xử lý thủ công trong thời gian gián đoạn (ghi nhận kết quả rà soát hoặc thực hiện `POST /api/v1/workspace/block` ngay cho các yêu cầu rút đồng ý/ngừng liên hệ phát sinh trong lúc hệ thống ngừng) để hàng đợi AI-02 khớp 100% với CRM nguồn.

> *Quy trình này đồng bộ với Hướng dẫn 5 Vai trò tại [user_guide_5_roles.md](./user_guide_5_roles.md) (Mục 6), Khung DEL 05/06 tại [del05_del06_tco_sla_and_deletion_checklist.md](./del05_del06_tco_sla_and_deletion_checklist.md), Hướng dẫn Thoát Hệ thống tại [portable_exit_guide.md](./portable_exit_guide.md) và Hồ sơ Gate G3/G4 tại [pilot_evidence_and_gate_g3_g4_dossier.md](../governance/pilot_evidence_and_gate_g3_g4_dossier.md).*
