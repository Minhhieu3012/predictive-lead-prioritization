# BIÊN BẢN QUYẾT ĐỊNH CỔNG ĐỐI CHUẨN THỜI GIAN (GATE G1 DECISION RECORD)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Vị trí lưu trữ trong repo:** `docs/governance/gate_g1_decision_record.md`
* **Mã công việc Jira:** `PLPT-28` (`US-04`), thuộc Epic `PLPT-3` (Evaluation & Gate G1)
* **Báo cáo đối chuẩn JSON:** [`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json)
* **Báo cáo kiểm soát hồi quy:** [`artifacts/gate_g1/control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json)
* **Khóa tập niêm phong:** [`artifacts/gate_g1/sealed_cohort_locks.json`](../../artifacts/gate_g1/sealed_cohort_locks.json)
* **Căn cứ:** RFP SongNhat Mục 6 (`WP 03`), Mục 8, Mục 9 (`Gate G1`), Mục 10.
* **Quyết định chính thức:** **`FALLBACK_RULES_BASELINE`**
* **Chế độ phục vụ kích hoạt:** **`RULES_BASELINE`**

---

> [!IMPORTANT]
> **CẢNH BÁO GIỚI HẠN PHI NHÂN QUẢ (MANDATORY NON-CAUSAL DISCLAIMER):**
> *Offline ranking lift reflects historical qualification association and does not establish causal sales uplift.*
> Mức nâng độ chính xác xếp hạng offline chỉ phản ánh mối tương quan thống kê lịch sử đối với nhãn thẩm định báo giá; hoàn toàn không thiết lập bằng chứng hay cam kết về việc gia tăng doanh thu bán hàng mang tính nhân quả.

> [!WARNING]
> **CÔNG BỐ PHẠM VI HỌC THUẬT & DỮ LIỆU TỔNG HỢP (ACADEMIC SYNTHETIC DISCLOSURE):**
> Đánh giá Gate G1 được thực hiện trên phân bổ dữ liệu giả lập có kiểm soát (**SYNTHETIC**). Do chưa có dữ liệu CRM thật trưởng thành từ SongNhat để thẩm định độ tin cậy thống kê, mô hình học máy ứng viên chưa đủ điều kiện triển khai phục vụ thực tế; hệ thống bắt buộc kích hoạt chế độ thoái lui an toàn: `FALLBACK_RULES_BASELINE`.

---

## 1. Tóm Tắt Kết Quả Đánh Giá 7 Tiêu Chí Cổng Gate G1

| Mã tiêu chí | Nội dung tiêu chí kiểm soát | Kết quả đo lường | Trạng thái |
| :--- | :--- | :--- | :--- |
| **G1-C1** | Tính toàn vẹn pipeline dữ liệu & kho đặc trưng pre-$t_0$ | Xác nhận 0 rò rỉ sự kiện tương lai | **PASS** |
| **G1-C2** | Sẵn sàng bộ luật xếp hạng cơ sở (`RULES_BASELINE`) | Hoàn tất bảng trọng số và luật nghiệp vụ | **PASS** |
| **G1-C3** | Vượt qua bộ kiểm thử kiểm soát 40 ca hồi quy | 40/40 ca kiểm thử PASSED (100%) | **PASS** |
| **G1-C4** | Mô hình có mức nâng Precision@K vượt trội so với Baseline | Chưa chứng minh được trên dữ liệu giả lập | **FAIL** |
| **G1-C5** | Paired Bootstrap ($B=10.000$) có cận dưới khoảng tin cậy 95% $> 0$ | Cận dưới khoảng tin cậy 95% $\le 0$ | **FAIL** |
| **G1-C6** | Không suy giảm hiệu quả trên phân khúc tài khoản mới (`New Accounts`) | Không đủ bằng chứng thống kê độc lập | **FAIL** |
| **G1-C7** | Chữ ký phê duyệt chính thức của Independent Model Reviewer | Không phê duyệt triển khai ML trên SYNTHETIC | **FAIL** |
| **REAL_DATA** | Dữ liệu CRM thật được xác thực bởi SongNhat | Dữ liệu thực tế: `SYNTHETIC` | **FAIL** |

---

## 2. Dữ Liệu Đối Chuẩn Kỹ Thuật (Temporal Benchmark Details)

* **Phiên bản đánh giá:** `gate-g1-eval-v1.0.0`
* **Mô hình ứng viên:** `plpt-logreg-v1.0.0` (Logistic Regression trên không gian đặc trưng tiền thẩm định)
* **Ngưỡng tải dung lượng ($K$):** $K = 25$ hồ sơ ưu tiên hàng đầu.
* **Thời điểm cắt dữ liệu ($t_0$ Cutoff):** `2026-08-31T23:59:59+07:00`.
* **Mã băm tập kiểm thử niêm phong:** `3363339bb3a57fdaa871f8132467c6371aded758331be6b75213a15d883644f9` (200 hồ sơ được khóa bất biến trong `sealed_cohort_locks.json`).

---

## 3. Nghị Quyết Quản Trị Gate G1 (Resolution)

1. **Khóa thoái lui an toàn (`Safety Lock`):** Khóa cứng chế độ phục vụ nhân viên ở mức **`RULES_BASELINE`**. Mô hình học máy dự đoán (`PREDICTIVE_ML`) tuyệt đối không được phép hiển thị điểm số hoặc can thiệp trực tiếp vào thứ tự phân bổ danh sách khách hàng.
2. **Bảo tồn tính toàn vẹn tập niêm phong:** Tập kiểm thử niêm phong phục vụ Gate G1 được lưu giữ bất biến; nghiêm cấm nạp lại vào tập huấn luyện của bất kỳ phiên bản mô hình kế tiếp nào.
3. **Quy định chuyển tiếp Gate G2:** Được phép chuyển tiếp sang Gate G2 để đánh giá khả năng vận hành thử nghiệm có giám sát, với điều kiện mô hình học máy chỉ được chạy ở chế độ bóng (`Shadow Mode`) trong nền và không tự động cập nhật trọng số (`auto_retrain_enabled = false`).

---

## 4. Xác Nhận Chữ Ký Gate G1

* **Product Owner:** *Minh Hieu Phan* — Đã phê duyệt kích hoạt `FALLBACK_RULES_BASELINE`.
* **Lead Engineer:** *Nguyễn Tuấn Du* — Xác nhận thực thi cấu hình an toàn trên toàn bộ API.
* **Model Reviewer:** *Independent Reviewer* — Ký duyệt khóa thoái lui quy tắc cơ sở.
