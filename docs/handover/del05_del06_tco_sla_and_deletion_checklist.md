# Khung DEL 05 / DEL 06: Chi phí Vận hành (TCO 3 năm), SLA 99.5% & Checklist Xóa Dữ liệu (`PLPT-93`)

---

## 1. Khung năng lực & SLA vận hành (`DEL 05`)

| Thông số vận hành | Ngưỡng cam kết | Ghi chú kỹ thuật |
| :--- | :--- | :--- |
| **Lưu lượng thiết kế** | Tối đa **200.000 dòng/tháng** | Batch ingestion + Rules Baseline / Shadow Logistic Regression chạy thuần CPU, không cần GPU. |
| **Độ trễ tương tác** | `p95 <= 3.0 giây` (5 phiên đồng thời) | Đã tối ưu SQLite WAL + index + cache snapshot trong `src/services/queue_service.py`. |
| **Thời gian sẵn sàng (SLA)** | **99.5%** trong khung `08:00 – 17:00` giờ VN | Tương đương tối đa ~1.1 giờ gián đoạn/tháng trong giờ hành chính; `RTO <= 4h`, `RPO <= 24h`. |

---

## 2. Khung Báo giá Tách dòng & Tổng Chi phí Sở hữu (TCO) 3 Năm bằng VND kèm Thuế VAT (`DEL 05`, `Part 11`, `Annex E`)

> [!IMPORTANT]
> **Tuyên bố minh bạch thương mại:** Toàn bộ các con số dưới đây là **khung tham chiếu chuẩn hóa từ mô hình kinh tế Annex E RFP** nhằm phục vụ so sánh minh bạch 3 tuyến giải pháp và lập ngân sách tại Gate G0 (không phải báo giá hợp đồng cố định hay cam kết ROI). Đơn giá thương mại và thuế suất VAT chính thức sẽ được chốt trong Phụ lục Thương mại trước khi mở triển khai trên dữ liệu thật của SongNhat.

### 2.1. Bảng tách dòng 6 khoản mục bắt buộc (`DEL 05` / `Part 11`) & TCO 3 năm (36 tháng, đơn vị: VND)

| STT | Khoản mục chi phí (`DEL 05` / `Part 11`) | Tuyến 1: **Chỉ chạy Rules (`Rules-Only`)** | Tuyến 2: **Cấu hình CRM sẵn có (`Configured CRM`, 20 users)** | Tuyến 3: **Rules + Predictive ML tùy biến** | Ghi chú kiểm soát & nguồn gốc số liệu |
| :-: | :--- | ---: | :--- | ---: | :--- |
| **1** | **Gói Discovery có trần (`DEL 01 / Gate G0`)** *(tách đơn đặt hàng riêng)* | `12.000.000` | `12.000.000` *(khảo sát & khóa phạm vi G0)* | `12.000.000` | Nếu chọn **Nhánh 1 (Dừng tại G0)**, dự án dừng sạch tại mốc này mà không phát sinh mục 2–6. |
| **2** | **Triển khai tuyến Rules Baseline (`DEL 02–06`, nhà cung cấp)** | `18.000.000` | `40.000.000 – 100.000.000` *(phí cấu hình & tích hợp hãng)* | `18.000.000` | Tổng phí nhà cung cấp tuyến Rules = `30.000.000 VND` (khớp Annex E); `0 VND` bản quyền phần mềm lõi open-source. |
| **3** | **Chi phí tái tạo & chuẩn hóa dữ liệu lịch sử (`Data reconstruction`)** | `0` *(đã gồm trong gói Rules `30tr` + 3 tháng vận hành trước go-live `3tr`)* | Phụ thuộc phạm vi làm sạch/migration dữ liệu CRM | `24.000.000` *(nằm trong `120tr` nhà cung cấp Predictive — tái tạo `t0_time` & đối soát nhãn 60d)* | Tách dòng riêng theo `DEL 05`; tăng mạnh nếu CRM hiện tại không lưu lịch sử trạng thái tại `t0`. |
| **4** | **Phần chi phí phát triển & kiểm định Predictive ML tăng thêm** | `0` | N/A *(phụ thuộc gói AI add-on SaaS của hãng)* | `66.000.000` *(cộng mục 1+2+3 = `120.000.000 VND` nhà cung cấp ban đầu, khớp Annex E)* | Pipeline `pre_t0_store`, mô hình ứng viên, Shadow Scoring, Gate G1, 40 Control Fixtures, drift monitor. |
| **5** | **Quy đổi giờ công nội bộ phía Purchaser (`Owner hours`, 150.000đ/h)** | `27.600.000`<br>*(Ban đầu 40h = `6tr` + vận hành 4h/tháng × 36th = `21,6tr`)* | `>= 27.600.000`<br>*(Quản trị cấu hình, kiểm tra dữ liệu & đào tạo user)* | `55.200.000`<br>*(Ban đầu 80h = `12tr` + vận hành/rà soát 8h/tháng × 36th = `43,2tr`)* | Khớp chính xác Annex E RFP (`6tr` + `4h/th` cho Rules; `12tr` + `8h/th` cho Predictive); chi phí quy đổi nội bộ (không chịu VAT hóa đơn ngoài). |
| **6** | **Hạ tầng Cloud VN & vận hành ngoài (3 tháng trước go-live + 36 tháng vận hành)** | `39.000.000`<br>*(`3tr` [3th đầu] + `36tr` [`1,0tr/th` × 36th] — thuần CPU tại VN)* | `180.000.000 – 1.080.000.000`<br>*(License SaaS 20 users × 36th, `250k–1,5tr/user/tháng`)* | `117.000.000`<br>*(`9tr` [3th đầu] + `108tr` [`3,0tr/th` × 36th] — thuần CPU, không GPU/LLM)* | Khớp chính xác Annex E (`1tr/th` Rules vs. `3tr/th` Predictive, chạy từ tháng 1); lưu trữ 100% tại Việt Nam (`SEC 04`). |
| — | **Tổng Đầu tư trước Go-live (*Prelaunch*, 3 tháng đầu — chưa VAT)** | **`39.000.000`** *(`30 + 6 + 3`)* | **`52.000.000 – 112.000.000+`** | **`141.000.000`** *(`120 + 12 + 9`, +`102tr` vs Rules)* | Khớp chính xác 100% mốc `39tr` vs. `141tr` (`+102tr`) trong Annex E RFP. |
| — | **Định phí hằng tháng sau Go-live (*Recurring*, chưa VAT)** | **`1.600.000 / tháng`** *(`1,0 + 0,6`)* | **`5.000.000 – 30.000.000+ / tháng`** | **`4.200.000 / tháng`** *(`3,0 + 1,2`, +`2,6tr/th` vs Rules)* | Khớp chính xác 100% mốc `1,6tr/tháng` vs. `4,2tr/tháng` trong Annex E RFP. |
| — | **TỔNG TCO 3 NĂM (Prelaunch + 36 tháng vận hành — chưa VAT)** | **`96.600.000 VND`** | **`232.000.000 – 1.192.000.000+ VND`** | **`292.200.000 VND`** *(+`195,6tr` so với Rules)* | Tổng chi phí toàn vòng đời 3 năm (gồm cả phần quy đổi giờ công nội bộ SongNhat). |
| — | **Thuế VAT tham chiếu (`10%` trên phần hóa đơn dịch vụ/hạ tầng ngoài)** | `6.900.000 VND`<br>*(10% × `69.000.000`)* | `10%` theo hóa đơn license/dịch vụ hãng | `23.700.000 VND`<br>*(10% × `237.000.000`)* | *Lưu ý Luật Thuế GTGT VN:* dịch vụ phần mềm có thể thuộc diện không chịu VAT, dịch vụ hạ tầng/tư vấn chịu `10%` (hoặc `8%` theo Nghị quyết giảm VAT hiện hành). |
| — | **TỔNG TCO 3 NĂM (ĐÃ GỒM VAT THAM CHIẾU)** | **`103.500.000 VND`** | **`255.200.000 – 1.311.200.000+ VND`** | **`315.900.000 VND`** | Trần dự phòng nếu tính VAT `10%` trên toàn bộ TCO: `106.260.000 VND` (Rules) / `321.420.000 VND` (Predictive ML). |

### 2.2. Ghi chú cơ cấu hạ tầng & bản quyền phần mềm lõi

| Hạng mục nền tảng | Quy mô đề xuất | Ghi chú |
| :--- | :--- | :--- |
| **Hạ tầng Cloud tại Việt Nam (VM 2–4 vCPU, 4–8 GB RAM, SSD 50 GB + Backup 35 ngày)** | Chi phí hạ tầng & vận hành ngoài (`1,0tr – 3,0tr/tháng`) | Lưu trữ 100% tại Việt Nam; không tốn chi phí GPU hay API LLM bên ngoài. |
| **Vận hành & Bảo trì định kỳ (`Data Steward` / `Administrator`)** | `4 giờ/tháng` (Rules) đến `8 giờ/tháng` (ML) | Gồm nạp 2 file CSV, kiểm tra drift/mùa vụ/kênh hằng ngày, xoay vòng backup 35 ngày và diễn tập định kỳ. |
| **Giấy phép phần mềm lõi** | `0 VNĐ` (Open-source stack) | Python, FastAPI, SQLite, Pandas, NumPy, SciPy, Pytest — không khóa nhà cung cấp (*no vendor lock-in*). |

---

## 3. Checklist Xóa / Rút Đồng ý Dữ liệu Chủ thể (`DEL 06` / `SEC 07`)

1. [ ] Tiếp nhận yêu cầu xóa/hạn chế xử lý từ Chủ sở hữu dữ liệu SongNhat (`Data Controller`).
2. [ ] Ghi nhận lệnh chặn/xóa vào `blocked_accounts` và `deletion_withdrawal_logs` (kèm `enquiry_id` / `account_key`, `reason`, `requested_by`, `requested_at`).
3. [ ] Chạy xóa bản ghi tương ứng trên `raw_enquiries`, `clean_enquiries` và kiểm tra xác nhận biến mất khỏi `GET /api/v1/workspace/queue`.
4. [ ] Xóa bản xuất thô liên quan quá 30 ngày (hoặc thu hồi ngay bản xuất đang lưu giữ theo Annex C).
5. [ ] Kiểm chứng chạy lại `restore_backup_with_restriction_replay()` đảm bảo **0 hồ sơ bị xóa/chặn tái xuất hiện** sau khi khôi phục backup 35 ngày.
6. [ ] Ghi nhận giới hạn `SEC 07`: không cam kết *machine unlearning* tuyệt đối trên artifact mô hình đã huấn luyện trước đó.
