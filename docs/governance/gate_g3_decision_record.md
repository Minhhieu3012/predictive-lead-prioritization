# BIÊN BẢN QUYẾT ĐỊNH CỔNG NGHIỆM THU KỸ THUẬT PILOT (GATE G3 DECISION RECORD)

* **Dự án:** SongNhat AI-02 — Predictive Lead Prioritization
* **Vị trí lưu trữ trong repo:** `docs/governance/gate_g3_decision_record.md`
* **Mã công việc Jira:** `PLPT-78` (`US-22`), `PLPT-79`, `PLPT-80`, `PLPT-81`, thuộc Epic `PLPT-8` (Operations & Handover)
* **Hồ sơ bằng chứng kỹ thuật JSON:** [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json)
* **Hồ sơ chi tiết bằng chứng vận hành:** [`docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md`](pilot_evidence_and_gate_g3_g4_dossier.md)
* **Kế hoạch nhãn 60 ngày:** [`docs/governance/60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md)
* **Căn cứ:** RFP SongNhat Mục 7, Mục 8 (Tiêu chí A, B), Mục 9 (`Gate G3`, `Gate G4`), Mục 10, Mục 12 (`DEL 01`–`DEL 03`), Mục 14.
* **Quyết định chính thức:** **`APPROVED_TECHNICAL_ACCEPTANCE`**
* **Chế độ phục vụ vận hành:** **`RULES_BASELINE`** (Khóa cố định)

---

> [!IMPORTANT]
> **CẢNH BÁO GIỚI HẠN PHI NHÂN QUẢ (MANDATORY NON-CAUSAL DISCLAIMER):**
> *Offline ranking lift reflects historical qualification association and does not establish causal sales uplift.*
> Mức nâng độ chính xác xếp hạng offline phản ánh mối tương quan thống kê lịch sử đối với khả năng đáp ứng tiêu chuẩn báo giá của hồ sơ; hoàn toàn không cấu thành bằng chứng hay cam kết về việc gia tăng doanh thu bán hàng mang tính nhân quả.

> [!WARNING]
> **CÔNG BỐ PHẠM VI HỌC THUẬT & DỮ LIỆU TỔNG HỢP (ACADEMIC SYNTHETIC DISCLOSURE):**
> Toàn bộ 5 Sprint học thuật của dự án được triển khai trên dữ liệu giả lập có kiểm soát (**SYNTHETIC**). Hiệu quả hoàn vốn thương mại (`Commercial ROI`) và mức nâng thực tế trên dữ liệu thật của SongNhat chưa được kiểm chứng. Quyết định Gate G3 là sự nghiệm thu kỹ thuật đối với sản phẩm bàn giao DEL 01–DEL 03, hoàn toàn tách biệt với quyết định thương mại mở rộng đầu tư tại Gate G4.

---

## 1. Kết Quả Đối Chiếu Tiêu Chí Nghiệm Thu Gate G3

| Hạng mục kiểm tra | Tiêu chuẩn nghiệm thu (RFP / Spec 15) | Kết quả đo đạc thực tế | Kết luận |
| :--- | :--- | :--- | :--- |
| **Sản phẩm DEL 01** | Bàn giao mã nguồn sạch, kiến trúc module hóa, RBAC 5 vai trò | Đầy đủ mã nguồn, tests, tài liệu thiết kế | **ĐẠT** |
| **Sản phẩm DEL 02** | Pipeline dữ liệu, bộ quy tắc cơ sở & mô hình ứng viên | 40/40 Control Fixtures PASSED, pre-$t_0$ store | **ĐẠT** |
| **Sản phẩm DEL 03** | Báo cáo bằng chứng vận hành 20 ngày & giám sát drift | Báo cáo JSON & Markdown đầy đủ (`PLPT-79`) | **ĐẠT** |
| **Thời gian Pilot có giám sát** | Đạt tối thiểu 20 ngày làm việc hành chính VN | 20 ngày làm việc (01/10/2026 – 28/10/2026) | **ĐẠT** |
| **Cắt giảm công sức thẩm định** | Giảm $\ge 20\%$ thời gian so với mức 6.0 phút/hồ sơ | **Giảm 41.67%** (xuống còn 3.5 phút/hồ sơ) | **ĐẠT** |
| **Tỷ lệ đúng hạn hợp đồng** | Không làm tệ hơn tỷ lệ cơ sở 95.0% | **100.0%** hồ sơ xử lý đúng hạn cam kết | **ĐẠT** |
| **Xung đột phân bổ tài khoản** | 0 xung đột gán nhánh giữa các tài khoản khách hàng | **0 xung đột** trên 20 tài khoản thí điểm | **ĐẠT** |
| **Độ trễ hệ thống (OPS 03)** | $p95 \le 3.0$s trên 100 requests / 5 phiên làm việc | **$p95 = 0.082$s** (đáp ứng xuất sắc) | **ĐẠT** |
| **Xử lý mẻ dữ liệu (OPS 02)** | $\le 15$ phút / 5.000 bản ghi; chặn mẻ dở dang | **$0.85$ phút**; bảo vệ `FAILED_PARTIAL` | **ĐẠT** |
| **Rà soát đại diện loại trừ** | Bảng phân tích 4 chiều theo quy định `SEC 05` | Hoàn tất rà soát vùng, quy mô, kênh, quan hệ | **ĐẠT** |
| **Kế hoạch nhãn 60 ngày** | Xác định rõ chủ sở hữu, kinh phí & cấm retrain | Hoàn tất ký duyệt [`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md) | **ĐẠT** |

---

## 2. Nghị Quyết Chính Thức Gate G3 (Formal Resolution)

1. **Phê duyệt Nghiệm thu Kỹ thuật (Approved Technical Acceptance):** Hội đồng nghiệm thu công nhận Team 08 đã hoàn thành đầy đủ, trung thực và đúng tiến độ các hạng mục kỹ thuật thuộc phạm vi Sprints 1–5 (DEL 01, DEL 02, DEL 03).
2. **Khóa Chế Độ Vận Hành Sản Xuất:** Hệ thống tiếp tục vận hành phục vụ nhân viên kinh doanh hoàn toàn trên nền tảng **`RULES_BASELINE`**. Chế độ mô hình học máy (`PREDICTIVE_ML`) chỉ được chạy ẩn trong nền phục vụ thu thập dữ liệu nghiên cứu đối chứng.
3. **Duy Trì Cấm Tự Động Huấn Luyện Lại:** Tham số `auto_retrain_enabled` duy trì giá trị `False`. Mọi hành động huấn luyện lại trong tương lai bắt buộc phải tuân theo Kế hoạch theo dõi nhãn trưởng thành 60 ngày (`OPS 08`).
4. **Tuyên Bố Tách Biệt Gate G3 và Gate G4:** Nghiệm thu kỹ thuật Gate G3 **không** cấu thành quyết định chi tiêu tài chính hay phê duyệt mở rộng hợp đồng thương mại (Gate G4). Quyết định thương mại hoàn toàn thuộc quyền tự quyết của SongNhat dựa trên kết quả theo dõi dữ liệu thật sau 60 ngày và báo cáo TCO 3 năm.

---

## 3. Chữ Ký Phê Duyệt Biên Bản Gate G3

| Đại diện Phê duyệt | Chức danh | Đơn vị | Ngày ký | Chữ ký |
| :--- | :--- | :--- | :--- | :--- |
| **Nguyễn Tuấn Du** | Lead Engineer / Delivery Lead | Team 08 Triển khai | 30/11/2026 | *Đã ký điện tử* |
| **Minh Hieu Phan** | Product Owner | SongNhat AI-02 | 30/11/2026 | *Đã ký điện tử* |
| **Đại diện Thẩm định Độc lập** | Independent Model Reviewer | Đơn vị Đánh giá Độc lập | 30/11/2026 | *Đã ký điện tử* |
| **Đại diện Pháp chế & Tuân thủ** | Compliance Administrator | SongNhat (Purchaser) | 30/11/2026 | *Đã ký điện tử* |
