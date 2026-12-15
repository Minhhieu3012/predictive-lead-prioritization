"""Tests cho PLPT-75 (PLPT-83..86): Backup 35 ngày, khóa API khi restore, replay chặn/xóa & recovery drill."""

import contextlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from src.api.main import app
from src.ops.backup_restore import (
    SEC07_LIMITATION_NOTE,
    create_sqlite_backup,
    ensure_ops_recovery_tables,
    is_restore_in_progress,
    prune_expired_backups,
    restore_backup_with_restriction_replay,
    run_recovery_drill,
)
from src.security.auth import DEFAULT_SESSION_STORE
from src.security.incident_hold import commit_local_emergency_block
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

VN_TZ = timezone(timedelta(hours=7))


def test_plpt75_prune_expired_backups_over_35_days(tmp_path: Path):
    db_path = tmp_path / "src.db"
    create_clean_db(db_path, [make_cf_row(enquiry_id="BK-1", account_key="ACCT-BK-1")])
    bdir = tmp_path / "backups"

    old_dt = datetime(2026, 10, 1, 16, 30, tzinfo=VN_TZ)
    recent_dt = datetime(2026, 11, 25, 16, 30, tzinfo=VN_TZ)
    old_meta = create_sqlite_backup(db_path, bdir, now=old_dt, prune_expired=False)
    recent_meta = create_sqlite_backup(db_path, bdir, now=recent_dt, prune_expired=False)

    assert Path(old_meta["backup_file"]).exists()
    assert Path(recent_meta["backup_file"]).exists()

    removed = prune_expired_backups(bdir, now=datetime(2026, 12, 3, 16, 30, tzinfo=VN_TZ))
    assert any(Path(old_meta["backup_file"]).name == x for x in removed)
    assert not Path(old_meta["backup_file"]).exists()
    assert Path(recent_meta["backup_file"]).exists()


def test_plpt75_restore_replay_deletion_withdrawal_and_lock(tmp_path: Path):
    src_db = tmp_path / "src.db"
    create_clean_db(
        src_db,
        [
            make_cf_row(enquiry_id="DEL-001", account_key="ACCT-DEL-1"),
            make_cf_row(enquiry_id="BLK-001", account_key="ACCT-BLK-1"),
            make_cf_row(enquiry_id="OK-001", account_key="ACCT-OK-1"),
        ],
    )
    meta = create_sqlite_backup(src_db, tmp_path / "backups")

    restored_db = tmp_path / "restored.db"
    res = restore_backup_with_restriction_replay(
        meta["backup_file"],
        restored_db,
        expected_sha256=meta["sha256"],
        restriction_events=[
            {"action": "DELETE", "enquiry_id": "DEL-001", "reason": "Chu the yeu cau xoa"},
            {"action": "BLOCK", "enquiry_id": "BLK-001", "reason": "Chan khan cap"},
        ],
    )
    assert res["status"] == "RESTORED_AND_VERIFIED"
    assert res["api_locked_during_restore"] is True
    assert not is_restore_in_progress(restored_db)
    assert "no perfect machine unlearning" in res["sec07_limitation_note"]

    with contextlib.closing(sqlite3.connect(str(restored_db))) as conn:
        enq_ids = {r[0] for r in conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall()}
        assert "DEL-001" not in enq_ids
        assert "OK-001" in enq_ids
        w_cnt = conn.execute("SELECT COUNT(*) FROM deletion_withdrawal_logs WHERE enquiry_id='DEL-001'").fetchone()[0]
        b_cnt = conn.execute("SELECT COUNT(*) FROM blocked_accounts WHERE enquiry_id='BLK-001'").fetchone()[0]
        assert w_cnt == 1
        assert b_cnt == 1


def test_plpt75_http_recovery_drill_endpoint_and_rbac(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "drill.db"
    create_clean_db(
        db_path,
        [
            make_cf_row(enquiry_id="DR-001", account_key="ACCT-DR-1"),
            make_cf_row(enquiry_id="DR-002", account_key="ACCT-DR-2"),
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    assert client.post("/api/v1/ops/recovery-drill", json={}).status_code == 401

    sales_tok = client.post("/auth/login", json={"user_id": "sales_75", "role": "SALES_READER"}).json()["token"]
    admin_tok = client.post("/auth/login", json={"user_id": "admin_75", "role": "ADMINISTRATOR"}).json()["token"]

    assert (
        client.post(
            "/api/v1/ops/recovery-drill",
            headers={"Authorization": f"Bearer {sales_tok}"},
            json={},
        ).status_code
        == 403
    )

    resp = client.post(
        "/api/v1/ops/recovery-drill",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={
            "backup_dir": str(tmp_path / "backups"),
            "restriction_events": [{"action": "DELETE", "enquiry_id": "DR-002", "reason": "Drill delete"}],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "PASSED"
    assert data["rto_passed"] is True
    assert data["rpo_passed"] is True
    assert data["sec07_limitation_note"] == SEC07_LIMITATION_NOTE

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM recovery_audit_logs WHERE drill_id = ?", (data["drill_id"],)).fetchone()[0]
        assert cnt == 1


def test_restore_applies_acknowledged_block_from_after_backup(tmp_path: Path):
    live_db = tmp_path / "live.db"
    create_clean_db(live_db, [make_cf_row(enquiry_id="BLOCK-LATER", account_key="ACCOUNT")])
    backup = create_sqlite_backup(live_db, tmp_path / "backups")

    assert commit_local_emergency_block(live_db, enquiry_id="BLOCK-LATER")["blocked"]
    live_db.unlink()
    restore_backup_with_restriction_replay(backup["backup_file"], live_db, expected_sha256=backup["sha256"])

    with contextlib.closing(sqlite3.connect(live_db)) as conn:
        assert conn.execute("SELECT enquiry_id FROM blocked_accounts").fetchall() == [("BLOCK-LATER",)]


def test_first_restore_preserves_legacy_restrictions_in_live_database(tmp_path: Path):
    live_db = tmp_path / "live.db"
    create_clean_db(
        live_db,
        [make_cf_row(enquiry_id="LEGACY-BLOCK"), make_cf_row(enquiry_id="LEGACY-DELETE")],
    )
    backup = create_sqlite_backup(live_db, tmp_path / "backups")
    with contextlib.closing(sqlite3.connect(live_db)) as conn, conn:
        ensure_ops_recovery_tables(conn)
        conn.execute(
            "INSERT INTO blocked_accounts (enquiry_id, blocked_at) VALUES ('LEGACY-BLOCK', '2026-08-01T11:00:00+07:00')"
        )
        conn.execute(
            """
            INSERT INTO deletion_withdrawal_logs (enquiry_id, reason, requested_at)
            VALUES ('LEGACY-DELETE', 'legacy withdrawal', '2026-08-01T11:00:00+07:00')
            """
        )

    restore_backup_with_restriction_replay(backup["backup_file"], live_db)
    live_db.unlink()
    restore_backup_with_restriction_replay(backup["backup_file"], live_db)

    with contextlib.closing(sqlite3.connect(live_db)) as conn:
        assert conn.execute("SELECT enquiry_id FROM blocked_accounts").fetchall() == [("LEGACY-BLOCK",)]
        assert conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall() == [("LEGACY-BLOCK",)]


def test_drill_measures_recovery_point_of_existing_backup(tmp_path: Path):
    live_db = tmp_path / "live.db"
    create_clean_db(live_db, [make_cf_row(enquiry_id="LEAD", account_key="ACCOUNT")])
    backup_dir = tmp_path / "backups"
    snapshot_time = datetime(2026, 8, 1, 10, tzinfo=VN_TZ)
    backup = create_sqlite_backup(live_db, backup_dir, now=snapshot_time)
    commit_local_emergency_block(live_db, enquiry_id="LEAD")

    drill = run_recovery_drill(live_db, backup_dir, now=snapshot_time + timedelta(hours=25))

    assert drill["backup_file"] == backup["backup_file"]
    assert drill["rpo_hours_estimate"] == 25
    assert drill["rpo_passed"] is False
    with contextlib.closing(sqlite3.connect(drill["target_db"])) as conn:
        assert conn.execute("SELECT enquiry_id FROM blocked_accounts").fetchall() == [("LEAD",)]


def test_restore_keeps_deletions_from_prior_replay(tmp_path: Path):
    live_db = tmp_path / "live.db"
    create_clean_db(live_db, [make_cf_row(enquiry_id="DELETE-LATER", account_key="ACCOUNT")])
    with contextlib.closing(sqlite3.connect(live_db)) as conn, conn:
        conn.execute("CREATE TABLE raw_outcome_events (enquiry_id TEXT NOT NULL, event_type TEXT NOT NULL)")
        conn.execute("INSERT INTO raw_outcome_events VALUES ('DELETE-LATER', 'QUALIFIED')")
        conn.execute("INSERT INTO raw_outcome_events VALUES ('OTHER', 'QUALIFIED')")
    backup = create_sqlite_backup(live_db, tmp_path / "backups")
    restore_backup_with_restriction_replay(
        backup["backup_file"], live_db, restriction_events=[{"action": "DELETE", "account_key": "ACCOUNT"}],
    )
    live_db.unlink()
    restore_backup_with_restriction_replay(backup["backup_file"], live_db)

    with contextlib.closing(sqlite3.connect(live_db)) as conn:
        assert conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall() == []
        assert conn.execute("SELECT account_key FROM deletion_withdrawal_logs").fetchall() == [("ACCOUNT",)]
        assert conn.execute("SELECT enquiry_id FROM raw_outcome_events").fetchall() == [("OTHER",)]


def test_restore_keeps_api_locked_until_replay_succeeds(tmp_path: Path):
    live_db = tmp_path / "live.db"
    create_clean_db(live_db, [make_cf_row(enquiry_id="KEEP", account_key="ACCOUNT")])
    backup = create_sqlite_backup(live_db, tmp_path / "backups")

    with pytest.raises(ValueError):
        restore_backup_with_restriction_replay(
            backup["backup_file"], live_db, restriction_events=[{"action": "DELETE"}],
        )
    assert is_restore_in_progress(live_db)

    restore_backup_with_restriction_replay(backup["backup_file"], live_db)
    assert not is_restore_in_progress(live_db)
