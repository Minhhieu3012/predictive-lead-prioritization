# KẾ HOẠCH THEO DÕI NHÃN TRƯỞNG THÀNH 60 NGÀY & QUẢN TRỊ HUẤN LUYỆN LẠI (OPS 08)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Vị trí lưu trữ trong repo:** `docs/governance/60_day_outcome_followup_plan.md`
* **Mã công việc Jira:** `PLPT-80` (`US-22`), thuộc Epic `PLPT-8` (Operations & Handover)
* **Căn cứ tham chiếu:**
  * Technical Spec 15 (Mục 3: Sixty-Calendar-Day Mature Outcome Follow-Up Governance)
  * RFP Mục 8 (Criterion A, B), Mục 9 (Gate G3, Gate G4), Mục 10, Mục 12 (`DEL 03`), Phụ lục D (`OPS 08`)
  * Báo cáo bằng chứng: [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
  * Khóa cohort niêm phong: [`artifacts/gate_g1/sealed_cohort_locks.json`](../../artifacts/gate_g1/sealed_cohort_locks.json)
* **Trạng thái:** BAN HÀNH QUẢN TRỊ (Phục vụ bàn giao Gate G3 và chốt kế hoạch vận hành Gate G4)

---

> [!IMPORTANT]
> **CẢNH BÁO GIỚI HẠN PHI NHÂN QUẢ (MANDATORY NON-CAUSAL DISCLAIMER):**
> *Offline ranking lift reflects historical qualification association and does not establish causal sales uplift.*
> Mức nâng độ chính xác xếp hạng offline phản ánh mối tương quan thống kê lịch sử với kết quả thẩm định báo giá, hoàn toàn không cấu thành bằng chứng hay cam kết về việc gia tăng doanh thu bán hàng nhân quả.

> [!WARNING]
> **CÔNG BỐ PHẠM VI HỌC THUẬT & DỮ LIỆU TỔNG HỢP (ACADEMIC SYNTHETIC DISCLOSURE):**
> Kế hoạch 14 tuần của RFP (2 tuần discovery + 12 tuần thực hiện) được nén thành 5 Sprint học thuật triển khai trên dữ liệu giả lập có kiểm soát (**SYNTHETIC**). Hiệu quả hoàn vốn thương mại (**ROI**) và mức tăng hiệu quả trên dữ liệu CRM thật của SongNhat chưa được kiểm chứng. Trạng thái phục vụ vận hành giữ khóa cố định: `serving_mode_locked = "RULES_BASELINE"`.

---

## 1. Mục tiêu & Nguyên tắc Quản trị Nhãn 60 Ngày (OPS 08)

Trong quy trình bán hàng công nghiệp B2B (Động cơ điện, Biến tần, Hộp số), một yêu cầu báo giá (`enquiry`) cần chu kỳ thẩm định kéo dài từ **30 đến 60 ngày** để xác nhận đầy đủ 3 tiêu chí thẩm định chất lượng (`verified qualification outcome`):
1. Nhu cầu kinh doanh thực tế được xác nhận (`business_need_confirmed`).
2. Mức độ phù hợp sản phẩm kỹ thuật được làm rõ (`product_fit_confirmed`).
3. Kế hoạch hoặc bước đi tiếp theo được thống nhất (`agreed_next_step_confirmed`).

Hồ sơ chưa đủ 60 ngày kể từ thời điểm tiếp nhận $t_0$ được phân loại là **chưa trưởng thành (`IMMATURE / UNKNOWN`)**. Kế hoạch này thiết lập cơ chế thu thập nhãn chuẩn hóa sau bàn giao mà không làm xáo trộn vận hành thực tế.

---

## 2. Phân công Trách nhiệm & Nguồn Kinh phí Vận hành (Gate G4)

Để đảm bảo việc thu thập dữ liệu nhãn trưởng thành 60 ngày diễn ra liên tục, khách quan và không phụ thuộc vào đội ngũ phát triển ban đầu, trách nhiệm và ngân sách được xác lập cụ thể như sau:

| Vai trò quản trị | Nhân sự chịu trách nhiệm | Nhiệm vụ bắt buộc | Nguồn kinh phí / Hạn mức |
| :--- | :--- | :--- | :--- |
| **Data Steward (Bên mua - SongNhat)** | Cán bộ Quản trị Dữ liệu được chỉ định | - Giám sát pipeline nạp dữ liệu định kỳ.<br>- Đối soát nhãn 60 ngày từ CRM gốc.<br>- Theo dõi biến động đặc trưng (`drift`) và tỷ lệ thiếu hụt (`missingness`). | Ngân sách vận hành nội bộ SongNhat (`Purchaser operational ownership`). |
| **Sales Owner (Bên mua - SongNhat)** | Trưởng phòng Kinh doanh B2B | - Đảm bảo nhân viên kinh doanh cập nhật trạng thái thẩm định trung thực trên CRM.<br>- Theo dõi tỷ lệ đúng hạn SLA và các trường hợp ghi đè (`override`). | Ngân sách phòng Kinh doanh (`Purchaser operational ownership`). |
| **Model Reviewer (Độc lập)** | Cán bộ Đánh giá Mô hình Độc lập | - Phê duyệt ngưỡng kỹ thuật trước khi đánh giá lại.<br>- Kiểm toán độc lập kết quả đối chuẩn temporal benchmark và bootstrap. | Hợp đồng dịch vụ bảo trì/đánh giá định kỳ (hoặc đơn đặt hàng mở rộng riêng biệt). |
| **Delivery Lead (Team 08)** | Đại diện Kỹ thuật Bàn giao | - Chuyển giao toàn bộ runbook vận hành, scripts đối chuẩn và cơ chế khóa an toàn.<br>- Hỗ trợ kỹ thuật theo phạm vi bảo hành SLA 08:00–17:00 giờ Việt Nam. | Gói bàn giao Sprint 5 / Bảo hành sau chuyển giao. |

---

## 3. Lịch Trình Theo Dõi Nhãn 60 Ngày (60-Calendar-Day Schedule)

Lịch trình 60 ngày được kích hoạt ngay sau mốc nghiệm thu kỹ thuật Gate G3:

```
[Ngày 0: Nghiệm thu G3] ──> [Ngày 15: Kiểm tra Drift #1] ──> [Ngày 30: Rà soát Giữa kỳ]
                                                                        │
[Ngày 65+: Đánh giá lại] <── [Ngày 60: Đóng băng Nhãn] <── [Ngày 45: Chuẩn bị Cohort]
```

### Chi tiết các cột mốc:

* **Mốc 1 — Ngày 0 (Khởi động sau bàn giao Gate G3):**
  * Khóa hủy vĩnh viễn cohort niêm phong cũ (`artifacts/gate_g1/sealed_cohort_locks.json`).
  * Xác nhận cấu hình sản xuất: `serving_mode_locked = "RULES_BASELINE"`, `auto_retrain_enabled = false`.
  * Khởi tạo bảng theo dõi tiến độ trưởng thành nhãn (`pilot_maturation_tracker`).
* **Mốc 2 — Ngày 15 (Kiểm tra biến động dữ liệu đợt 1):**
  * Chạy snapshot giám sát định kỳ (`src/monitoring/drift_monitor.py::compute_daily_monitoring_snapshot`).
  * Kiểm tra tỷ lệ bao phủ điểm (`score_coverage_pct >= 90%`) và cảnh báo nếu có trường dữ liệu thiếu đột biến (`>= 10 pp`).
* **Mốc 3 — Ngày 30 (Rà soát tiến độ giữa kỳ):**
  * Đối chiếu sơ bộ các nhãn đóng sớm (từ chối ngay hoặc chốt nhanh).
  * Đảm bảo quyền rút phép liên hệ / yêu cầu xóa dữ liệu của khách hàng (`SEC 07`) được thực thi đúng hạn qua bảng `deletion_withdrawal_logs`.
* **Mốc 4 — Ngày 45 (Kiểm tra sẵn sàng cỡ mẫu):**
  * Đánh giá khối lượng hồ sơ đã tích lũy trong cohort mới.
  * Đảm bảo tốc độ thu thập đủ để đạt ngưỡng tối thiểu $\ge 200$ hồ sơ trước mốc Ngày 60.
* **Mốc 5 — Ngày 60 (Đóng băng nhãn trưởng thành & Khóa Cohort Mới):**
  * Khóa sổ dữ liệu thẩm định: mọi hồ sơ trong cohort thu thập đều đã đủ 60 ngày lịch.
  * Kết xuất bảng kết quả thẩm định chính thức: phân định rõ `POSITIVE`, `NEGATIVE` và ghi nhận trường hợp bất khả kháng.
  * Tạo mã băm SHA-256 niêm phong tập kiểm thử mới vào file quản trị.
* **Mốc 6 — Ngày 65+ (Đánh giá lại & Quyết định Gate G4):**
  * Thực hiện quy trình đối chuẩn Temporal Benchmark & Paired Bootstrap nếu đáp ứng đủ điều kiện tái đánh giá.

---

## 4. Cơ Chế Khóa Hủy Cohort Cũ & Điều Kiện Tái Đánh Giá (OPS 08)

### 4.1. Khóa hủy vĩnh viễn Cohort cũ
Nhằm ngăn chặn triệt để hiện tượng rò rỉ dữ liệu (`data leakage`) và tối ưu hóa quá mức trên tập dữ liệu đã biết (`data dredging / p-hacking`):
* Tập dữ liệu niêm phong tại Gate G1 (mã băm `3363339bb3a57fdaa871f8132467c6371aded758331be6b75213a15d883644f9` trong `artifacts/gate_g1/sealed_cohort_locks.json`) được **nghỉ hưu vĩnh viễn (`PERMANENTLY RETIRED`)**.
* Tuyệt đối không được sử dụng lại tập dữ liệu này để huấn luyện lại hoặc tinh chỉnh trọng số mô hình.

### 4.2. Điều kiện Tiên quyết Bắt buộc để Huấn luyện lại (Retraining Gate)
Chỉ được phép tiến hành huấn luyện lại hoặc cân nhắc chuyển đổi chế độ phục vụ từ `RULES_BASELINE` sang mô hình dự đoán (`PREDICTIVE_ML`) khi thỏa mãn **toàn bộ 5 điều kiện** sau:

1. **Cỡ mẫu Cohort Mới Đạt Chuẩn:**
   * Tập dữ liệu mới phải liên tục, diễn ra sau thời điểm $t_0$ của cohort cũ.
   * Khối lượng tối thiểu: **$\ge 200$ yêu cầu báo giá độc lập**, trong đó phải có ít nhất **$\ge 40$ nhãn dương tính (`POSITIVE`)** và **$\ge 40$ nhãn âm tính (`NEGATIVE`)** đã trưởng thành trọn vẹn 60 ngày.
2. **Vượt qua 100% Bộ Kiểm thử Kiểm soát (40/40 Control Fixtures):**
   * Chạy lại toàn bộ bộ 40 ca kiểm thử hồi quy (`tests/control_fixtures/test_gate_g1_controls.py`).
   * Tỷ lệ đạt yêu cầu bắt buộc: **40/40 (100% PASS)**, không có bất kỳ ngoại lệ nào.
3. **Độ Tin Cậy Thống Kê Vượt Trội (Paired Bootstrap Lift):**
   * Kết quả chạy Paired Bootstrap ($B = 10,000$ mẫu) so sánh giữa Mô hình đề xuất và `RULES_BASELINE` tại ngưỡng tải $K=25$ phải chứng minh:
   $$\text{Khoảng tin cậy 95\% của mức chênh lệch độ chính xác có cận dưới } > 0$$
   * Mô hình không làm suy giảm hiệu quả trên phân khúc tài khoản mới (`New Accounts`) hoặc các nhóm phân loại theo kênh.
4. **Phê Duyệt Bằng Văn Bản Song Trùng (Dual Authorization):**
   * Biên bản phê duyệt có đầy đủ chữ ký của **Independent Model Reviewer** và **Sales Owner (SongNhat)**.
5. **Nghiêm Cấm Tự Động Huấn Luyện Lại (Zero Auto-Retraining):**
   * Biến cờ hệ thống `auto_retrain_enabled` phải duy trì giá trị `False` vĩnh viễn trên môi trường triển khai.
   * Mọi quy trình huấn luyện lại phải được kích hoạt thủ công, có phiên bản hóa rõ ràng và lưu vết kiểm toán đầy đủ trong `security_audit_logs`.

---

## 5. Quy Trình Ứng Xử Khi Không Thỏa Mãn Điều Kiện Tái Đánh Giá

Nếu sau 60 ngày, dữ liệu thực tế không đáp ứng đủ 5 tiêu chí trên (ví dụ: số nhãn dương tính $< 40$, hoặc cận dưới khoảng tin cậy bootstrap $\le 0$):
* Hệ thống tiếp tục duy trì vận hành ổn định trên chế độ **`RULES_BASELINE`**.
* Đội ngũ kinh doanh tiếp tục sử dụng danh sách ưu tiên dựa trên luật nghiệp vụ đã chứng minh hiệu quả và được kiểm thử an toàn.
* Không phát sinh rủi ro sai lệch thuật toán hoặc thiên vị bất công đối với khách hàng B2B của SongNhat.

---

## 6. Cam Kết Chữ Ký Ban Hành Kế Hoạch

| Đại diện Phê duyệt | Chức danh | Đơn vị | Ngày ký | Chữ ký xác nhận |
| :--- | :--- | :--- | :--- | :--- |
| **Nguyễn Tuấn Du** | Lead Engineer / Delivery Lead | Team 08 Triển khai | 30/11/2026 | *Đã ký điện tử* |
| **Minh Hieu Phan** | Product Owner | SongNhat AI-02 | 30/11/2026 | *Đã ký điện tử* |
| **Đại diện Quản trị Dữ liệu** | Data Steward | SongNhat (Purchaser) | Chờ tiếp nhận bàn giao Gate G4 | `[Chờ ký]` |
| **Đại diện Kinh doanh** | Sales Owner | SongNhat (Purchaser) | Chờ tiếp nhận bàn giao Gate G4 | `[Chờ ký]` |
