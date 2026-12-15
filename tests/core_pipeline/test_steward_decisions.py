"""TDD tests for Data Steward merge decision workflow (steward_review_queue, RFP DAT 01 / Annex B)."""

from pathlib import Path
import contextlib
import sqlite3

from fastapi.testclient import TestClient
import pandas as pd
import pytest

from src.api.main import app
from src.ingest.deduplicator import (
    deduplicate_enquiries,
    record_steward_merge_decision,
)
from src.security.auth import DEFAULT_SESSION_STORE


def _base_row(**overrides):
    row = {
        "enquiry_id": "SN-001",
        "account_key": "ACCT-100",
        "cohort": "TRAINING_CANDIDATE",
        "source": "WEB_FORM",
        "t0_time": "2026-10-01T08:00:00+07:00",
        "extraction_time": "2026-10-01T09:00:00+07:00",
        "product_family": "Motor_DongCo",
        "project_ref_code": "PRJ-A",
        "spec_completeness": "Full",
        "is_urgent_replacement": "Normal",
        "contract_due_date": "2026-10-30",
        "workflow_state": "New",
        "industry_at_t0": "Manufacturing",
        "enquiry_channel_at_t0": "WEB_FORM",
        "region_at_t0": "South",
        "account_age_days_at_t0": 100,
        "prior_purchase_count_at_t0": 2,
        "estimated_value_band_at_t0": "MEDIUM",
        "feature_event_time": "2026-10-01T08:00:00+07:00",
        "feature_available_at": "2026-10-01T08:00:00+07:00",
        "current_urgency": None,
        "current_due_date": "2026-10-30",
    }
    row.update(overrides)
    return row


def _seed_raw_enquiries(db_path: Path, rows: list[dict]) -> None:
    df = pd.DataFrame(rows)
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            df.to_sql("raw_enquiries", conn, index=False, if_exists="replace")


def _login(client: TestClient, user_id: str, role: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"user_id": user_id, "role": role})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_record_steward_merge_decision_validation_and_pair_normalization(tmp_path: Path):
    db_path = tmp_path / "steward_val.db"

    with pytest.raises(ValueError):
        record_steward_merge_decision(db_path, "SN-1", "SN-2", "DELETE", "invalid action", "steward_01")

    with pytest.raises(ValueError):
        record_steward_merge_decision(db_path, "SN-1", "SN-2", "MERGE", "   ", "steward_01")

    with pytest.raises(ValueError):
        record_steward_merge_decision(db_path, "SN-1", "SN-1", "MERGE", "same id", "steward_01")

    with pytest.raises(ValueError):
        record_steward_merge_decision(db_path, "", "SN-2", "MERGE", "empty id", "steward_01")

    with pytest.raises(ValueError):
        record_steward_merge_decision(db_path, "SN-1", "SN-2", "MERGE", "valid reason", "")

    # Normalized pair order: (SN-2, SN-1) -> (SN-1, SN-2)
    saved1 = record_steward_merge_decision(
        db_path, "SN-2", "SN-1", "keep_separate", "Two distinct factory lines", "steward_01"
    )
    assert saved1["enquiry_id_a"] == "SN-1"
    assert saved1["enquiry_id_b"] == "SN-2"
    assert saved1["decision"] == "KEEP_SEPARATE"
    assert saved1["decided_by"] == "steward_01"

    # Re-deciding the same normalized pair updates in-place (no duplicate rows)
    saved2 = record_steward_merge_decision(
        db_path, "SN-1", "SN-2", "MERGE", "Confirmed same project by sales", "steward_02"
    )
    assert saved2["decision"] == "MERGE"
    assert saved2["decided_by"] == "steward_02"

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        rows = conn.execute(
            "SELECT enquiry_id_a, enquiry_id_b, decision, reason, decided_by FROM steward_merge_decisions"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0] == ("SN-1", "SN-2", "MERGE", "Confirmed same project by sales", "steward_02")


def test_steward_merge_decision_merges_with_cf07_semantics_and_persists_across_reruns(tmp_path: Path):
    db_path = tmp_path / "steward_merge.db"
    _seed_raw_enquiries(
        db_path,
        [
            _base_row(
                enquiry_id="SN-10",
                t0_time="2026-10-01T08:00:00+07:00",
                extraction_time="2026-10-01T09:00:00+07:00",
                project_ref_code="PRJ-1",
                enquiry_channel_at_t0="WEB_FORM",
                industry_at_t0="Manufacturing",
                is_urgent_replacement="Normal",
                workflow_state="restricted_contact",
                current_due_date="2026-10-30",
            ),
            _base_row(
                enquiry_id="SN-20",
                t0_time="2026-10-02T10:00:00+07:00",
                extraction_time="2026-10-03T11:00:00+07:00",
                project_ref_code="",
                enquiry_channel_at_t0="DIRECT_EMAIL",
                industry_at_t0="Energy",
                is_urgent_replacement="Urgent",
                workflow_state="In Progress",
                current_due_date="2026-10-20",
            ),
        ],
    )

    # Before decision: CF-09 routes uncertain pair to steward_review_queue
    initial = deduplicate_enquiries(db_path=db_path)
    assert initial["clean_count"] == 2
    assert initial["duplicates_count"] == 0
    assert initial["steward_review_count"] == 1
    assert initial["math_check_passed"] is True

    # Steward confirms MERGE (passing reversed ID order to verify normalization)
    record_steward_merge_decision(
        db_path, "SN-20", "SN-10", "MERGE", "Same motor retrofit project", "steward_an"
    )

    after_merge = deduplicate_enquiries(db_path=db_path)
    assert after_merge["raw_count"] == 2
    assert after_merge["clean_count"] == 1
    assert after_merge["duplicates_count"] == 1
    assert after_merge["steward_review_count"] == 0
    assert after_merge["math_check_passed"] is True

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        conn.row_factory = sqlite3.Row
        clean = dict(conn.execute("SELECT * FROM clean_enquiries").fetchone())
        audit = dict(conn.execute("SELECT * FROM merge_audit_log").fetchone())
        queue_cnt = conn.execute("SELECT COUNT(*) FROM steward_review_queue").fetchone()[0]
        decision_cnt = conn.execute("SELECT COUNT(*) FROM steward_merge_decisions").fetchone()[0]

    # Preserves earliest t0 & immutable t0 features
    assert clean["enquiry_id"] == "SN-10"
    assert clean["t0_time"] == "2026-10-01T08:00:00+07:00"
    assert clean["enquiry_channel_at_t0"] == "WEB_FORM"
    assert clean["industry_at_t0"] == "Manufacturing"
    assert clean["is_urgent_replacement"] == "Normal"
    # Updates mutable operational fields from newer record + preserves restricted_contact
    assert clean["extraction_time"] == "2026-10-03T11:00:00+07:00"
    assert clean["current_due_date"] == "2026-10-20"
    assert clean["current_urgency"] == "Urgent"
    assert clean["workflow_state"] == "restricted_contact"

    # Audit log explicitly records Steward confirmed MERGE + decided_by
    assert audit["canonical_enquiry_id"] == "SN-10"
    assert audit["merged_enquiry_id"] == "SN-20"
    assert "Steward confirmed MERGE" in audit["merge_reason"]
    assert "steward_an" in audit["merge_reason"]
    assert queue_cnt == 0
    assert decision_cnt == 1

    # Re-running daily deduplication preserves decision table and stays idempotent
    rerun = deduplicate_enquiries(db_path=db_path)
    assert rerun["clean_count"] == 1
    assert rerun["duplicates_count"] == 1
    assert rerun["steward_review_count"] == 0
    assert rerun["math_check_passed"] is True


def test_steward_merge_on_attribute_conflict_and_keep_separate_on_second_pair(tmp_path: Path):
    db_path = tmp_path / "steward_mixed.db"
    _seed_raw_enquiries(
        db_path,
        [
            # Pair 1: conflicting spec_completeness (Full vs Minimal) -> will be MERGE
            _base_row(
                enquiry_id="SN-A1",
                account_key="ACCT-1",
                t0_time="2026-10-01T08:00:00+07:00",
                extraction_time="2026-10-01T09:00:00+07:00",
                project_ref_code="PRJ-X",
                spec_completeness="Full",
                workflow_state="New",
            ),
            _base_row(
                enquiry_id="SN-A2",
                account_key="ACCT-1",
                t0_time="2026-10-02T08:00:00+07:00",
                extraction_time="2026-10-02T12:00:00+07:00",
                project_ref_code="PRJ-X",
                spec_completeness="Minimal",
                workflow_state="Qualified",
            ),
            # Pair 2: conflicting urgency -> will be KEEP_SEPARATE
            _base_row(
                enquiry_id="SN-B1",
                account_key="ACCT-2",
                t0_time="2026-10-01T08:00:00+07:00",
                project_ref_code="PRJ-Y",
                is_urgent_replacement="Urgent",
            ),
            _base_row(
                enquiry_id="SN-B2",
                account_key="ACCT-2",
                t0_time="2026-10-02T08:00:00+07:00",
                project_ref_code="PRJ-Y",
                is_urgent_replacement="Normal",
            ),
            # Pair 3: missing project_ref_code -> undecided, must stay in steward_review_queue
            _base_row(
                enquiry_id="SN-C1",
                account_key="ACCT-3",
                t0_time="2026-10-01T08:00:00+07:00",
                project_ref_code="PRJ-Z",
            ),
            _base_row(
                enquiry_id="SN-C2",
                account_key="ACCT-3",
                t0_time="2026-10-02T08:00:00+07:00",
                project_ref_code="",
            ),
        ],
    )

    before = deduplicate_enquiries(db_path=db_path)
    assert before["steward_review_count"] == 3
    assert before["clean_count"] == 6

    record_steward_merge_decision(db_path, "SN-A1", "SN-A2", "MERGE", "Follow-up with minimal spec", "steward_01")
    record_steward_merge_decision(db_path, "SN-B2", "SN-B1", "KEEP_SEPARATE", "Different lines", "steward_01")

    after = deduplicate_enquiries(db_path=db_path)
    assert after["raw_count"] == 6
    assert after["clean_count"] == 5
    assert after["duplicates_count"] == 1
    assert after["steward_review_count"] == 1
    assert after["math_check_passed"] is True

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        clean_ids = {r[0] for r in conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall()}
        queue_pairs = conn.execute(
            "SELECT enquiry_id_a, enquiry_id_b, status FROM steward_review_queue"
        ).fetchall()
        a1_state = conn.execute(
            "SELECT workflow_state, spec_completeness FROM clean_enquiries WHERE enquiry_id='SN-A1'"
        ).fetchone()

    assert clean_ids == {"SN-A1", "SN-B1", "SN-B2", "SN-C1", "SN-C2"}
    assert a1_state == ("Qualified", "Full")
    assert queue_pairs == [("SN-C1", "SN-C2", "DATA_STEWARD")]


def test_steward_decision_api_rbac_audit_and_pipeline_status(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "steward_api.db"
    q_dir = tmp_path / "quarantine"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(q_dir))
    monkeypatch.setenv("ENV_MODE", "development")
    monkeypatch.setenv("SESSION_SECRET_KEY", "s" * 40)
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    _seed_raw_enquiries(
        db_path,
        [
            _base_row(enquiry_id="SN-101", account_key="ACCT-10", project_ref_code="PRJ-10"),
            _base_row(
                enquiry_id="SN-102",
                account_key="ACCT-10",
                t0_time="2026-10-02T08:00:00+07:00",
                project_ref_code="",
            ),
            _base_row(enquiry_id="SN-201", account_key="ACCT-20", project_ref_code="PRJ-20", is_urgent_replacement="Urgent"),
            _base_row(
                enquiry_id="SN-202",
                account_key="ACCT-20",
                t0_time="2026-10-02T08:00:00+07:00",
                project_ref_code="PRJ-20",
                is_urgent_replacement="Normal",
            ),
        ],
    )
    deduplicate_enquiries(db_path=db_path)

    client = TestClient(app)

    payload_merge = {
        "enquiry_id_a": "SN-101",
        "enquiry_id_b": "SN-102",
        "decision": "MERGE",
        "reason": "Verified duplicate channel contact",
    }

    # Unauthenticated -> 401
    assert client.post("/api/v1/pipeline/steward/decision", json=payload_merge).status_code == 401

    # Non-steward roles -> 403
    for forbidden_role in ("SALES_READER", "SUPERVISOR", "MODEL_REVIEWER"):
        hdr = _login(client, f"u_{forbidden_role.lower()}", forbidden_role)
        r_forbid = client.post("/api/v1/pipeline/steward/decision", headers=hdr, json=payload_merge)
        assert r_forbid.status_code == 403

    steward_hdr = _login(client, "steward_01", "DATA_STEWARD")
    admin_hdr = _login(client, "admin_01", "ADMINISTRATOR")

    # Validation error -> 400
    r_bad = client.post(
        "/api/v1/pipeline/steward/decision",
        headers=steward_hdr,
        json={"enquiry_id_a": "SN-101", "enquiry_id_b": "SN-102", "decision": "MERGE", "reason": "  "},
    )
    assert r_bad.status_code == 400

    # Non-existent enquiry IDs -> 404
    r_missing = client.post(
        "/api/v1/pipeline/steward/decision",
        headers=steward_hdr,
        json={"enquiry_id_a": "SN-101", "enquiry_id_b": "SN-DOES-NOT-EXIST", "decision": "MERGE", "reason": "Typo check"},
    )
    assert r_missing.status_code == 404

    # DATA_STEWARD submits MERGE -> 200 & auto-reruns dedup
    r_ok = client.post("/api/v1/pipeline/steward/decision", headers=steward_hdr, json=payload_merge)
    assert r_ok.status_code == 200, r_ok.text
    body = r_ok.json()
    assert body["decision"]["decision"] == "MERGE"
    assert body["decision"]["decided_by"] == "steward_01"
    assert body["deduplication"]["raw_count"] == 4
    assert body["deduplication"]["clean_count"] == 3
    assert body["deduplication"]["merged_count"] == 1
    assert body["deduplication"]["steward_review_count"] == 1
    assert body["deduplication"]["math_check_passed"] is True

    # ADMINISTRATOR submits KEEP_SEPARATE on second pair -> 200 & clears queue
    r_keep = client.post(
        "/api/v1/pipeline/steward/decision",
        headers=admin_hdr,
        json={
            "enquiry_id_a": "SN-202",
            "enquiry_id_b": "SN-201",
            "decision": "KEEP_SEPARATE",
            "reason": "Separate urgent breakdown and routine quote",
        },
    )
    assert r_keep.status_code == 200, r_keep.text
    body2 = r_keep.json()
    assert body2["decision"]["enquiry_id_a"] == "SN-201"
    assert body2["decision"]["enquiry_id_b"] == "SN-202"
    assert body2["deduplication"]["clean_count"] == 3
    assert body2["deduplication"]["merged_count"] == 1
    assert body2["deduplication"]["steward_review_count"] == 0
    assert body2["deduplication"]["math_check_passed"] is True

    # security_audit_logs recorded both decisions
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        audit_events = conn.execute(
            """
            SELECT event_type, user_id, role, endpoint, status_code
            FROM security_audit_logs
            WHERE event_type = 'PIPELINE_STEWARD_DECISION'
            ORDER BY id ASC
            """
        ).fetchall()
    assert len(audit_events) == 2
    assert audit_events[0] == ("PIPELINE_STEWARD_DECISION", "steward_01", "DATA_STEWARD", "/api/v1/pipeline/steward/decision", 200)
    assert audit_events[1] == ("PIPELINE_STEWARD_DECISION", "admin_01", "ADMINISTRATOR", "/api/v1/pipeline/steward/decision", 200)

    # GET /api/v1/pipeline/status includes backward-compatible fields + steward_decisions_*
    r_st = client.get("/api/v1/pipeline/status", headers=steward_hdr)
    assert r_st.status_code == 200
    st = r_st.json()
    dedup_st = st["deduplication"]
    assert dedup_st["raw_count"] == 4
    assert dedup_st["clean_count"] == 3
    assert dedup_st["merged_count"] == 1
    assert dedup_st["math_check_ok"] is True
    assert dedup_st["steward_review_count"] == 0
    assert dedup_st["steward_decisions_count"] == 2
    assert len(dedup_st["steward_decisions_preview"]) == 2
    assert {row["decision"] for row in dedup_st["steward_decisions_preview"]} == {"MERGE", "KEEP_SEPARATE"}

    # Frontend exposes steward decision controls
    r_js = client.get("/pipeline.js")
    assert r_js.status_code == 200
    assert "/api/v1/pipeline/steward/decision" in r_js.text
    assert "Gộp (MERGE)" in r_js.text
    assert "Giữ riêng (KEEP_SEPARATE)" in r_js.text
