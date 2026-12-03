# Quản trị Cổng Phát hành & Tuân thủ Pháp lý Việt Nam (`docs/governance/`)

Thư mục này lưu trữ các biên bản chốt cổng kiểm soát theo RFP Mục 9 & Mục 12 (`DEL 03`) và hồ sơ tuân thủ pháp lý trước khi vận hành dữ liệu thật (`SEC 03`, `Annex F`).

## Danh mục tài liệu Quản trị (Sprint 4–5)
1. **Biên bản chốt Gate G1 (`gate_g1_signoff.md`):** Đối chiếu báo cáo [`artifacts/gate_g1/gate_g1_benchmark_report.json`](../../artifacts/gate_g1/gate_g1_benchmark_report.json) và [`artifacts/gate_g1/control_fixtures_report.json`](../../artifacts/gate_g1/control_fixtures_report.json) (khóa `FALLBACK_RULES_BASELINE` nếu chưa đạt đủ `G1-C1..G1-C7` trên dữ liệu `REAL`).
2. **Biên bản chốt Gate G2 (`gate_g2_supervised_use_approval.md`):** Phê duyệt chạy Shadow Scoring (`src/models/shadow_runner.py`), kiểm thử RBAC 5 vai trò, đào tạo người dùng và kích hoạt sử dụng có giám sát 20 ngày làm việc (`PLPT-57`).
3. **Hồ sơ Bằng chứng Gate G3 / Gate G4 ([`pilot_evidence_and_gate_g3_g4_dossier.md`](pilot_evidence_and_gate_g3_g4_dossier.md)):** Tổng hợp bằng chứng vận hành từ [`artifacts/gate_g3/gate_g3_g4_evidence_dossier.json`](../../artifacts/gate_g3/gate_g3_g4_evidence_dossier.json), phân tách Gate G3 (nghiệm thu kỹ thuật trên `SYNTHETIC`) và Gate G4 (Restore/Exit), không đánh đồng offline lift với causal revenue (`PLPT-81`).
4. **Kế hoạch Theo dõi Kết quả Chín 60 Ngày ([`60_day_outcome_followup_plan.md`](60_day_outcome_followup_plan.md)):** Chỉ định chủ sở hữu & nguồn kinh phí theo dõi 60 ngày, khóa hủy cohort cũ và cấm tự động retrain khi chưa phê duyệt (`PLPT-80` / `OPS 08`).
5. **Hồ sơ Tuân thủ Pháp lý Việt Nam & Nhà thầu phụ ([`vietnam_compliance_and_subprocessor_dossier.md`](vietnam_compliance_and_subprocessor_dossier.md)):** Ma trận Controller/Processor (SongNhat / Team 08), lưu trữ 100% tại Việt Nam, ranh giới SLA 2h nội bộ vs 4h Purchaser và các ô chờ điền khi mở Gate G2 dữ liệu thật (`PLPT-89` / `SEC 03`, `SEC 04`, `SEC 08`).
