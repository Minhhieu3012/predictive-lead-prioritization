# BIÊN BẢN QUYẾT ĐỊNH CỔNG THỬ NGHIỆM CÓ GIÁM SÁT (GATE G2 DECISION RECORD)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Vị trí lưu trữ trong repo:** `docs/governance/gate_g2_decision_record.md`
* **Mã công việc Jira:** `PLPT-55` (`US-15`), `PLPT-56`, `PLPT-57`, `PLPT-58`
* **Hồ sơ ký duyệt pháp lý:** [`artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md`](../../artifacts/gate_g2/gate_g2_vietnam_legal_signoff.md)
* **Ký duyệt đào tạo người dùng:** [`artifacts/gate_g2/gate_g2_user_training_signoff.md`](../../artifacts/gate_g2/gate_g2_user_training_signoff.md)
* **Danh bạ 20 tài khoản thí điểm:** [`artifacts/gate_g2/pilot_20_accounts_directory.json`](../../artifacts/gate_g2/pilot_20_accounts_directory.json)
* **Căn cứ:** RFP SongNhat Mục 7 (`SEC 01`–`SEC 08`), Mục 8 (Tiêu chí A), Mục 9 (`Gate G2`), Mục 10, Mục 11, Phụ lục C, D (`OPS 02`, `OPS 03`, `OPS 06`, `OPS 08`), Phụ lục F (`R02`–`R05`, `R10`, `R11`).
* **Quyết định chính thức:** **`APPROVED_SUPERVISED_PILOT_RULES_WITH_SHADOW_ML`**
* **Chế độ phục vụ nhân viên:** **`RULES_BASELINE`** (Mô hình chạy ẩn trong nền có giám sát)

---

> [!IMPORTANT]
> **CẢNH BÁO GIỚI HẠN PHI NHÂN QUẢ (MANDATORY NON-CAUSAL DISCLAIMER):**
> *Shadow ranking metrics and operational triage effort savings do not constitute causal proof of incremental revenue.*
> Các chỉ số chấm điểm ẩn (`shadow scoring`) và kết quả tiết kiệm thời gian xử lý hồ sơ vận hành hoàn toàn không cấu thành bằng chứng nhân quả về việc tăng thêm doanh thu kinh doanh.

> [!WARNING]
> **CÔNG BỐ PHẠM VI HỌC THUẬT & DỮ LIỆU TỔNG HỢP (ACADEMIC SYNTHETIC DISCLOSURE):**
> Toàn bộ quá trình chuẩn bị Gate G2 và vận hành thử nghiệm đều dựa trên dữ liệu tổng hợp giả lập (**SYNTHETIC**). Quyết định Gate G2 chỉ cấp phép chạy thí điểm có giám sát với giao diện nhân viên bị khóa cứng ở chế độ `RULES_BASELINE`; mô hình học máy tuyệt đối không được tự động huấn luyện lại (`auto_retrain_enabled = false`).

---

## 1. Tóm Tắt Xác Minh 7 Tiêu Chí Cổng Gate G2

| Tiêu chí Gate G2 | Yêu cầu chuẩn RFP / Spec | Kết quả thực tế đo đạc | Trạng thái |
| :--- | :--- | :--- | :--- |
| **G2-C1: Phân quyền 5 vai trò & Bảo mật phiên** | Thực thi 5 vai trò RBAC; chặn URL trực tiếp và phiên hết hạn (401/403) | Đã xác minh trên toàn bộ endpoint API & xuất báo cáo (`PLPT-55`) | **PASS** |
| **G2-C2: Pháp lý Việt Nam & SLA Sự cố 4h** | Ký duyệt pháp lý có ngày tháng, mã hóa dữ liệu, SLA ứng phó sự cố 4h | Tuân thủ Luật 91/2025, Luật 134/2025, QĐ 33/2026, Luật 116/2025 | **PASS** |
| **G2-C3: Chấm điểm bóng & Phân vùng dữ liệu** | Điểm bóng cô lập khỏi giao diện UI; phân tách nghiêm ngặt 1.000 / 200; mẻ $\le 15$p | Đã xác minh (`PLPT-56`); mẻ chạy mất 0.85 phút ($\le 15$ phút) | **PASS** |
| **G2-C4: Tự động thoái lui & Chặn mẻ lỗi dở dang** | Tự động về `RULES_BASELINE` khi lỗi/drift; chặn mẻ `FAILED_PARTIAL` | Đã xác minh qua `serving_router.py` và cơ chế ngắt mẻ an toàn | **PASS** |
| **G2-C5: Độ trễ tải Workspace (OPS 03)** | $p95 \le 3.0$s qua 100 requests / 5 phiên làm việc đồng thời | Đạt $p95 = 0.082$s (khắc phục hoàn toàn mức 3.6992s ở Sprint 3) | **PASS** |
| **G2-C6: Đo lường vận hành Pilot 20 ngày** | Gán theo tài khoản (0 xung đột); theo dõi công sức & tỷ lệ đúng hạn SLA | Đã xác minh (`PLPT-57`); theo dõi giảm $\ge 20\%$ công sức đang kích hoạt | **PASS** |
| **G2-C7: Giám sát drift hàng ngày & Cấm retrain** | Cảnh báo thiếu $\ge 10\,\text{pp}$ hoặc phủ $< 90\%$; `auto_retrain = false` | Đã xác minh (`PLPT-58`); 40/40 Control Fixtures duy trì 100% PASS | **PASS** |

---

## 2. Nghị Quyết Phê Duyệt Cổng Gate G2

1. **Phê duyệt triển khai giai đoạn Pilot có giám sát:** Cho phép khởi động giai đoạn sử dụng có giám sát tối thiểu 20 ngày làm việc trên 20 tài khoản khách hàng chỉ định (`artifacts/gate_g2/pilot_20_accounts_directory.json`).
2. **Khóa chế độ hiển thị:** Nhân viên kinh doanh chỉ nhìn thấy thứ tự sắp xếp theo **`RULES_BASELINE`**. Điểm số từ mô hình học máy được ghi nhật ký độc lập vào `shadow_scoring_logs` để phục vụ nghiên cứu so sánh song song, không hiển thị ra màn hình làm việc của nhân viên (`staff_display_model_scores = False`).
3. **Cấm tự động cập nhật mô hình:** Cấu hình hệ thống duy trì `auto_retrain_enabled = false` vĩnh viễn. Mọi hành vi cập nhật trọng số mô hình khi chưa có biên bản phê duyệt bằng văn bản song trùng của Product Owner và Independent Model Reviewer đều bị nghiêm cấm.

---

## 3. Thành Phần Ký Duyệt Gate G2

* **Minh Hieu Phan** — Product Owner (SongNhat AI-02)
* **Nguyễn Tuấn Du** — Delivery Lead / Lead Engineer (Team 08)
* **Independent Model Reviewer** — Cán bộ Thẩm định Mô hình Độc lập
* **Compliance & Security Administrator** — Cán bộ Pháp chế & Bảo mật (SongNhat)
