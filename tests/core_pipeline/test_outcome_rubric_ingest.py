"""TDD tests cho Hang muc 1.1 (RFP DAT 03 / DAT 04): Chuan hoa nhan outcome theo Rubric 3/3 + moc 60 ngay khi nap CSV."""

from __future__ import annotations

import contextlib
from pathlib import Path
import sqlite3

import pandas as pd

from src.ingest import csv_validator


def _write_csv(path: Path, rows: list[dict], columns: list[str] | None = None) -> None:
    if rows:
        pd.DataFrame(rows).to_csv(path, index=False, encoding="utf-8")
    else:
        pd.DataFrame(columns=columns or []).to_csv(path, index=False, encoding="utf-8")


def _configure_paths(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    enq_csv = tmp_path / "enquiries_snapshot.csv"
    out_csv = tmp_path / "outcome_events.csv"
    db_path = tmp_path / "songnhat.db"

    monkeypatch.setattr(csv_validator, "ENQUIRIES_PATH", enq_csv)
    monkeypatch.setattr(csv_validator, "OUTCOMES_PATH", out_csv)
    monkeypatch.setattr(csv_validator, "QUARANTINE_PATH", tmp_path / "quarantine_rows.csv")
    monkeypatch.setattr(csv_validator, "QUARANTINE_OUTCOMES_PATH", tmp_path / "quarantine_outcomes.csv")
    monkeypatch.setattr(csv_validator, "DB_PATH", db_path)
    return enq_csv, out_csv, db_path


def _enq_row(
    enquiry_id: str,
    *,
    t0_time: str = "2026-06-01T08:00:00+07:00",
    extraction_time: str = "2026-06-02T08:00:00+07:00",
    workflow_state: str = "New",
) -> dict:
    return {
        "enquiry_id": enquiry_id,
        "account_key": f"ACCT-{enquiry_id}",
        "cohort": "TRAINING_CANDIDATE",
        "source": "CRM",
        "t0_time": t0_time,
        "extraction_time": extraction_time,
        "product_family": "Motor_DongCo",
        "spec_completeness": "Full",
        "workflow_state": workflow_state,
    }


def _out_row(
    enquiry_id: str,
    *,
    event_type: str = "QUALIFICATION_CONFIRMED",
    event_time: str = "2026-07-01T08:00:00+07:00",
    recorded_at: str = "",
    qualification_evidence: str = "Business need + product fit + agreed next step documented",
    business_need_confirmed: str = "Yes",
    product_fit_confirmed: str = "Yes",
    agreed_next_step_confirmed: str = "Yes",
    observer_coverage: str = "Complete",
    observation_window_days: int | str = 60,
    maturity_state: str = "MATURE",
    label: str = "POSITIVE",
    correction_status: str = "No correction",
    cohort: str = "TRAINING_CANDIDATE",
) -> dict:
    return {
        "enquiry_id": enquiry_id,
        "event_type": event_type,
        "event_time": event_time,
        "recorded_at": recorded_at or event_time,
        "qualification_evidence": qualification_evidence,
        "business_need_confirmed": business_need_confirmed,
        "product_fit_confirmed": product_fit_confirmed,
        "agreed_next_step_confirmed": agreed_next_step_confirmed,
        "observer_coverage": observer_coverage,
        "observation_window_days": observation_window_days,
        "maturity_state": maturity_state,
        "label": label,
        "correction_status": correction_status,
        "cohort": cohort,
    }


def test_valid_positive_and_negative_rubric_rows_keep_labels_without_audit_noise(tmp_path, monkeypatch):
    enq_csv, out_csv, db_path = _configure_paths(tmp_path, monkeypatch)

    _write_csv(enq_csv, [
        _enq_row("SN-POS-OK"),
        _enq_row("SN-NEG-FULL"),
        _enq_row("SN-NEG-COMPLETE"),
        _enq_row("SN-OPEN-UNK", t0_time="2026-07-20T08:00:00+07:00"),
    ])
    _write_csv(out_csv, [
        _out_row("SN-POS-OK", event_time="2026-07-01T08:00:00+07:00"),
        _out_row(
            "SN-NEG-FULL",
            event_type="60_DAY_MATURITY_NO_QUALIFICATION",
            event_time="2026-07-31T08:00:00+07:00",
            qualification_evidence="No qualifying event recorded during full 60-day window",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="FULL",
            observation_window_days=60,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
        _out_row(
            "SN-NEG-COMPLETE",
            event_type="60_DAY_MATURITY_NO_QUALIFICATION",
            event_time="2026-07-31T08:00:00+07:00",
            qualification_evidence="No qualifying event recorded during full 60-day window",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="Complete",
            observation_window_days=60,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
        _out_row(
            "SN-OPEN-UNK",
            event_type="PENDING_OBSERVATION",
            event_time="2026-07-25T08:00:00+07:00",
            qualification_evidence="Within 60-day observation window",
            business_need_confirmed="Unknown",
            product_fit_confirmed="Unknown",
            agreed_next_step_confirmed="Unknown",
            observer_coverage="In_Progress",
            observation_window_days=5,
            maturity_state="IMMATURE",
            label="Unknown",
        ),
    ])

    csv_validator.validate_and_load()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        rows = dict(
            conn.execute(
                "SELECT enquiry_id, label || '|' || maturity_state || '|' || correction_status FROM raw_outcomes"
            ).fetchall()
        )
        audit_count = conn.execute("SELECT COUNT(*) FROM outcome_rubric_audit_logs").fetchone()[0]

    assert rows["SN-POS-OK"] == "POSITIVE|MATURE|No correction"
    assert rows["SN-NEG-FULL"] == "NEGATIVE|MATURE|No correction"
    assert rows["SN-NEG-COMPLETE"] == "NEGATIVE|MATURE|No correction"
    assert rows["SN-OPEN-UNK"] == "Unknown|IMMATURE|No correction"
    assert audit_count == 0


def test_positive_contradictions_downgraded_to_unknown_with_audit(tmp_path, monkeypatch):
    enq_csv, out_csv, db_path = _configure_paths(tmp_path, monkeypatch)

    _write_csv(enq_csv, [
        _enq_row("SN-CRM-ONLY"),
        _enq_row("SN-MISS-CRITERION"),
        _enq_row("SN-MISS-EVIDENCE"),
        _enq_row("SN-PLACEHOLDER-EVIDENCE"),
    ])
    _write_csv(out_csv, [
        _out_row(
            "SN-CRM-ONLY",
            event_type="CRM_STAGE_QUALIFIED",
            event_time="2026-06-21T08:00:00+07:00",
            qualification_evidence="",
            business_need_confirmed="Yes",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="In_Progress",
            observation_window_days=20,
            maturity_state="MATURE",
            label="POSITIVE",
        ),
        _out_row(
            "SN-MISS-CRITERION",
            event_time="2026-06-21T08:00:00+07:00",
            qualification_evidence="Call notes confirmed need and fit",
            business_need_confirmed="Yes",
            product_fit_confirmed="Yes",
            agreed_next_step_confirmed="No",
            observer_coverage="In_Progress",
            observation_window_days=20,
            maturity_state="MATURE",
            label="POSITIVE",
        ),
        _out_row(
            "SN-MISS-EVIDENCE",
            event_time="2026-06-21T08:00:00+07:00",
            qualification_evidence="",
            business_need_confirmed="Yes",
            product_fit_confirmed="Yes",
            agreed_next_step_confirmed="Yes",
            observer_coverage="In_Progress",
            observation_window_days=20,
            maturity_state="MATURE",
            label="POSITIVE",
        ),
        _out_row(
            "SN-PLACEHOLDER-EVIDENCE",
            event_time="2026-06-21T08:00:00+07:00",
            qualification_evidence="CRM stage only",
            business_need_confirmed="Yes",
            product_fit_confirmed="Yes",
            agreed_next_step_confirmed="Yes",
            observer_coverage="In_Progress",
            observation_window_days=20,
            maturity_state="MATURE",
            label="POSITIVE",
        ),
    ])

    csv_validator.validate_and_load()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        outcomes = {
            r[0]: (r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT enquiry_id, label, maturity_state, correction_status FROM raw_outcomes"
            ).fetchall()
        }
        history = {
            r[0]: (r[1], r[2])
            for r in conn.execute("SELECT enquiry_id, label, maturity_state FROM raw_outcome_events").fetchall()
        }
        audits = {
            r[0]: (r[1], r[2], r[3], r[4])
            for r in conn.execute(
                "SELECT enquiry_id, claimed_label, evaluated_label, evaluated_maturity_state, reason "
                "FROM outcome_rubric_audit_logs"
            ).fetchall()
        }

    for eid in ("SN-CRM-ONLY", "SN-MISS-CRITERION", "SN-MISS-EVIDENCE", "SN-PLACEHOLDER-EVIDENCE"):
        assert outcomes[eid][0] == "Unknown"
        assert outcomes[eid][1] == "IMMATURE"
        assert "POSITIVE->Unknown" in outcomes[eid][2]
        assert history[eid] == ("Unknown", "IMMATURE")
        assert audits[eid][:3] == ("POSITIVE", "Unknown", "IMMATURE")
        assert audits[eid][3]


def test_negative_contradictions_downgraded_for_short_window_or_incomplete_coverage(tmp_path, monkeypatch):
    enq_csv, out_csv, db_path = _configure_paths(tmp_path, monkeypatch)

    _write_csv(enq_csv, [
        _enq_row("SN-NEG-EARLY"),
        _enq_row("SN-NEG-PARTIAL"),
        _enq_row("SN-NEG-SHORT-OBS"),
    ])
    _write_csv(out_csv, [
        _out_row(
            "SN-NEG-EARLY",
            event_type="60_DAY_MATURITY_NO_QUALIFICATION",
            event_time="2026-07-01T08:00:00+07:00",  # 30 days < 60
            qualification_evidence="No qualifying event",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="FULL",
            observation_window_days=60,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
        _out_row(
            "SN-NEG-PARTIAL",
            event_type="60_DAY_MATURITY_NO_QUALIFICATION",
            event_time="2026-08-05T08:00:00+07:00",  # 65 days >= 60, but coverage PARTIAL
            qualification_evidence="No qualifying event",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="PARTIAL",
            observation_window_days=65,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
        _out_row(
            "SN-NEG-SHORT-OBS",
            event_type="60_DAY_MATURITY_NO_QUALIFICATION",
            event_time="2026-08-05T08:00:00+07:00",  # event day 65, but observation_window_days=45 < 60
            qualification_evidence="No qualifying event",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="FULL",
            observation_window_days=45,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
    ])

    csv_validator.validate_and_load()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        outcomes = {
            r[0]: (r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT enquiry_id, label, maturity_state, correction_status FROM raw_outcomes"
            ).fetchall()
        }
        audits = conn.execute(
            "SELECT enquiry_id, claimed_label, evaluated_label, evaluated_maturity_state FROM outcome_rubric_audit_logs"
        ).fetchall()

    for eid in ("SN-NEG-EARLY", "SN-NEG-PARTIAL", "SN-NEG-SHORT-OBS"):
        assert outcomes[eid][0] == "Unknown"
        assert outcomes[eid][1] == "IMMATURE"
        assert "NEGATIVE->Unknown" in outcomes[eid][2]

    assert sorted(audits) == [
        ("SN-NEG-EARLY", "NEGATIVE", "Unknown", "IMMATURE"),
        ("SN-NEG-PARTIAL", "NEGATIVE", "Unknown", "IMMATURE"),
        ("SN-NEG-SHORT-OBS", "NEGATIVE", "Unknown", "IMMATURE"),
    ]


def test_workflow_state_invalid_and_withdrawn_from_batch_and_sqlite(tmp_path, monkeypatch):
    enq_csv, out_csv, db_path = _configure_paths(tmp_path, monkeypatch)

    # Batch 1: seed SQLite with SN-SQLITE-INV (no outcome yet) + batch enquiries
    _write_csv(enq_csv, [
        _enq_row("SN-INV", workflow_state="invalid"),
        _enq_row("SN-WD-EARLY", workflow_state="withdrawn"),
        _enq_row("SN-WD-MATURE", workflow_state="withdrawn"),
        _enq_row("SN-SQLITE-INV", workflow_state="invalid"),
    ])
    _write_csv(out_csv, [
        _out_row("SN-INV", event_time="2026-06-15T08:00:00+07:00", label="POSITIVE"),
        _out_row(
            "SN-WD-EARLY",
            event_type="EARLY_CLOSURE",
            event_time="2026-06-21T08:00:00+07:00",
            qualification_evidence="Withdrawn at day 20",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="FULL",
            observation_window_days=20,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
        _out_row(
            "SN-WD-MATURE",
            event_type="EARLY_CLOSURE",
            event_time="2026-08-05T08:00:00+07:00",
            qualification_evidence="No qualifying event after 60d",
            business_need_confirmed="No",
            product_fit_confirmed="No",
            agreed_next_step_confirmed="No",
            observer_coverage="FULL",
            observation_window_days=65,
            maturity_state="MATURE",
            label="NEGATIVE",
        ),
    ])
    csv_validator.validate_and_load()

    # Batch 2: empty enquiries CSV, outcome arrives for SN-SQLITE-INV (must read t0 & workflow_state from SQLite)
    _write_csv(enq_csv, [], columns=csv_validator.REQUIRED_ENQ_COLS)
    _write_csv(out_csv, [
        _out_row("SN-SQLITE-INV", event_time="2026-06-20T08:00:00+07:00", label="POSITIVE"),
    ])
    csv_validator.validate_and_load()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        outcomes = {
            r[0]: (r[1], r[2])
            for r in conn.execute("SELECT enquiry_id, label, maturity_state FROM raw_outcomes").fetchall()
        }
        audits = {
            r[0]: (r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT enquiry_id, claimed_label, evaluated_label, evaluated_maturity_state "
                "FROM outcome_rubric_audit_logs"
            ).fetchall()
        }

    assert outcomes["SN-INV"] == ("Unknown", "INVALID_EXCLUDED")
    assert outcomes["SN-WD-EARLY"] == ("Unknown", "IMMATURE_EARLY_CLOSURE")
    assert outcomes["SN-WD-MATURE"] == ("NEGATIVE", "MATURE")
    assert outcomes["SN-SQLITE-INV"] == ("Unknown", "INVALID_EXCLUDED")

    assert audits["SN-INV"] == ("POSITIVE", "Unknown", "INVALID_EXCLUDED")
    assert audits["SN-WD-EARLY"] == ("NEGATIVE", "Unknown", "IMMATURE_EARLY_CLOSURE")
    assert audits["SN-SQLITE-INV"] == ("POSITIVE", "Unknown", "INVALID_EXCLUDED")
    assert "SN-WD-MATURE" not in audits


def test_late_positive_after_60d_pre_t0_event_and_idempotent_audit(tmp_path, monkeypatch):
    enq_csv, out_csv, db_path = _configure_paths(tmp_path, monkeypatch)

    _write_csv(enq_csv, [
        _enq_row("SN-LATE-POS-FULL"),
        _enq_row("SN-LATE-POS-PARTIAL"),
        _enq_row("SN-PRE-T0", t0_time="2026-06-10T08:00:00+07:00"),
    ])
    _write_csv(out_csv, [
        _out_row(
            "SN-LATE-POS-FULL",
            event_time="2026-08-05T08:00:00+07:00",  # day 65 > 60
            observer_coverage="FULL",
            observation_window_days=65,
            label="POSITIVE",
        ),
        _out_row(
            "SN-LATE-POS-PARTIAL",
            event_time="2026-08-05T08:00:00+07:00",  # day 65 > 60, partial coverage
            observer_coverage="PARTIAL",
            observation_window_days=65,
            label="POSITIVE",
        ),
        _out_row(
            "SN-PRE-T0",
            event_time="2026-06-05T08:00:00+07:00",  # before t0!
            observer_coverage="In_Progress",
            observation_window_days=0,
            label="POSITIVE",
        ),
    ])

    csv_validator.validate_and_load()
    # Idempotent re-run must not duplicate audit rows
    csv_validator.validate_and_load()

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        outcomes = {
            r[0]: (r[1], r[2], r[3])
            for r in conn.execute(
                "SELECT enquiry_id, label, maturity_state, correction_status FROM raw_outcomes"
            ).fetchall()
        }
        audit_count = conn.execute("SELECT COUNT(*) FROM outcome_rubric_audit_logs").fetchone()[0]

    assert outcomes["SN-LATE-POS-FULL"][:2] == ("NEGATIVE", "MATURE")
    assert "POSITIVE->NEGATIVE" in outcomes["SN-LATE-POS-FULL"][2]
    assert outcomes["SN-LATE-POS-PARTIAL"][:2] == ("Unknown", "IMMATURE")
    assert "POSITIVE->Unknown" in outcomes["SN-LATE-POS-PARTIAL"][2]
    assert outcomes["SN-PRE-T0"][:2] == ("Unknown", "IMMATURE")
    assert "POSITIVE->Unknown" in outcomes["SN-PRE-T0"][2]
    assert audit_count == 3
