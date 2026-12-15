"""TDD verification for Phase 4.2 governance docs: 62-item RFP matrix, 60-day anchor, 22 Jira stories & README sync."""

from pathlib import Path
import re


PROJECT_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_WP_CODES = [f"WP 0{i}" for i in range(1, 7)]

EXPECTED_22_STORIES = [
    ("US-01", "PLPT-9"),
    ("US-02", "PLPT-10"),
    ("US-03", "PLPT-11"),
    ("US-04", "PLPT-12"),
    ("US-05", "PLPT-13"),
    ("US-06", "PLPT-14"),
    ("US-07", "PLPT-15"),
    ("US-08", "PLPT-16"),
    ("US-09", "PLPT-17"),
    ("US-10", "PLPT-24"),
    ("US-11", "PLPT-25"),
    ("US-12", "PLPT-26"),
    ("US-13", "PLPT-27"),
    ("US-14", "PLPT-28"),
    ("US-15", "PLPT-55"),
    ("US-16", "PLPT-56"),
    ("US-17", "PLPT-57"),
    ("US-18", "PLPT-58"),
    ("US-19", "PLPT-75"),
    ("US-20", "PLPT-76"),
    ("US-21", "PLPT-77"),
    ("US-22", "PLPT-78"),
]


def _extract_section_table_rows(markdown_text: str, heading_prefix: str) -> list[list[str]]:
    """Extract markdown table data rows (excluding header and separator) under a level-2 heading."""
    lines = markdown_text.splitlines()
    in_section = False
    table_lines: list[str] = []
    for line in lines:
        if line.startswith("## "):
            if in_section:
                break
            if line.startswith(heading_prefix):
                in_section = True
            continue
        if not in_section:
            continue
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            table_lines.append(stripped)
        elif table_lines:
            break

    # Skip header row (index 0) and alignment separator row (index 1)
    rows: list[list[str]] = []
    for row_line in table_lines[2:]:
        cells = [cell.strip() for cell in row_line.strip("|").split("|")]
        rows.append(cells)
    return rows


def test_rfp_compliance_matrix_has_wp01_to_wp06_and_62_synced_items():
    matrix_path = PROJECT_ROOT / "docs" / "governance" / "rfp_requirement_compliance_matrix.md"
    text = matrix_path.read_text(encoding="utf-8")

    # Summary heading and summary table must reflect 62 items (57 codes + 5 gates)
    assert "62 Hạng mục" in text or "62 hạng mục" in text
    assert "57" in text

    summary_rows = _extract_section_table_rows(text, "## Tóm tắt Độ phủ Tuân thủ")
    assert len(summary_rows) == 10, f"Expected 9 group rows + 1 total row, got {len(summary_rows)}"

    group_summary_rows = summary_rows[:-1]
    total_row = summary_rows[-1]

    section_headings = [
        "## 1. Yêu cầu Dữ liệu",
        "## 2. Yêu cầu Mô hình",
        "## 3. Yêu cầu Giao diện",
        "## 4. Yêu cầu Bảo mật",
        "## 5. Yêu cầu Vận hành",
        "## 6. Yêu cầu Bối cảnh Việt Nam",
        "## 7. Yêu cầu Gói bàn giao",
        "## 8. Yêu cầu Gói công việc",
        "## 9. Trạng thái các Cổng Kiểm soát Phát hành",
    ]

    total_actual_items = 0
    total_actual_dat = 0
    total_actual_cho = 0

    for summary_row, heading in zip(group_summary_rows, section_headings, strict=True):
        expected_total = int(re.sub(r"[^\d]", "", summary_row[2]))
        expected_dat = int(re.sub(r"[^\d]", "", summary_row[3]))
        expected_cho = int(re.sub(r"[^\d]", "", summary_row[4]))
        assert expected_total == expected_dat + expected_cho, f"Mismatch in summary row {summary_row[0]}"

        detail_rows = _extract_section_table_rows(text, heading)
        actual_total = len(detail_rows)
        actual_dat = sum(1 for row in detail_rows if row[-1].startswith("`ĐẠT (Kỹ thuật/SYNTHETIC)`"))
        actual_cho = sum(1 for row in detail_rows if row[-1].startswith("`CHỜ DỮ LIỆU THẬT / KÝ DUYỆT`"))

        assert actual_total == expected_total, (
            f"Section '{heading}' row count {actual_total} != summary {expected_total}"
        )
        assert actual_dat == expected_dat, (
            f"Section '{heading}' ĐẠT count {actual_dat} != summary {expected_dat}"
        )
        assert actual_cho == expected_cho, (
            f"Section '{heading}' CHỜ count {actual_cho} != summary {expected_cho}"
        )
        assert actual_dat + actual_cho == actual_total, f"Unclassified status row in section '{heading}'"

        total_actual_items += actual_total
        total_actual_dat += actual_dat
        total_actual_cho += actual_cho

    summary_grand_total = int(re.sub(r"[^\d]", "", total_row[2]))
    summary_grand_dat = int(re.sub(r"[^\d]", "", total_row[3]))
    summary_grand_cho = int(re.sub(r"[^\d]", "", total_row[4]))

    assert summary_grand_total == total_actual_items == 62
    assert summary_grand_dat == total_actual_dat
    assert summary_grand_cho == total_actual_cho
    assert summary_grand_dat + summary_grand_cho == 62

    # Dedicated WP 01 - WP 06 section with all 6 rows and dependencies/cost/owner detail
    wp_rows = _extract_section_table_rows(text, "## 8. Yêu cầu Gói công việc")
    assert len(wp_rows) == 6
    for wp_code, row in zip(EXPECTED_WP_CODES, wp_rows, strict=True):
        assert wp_code in row[0], f"Missing {wp_code} in WP section row: {row[0]}"
        assert len(row) >= 6, f"{wp_code} row must include dedicated dependency/cost/owner column"
        assert all(cell.strip() for cell in row), f"{wp_code} row has empty cell"

    # Phase 1-4 technical upgrades reflected across relevant matrix rows
    for token in (
        "test_outcome_rubric_ingest.py",
        "test_steward_decisions.py",
        "GET /api/v1/workspace/export",
        "overdue_2bd_items",
        "CURRENT_LAWFUL_FIFO",
        "model_artifact.json",
        "test_predictive_ml_queue_serving.py",
        "restriction_journal.py",
        "scripts/ops/run_daily_ops.py",
        # Sprint 5 cross-sync tokens required by test_plpt78
        "proprietary_dependencies_and_exit_alternatives",
        "artifact_correction_decision_matrix",
        "del_05_workload_pricing_and_overage_controls",
        "end_to_end_provider_disruption_reporting_required",
        "unresolved_outcome_maturity",
        "annex_c_retention_approval",
    ):
        assert token in text, f"Missing expected token in rfp_requirement_compliance_matrix.md: {token}"


def test_60_day_followup_plan_anchored_to_last_enrolled_enquiry_t0():
    plan_path = PROJECT_ROOT / "docs" / "governance" / "60_day_outcome_followup_plan.md"
    text = plan_path.read_text(encoding="utf-8")

    assert "last_enrolled_enquiry_t0" in text
    assert "hồ sơ cuối cùng được đưa vào pilot" in text.lower()
    assert "60 ngày dương lịch" in text.lower()
    assert "thời gian đối soát" in text.lower()
    assert "auto_retrain_enabled = false" in text
    assert "sealed_cohort_locks.json" in text
    assert "pilot_assignments" in text
    for milestone in ("+15", "+30", "+45", "+60", "OPS 08"):
        assert milestone in text, f"Missing milestone '{milestone}' in 60_day_outcome_followup_plan.md"


def test_jira_22_stories_reconciliation_covers_all_stories_and_pending_signoffs():
    reconcile_path = PROJECT_ROOT / "docs" / "governance" / "jira_22_stories_reconciliation.md"
    assert reconcile_path.exists(), "Missing docs/governance/jira_22_stories_reconciliation.md"
    text = reconcile_path.read_text(encoding="utf-8")

    assert "94" in text and "8 Epic" in text
    assert "Jira_Group08.xlsx" in text
    assert "SongNhat_Vietnam_Predictive_Lead_Prioritization_RFP.md" in text
    assert "Kết quả kỹ thuật & Bằng chứng trong repo" in text
    assert "Tiêu chí nghiệm thu, Người duyệt & Hồ sơ còn chờ SongNhat" in text

    rows = _extract_section_table_rows(text, "## 2. Bảng Đối chiếu 22 Story Jira")
    assert len(rows) == 22, f"Expected 22 Story rows, got {len(rows)}"

    row_by_plpt: dict[str, list[str]] = {}
    for (expected_us, expected_plpt), row in zip(EXPECTED_22_STORIES, rows, strict=True):
        joined = " | ".join(row)
        assert expected_us in joined, f"Missing {expected_us} in row: {joined}"
        assert expected_plpt in joined, f"Missing {expected_plpt} in row: {joined}"
        row_by_plpt[expected_plpt] = row

    # Critical stories requiring real-data / SongNhat signoff must explicitly state pending approval
    for plpt_id, expected_marker in (
        ("PLPT-13", "G0"),
        ("PLPT-55", "G2"),
        ("PLPT-57", "baseline_on_time_rate"),
        ("PLPT-75", "restore"),
        ("PLPT-76", "subprocessor"),
        ("PLPT-78", "last_enrolled_enquiry_t0"),
    ):
        acceptance_col = row_by_plpt[plpt_id][-1]
        assert "CHỜ" in acceptance_col, f"{plpt_id} must explicitly flag pending SongNhat sign-off/real evidence"
        assert expected_marker.lower() in acceptance_col.lower(), (
            f"{plpt_id} acceptance column missing required detail '{expected_marker}'"
        )


def test_governance_readme_and_root_readme_synced_with_62_items_and_jira_reconciliation():
    gov_readme = (PROJECT_ROOT / "docs" / "governance" / "README.md").read_text(encoding="utf-8")
    assert "jira_22_stories_reconciliation.md" in gov_readme
    assert "62 hạng mục" in gov_readme
    assert "WP 01" in gov_readme and "WP 06" in gov_readme
    # Preserve links verified by test_plpt77_handover_exit.py
    assert "pilot_evidence_and_gate_g3_g4_dossier.md" in gov_readme
    assert "60_day_outcome_followup_plan.md" in gov_readme
    assert "vietnam_compliance_and_subprocessor_dossier.md" in gov_readme

    root_readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert "62 hạng mục" in root_readme or "62/62" in root_readme
    assert "57" in root_readme
    assert "WP 01" in root_readme
    assert "jira_22_stories_reconciliation.md" in root_readme
    assert "scripts/ops/run_daily_ops.py" in root_readme
    assert "model_artifact.json" in root_readme
    assert "GET /api/v1/workspace/export" in root_readme
    assert "SYNTHETIC_ONLY" in root_readme
    assert "56/56" not in root_readme, "Stale 56/56 compliance matrix count still in README.md"
    assert "126/126" not in root_readme, "Stale 126/126 pytest count still in README.md"
