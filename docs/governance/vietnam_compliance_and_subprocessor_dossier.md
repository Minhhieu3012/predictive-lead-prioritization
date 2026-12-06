# Hồ sơ Tuân thủ Pháp lý Việt Nam & Nhà thầu phụ (`PLPT-89` / `SEC 03`, `SEC 04`, `SEC 05`, `SEC 07`, `VN 05`)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Căn cứ đối chiếu:**
  * [`docs/discovery/us_04_bao_mat_va_phap_ly_vietnam.md`](../discovery/us_04_bao_mat_va_phap_ly_vietnam.md)
  * [`docs/discovery/del_01_go_addendum.md`](../discovery/del_01_go_addendum.md)
  * [`artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md`](../../artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md)
* **Trạng thái:** `ĐÃ CHỐT QUY TẮC NỀN TẢNG (v1.0.0-handover) — Ô ĐỊNH DANH THỰC TẾ CHỜ MỞ GATE G2 DỮ LIỆU THẬT`

> **Lưu ý tuân thủ:** Hồ sơ này ghi lại các kiểm soát và điều kiện vận hành dự kiến, không phải ý kiến tư vấn pháp lý hay kết luận rằng dự án đã tuân thủ đầy đủ. Việc dùng nội bộ, có con người rà soát, không dùng LLM hoặc lưu trữ tại Việt Nam **không tự miễn trừ** nghĩa vụ pháp lý. SongNhat cần rà soát và phê duyệt bằng văn bản trước khi xử lý dữ liệu thật; vai trò pháp lý phải được xác nhận theo hoạt động xử lý thực tế và hợp đồng, không chỉ theo nhãn trong tài liệu.

---

## 1. Ma trận Phân định Vai trò Pháp lý (`SEC 03`, Luật 91/2025/QH15 & NĐ 356/2025/NĐ-CP)

| Vai trò pháp lý | Chủ thể đảm nhiệm | Nghĩa vụ & Giới hạn bắt buộc |
| :--- | :--- | :--- |
| **Bên kiểm soát dữ liệu (`Data Controller`)** | **SongNhat (Purchaser)** — theo phân công dự kiến, cần xác nhận trong hồ sơ/hợp đồng | Quyết định mục đích và phạm vi xử lý; xác nhận căn cứ xử lý, thông tin minh bạch và quy trình thực hiện quyền của chủ thể; phê duyệt bằng văn bản trước khi dùng dữ liệu thật. |
| **Bên xử lý dữ liệu (`Data Processor`)** | **Team triển khai (Team 08)** — theo phân công dự kiến, cần xác nhận trong hồ sơ/hợp đồng | Chỉ xử lý dữ liệu theo chỉ dẫn được ghi nhận của SongNhat và trong phạm vi đã thống nhất; bảo mật, hỗ trợ xử lý yêu cầu/sự cố theo thỏa thuận; không tái sử dụng dữ liệu hoặc dùng để huấn luyện mô hình bên ngoài. |
| **Bên xử lý phụ (`Subprocessor`)** | Pilot nội bộ hiện tại: **không có bên xử lý phụ bên ngoài được xác định**. Cloud/backup provider cho môi trường sản xuất: **chưa được chọn/điền**. | Không đưa vào xử lý dữ liệu thật trước khi xác định pháp nhân, dịch vụ, địa điểm xử lý/lưu trữ/hỗ trợ, quyền truy cập và các bên phụ tiếp theo; yêu cầu SongNhat phê duyệt trước bằng văn bản và ràng buộc điều khoản phù hợp. Không coi thư viện phần mềm chạy cục bộ là bên xử lý phụ chỉ vì là phần mềm bên thứ ba; phải rà soát luồng dữ liệu và dịch vụ thực tế. |
| **Chủ thể dữ liệu** | Cá nhân có dữ liệu được xử lý, có thể gồm người liên hệ doanh nghiệp | Mã định danh giả danh hoặc dữ liệu liên hệ công việc vẫn có thể gắn với một cá nhân; không mặc định loại khỏi phạm vi kiểm soát dữ liệu cá nhân. |

> **Điều kiện chốt vai trò:** Bảng trên là phân công làm việc cho hồ sơ dự án, không tự quyết định tư cách pháp lý. SongNhat và Team 08 cần đối chiếu hoạt động thực tế, chỉ dẫn xử lý và hợp đồng trước Gate G2; nếu một bên tự quyết định mục đích/phương tiện xử lý ngoài chỉ dẫn, cần rà soát lại phân vai và nghĩa vụ tương ứng.

---

## 2. Điều kiện Lưu trữ tại Việt Nam, Miễn trừ Pháp lý & Bảng Công bố Nhà cung cấp (`SEC 03`, `SEC 04`)

1. **Lưu trữ & xử lý 100% tại Việt Nam:** Toàn bộ dữ liệu vận hành (`data/songnhat.db`), nhật ký kiểm toán (`security_audit_logs`), bản sao lưu xoay vòng 35 ngày (`data/backups/`) và bản xuất trung lập bắt buộc lưu trữ, xử lý và sao lưu **100% trong lãnh thổ Việt Nam**; nghiêm cấm chuyển dữ liệu xuyên biên giới trái phép và nghiêm cấm sử dụng LLM/AI ngoài cho lõi chấm điểm.
2. **Không tự động miễn trừ nghĩa vụ pháp lý:** Dù hệ thống chỉ phục vụ sắp xếp thứ tự nội bộ B2B (`Human-in-the-loop`, không dùng LLM/GenAI, và theo đánh giá hồ sơ hiện tại không thuộc nhóm AI rủi ro cao theo QĐ 33/2026/QĐ-TTg) và đặt máy chủ tại Việt Nam, các yếu tố này **không tự thân miễn trừ** hoặc thay thế việc xác định nghĩa vụ áp dụng theo Luật 91/2025/QH15, Luật 134/2025/QH15, Luật 116/2025/QH15 và văn bản hướng dẫn có liên quan. Chủ sở hữu Pháp lý & Bảo mật SongNhat cần rà soát, xác nhận và ký duyệt chính thức trước khi nạp dữ liệu `REAL`; đánh giá pháp lý cần cập nhật nếu mục đích, dữ liệu, nhà cung cấp hoặc cách triển khai thay đổi.

### Bảng Công bố Nhà cung cấp, Địa điểm & Nhà thầu phụ (`SEC 04` — Part 7)

Bảng dưới đây công bố đầy đủ **9 hạng mục bắt buộc** của `SEC 04` (Part 7 — *Providers, locations and subprocessors*), tách bạch rõ hiện trạng Pilot nội bộ và danh sách khung cần Pháp lý SongNhat phê duyệt trước khi triển khai Cloud VN sản xuất:

| STT | Hạng mục bắt buộc (`SEC 04`) | Quy định & Hiện trạng Pilot nội bộ SongNhat | Yêu cầu chốt trước Production (Cloud VN) |
| :-: | :--- | :--- | :--- |
| **1** | **Địa điểm xử lý (*Processing location*)** | **100% trong lãnh thổ Việt Nam.** Toàn bộ pipeline nạp CSV, Rules Engine, Shadow ML và API Workspace chạy thuần CPU nội bộ tại môi trường kiểm soát của SongNhat (không gọi dịch vụ xử lý ngoài lãnh thổ VN). | Đặt 100% máy chủ ứng dụng & xử lý lô tại Region Cloud nội địa Việt Nam được SongNhat phê duyệt bằng văn bản. |
| **2** | **Địa điểm lưu trữ chính (*Storage location*)** | **100% trong lãnh thổ Việt Nam.** Lưu trữ tập trung tại `data/songnhat.db`, `artifacts/` và bảng nhật ký `security_audit_logs` trên ổ đĩa nội địa được kiểm soát truy cập. | Lưu trữ cơ sở dữ liệu sản xuất, ảnh chụp quyết định và nhật ký kiểm toán tại trung tâm dữ liệu đặt trong lãnh thổ Việt Nam (bật mã hóa *at-rest*). |
| **3** | **Địa điểm hỗ trợ kỹ thuật (*Support location*)** | **100% tại Việt Nam.** Nhóm kỹ thuật vận hành & hỗ trợ (Team 08 / đội CNTT SongNhat) thực hiện hỗ trợ trong lãnh thổ Việt Nam theo khung giờ làm việc chuẩn **`08:00–17:00` giờ Việt Nam (`UTC+7`)**, Thứ Hai – Thứ Sáu (theo [`vn_holidays.py`](../../src/config/vn_holidays.py)). | Duy trì đầu mối hỗ trợ đặt tại Việt Nam; mọi quyền truy cập hỗ trợ kỹ thuật sản xuất phải có phê duyệt, ghi vết `security_audit_logs` và tuân thủ nguyên tắc tối thiểu hóa đặc quyền. |
| **4** | **Địa điểm sao lưu (*Backup location*)** | **100% trong lãnh thổ Việt Nam.** Bản sao lưu SQLite WAL-safe kèm SHA-256 lưu tại `data/backups/` nội địa theo chu kỳ xoay vòng 35 ngày ([`backup_restore.py`](../../src/ops/backup_restore.py)). | Bản sao lưu sản xuất và bản sao lưu dự phòng lưu tại kho lưu trữ sao lưu nội địa đặt 100% trong lãnh thổ Việt Nam, đáp ứng `RTO <= 4 giờ` và `RPO <= 24 giờ`. |
| **5** | **Danh sách bên xử lý phụ (*Subprocessors*)** | **Hiện trạng Pilot nội bộ SongNhat: `0` bên xử lý phụ bên ngoài & `0` dịch vụ LLM/GenAI gọi ra ngoài.** Toàn bộ ngăn xếp phần mềm là mã nguồn mở chạy cục bộ (Python, FastAPI, SQLite, Pandas, Scikit-learn); không truyền dữ liệu ra bất kỳ API bên thứ ba nào. | **Danh sách khung chờ Pháp lý SongNhat duyệt trước khi lên Cloud VN sản xuất:** (i) Nhà cung cấp hạ tầng Cloud nội địa VN (Compute / Storage / Managed Backup VN — `[CHỜ SONGNHAT/PO ĐIỀN & DUYỆT TẠI GATE G2]`); (ii) **Nghiêm cấm** bổ sung bất kỳ subprocessor, API AI/LLM hay dịch vụ phân tích ngoài nào nếu chưa có phê duyệt trước bằng văn bản của SongNhat. |
| **6** | **Cấm tái sử dụng trái phép & cấm huấn luyện mô hình bên ngoài (*No unauthorized reuse / no external model training*)** | **Khóa cứng tuyệt đối.** Dữ liệu của SongNhat chỉ được xử lý phục vụ duy nhất mục đích sắp xếp thứ tự ưu tiên hỏi mua hàng B2B nội bộ; **nghiêm cấm** tái sử dụng cho mục đích khác, bán/chia sẻ cho bên thứ ba hoặc đưa vào huấn luyện bất kỳ mô hình AI/LLM dùng chung hay bên ngoài nào. | Đưa thành điều khoản hợp đồng ràng buộc pháp lý đối với nhà cung cấp vận hành/hạ tầng trong gói `DEL 06`; không có kết nối outbound tới dịch vụ LLM/AI công cộng. |
| **7** | **Điều kiện lưu giữ & xóa dữ liệu (*Retention & deletion* — Annex C & `SEC 07`)** | Áp dụng lịch lưu giữ vận hành đề xuất theo Annex C (đồng bộ trong `ANNEX_C_RETENTION_POLICY` tại [`backup_restore.py`](../../src/ops/backup_restore.py)): **bản xuất thô (`raw exports`) 30 ngày**, **nhật ký hàng đợi/kiểm toán (`queue/audit logs`) 12 tháng**, **ảnh chụp quyết định (`enquiry_decision_snapshots`) 24 tháng**, **bản sao lưu xoay vòng (`backups`) 35 ngày**. *(Lưu ý: đây là các mốc vận hành đề xuất, không phải thời hạn luật định.)* Hỗ trợ xóa/ẩn danh theo yêu cầu chủ thể (`SEC 07`) và tự động chạy lại khi khôi phục sao lưu (`OPS 07`). | Legal & Records Owners SongNhat phê duyệt chính thức lịch lưu giữ trước Gate G2 dữ liệu thật; vận hành định kỳ checklist xóa & xác nhận 0 bản ghi tái xuất hiện sau restore (`DEL 06`). |
| **8** | **Cô lập tenant (*Tenant isolation*)** | **Single-tenant tuyệt đối cho SongNhat.** Cơ sở dữ liệu (`songnhat.db`), kho sao lưu, danh bạ tối đa 20 tài khoản, khóa phiên (`SESSION_SECRET_KEY`) và tiến trình ứng dụng chạy hoàn toàn riêng biệt cho SongNhat; **không dùng chung cơ sở dữ liệu, tệp hay artifact với bất kỳ khách hàng nào khác**. Tách biệt hoàn toàn môi trường `development` / `evaluation` / `production` qua `ENV_MODE`. | Duy trì triển khai Single-tenant riêng biệt trên VPC/VM và kho dữ liệu tách lập của SongNhat; khóa `ENV_MODE=production` và khóa `HTTP 403` toàn bộ endpoint sandbox. |
| **9** | **Điều kiện xử lý xuyên biên giới (*Cross-border processing conditions*)** | **Mặc định KHÔNG chuyển dữ liệu ra ngoài lãnh thổ Việt Nam (*zero cross-border transfer by default*).** Mọi xử lý, lưu trữ, hỗ trợ và sao lưu nằm trọn trong lãnh thổ Việt Nam. | Mọi ngoại lệ chuyển dữ liệu xuyên biên giới (nếu phát sinh trong tương lai) **bắt buộc** thực hiện đầy đủ **Đánh giá tác động chuyển dữ liệu cá nhân ra nước ngoài** theo **Nghị định 13/2023/NĐ-CP**, **Luật Bảo vệ Dữ liệu Cá nhân 91/2025/QH15** & **Nghị định 356/2025/NĐ-CP** và chỉ được tiến hành sau khi có **phê duyệt trước bằng văn bản** của Chủ sở hữu Pháp lý & Bảo mật SongNhat (`Data Controller`). |

---

## 3. Rà soát Đặc trưng & Biến Đại diện Loại trừ (`SEC 05` — Part 7)

1. **Nguyên tắc chỉ dùng các đặc trưng có lý giải (*Justified Features Only*):**
   - Toàn bộ đầu vào cho Rules Engine và ứng viên ML bị giới hạn nghiêm ngặt trong từ điển đặc trưng pre-`t0` đã phê duyệt (`APPROVED_FEATURE_DICTIONARY <= 30` cột tại [`pre_t0_store.py`](../../src/features/pre_t0_store.py)) kèm bảng lý giải nghiệp vụ hợp lệ (`feature_justification_table` trong [`sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py)).
   - Cắt bỏ tuyệt đối PII trực tiếp (họ tên, SĐT `contact_phone_DO_NOT_USE`, email, nhân khẩu học nhạy cảm, văn bản tự do) và mọi trường hậu `t0` (`*_DO_NOT_USE`), đồng thời loại `account_key` khỏi tập biến dự đoán (`SEC 02`, `MOD 04`).
2. **Rà soát định lượng 4 nhóm biến đại diện loại trừ tiềm ẩn theo Part 7:**
   - Hệ thống tự động kiểm toán qua [`src/monitoring/sec05_proxy_review.py`](../../src/monitoring/sec05_proxy_review.py) (đối chiếu 6 bảng độ phủ trong [`docs/discovery/del_01_go_addendum.md`](../discovery/del_01_go_addendum.md)) trên đầy đủ 4 nhóm biến đại diện theo Part 7 (kèm phân tách theo dòng sản phẩm `product_family`):
     1. **Địa lý:** `region_at_t0` (`North`, `Central`, `South`).
     2. **Quy mô doanh nghiệp & dải giá trị:** `estimated_value_band_at_t0` kết hợp ngành nghề quy mô vận hành `industry_at_t0` (và `product_family`).
     3. **Kênh tiếp nhận:** `enquiry_channel_at_t0` / `source` (`Website`, `Email`, `Trade Fair`, `Referral`, `Phone`).
     4. **Trạng thái tài khoản lịch sử:** Tài khoản mới (`new`: `prior == 0`) vs. Tài khoản cũ (`returning`: `prior > 0`) — cấm diễn giải `prior == 0` là nhu cầu thấp.
   - Với mỗi phân khúc hợp lệ, hệ thống so sánh đồng thời **tỷ lệ thiếu dữ liệu (`feature_missingness_pct`)**, **độ bao phủ chấm điểm (`score_coverage_pct`)** và **tỷ lệ đạt chuẩn chín 60 ngày (`positive_yield_pct`)**; tự động gắn cờ rà soát `RULES_BASELINE` đối với mọi phân khúc có cỡ mẫu nhỏ (`< 40 POSITIVE`), độ bao phủ `< 90%` hoặc thiếu dữ liệu tăng `>= 10 pp`, đồng thời khẳng định **không tuyên bố công bằng thiếu căn cứ** (`no_unsupported_fairness_claim = true`).
3. **Lộ trình hoàn thiện khép kín từ Sprint 4 sang Sprint 5:**
   - **Sprint 4:** Thiết lập tường lửa PII (`SEC 02`), khóa đặc trưng pre-`t0`, chặn truy cập chéo theo đội/tài khoản và giám sát thiếu dữ liệu/bao phủ cơ bản.
   - **Sprint 5:** Khép kín hoàn toàn `SEC 05` bằng mô-đun phân tích tự động `sec05_proxy_review.py` (bao phủ cả `industry_at_t0` & bảng lý giải đặc trưng `feature_justification_table`), nhúng trực tiếp kết quả động vào [`gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json) và quy định bắt buộc chạy lại toàn bộ rà soát trên dữ liệu `REAL` của SongNhat trước khi mở khóa ML tại Gate G1/G3.

---

## 4. Xử lý Quyền Chủ thể Dữ liệu (`SEC 07`) & Tác động lên Mô hình Đã Huấn luyện (`Annex F`)

1. **Quy trình xử lý quyền chủ thể dữ liệu (*Rights handling* — `SEC 07`):**
   - Khi **SongNhat (`Data Controller`)** tiếp nhận yêu cầu rút lại đồng ý, phản đối xử lý, hạn chế hoặc xóa dữ liệu từ chủ thể dữ liệu:
     1. Ghi nhận yêu cầu vào bảng **`blocked_accounts`** (chặn khẩn cấp) và **`deletion_withdrawal_logs`** (nhật ký xóa/rút đồng ý có dấu thời gian `UTC+7` và người phê duyệt).
     2. Chặn hiển thị và chấm điểm lập tức trên hàng đợi phục vụ (`queue_service.py`), xóa bản ghi tương ứng trên các bảng vận hành (`raw_enquiries`, `clean_enquiries`) và thu hồi/xóa bản xuất thô liên quan theo lịch Annex C.
     3. Khi khôi phục bản sao lưu 35 ngày (`OPS 07`), bắt buộc thực thi [`restore_backup_with_restriction_replay()`](../../src/ops/backup_restore.py) để chạy lại toàn bộ `blocked_accounts` & `deletion_withdrawal_logs` trước khi mở khóa API phục vụ (`HTTP 503`), đảm bảo **0 bản ghi bị hạn chế/xóa tái xuất hiện**.
2. **Tác động lên mô hình đã huấn luyện (`SEC 07` & `OPS 06`):**
   - **Không lưu PII trong trọng số mô hình:** Mô hình chỉ huấn luyện trên đặc trưng bảng pre-`t0` đã khử toàn bộ PII trực tiếp (`SEC 02`) và đã loại `account_key` khỏi tập biến đầu vào. Tuy nhiên, hệ thống công bố trung thực giới hạn **không cam kết xóa tuyệt đối (*no perfect machine unlearning*)** trên các trọng số thống kê tổng hợp của artifact ML đã huấn luyện trước đó.
   - **Chặn ngay ở tầng phục vụ/chấm điểm:** Mọi tài khoản/hồ sơ nằm trong `blocked_accounts` hoặc `deletion_withdrawal_logs` bị chặn lập tức ở tầng phục vụ và chấm điểm, không bao giờ xuất hiện trở lại trên Workspace.
   - **Cấm tự động huấn luyện lại (`OPS 06`):** Hệ thống khóa cứng `auto_retrain_enabled = false`; yêu cầu xóa/rút đồng ý tuyệt đối không kích hoạt huấn luyện lại tự động.
   - **Đánh giá có kiểm soát bởi `Model Reviewer` & `Administrator`:** Nếu khối lượng xóa/rút lại dữ liệu ảnh hưởng đáng kể tới tập huấn luyện hoặc chất lượng phân hạng (hoặc theo chỉ dẫn bằng văn bản của Pháp lý SongNhat), `Model Reviewer` độc lập và `Administrator` thực hiện đánh giá có kiểm soát để: (a) **khóa ngay về `FALLBACK_RULES_BASELINE`** (`POST /api/v1/shadow/fallback`) và thu hồi artifact ML chịu ảnh hưởng, hoặc (b) **huấn luyện lại thủ công** trên tập dữ liệu sạch đã loại bỏ các bản ghi bị xóa và **tái duyệt đầy đủ Gate G1** trước khi đưa vào phục vụ.

---

## 5. Các quy tắc đã chốt & Ô thông tin chờ mở Gate G2 dữ liệu thật (`SEC 03`, `SEC 04`, `SEC 08`, Part 9)

| Hạng mục | Quy tắc đã chốt (Sprint 5) | Ô thông tin thực tế |
| :--- | :--- | :--- |
| **Sự cố dữ liệu / kiểm soát chấm điểm nghiêm trọng (`SEC 08` — RFP Trang 9)** | **Thông báo cho SongNhat: `<= 4 giờ trôi qua` (*elapsed hours*)** kể từ lúc nhận biết sự cố; đồng hồ không dừng ngoài giờ làm việc. Đây là hạn thông báo theo yêu cầu `SEC 08`, không phải SLA hỗ trợ vận hành Part 9. | Quy trình kỹ thuật được ghi tại [`src/security/incident_hold.py`](../../src/security/incident_hold.py); đầu mối, kênh liên lạc và điều khoản phải được chốt trước Gate G2. |
| **Lỗi vận hành nghiêm trọng trong sản xuất (Part 9 — RFP Trang 11 / `DEL 06`)** | Trong giờ hỗ trợ **`08:00–17:00` giờ Việt Nam** vào ngày làm việc được thỏa thuận: xác nhận (*acknowledge*) trong **`<= 2 giờ làm việc`**, mục tiêu khoanh vùng (*containment*) trong **`<= 4 giờ làm việc`**. Đồng hồ tính theo giờ được bao phủ (*covered hours*), khác với `SEC 08` tính giờ trôi qua. | Khung hỗ trợ & SLA sẵn sàng 99.5% ghi tại [`docs/handover/del05_del06_tco_sla_and_deletion_checklist.md`](../handover/del05_del06_tco_sla_and_deletion_checklist.md); chốt điều khoản hợp đồng, lịch ngày làm việc/ngày nghỉ và kênh tiếp nhận trước Production. |
| **Hạ tầng Cloud Việt Nam & Subprocessor (`SEC 04`)** | Khóa nguyên tắc lưu trữ, xử lý, hỗ trợ và sao lưu **100% tại Việt Nam**, Single-tenant SongNhat, Pilot hiện tại có **0 subprocessor bên ngoài / 0 LLM gọi ra ngoài**, cấm chuyển dữ liệu xuyên biên giới mặc định và cấm dùng dữ liệu để huấn luyện mô hình bên ngoài. | **Tên nhà cung cấp Cloud / Region VN & danh sách Subprocessor thực tế:** `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]` |
| **Đầu mối nhận thông báo sự cố phía SongNhat (`SEC 08`)** | Chốt theo vai trò **Privacy & Security Owners + Purchaser Sponsor / Sales Owner**, kênh liên hệ `OFFICIAL_EMAIL` + hotline khẩn cấp. | **Họ tên & liên hệ cụ thể:** `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]` |
