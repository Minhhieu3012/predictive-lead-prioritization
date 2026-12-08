# Hệ thống Tài liệu Dự án SongNhat AI-02 (`docs/`)

Thư mục `docs/` được phân tầng thành **4 nhóm rõ ranh giới** theo vòng đời dự án và các Gói bàn giao RFP (`DEL 01` – `DEL 06`):

| Thư mục | Phạm vi & Gói bàn giao RFP | Nội dung chính |
| :--- | :--- | :--- |
| [`docs/discovery/`](./discovery/) | **DEL 01 — Discovery & Gate G0 (Sprint 1 + Phụ lục chuẩn hóa)** | 5 tài liệu nền tảng `us_01` đến `us_05` (mốc `t0_time`, khung 60 ngày, công suất `K`, Rubric 3 điều kiện, cấu trúc 2 file CSV, pháp lý VN, hồ sơ G0) và Phụ lục chuẩn hóa [`del_01_go_addendum.md`](./discovery/del_01_go_addendum.md) (Chủ sở hữu SongNhat vs. 5 vai trò RBAC, hồ sơ độ phủ `DAT 08` & sai lệch chọn mẫu, checklist xác minh nút thắt G0, đối chiếu 3 tuyến chi phí Annex E & bản đồ khép kín Sprint 1–5). |
| [`docs/specs/`](./specs/) | **Đặc tả & Quyết định Kỹ thuật (Sprint 3–4)** | Quyết định nghiệp vụ & kiến trúc chi tiết: [`PO-Decisions-Daily-Lead-Workspace.md`](./specs/PO-Decisions-Daily-Lead-Workspace.md), [`ML-Pre-T0-Feature-Store-Decisions.md`](./specs/ML-Pre-T0-Feature-Store-Decisions.md) và các tài liệu Spec của Sprint 4 (`PLPT-56`, `PLPT-57`, `PLPT-58`). |
| [`docs/governance/`](./governance/) | **Quản trị Cổng, Pháp lý & Ma trận Tuân thủ (`DEL 03` / `SEC 03`)** | Ma trận tuân thủ toàn diện [`rfp_requirement_compliance_matrix.md`](./governance/rfp_requirement_compliance_matrix.md) (`DAT 01`–`08`, `MOD 01`–`08`, `USR 01`–`07`, `SEC 01`–`08`, `OPS 01`–`08`, `VN 01`–`06`, `DEL 01`–`06`, `G0`–`G4`), hồ sơ bằng chứng [`pilot_evidence_and_gate_g3_g4_dossier.md`](./governance/pilot_evidence_and_gate_g3_g4_dossier.md), kế hoạch [`60_day_outcome_followup_plan.md`](./governance/60_day_outcome_followup_plan.md) và hồ sơ pháp lý [`vietnam_compliance_and_subprocessor_dossier.md`](./governance/vietnam_compliance_and_subprocessor_dossier.md). |
| [`docs/handover/`](./handover/) | **Bàn giao, Vận hành & Khung TCO/Xóa (`DEL 04`–`DEL 06` — Sprint 5)** | Hướng dẫn sử dụng theo **5 vai trò RBAC** ([`user_guide_5_roles.md`](./handover/user_guide_5_roles.md)), sổ tay vận hành ([`operations_runbook.md`](./handover/operations_runbook.md)), quy trình xuất dữ liệu rời bỏ hệ thống ([`portable_exit_guide.md`](./handover/portable_exit_guide.md)) và khung TCO 3 năm / SLA 99.5% / Checklist xóa dữ liệu ([`del05_del06_tco_sla_and_deletion_checklist.md`](./handover/del05_del06_tco_sla_and_deletion_checklist.md)). |


