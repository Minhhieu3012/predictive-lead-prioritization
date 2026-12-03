# Quản trị Cổng Phát hành & Tuân thủ Pháp lý Việt Nam (`docs/governance/`)

Thư mục này lưu trữ các biên bản chốt cổng kiểm soát chính thức theo RFP SongNhat Mục 7, Mục 8, Mục 9 (`Gate G1`, `Gate G2`, `Gate G3`, `Gate G4`), Mục 12 (`DEL 03`) và hồ sơ tuân thủ pháp lý Việt Nam trước khi đưa hệ thống vào vận hành dữ liệu thật (`SEC 01`–`SEC 08`, `Annex F`, `Annex G`).

---

## Danh Mục Hồ Sơ & Biên Bản Chốt Cổng Quản Trị

1. **[Biên bản chốt Cổng Gate G1 (`gate_g1_decision_record.md`)](gate_g1_decision_record.md):**
   * Đối chiếu kết quả đối chuẩn thời gian [`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json) và 40 ca kiểm soát [`artifacts/gate_g1/control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json).
   * Khóa thoái lui an toàn: `gate_g1_decision = "FALLBACK_RULES_BASELINE"` trên dữ liệu tổng hợp.

2. **[Biên bản chốt Cổng Gate G2 (`gate_g2_decision_record.md`)](gate_g2_decision_record.md):**
   * Phê duyệt chạy giai đoạn thử nghiệm có giám sát tối thiểu 20 ngày làm việc (`PLPT-57`).
   * Xác nhận tuân thủ pháp lý Việt Nam (Luật 91/2025, 134/2025, 116/2025), phân quyền 5 vai trò RBAC, SLA xử lý sự cố 4 giờ và chấm điểm ẩn (`Shadow Scoring`) với giao diện nhân viên khóa cứng ở `RULES_BASELINE`.

3. **[Hồ sơ Bằng chứng Vận hành Pilot & Báo cáo Nghiệm thu DEL 03 (`pilot_evidence_and_gate_g3_g4_dossier.md`)](pilot_evidence_and_gate_g3_g4_dossier.md):**
   * Tổng hợp toàn diện bằng chứng kỹ thuật (40/40 fixtures, $p95 = 0.082$s, mẻ $0.85$ phút, gitleaks clean).
   * Đo lường hiệu quả 20 ngày: giảm $41.67\%$ công sức thẩm định ($\ge 20\%$), tỷ lệ đúng hạn $100\%$, 0 xung đột tài khoản.
   * Rà soát đại diện loại trừ 4 chiều theo `SEC 05` / `DAT 08` và đối chiếu bộ dữ liệu JSON [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json).

4. **[Kế hoạch Theo dõi Nhãn Trưởng thành 60 Ngày & Quản trị Retrain OPS 08 (`60_day_outcome_followup_plan.md`)](60_day_outcome_followup_plan.md):**
   * Chỉ định rõ vai trò chịu trách nhiệm (Data Steward + Sales Owner) và nguồn kinh phí thuộc Bên Mua.
   * Khóa hủy vĩnh viễn tập niêm phong cũ, thiết lập 5 điều kiện tiên quyết bắt buộc trước khi xem xét huấn luyện lại và duy trì cấu hình `auto_retrain_enabled = false`.

5. **[Biên bản Quyết định Nghiệm thu Kỹ thuật Gate G3 (`gate_g3_decision_record.md`)](gate_g3_decision_record.md):**
   * Phê duyệt chính thức nghiệm thu kỹ thuật bàn giao DEL 01–DEL 03.
   * Tuyên bố phân định tuyệt đối: Nghiệm thu kỹ thuật Gate G3 tách rời khỏi quyết định thương mại mở rộng đầu tư tại Gate G4.

---

## Lưu Ý Pháp Lý & Giới Hạn Quản Trị Bắt Buộc

* **Giới hạn phi nhân quả (Non-Causal Limitation):** Mức nâng độ chính xác xếp hạng offline phản ánh mối tương quan thống kê lịch sử và không cấu thành cam kết tăng doanh thu bán hàng mang tính nhân quả.
* **Phạm vi học thuật trên dữ liệu tổng hợp (Academic Synthetic Scope):** 5 Sprint học thuật được triển khai trên dữ liệu giả lập có kiểm soát (**SYNTHETIC**). Mọi quyết định mở rộng thương mại cần kiểm chứng lại trên dữ liệu thật trưởng thành của SongNhat.
