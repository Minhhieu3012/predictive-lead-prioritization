"""TDD tests for Phase 2 workspace backend: staff actions, real owners, full overdue cohort, auto due_on_time, exposure API & scoped export."""

import contextlib
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import io
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import app
from src.security.restriction_journal import restore_lock_path
from src.security.auth import DEFAULT_SESSION_STORE, upsert_internal_account
from src.security.rbac import has_permission

VN_TZ = timezone(timedelta(hours=7))


def _auth_headers(
    client: TestClient,
    role: str,
    user_id: str | None = None,
    *,
    team_id: str | None = None,
    assigned_accounts: list[str] | None = None,
) -> dict[str, str]:
    DEFAULT_SESSION_STORE._sessions.clear()
    uid = user_id or f"test_{role.lower()}"
    payload: dict[str, object] = {"user_id": uid, "role": role}
    if team_id is not None:
        payload["team_id"] = team_id
    if assigned_accounts is not None:
        payload["assigned_accounts"] = assigned_accounts
    res = client.post("/auth/login", json=payload)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def _seed_db(
    db_path: Path,
    rows: list[tuple[object, ...]],
) -> None:
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE clean_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    t0_time TEXT NOT NULL,
                    extraction_time TEXT NOT NULL,
                    product_family TEXT NOT NULL,
                    project_ref_code TEXT,
                    spec_completeness TEXT,
                    is_urgent_replacement TEXT,
                    contract_due_date TEXT,
                    workflow_state TEXT,
                    owner TEXT,
                    team_id TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE raw_outcomes (
                    enquiry_id TEXT PRIMARY KEY,
                    label TEXT
                )
                """
            )
            conn.executemany(
                "INSERT INTO clean_enquiries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()


def _make_row(
    idx: int,
    *,
    enquiry_id: str | None = None,
    account_key: str | None = None,
    days_ago_t0: int = 1,
    hours_ago_ext: int = 1,
    product_family: str = "Motor_DongCo",
    spec_completeness: str = "Full",
    is_urgent: str = "Normal",
    contract_due_date: str | None = "2026-12-28",
    owner: str | None = None,
    team_id: str | None = None,
) -> tuple[object, ...]:
    now = datetime.now(VN_TZ)
    t0_iso = (now - timedelta(days=days_ago_t0)).replace(microsecond=0).isoformat()
    ext_iso = (now - timedelta(hours=hours_ago_ext)).replace(microsecond=0).isoformat()
    return (
        enquiry_id or f"SN-{idx:04d}",
        account_key or f"ACCT-{idx:04d}",
        t0_iso,
        ext_iso,
        product_family,
        f"PRJ-{idx:04d}",
        spec_completeness,
        is_urgent,
        contract_due_date,
        "New",
        owner,
        team_id,
    )


# ============================================================================
# 1. Tach hanh dong nhan vien (USR 04-06)
# ============================================================================


def test_review_accept_defaults_contact_attempted_false_and_requires_permission(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "actions_accept.db"
    _seed_db(db_path, [_make_row(1)])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "SALES_READER", user_id="sales_01")

    # ACCEPT_PRIORITY without contact_permission_verified=True -> 400
    bad = client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "SN-0001", "decision_type": "ACCEPT_PRIORITY", "contact_permission_verified": False},
        headers=hdr,
    )
    assert bad.status_code == 400

    # ACCEPT alias with contact_permission_verified=True, omitting contact_attempted -> contact_attempted=False
    ok = client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "SN-0001", "decision": "ACCEPT", "contact_permission_verified": True},
        headers=hdr,
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["decision_type"] == "ACCEPT_PRIORITY"
    assert body["review_completed"] is True
    assert body["contact_attempted"] is False
    assert body["isolated_from_outcome_events"] is True

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        row = conn.execute(
            "SELECT decision_type, contact_permission_verified, contact_attempted, review_completed FROM staff_review_logs"
        ).fetchone()
        assert row == ("ACCEPT_PRIORITY", 1, 0, 1)
        assert conn.execute("SELECT COUNT(*) FROM raw_outcomes").fetchone()[0] == 0


def test_review_contact_attempt_requires_permission_and_marks_contacted(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "actions_contact.db"
    _seed_db(db_path, [_make_row(1)])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "SALES_READER", user_id="sales_02")

    bad = client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "SN-0001", "decision_type": "CONTACT_ATTEMPT", "contact_permission_verified": False},
        headers=hdr,
    )
    assert bad.status_code == 400

    ok = client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "SN-0001", "decision_type": "CONTACT_ATTEMPT", "contact_permission_verified": True},
        headers=hdr,
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["decision_type"] == "CONTACT_ATTEMPT"
    assert body["contact_permission_verified"] is True
    assert body["contact_attempted"] is True
    assert body["review_completed"] is True
    assert body["isolated_from_outcome_events"] is True

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        row = conn.execute(
            "SELECT decision_type, contact_permission_verified, contact_attempted, review_completed FROM staff_review_logs"
        ).fetchone()
        assert row == ("CONTACT_ATTEMPT", 1, 1, 1)


def test_review_qualification_note_and_local_close_require_note_and_isolate(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "actions_notes.db"
    _seed_db(db_path, [_make_row(1), _make_row(2)])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "SALES_READER", user_id="sales_03")

    for decision in ("QUALIFICATION_NOTE", "LOCAL_CLOSE"):
        empty_res = client.post(
            "/api/v1/workspace/review",
            json={"enquiry_id": "SN-0001", "decision_type": decision, "next_step_note": "   "},
            headers=hdr,
        )
        assert empty_res.status_code == 400

    q_res = client.post(
        "/api/v1/workspace/review",
        json={
            "enquiry_id": "SN-0001",
            "decision_type": "QUALIFICATION_NOTE",
            "next_step_note": "Cho ban ve ky thuat motor 15kW",
        },
        headers=hdr,
    )
    assert q_res.status_code == 200, q_res.text
    q_body = q_res.json()
    assert q_body["decision_type"] == "QUALIFICATION_NOTE"
    assert q_body["contact_attempted"] is False
    assert q_body["review_completed"] is True
    assert q_body["next_step_note"] == "Cho ban ve ky thuat motor 15kW"
    assert q_body["isolated_from_outcome_events"] is True

    c_res = client.post(
        "/api/v1/workspace/review",
        json={
            "enquiry_id": "SN-0002",
            "decision_type": "LOCAL_CLOSE",
            "next_step_note": "Khach hang tam hoan du an quy sau",
        },
        headers=hdr,
    )
    assert c_res.status_code == 200, c_res.text
    c_body = c_res.json()
    assert c_body["decision_type"] == "LOCAL_CLOSE"
    assert c_body["contact_attempted"] is False
    assert c_body["review_completed"] is True
    assert c_body["isolated_from_outcome_events"] is True

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        rows = conn.execute(
            "SELECT enquiry_id, decision_type, contact_attempted, review_completed, next_step_note FROM staff_review_logs ORDER BY id ASC"
        ).fetchall()
        assert rows == [
            ("SN-0001", "QUALIFICATION_NOTE", 0, 1, "Cho ban ve ky thuat motor 15kW"),
            ("SN-0002", "LOCAL_CLOSE", 0, 1, "Khach hang tam hoan du an quy sau"),
        ]
        assert conn.execute("SELECT COUNT(*) FROM raw_outcomes").fetchone()[0] == 0


# ============================================================================
# 2. Anh xa owner thuc, contract_due_date & overdue_2bd_items toan cohort
# ============================================================================


def test_owner_resolution_priority_and_contract_due_date_field(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "owner_map.db"
    _seed_db(
        db_path,
        [
            _make_row(1, owner="raw_owner_1", team_id="TEAM-A", contract_due_date="2026-12-20"),
            _make_row(2, owner=None, team_id="TEAM-A", contract_due_date="2026-12-22"),
            _make_row(3, owner="raw_owner_3", team_id="TEAM-B", contract_due_date=""),
            _make_row(4, owner=None, team_id="TEAM-SOUTH", contract_due_date=None),
            _make_row(5, owner=None, team_id=None, contract_due_date="2026-12-25"),
        ],
    )
    upsert_internal_account(
        db_path, user_id="sup_active", role="SUPERVISOR", team_id="TEAM-A", assigned_accounts=["ACCT-0001", "ACCT-0002"], status="ACTIVE"
    )
    upsert_internal_account(
        db_path, user_id="sales_active", role="SALES_READER", team_id="TEAM-A", assigned_accounts=["ACCT-0001"], status="ACTIVE"
    )
    upsert_internal_account(
        db_path, user_id="sales_revoked", role="SALES_READER", team_id="TEAM-B", assigned_accounts=["ACCT-0003"], status="REVOKED"
    )

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "ADMINISTRATOR")
    res = client.get("/api/v1/workspace/queue?limit=25", headers=hdr)
    assert res.status_code == 200, res.text
    by_id = {item["enquiry_id"]: item for item in res.json()["items"]}

    assert by_id["SN-0001"]["owner"] == "sales_active"
    assert by_id["SN-0001"]["contract_due_date"] == "2026-12-20"
    assert by_id["SN-0002"]["owner"] == "sup_active"
    assert by_id["SN-0002"]["contract_due_date"] == "2026-12-22"
    assert by_id["SN-0003"]["owner"] == "raw_owner_3"
    assert by_id["SN-0003"]["contract_due_date"] == ""
    assert by_id["SN-0004"]["owner"] == "TEAM-SOUTH"
    assert by_id["SN-0004"]["contract_due_date"] == ""
    assert by_id["SN-0005"]["owner"] == "UNASSIGNED"
    assert by_id["SN-0005"]["owner"] != "Sales Team"
    assert by_id["SN-0005"]["contract_due_date"] == "2026-12-25"


def test_overdue_2bd_items_full_cohort_unpaginated_scoped_and_restriction_filtered(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "overdue_cohort.db"
    rows = [
        _make_row(i, days_ago_t0=7, team_id="TEAM-A" if i <= 8 else "TEAM-B")
        for i in range(1, 13)
    ]
    _seed_db(db_path, rows)
    upsert_internal_account(
        db_path, user_id="sales_a", role="SALES_READER", team_id="TEAM-A", assigned_accounts=["ACCT-0001"], status="ACTIVE"
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))
    monkeypatch.setenv("DAILY_CAPACITY_K", "25")

    client = TestClient(app)
    admin_hdr = _auth_headers(client, "ADMINISTRATOR")
    res = client.get("/api/v1/workspace/queue?page=1&limit=3", headers=admin_hdr)
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["items"]) == 3
    assert body["overdue_2bd_count"] == 12
    assert len(body["overdue_2bd_items"]) == 12
    for ov in body["overdue_2bd_items"]:
        assert set(ov.keys()) == {"enquiry_id", "account_key", "owner", "t0_time", "sla_due_timestamp"}
    ov_by_id = {ov["enquiry_id"]: ov for ov in body["overdue_2bd_items"]}
    assert ov_by_id["SN-0001"]["owner"] == "sales_a"

    # Block SN-0001 -> must be stripped from overdue_2bd_items immediately
    blk = client.post("/api/v1/workspace/block", json={"enquiry_id": "SN-0001", "reason": "Opt-out"}, headers=admin_hdr)
    assert blk.status_code == 200
    after_blk = client.get("/api/v1/workspace/queue?page=1&limit=3", headers=admin_hdr).json()
    assert after_blk["overdue_2bd_count"] == 11
    assert len(after_blk["overdue_2bd_items"]) == 11
    assert all(x["enquiry_id"] != "SN-0001" for x in after_blk["overdue_2bd_items"])

    # Scoped SUPERVISOR for TEAM-A sees all 7 remaining TEAM-A overdue items (not cut by limit=2) and 0 TEAM-B
    sup_hdr = _auth_headers(client, "SUPERVISOR", user_id="sup_a", team_id="TEAM-A")
    sup_res = client.get("/api/v1/workspace/queue?page=1&limit=2", headers=sup_hdr).json()
    assert len(sup_res["items"]) == 2
    assert sup_res["overdue_2bd_count"] == 7
    assert len(sup_res["overdue_2bd_items"]) == 7
    assert {x["enquiry_id"] for x in sup_res["overdue_2bd_items"]} == {f"SN-{i:04d}" for i in range(2, 9)}


# ============================================================================
# 3. Tu tinh due_on_time & POST /pilot/exposure (WP 05, USR 06)
# ============================================================================


def test_pilot_effort_auto_computes_due_on_time_from_db_and_preserves_explicit(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "pilot_due.db"
    _seed_db(
        db_path,
        [
            _make_row(1, enquiry_id="E-ONTIME", account_key="ACCT-1", contract_due_date="2026-10-10"),
            _make_row(2, enquiry_id="E-LATE", account_key="ACCT-2", contract_due_date="2026-10-01"),
            _make_row(3, enquiry_id="E-NODUE", account_key="ACCT-3", contract_due_date=None),
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "SALES_READER", user_id="sales_due")

    # 1) On time: business_date 2026-10-05 <= 2026-10-10 -> (1, 1)
    r1 = client.post(
        "/pilot/effort",
        json={"enquiry_id": "E-ONTIME", "account_key": "ACCT-1", "business_date": "2026-10-05", "enquiries_reviewed": 1, "triage_duration_seconds": 60},
        headers=hdr,
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["due_total"] == 1 and r1.json()["due_on_time"] == 1

    # 2) Late: business_date 2026-10-05 > 2026-10-01 -> (1, 0)
    r2 = client.post(
        "/pilot/effort",
        json={"enquiry_id": "E-LATE", "account_key": "ACCT-2", "business_date": "2026-10-05", "enquiries_reviewed": 1, "triage_duration_seconds": 60},
        headers=hdr,
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["due_total"] == 1 and r2.json()["due_on_time"] == 0

    # 3) No due date -> (0, 0)
    r3 = client.post(
        "/pilot/effort",
        json={"enquiry_id": "E-NODUE", "account_key": "ACCT-3", "business_date": "2026-10-05", "enquiries_reviewed": 1, "triage_duration_seconds": 60},
        headers=hdr,
    )
    assert r3.status_code == 200, r3.text
    assert r3.json()["due_total"] == 0 and r3.json()["due_on_time"] == 0

    # 4) Explicit due_total/due_on_time preserved 100%
    r4 = client.post(
        "/api/v1/pilot/effort",
        json={
            "enquiry_id": "E-ONTIME",
            "account_key": "ACCT-1",
            "business_date": "2026-10-05",
            "enquiries_reviewed": 5,
            "triage_duration_seconds": 300,
            "due_total": 5,
            "due_on_time": 4,
        },
        headers=hdr,
    )
    assert r4.status_code == 200, r4.text
    assert r4.json()["due_total"] == 5 and r4.json()["due_on_time"] == 4

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        rows = conn.execute("SELECT due_total, due_on_time FROM pilot_effort_logs ORDER BY id ASC").fetchall()
        assert rows == [(1, 1), (1, 0), (0, 0), (5, 4)]


def test_pilot_exposure_endpoint_rbac_batch_single_and_same_day_dedup(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "pilot_exposure.db"
    _seed_db(db_path, [_make_row(1), _make_row(2), _make_row(3)])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)

    # RBAC: 401 unauthenticated, 403 for DATA_STEWARD and MODEL_REVIEWER
    assert client.post("/api/v1/pilot/exposure", json={"items": []}).status_code == 401
    for forbidden_role in ("DATA_STEWARD", "MODEL_REVIEWER"):
        hdr_bad = _auth_headers(client, forbidden_role)
        assert client.post("/api/v1/pilot/exposure", json={"items": []}, headers=hdr_bad).status_code == 403

    sales_hdr = _auth_headers(client, "SALES_READER", user_id="sales_exp")
    r_batch = client.post(
        "/api/v1/pilot/exposure",
        json={
            "items": [
                {"enquiry_id": "SN-0001", "account_key": "ACCT-0001", "scoring_mode": "RULES_BASELINE", "model_rank": 1},
                {"enquiry_id": "SN-0002", "account_key": "ACCT-0002", "scoring_mode": "RULES_BASELINE", "model_rank": 2},
            ]
        },
        headers=sales_hdr,
    )
    assert r_batch.status_code == 200, r_batch.text
    assert r_batch.json() == {"recorded": 2, "skipped_duplicates": 0, "exposure_logs_count": 2}

    # Same day duplicate check: 2 skipped, 1 new recorded
    r_dup = client.post(
        "/api/v1/pilot/exposure",
        json={
            "items": [
                {"enquiry_id": "SN-0001", "account_key": "ACCT-0001", "scoring_mode": "RULES_BASELINE", "model_rank": 1},
                {"enquiry_id": "SN-0002", "account_key": "ACCT-0002", "scoring_mode": "RULES_BASELINE", "model_rank": 2},
                {"enquiry_id": "SN-0003", "account_key": "ACCT-0003", "scoring_mode": "RULES_BASELINE", "model_rank": 3},
            ]
        },
        headers=sales_hdr,
    )
    assert r_dup.status_code == 200, r_dup.text
    assert r_dup.json() == {"recorded": 1, "skipped_duplicates": 2, "exposure_logs_count": 3}

    # Single object payload on /pilot/exposure alias (different scoring_mode -> new entry)
    r_single = client.post(
        "/pilot/exposure",
        json={"enquiry_id": "SN-0001", "account_key": "ACCT-0001", "scoring_mode": "PREDICTIVE_ML", "model_rank": 1},
        headers=sales_hdr,
    )
    assert r_single.status_code == 200, r_single.text
    assert r_single.json() == {"recorded": 1, "skipped_duplicates": 0, "exposure_logs_count": 4}

    r_single_dup = client.post(
        "/pilot/exposure",
        json={"enquiry_id": "SN-0001", "account_key": "ACCT-0001", "scoring_mode": "PREDICTIVE_ML", "model_rank": 1},
        headers=sales_hdr,
    )
    assert r_single_dup.status_code == 200
    assert r_single_dup.json() == {"recorded": 0, "skipped_duplicates": 1, "exposure_logs_count": 4}

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        assert conn.execute("SELECT COUNT(*) FROM pilot_assignments").fetchone()[0] == 3
        arms = {r[0] for r in conn.execute("SELECT treatment_arm FROM exposure_logs").fetchall()}
        assert arms <= {"RULES_CONTROL", "SUPERVISED_TREATMENT"}


# ============================================================================
# 4. Xuat hang doi tac nghiep theo quyen (USR 05, USR 07, SEC 01)
# ============================================================================


def test_rbac_workspace_export_permission_matrix():
    assert has_permission("SALES_READER", "workspace:export") is True
    assert has_permission("SUPERVISOR", "workspace:export") is True
    assert has_permission("ADMINISTRATOR", "workspace:export") is True
    assert has_permission("DATA_STEWARD", "workspace:export") is False
    assert has_permission("MODEL_REVIEWER", "workspace:export") is False


def test_workspace_export_csv_json_sha256_scope_restrictions_and_audit(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "export_ws.db"
    _seed_db(
        db_path,
        [
            _make_row(1, team_id="TEAM-A", contract_due_date="2026-12-20"),
            _make_row(2, team_id="TEAM-A", contract_due_date="2026-12-21"),
            _make_row(3, team_id="TEAM-B", contract_due_date="2026-12-22"),
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)

    # 401 without auth, 403 for DATA_STEWARD and MODEL_REVIEWER
    assert client.get("/api/v1/workspace/export").status_code == 401
    for forbidden_role in ("DATA_STEWARD", "MODEL_REVIEWER"):
        hdr_bad = _auth_headers(client, forbidden_role)
        assert client.get("/api/v1/workspace/export?format=csv", headers=hdr_bad).status_code == 403

    # Scoped SALES_READER exports only assigned accounts in CSV with valid SHA-256
    sales_hdr = _auth_headers(
        client,
        "SALES_READER",
        user_id="sales_exp_1",
        assigned_accounts=["ACCT-0001", "ACCT-0002"],
    )
    csv_res = client.get("/api/v1/workspace/export?format=csv&view=active", headers=sales_hdr)
    assert csv_res.status_code == 200, csv_res.text
    assert "text/csv" in csv_res.headers["content-type"]
    expected_csv_sha = hashlib.sha256(csv_res.content).hexdigest()
    assert csv_res.headers.get("X-Content-SHA256") == expected_csv_sha
    csv_rows = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert {r["enquiry_id"] for r in csv_rows} == {"SN-0001", "SN-0002"}

    # Block SN-0001 -> JSON export immediately strips SN-0001
    sup_hdr = _auth_headers(client, "SUPERVISOR", user_id="sup_blk")
    assert client.post("/api/v1/workspace/block", json={"enquiry_id": "SN-0001"}, headers=sup_hdr).status_code == 200

    sales_hdr = _auth_headers(
        client,
        "SALES_READER",
        user_id="sales_exp_1",
        assigned_accounts=["ACCT-0001", "ACCT-0002"],
    )
    json_res = client.get("/api/v1/workspace/export?format=json&view=active", headers=sales_hdr)
    assert json_res.status_code == 200, json_res.text
    assert "application/json" in json_res.headers["content-type"]
    expected_json_sha = hashlib.sha256(json_res.content).hexdigest()
    assert json_res.headers.get("X-Content-SHA256") == expected_json_sha
    json_body = json_res.json()
    assert [x["enquiry_id"] for x in json_body["items"]] == ["SN-0002"]

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        audit_cnt = conn.execute(
            "SELECT COUNT(*) FROM security_audit_logs WHERE event_type = 'WORKSPACE_QUEUE_EXPORT'"
        ).fetchone()[0]
        assert audit_cnt == 2


def test_workspace_export_blocked_when_stale_or_restoring(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "export_stale.db"
    _seed_db(db_path, [_make_row(1, hours_ago_ext=30)])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path))

    client = TestClient(app)
    hdr = _auth_headers(client, "ADMINISTRATOR")
    stale_res = client.get("/api/v1/workspace/export?format=csv", headers=hdr)
    assert stale_res.status_code == 503

    # Fresh DB but restore lock active -> HTTP 503
    db_fresh = tmp_path / "export_restore.db"
    _seed_db(db_fresh, [_make_row(1, hours_ago_ext=1)])
    monkeypatch.setenv("DATABASE_PATH", str(db_fresh))
    lock_file = restore_lock_path(db_fresh)
    lock_file.write_text("restoring", encoding="utf-8")
    try:
        hdr = _auth_headers(client, "ADMINISTRATOR")
        restore_res = client.get("/api/v1/workspace/export?format=json", headers=hdr)
        assert restore_res.status_code == 503
    finally:
        if lock_file.exists():
            lock_file.unlink()
