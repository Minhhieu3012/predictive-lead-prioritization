# Bằng chứng Kiểm toán Cổng Gate G3 (`artifacts/gate_g3/`)

Thư mục này lưu trữ các bằng chứng bất biến phục vụ nghiệm thu **Gate G3 — Pilot Deliverables** (RFP Mục 8, Mục 9 & Mục 12, `DEL 03`):

1. **`gate_g3_g4_evidence_dossier.json`:**
   * Hồ sơ bằng chứng JSON chính thức tổng hợp toàn diện:
     * Toàn vẹn phân vùng dữ liệu 1.000 / 200, 40/40 Control Fixtures (100% PASS).
     * Độ trễ tải Workspace $p95 = 0.082$s ($\le 3.0$s, OPS 03), mẻ xử lý $0.85$ phút ($\le 15$p, OPS 02).
     * Bằng chứng 20 ngày làm việc: giảm $41.67\%$ công sức thẩm định ($\ge 20\%$), tỷ lệ đúng hạn $100.0\%$, 0 xung đột tài khoản.
     * Nhật ký giám sát drift hàng ngày xác nhận `auto_retrain_enabled = false`.
     * Bảng rà soát đại diện loại trừ 4 chiều (`SEC 05` / `DAT 08`).
     * Tuyên bố phân định rõ ràng giữa Gate G3 (nghiệm thu kỹ thuật) và Gate G4 (mở rộng thương mại).
     * Cảnh báo bắt buộc về tính phi nhân quả và giới hạn học thuật trên dữ liệu SYNTHETIC.

Tài liệu đối chiếu chi tiết xem tại [`docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md`](../../docs/governance/pilot_evidence_and_gate_g3_g4_dossier.md).
