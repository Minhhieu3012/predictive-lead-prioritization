"""TDD tests cho Hang muc 2.2 (PLPT-70): Khoa phan nhom pilot theo account_key, dem xung dot va helper telemetry."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import pytest

from src.pilot.pilot_tracker import (
    assign_or_get_pilot_treatment,
    compute_due_on_time_counts,
    ensure_pilot_tables,
    record_exposure_logs_batch,
    summarize_pilot_20bd,
)

VN_TZ = timezone(timedelta(hours=7))


def test_same_account_with_two_projects_gets_same_arm_and_zero_conflicts(tmp_path: Path):
    db_path = tmp_path / "pilot_acct_lock.db"
    now = datetime(2026, 10, 5, 9, 0, 0, tzinfo=VN_TZ)

    r1 = assign_or_get_pilot_treatment(
        db_path,
        account_key="ACCT-SONGN-01",
        project_ref_code="PRJ-ALPHA",
        now=now,
    )
    r2 = assign_or_get_pilot_treatment(
        db_path,
        account_key=" acct-songn-01 ",
        project_ref_code="PRJ-BETA",
        now=now + timedelta(hours=2),
    )

    assert r1["assignment_key"] == "ACCT:ACCT-SONGN-01"
    assert r2["assignment_key"] == "ACCT:ACCT-SONGN-01"
    assert r1["treatment_arm"] == r2["treatment_arm"]
    assert r1["assigned_at"] == r2["assigned_at"]

    with sqlite3.connect(str(db_path)) as conn:
        row_count = conn.execute("SELECT COUNT(*) FROM pilot_assignments").fetchone()[0]
    assert row_count == 1

    summary = summarize_pilot_20bd(db_path)
    assert summary["pilot_assignments_count"] == 1
    assert summary["account_assignment_conflict_count"] == 0


def test_legacy_conflicting_rows_same_account_different_projects_detected(tmp_path: Path):
    db_path = tmp_path / "pilot_legacy_conflict.db"
    with sqlite3.connect(str(db_path)) as conn:
        ensure_pilot_tables(conn)
        conn.executemany(
            """
            INSERT INTO pilot_assignments (assignment_key, account_key, project_ref_code, treatment_arm, assigned_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("PROJ:PRJ-OLD-1", "ACCT-LEGACY-01", "PRJ-OLD-1", "RULES_CONTROL", "2026-10-01T09:00:00+07:00"),
                ("PROJ:PRJ-OLD-2", " acct-legacy-01 ", "PRJ-OLD-2", "SUPERVISED_TREATMENT", "2026-10-01T10:00:00+07:00"),
                ("PROJ:PRJ-OK-1", "ACCT-CLEAN-01", "PRJ-OK-1", "RULES_CONTROL", "2026-10-01T11:00:00+07:00"),
                ("PROJ:PRJ-OK-2", "ACCT-CLEAN-01", "PRJ-OK-2", "RULES_CONTROL", "2026-10-01T12:00:00+07:00"),
            ],
        )
        conn.commit()

    summary = summarize_pilot_20bd(db_path)
    assert summary["pilot_assignments_count"] == 4
    assert summary["account_assignment_conflict_count"] == 1

    # Also verify fallback conflict counting when account_key is missing and project_ref_code conflicts
    with sqlite3.connect(str(db_path)) as conn:
        conn.executemany(
            """
            INSERT INTO pilot_assignments (assignment_key, account_key, project_ref_code, treatment_arm, assigned_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                ("PROJ:PRJ-NOACCT-1A", None, "PRJ-NOACCT", "RULES_CONTROL", "2026-10-01T13:00:00+07:00"),
                ("PROJ:PRJ-NOACCT-1B", "", "prj-noacct", "SUPERVISED_TREATMENT", "2026-10-01T14:00:00+07:00"),
            ],
        )
        conn.commit()

    summary2 = summarize_pilot_20bd(db_path)
    assert summary2["account_assignment_conflict_count"] == 2

    # Calling assign_or_get_pilot_treatment on an account with an existing legacy PROJ:* row must not add a conflict
    reused = assign_or_get_pilot_treatment(db_path, account_key="ACCT-CLEAN-01", project_ref_code="PRJ-NEW")
    assert reused["treatment_arm"] == "RULES_CONTROL"
    assert summarize_pilot_20bd(db_path)["account_assignment_conflict_count"] == 2


def test_fallback_to_project_ref_code_when_account_key_empty(tmp_path: Path):
    db_path = tmp_path / "pilot_fallback.db"
    now = datetime(2026, 10, 5, 9, 0, 0, tzinfo=VN_TZ)

    r1 = assign_or_get_pilot_treatment(db_path, account_key="", project_ref_code="prj-fallback-01", now=now)
    r2 = assign_or_get_pilot_treatment(db_path, account_key=None, project_ref_code="PRJ-FALLBACK-01", now=now)

    assert r1["assignment_key"] == "PROJ:PRJ-FALLBACK-01"
    assert r1["account_key"] is None
    assert r1["project_ref_code"] == "PRJ-FALLBACK-01"
    assert r1["treatment_arm"] == r2["treatment_arm"]

    with pytest.raises(ValueError):
        assign_or_get_pilot_treatment(db_path, account_key="  ", project_ref_code="")


def test_compute_due_on_time_counts():
    assert compute_due_on_time_counts("2026-10-15", "2026-10-14") == (1, 1)
    assert compute_due_on_time_counts("2026-10-15", date(2026, 10, 15)) == (1, 1)
    assert compute_due_on_time_counts("2026-10-15T17:00:00+07:00", "2026-10-15") == (1, 1)
    assert compute_due_on_time_counts("2026-10-15", "2026-10-16") == (1, 0)
    assert compute_due_on_time_counts("2026-10-15", date(2026, 10, 20)) == (1, 0)
    assert compute_due_on_time_counts(None, "2026-10-15") == (0, 0)
    assert compute_due_on_time_counts("", "2026-10-15") == (0, 0)
    assert compute_due_on_time_counts("   ", "2026-10-15") == (0, 0)
    assert compute_due_on_time_counts("not-a-date", "2026-10-15") == (0, 0)
    assert compute_due_on_time_counts("2026-13-45", "2026-10-15") == (0, 0)


def test_record_exposure_logs_batch_idempotent_same_day_and_isolated(tmp_path: Path):
    db_path = tmp_path / "pilot_exposure_batch.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("CREATE TABLE outcome_events (id INTEGER PRIMARY KEY AUTOINCREMENT, enquiry_id TEXT NOT NULL)")
        conn.execute("INSERT INTO outcome_events (enquiry_id) VALUES ('EXISTING-OUTCOME-1')")
        conn.commit()

    day1_early = datetime(2026, 10, 6, 1, 30, 0, tzinfo=VN_TZ)
    day1_late = datetime(2026, 10, 6, 15, 45, 0, tzinfo=VN_TZ)
    day2 = datetime(2026, 10, 7, 9, 0, 0, tzinfo=VN_TZ)

    items = [
        {"enquiry_id": "ENQ-001", "account_key": "ACCT-BATCH-1", "project_ref_code": "PRJ-1", "model_rank": 1},
        {"enquiry_id": "ENQ-002", "account_key": "ACCT-BATCH-1", "project_ref_code": "PRJ-2", "model_rank": 2},
        {"enquiry_id": "ENQ-003", "account_key": "ACCT-BATCH-2", "project_ref_code": "PRJ-3", "model_rank": 3},
        {"enquiry_id": "ENQ-001", "account_key": "ACCT-BATCH-1", "project_ref_code": "PRJ-1", "model_rank": 1},
    ]

    first = record_exposure_logs_batch(
        db_path,
        items=items,
        staff_id="sales_01",
        scoring_mode="RULES_BASELINE",
        now=day1_early,
    )
    assert first == {"recorded": 3, "skipped_duplicates": 1, "exposure_logs_count": 3}

    # Same day (later hour in VN_TZ) -> completely idempotent
    second = record_exposure_logs_batch(
        db_path,
        items=items[:3],
        staff_id="sales_01",
        scoring_mode="RULES_BASELINE",
        now=day1_late,
    )
    assert second == {"recorded": 0, "skipped_duplicates": 3, "exposure_logs_count": 3}

    # Next day -> recorded again
    third = record_exposure_logs_batch(
        db_path,
        items=items[:2],
        staff_id="sales_01",
        scoring_mode="RULES_BASELINE",
        now=day2,
    )
    assert third == {"recorded": 2, "skipped_duplicates": 0, "exposure_logs_count": 5}

    # Different staff_id on same day -> recorded separately
    fourth = record_exposure_logs_batch(
        db_path,
        items=items[:1],
        staff_id="sales_02",
        scoring_mode="RULES_BASELINE",
        now=day1_late,
    )
    assert fourth == {"recorded": 1, "skipped_duplicates": 0, "exposure_logs_count": 6}

    # Different scoring_mode on same day & staff -> recorded separately
    fifth = record_exposure_logs_batch(
        db_path,
        items=items[:1],
        staff_id="sales_01",
        scoring_mode="SHADOW_MODEL",
        now=day1_late,
    )
    assert fifth == {"recorded": 1, "skipped_duplicates": 0, "exposure_logs_count": 7}

    with sqlite3.connect(str(db_path)) as conn:
        acct1_arms = {
            r[0]
            for r in conn.execute(
                "SELECT treatment_arm FROM exposure_logs WHERE account_key = 'ACCT-BATCH-1'"
            ).fetchall()
        }
        outcome_count = conn.execute("SELECT COUNT(*) FROM outcome_events").fetchone()[0]

    assert len(acct1_arms) == 1
    assert outcome_count == 1

    summary = summarize_pilot_20bd(db_path)
    assert summary["account_assignment_conflict_count"] == 0
    assert summary["exposure_logs_count"] == 7
    assert summary["table_isolation"]["outcome_events_count"] == 1
    assert summary["table_isolation"]["isolated_tables"] is True
