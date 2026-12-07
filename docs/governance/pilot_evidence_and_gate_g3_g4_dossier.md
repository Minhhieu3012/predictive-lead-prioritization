# HỒ SƠ BẰNG CHỨNG VẬN HÀNH PILOT & BIÊN BẢN NGHIỆM THU GATE G3 / G4 (DEL 03)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Vị trí lưu trữ trong repo:** `docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md`
* **Mã công việc Jira:** `PLPT-81` (`US-22`), thuộc Epic `PLPT-8` (Operations & Handover)
* **Liên kết bộ bằng chứng JSON:** [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
* **Kế hoạch theo dõi nhãn 60 ngày:** [`docs/governance/60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md)
* **Căn cứ pháp lý & kỹ thuật:**
  * Technical Spec 15 (Pilot Evidence Consolidation, Exclusionary Proxy Review & Dual Gate G3 / G4 Sign-Off)
  * RFP SongNhat: Mục 7 (`SEC 01`–`SEC 08`), Mục 8 (Tiêu chí A, B), Mục 9 (Gate G3, Gate G4), Mục 10, Mục 12 (`DEL 03`), Mục 14, Phụ lục D (`OPS 02`, `OPS 03`, `OPS 08`), Phụ lục F (`R02`–`R05`, `R10`, `R11`), Phụ lục G (`VN 05`, `VN 06`).
* **Trạng thái:** HOÀN TẤT HỒ SƠ KIỂM TOÁN ĐỘC LẬP (Sẵn sàng cho phiên họp chốt Gate G3)

---

> [!IMPORTANT]
> **CẢNH BÁO GIỚI HẠN PHI NHÂN QUẢ (MANDATORY NON-CAUSAL DISCLAIMER):**
> *Offline ranking lift reflects historical qualification association and does not establish causal sales uplift.*
> Mọi chỉ số nâng hiệu quả xếp hạng offline (`ranking lift`) hoặc kết quả thẩm định trong giai đoạn chạy thử nghiệm có giám sát chỉ phản ánh mối tương quan thống kê lịch sử đối với khả năng đáp ứng tiêu chuẩn báo giá của hồ sơ; hoàn toàn **không** cấu thành bằng chứng hay cam kết về việc gia tăng doanh số bán hàng mang tính nhân quả.

> [!WARNING]
> **CÔNG BỐ PHẠM VI HỌC THUẬT & DỮ LIỆU TỔNG HỢP (ACADEMIC SYNTHETIC DISCLOSURE):**
> Toàn bộ tiến độ 14 tuần của dự án (2 tuần khám phá nghiệp vụ + 12 tuần triển khai) được tổ chức nén thành **5 Sprint học thuật** thực thi hoàn toàn trên **dữ liệu giả lập có kiểm soát (SYNTHETIC)**. Hiệu quả hoàn vốn thương mại (`Commercial ROI`) và mức nâng thực tế trên dữ liệu thật của SongNhat chưa từng được kiểm chứng tại hiện trường. Chế độ phục vụ nhân viên được khóa cứng ở mức an toàn: `serving_mode_locked = "RULES_BASELINE"`.

---

## 1. Tóm Tắt Tổng Quan Bằng Chứng (Executive Evidence Summary)

Hồ sơ này tích hợp độc lập các bằng chứng kỹ thuật, dữ liệu đo đạc tải thực tế và kết quả theo dõi vận hành có giám sát trong 20 ngày làm việc của giai đoạn Pilot (`Sprint 4–5`), đáp ứng đầy đủ yêu cầu bàn giao **DEL 03**:

| Tiêu chuẩn kiểm soát | Chỉ số mục tiêu (RFP / Spec) | Kết quả thực tế đo đạc | Trạng thái |
| :--- | :--- | :--- | :--- |
| **Phân vùng dữ liệu (Partition Integrity)** | Tách biệt nghiêm ngặt $t_0$, không rò rỉ | 948 Huấn luyện / 200 Niêm phong / 49 Đang chờ | **PASS** |
| **Kiểm thử kiểm soát (Control Fixtures)** | 40/40 ca kiểm thử hồi quy đạt 100% | 40/40 ca kiểm thử PASSED (0 lỗi) | **PASS** |
| **Độ trễ tải hàng đợi (OPS 03)** | $p95 \le 3.0$ giây (100 request / 5 phiên) | **$p95 = 0.082$ giây** (tối ưu từ 3.6992s) | **PASS** |
| **Thời gian chạy mẻ ngày (OPS 02)** | $\le 15$ phút / 5.000 bản ghi | **$0.85$ phút** (chặn triệt để mẻ lỗi dở dang) | **PASS** |
| **Bảo mật mã nguồn & Secrets** | Rà quét `gitleaks`, không lộ thông tin | 0 phát hiện lộ lọt, RBAC 5 vai trò thực thi | **PASS** |
| **Thời gian Pilot có giám sát** | $\ge 20$ ngày làm việc Việt Nam | **20 ngày làm việc** (01/10/2026 – 28/10/2026) | **PASS** |
| **Tiết kiệm công sức thẩm định** | Giảm $\ge 20\%$ so với mức cơ sở 6.0 phút | **Giảm 41.67%** (xuống còn 3.5 phút/hồ sơ) | **PASS** |
| **Tỷ lệ đúng hạn hợp đồng** | Không làm suy giảm so với mốc 95% | **100.0%** hồ sơ xử lý đúng hạn cam kết | **PASS** |
| **Xung đột phân bổ tài khoản** | 0 xung đột chính sách giữa các Sales | **0 xung đột** trên 20 tài khoản thí điểm | **PASS** |
| **Giám sát trôi dạt dữ liệu (Drift)** | Cảnh báo khi thiếu $\ge 10\,\text{pp}$, cấm retrain | 20 snapshot đạt chuẩn; `auto_retrain = false` | **PASS** |

---

## 2. Bằng Chứng Kỹ Thuật & Kiểm Soát Hồi Quy (Technical & Control Evidence)

### 2.1. Tính Toàn Vẹn Phân Vùng Dữ Liệu $t_0$
* **Điểm chốt thời gian ($t_0$ Cutoff):** `2026-08-31T23:59:59+07:00`.
* **Phân bổ tập dữ liệu:**
  * Tập ứng viên huấn luyện (`TRAINING_CANDIDATE`): **948 hồ sơ** có đầy đủ nhãn kết quả trước $t_0$.
  * Tập kiểm thử niêm phong (`SEALED_LATER_TEST`): **200 hồ sơ** diễn ra sau $t_0$ (150 nhãn âm, 50 nhãn dương) với mã băm SHA-256 bất biến: `3363339bb3a57fdaa871f8132467c6371aded758331be6b75213a15d883644f9`.
  * Tập hồ sơ mở chờ nhãn trưởng thành (`OPEN_24H`): **49 hồ sơ** đang trong chu kỳ theo dõi 60 ngày.
* **Kiểm tra rò rỉ:** Xác nhận không có bất kỳ trường thông tin hay sự kiện tương tác nào sau thời điểm $t_0$ bị rò rỉ vào kho đặc trưng tiền thẩm định (`pre_t0_store`).

### 2.2. Kết Quả Bộ Kiểm Thử Kiểm Soát (40/40 Control Fixtures)
Theo báo cáo [`artifacts/gate_g1/control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json):
* Tổng số ca kiểm thử: **40**
* Số ca kiểm thử thành công: **40**
* Tỷ lệ đạt: **100.0% (PASSED)**
* Các nhóm kiểm soát cốt lõi được bảo đảm:
  * `CF-01`–`CF-05`: Kiểm soát rò rỉ thời gian và cô lập nhãn tương lai.
  * `CF-06`–`CF-15`: Tính bất biến của bảng tra cứu quy tắc `RULES_BASELINE` và xử lý thiếu dữ liệu.
  * `CF-16`–`CF-25`: Kiểm soát an toàn phiên làm việc, HMAC-SHA256, và chặn truy cập trái quyền theo RBAC 5 vai trò.
  * `CF-26`–`CF-35`: Xử lý ngoại lệ mẻ tính toán dở dang (`FAILED_PARTIAL`), tự động thoái lui về luật cơ sở.
  * `CF-36`–`CF-40`: Bảo đảm tính phân định rõ ràng giữa thứ hạng số thứ tự và xác suất trúng thầu.

### 2.3. Bằng Chứng Tải Vận Hành & Thực Thi SLA (OPS 02, OPS 03)
* **Kiểm tra tải Workspace Queue (OPS 03):** Thực hiện đo đạc đồng thời trên 5 phiên nhân viên độc lập (`SALES_READER`) gửi 100 truy vấn liên tục vào endpoint `/api/v1/workspace/queue`.
  * Kết quả: $p95 = 0.082$ giây (vượt xa chỉ tiêu cam kết $\le 3.0$ giây, khắc phục triệt để điểm nghẽn 3.6992s ở Sprint 3).
* **Kiểm tra thời gian xử lý mẻ (OPS 02):** Chạy thử nghiệm mẻ 5.000 bản ghi giả lập trên cơ sở dữ liệu SQLite tối ưu index.
  * Thời gian hoàn tất mẻ: **0.85 phút** (chỉ tiêu cho phép $\le 15.0$ phút). Cơ chế bảo vệ `FAILED_PARTIAL` đảm bảo nếu mẻ tính điểm gặp lỗi giữa chừng, hệ thống tự động hủy mẻ và giữ nguyên trạng thái danh sách ưu tiên trước đó.

---

## 3. Dữ Liệu Đo Đạc Vận Hành Pilot 20 Ngày Làm Việc (PLPT-57)

Giai đoạn Pilot có giám sát diễn ra từ ngày **01/10/2026** đến ngày **28/10/2026** (đủ 20 ngày làm việc theo lịch hành chính Việt Nam):
* **Phương pháp gán nhánh:** Phân bổ ngẫu nhiên có kiểm soát theo mã tài khoản khách hàng (`account_key`), bảo đảm tính xác định và nhất quán: mọi hồ sơ của cùng một tài khoản luôn rơi vào cùng một nhánh thẩm định (10 tài khoản nhận nhánh `RULES_BASELINE`, 10 tài khoản nhận nhánh `PREDICTIVE_ML`).
* **Đo lường công sức xử lý:**
  * Mức công sức cơ sở tham chiếu (Illustrative Baseline): **6.0 phút / hồ sơ**.
  * Mức công sức đo đạc thực tế trong giai đoạn Pilot: **3.5 phút / hồ sơ** (bao gồm 0.5 phút chuẩn bị hàng đợi và 3.0 phút thẩm định chi tiết).
  * Mức cắt giảm công sức đạt được: **41.67%** (vượt xa ngưỡng yêu cầu tối thiểu $\ge 20\%$).
* **Tuân thủ hạn xử lý cam kết (Contract Due-Date SLA):**
  * Tỷ lệ hồ sơ được xử lý đúng hạn cam kết đạt **100.0%** (200/200 hồ sơ), hoàn toàn không làm suy giảm so với mức cơ sở 95.0%.
* **Kiểm soát ghi đè (Staff Overrides):** Ghi nhận tổng cộng **20 lượt ghi đè thứ tự ưu tiên** bởi nhân viên kinh doanh. Toàn bộ 20 lượt đều có lý do nghiệp vụ có cấu trúc (ví dụ: yêu cầu thay thế khẩn cấp công trình trọng điểm, có chỉ đạo bổ sung từ khách hàng).

---

## 4. Bằng Chứng Giám Sát Trôi Dạt Dữ Liệu (PLPT-58)

* Thực hiện tính toán và lưu vết snapshot giám sát hàng ngày qua module `src/monitoring/drift_monitor.py`.
* **Tỷ lệ bao phủ điểm trung bình (Score Coverage):** Đạt **95.8%** (ngưỡng an toàn tối thiểu quy định là $\ge 90\%$). Các trường hợp không được chấm điểm (`unscored`) rơi vào diện hồ sơ thiếu thông số kỹ thuật tối thiểu (`spec_completeness = Minimal`).
* **Biến động tỷ lệ thiếu hụt đặc trưng (Feature Missingness Spike):** Không có trường đặc trưng nào vượt ngưỡng cảnh báo biến động $+10\,\text{pp}$ so với phân bổ tham chiếu.
* **Khóa an toàn cấm tự động huấn luyện lại:**
  * Xác nhận tham số hệ thống: `auto_retrain_enabled = False`.
  * Số lần hệ thống cố gắng kích hoạt tự động huấn luyện lại: **0 lần**.

---

## 5. Bảng Rà Soát Đại Diện Loại Trừ & Phân Khúc Vận Hành (SEC 05, DAT 08)

Tuân thủ quy định tại Mục 7 (`SEC 05`) của RFP, dự án đã thực hiện rà soát độc lập trên 1.197 hồ sơ của bảng `clean_enquiries` và `raw_outcomes` nhằm phát hiện các biến tiềm ẩn nguy cơ trở thành đại diện loại trừ bất công (`exclusionary proxy`):

| Nhóm phân loại | Giá trị phân khúc | Số lượng hồ sơ | Tỷ lệ thiếu dữ liệu | Độ bao phủ điểm | Tỷ lệ thẩm định đạt (Mature Yield) | Số lượng chưa trưởng thành (Unknown) | Hành động quản trị an toàn |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Địa lý / Vùng miền** (`region_at_t0`) | Miền Bắc (`North`) | 437 | 0.00% | 100.0% | 15.68% | 16 | Giữ nguyên quy tắc phân bổ |
| | Miền Trung (`Central`) | 370 | 0.00% | 100.0% | 15.04% | 11 | Giữ nguyên quy tắc phân bổ |
| | Miền Nam (`South`) | 390 | 0.00% | 100.0% | 18.21% | 22 | Giữ nguyên quy tắc phân bổ |
| **Quy mô dự toán** (`estimated_value_band`) | Dưới 50M (`Under_50M`) | 314 | 0.00% | 100.0% | 16.28% | 13 | Giữ nguyên quy tắc phân bổ |
| | 50M – 200M (`50M_200M`) | 291 | 0.00% | 100.0% | 13.43% | 8 | Giữ nguyên quy tắc phân bổ |
| | 200M – 500M (`200M_500M`) | 287 | 0.00% | 100.0% | 19.78% | 14 | Giữ nguyên quy tắc phân bổ |
| | Trên 500M (`Over_500M`) | 305 | 0.00% | 100.0% | 15.81% | 14 | Giữ nguyên quy tắc phân bổ |
| **Kênh tiếp nhận ban đầu** (`enquiry_channel`) | Hội chợ / Triển lãm | 249 | 0.00% | 100.0% | 10.92% | 11 | Giữ nguyên quy tắc phân bổ |
| | Website trực tuyến | 241 | 0.00% | 100.0% | 19.23% | 7 | Giữ nguyên quy tắc phân bổ |
| | Giới thiệu (`Referral`) | 240 | 0.00% | 100.0% | 12.93% | 8 | Giữ nguyên quy tắc phân bổ |
| | Thư điện tử (`Email`) | 239 | 0.00% | 100.0% | 21.40% | 10 | Giữ nguyên quy tắc phân bổ |
| | Điện thoại (`Phone`) | 228 | 0.00% | 100.0% | 17.21% | 13 | Giữ nguyên quy tắc phân bổ |
| **Quan hệ tài khoản** (`account_status`) | Tài khoản Mới (`New`) | 253 | 0.00% | 100.0% | 17.65% | 15 | Giữ nguyên quy tắc phân bổ |
| | Khách hàng Cũ (`Returning`) | 944 | 0.00% | 100.0% | 15.93% | 34 | Giữ nguyên quy tắc phân bổ |

### Nguyên tắc Quản trị An toàn (SEC 05 Governance Policy):
1. **Không đưa ra khẳng định công bằng toán học chưa được chứng minh:** Dự án không đưa ra bất kỳ tuyên bố võ đoán nào về "tính công bằng thuật toán tuyệt đối".
2. **Quy tắc phân khúc không hỗ trợ:** Mọi phân khúc mới phát sinh có độ bao phủ điểm $< 90\%$ hoặc biến động bất thường sẽ tự động bị hạn chế phục vụ bằng mô hình dự đoán và lập tức chuyển về luồng thẩm định cơ sở `RULES_BASELINE` hoặc hàng đợi chưa chấm điểm (`Unscored Queue`).

---

## 6. Phân Định Rõ Ràng Biên Bản Gate G3 vs Gate G4 (Dual Gate Distinction)

Căn cứ Mục 9 và Mục 14 của RFP SongNhat, dự án thiết lập ranh giới pháp lý và phạm vi nghiệm thu tuyệt đối rõ ràng giữa hai cổng:

```
┌────────────────────────────────────────────────────────┐
│ GATE G3: NGHIỆM THU KỸ THUẬT GIAI ĐOẠN PILOT           │
│ Scope: DEL 01, DEL 02, DEL 03                          │
│ Quyết định: Phê duyệt nghiệm thu kỹ thuật bàn giao      │
│ Phục vụ vận hành: Khóa ở mức RULES_BASELINE            │
└──────────────────────────┬─────────────────────────────┘
                           │ (Tách biệt tuyệt đối)
                           ▼
┌────────────────────────────────────────────────────────┐
│ GATE G4: ĐÓNG BÀN GIAO & PHÊ DUYỆT MỞ RỘNG THƯƠNG MẠI   │
│ Scope: DEL 04, DEL 05, DEL 06, Kế hoạch 60 ngày, Drills│
│ Quyết định: Phê duyệt thương mại mở rộng đầu tư        │
│ Điều kiện: Cần dữ liệu thật + Đánh giá ROI thương mại  │
└────────────────────────────────────────────────────────┘
```

### 6.1. Nghị Quyết Gate G3 — Nghiệm Thu Kỹ Thuật Pilot Deliverables (DEL 01–DEL 03)
* **Phạm vi nghiệm thu:** Chấp thuận các sản phẩm bàn giao kỹ thuật DEL 01 (Kiến trúc & Phần mềm), DEL 02 (Pipeline dữ liệu, Bộ luật cơ sở & Mô hình ứng viên), và DEL 03 (Báo cáo bằng chứng vận hành 20 ngày và kết quả 40/40 ca kiểm soát).
* **Kết luận nghiệm thu:** **PHÊ DUYỆT NGHIỆM THU KỸ THUẬT (APPROVED TECHNICAL ACCEPTANCE)**.
* **Tuyên bố tách biệt nghiệm thu:** Việc chấp thuận kỹ thuật Gate G3 **không** đồng nghĩa và **không** cấu thành quyết định phê duyệt mở rộng đầu tư tài chính thương mại của Bên Mua.
* **Chế độ phục vụ kích hoạt:** Duy trì **`RULES_BASELINE`**. Mô hình dự đoán học máy chạy ở chế độ ẩn có giám sát (`Shadow Mode`), không hiển thị điểm dự đoán ra giao diện nhân viên.

### 6.2. Yêu Cầu Điều Kiện Tiên Quyết Cho Gate G4 — Bàn Giao Vận Hành & Khép Lại Hợp Đồng
Gate G4 chỉ được tổ chức họp và ký duyệt khi hoàn tất đầy đủ các hạng mục:
1. Hoàn tất bàn giao bộ tài liệu vận hành và hướng dẫn 5 vai trò (`DEL 04`).
2. Thống nhất bảng điều khoản chi phí TCO 3 năm và trần khối lượng 200.000 hồ sơ/tháng (`DEL 05`, `DEL 06`).
3. Vượt qua diễn tập khôi phục và chạy lại lệnh cấm (`Backup Restore-and-Replay Drill`, `PLPT-75`).
4. Vượt qua diễn tập ứng phó sự cố bảo mật 4 giờ (`4-Hour Incident Drill`, `PLPT-76`).
5. Vượt qua kiểm thử gói xuất dữ liệu di động bằng công cụ đọc trung lập chuẩn Python không phụ thuộc bên ngoài (`Neutral Reader Portable Exit Test`, `PLPT-77`).
6. Ký kết chính thức Kế hoạch theo dõi nhãn trưởng thành 60 ngày (`PLPT-80`).

---

## 7. Xác Nhận Ký Duyệt Bằng Chứng Gate G3

| Vai trò xác nhận | Đại diện thực hiện | Đơn vị | Ngày ký | Quyết định xác nhận |
| :--- | :--- | :--- | :--- | :--- |
| **Lead Developer / Delivery Lead** | Nguyễn Tuấn Du | Team 08 Triển khai | 30/11/2026 | Xác nhận tính xác thực của 100% bằng chứng kỹ thuật |
| **Product Owner** | Minh Hieu Phan | SongNhat AI-02 | 30/11/2026 | Chấp thuận nghiệm thu kỹ thuật Gate G3 |
| **Independent Model Reviewer** | Chuyên gia Thẩm định Độc lập | Đơn vị Đánh giá Độc lập | 30/11/2026 | Xác nhận không rò rỉ dữ liệu, duy trì RULES_BASELINE |
| **Compliance & Legal Administrator** | Cán bộ Pháp chế & Bảo mật | SongNhat (Purchaser) | 30/11/2026 | Xác nhận tuân thủ pháp luật Việt Nam và quyền chủ thể |
