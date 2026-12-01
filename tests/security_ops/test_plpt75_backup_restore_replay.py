"""Tests cho PLPT-75 (US-19) / PLPT-83 / PLPT-84 / OPS-07 / SEC-07 / Annex C:
SQLite Backup (35-day rolling + SHA-256), Maintenance Hold Lock & Mandatory Restriction/Deletion Replay."""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3

import pytest

from src.ops.backup_restore import (
    ANNEX_C_RETENTION_POLICY,
    BACKUP_RETENTION_DAYS,
    LOCKED_SERVING_ENDPOINTS,
    RPO_HOURS,
    RTO_HOURS,
    VN_TZ,
    create_backup,
    restore_and_replay,
)
from src.security.incident_hold import activate_emergency_hold, get_active_incident_hold


def _seed_sample_db(db_path: Path) -> None:
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE raw_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    customer_name TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE clean_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    priority_score REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE blocked_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    enquiry_id TEXT,
                    account_key TEXT,
                    reason TEXT,
                    blocked_at TEXT NOT NULL,
                    created_by TEXT DEFAULT 'PO_OPERATOR'
                )
                """
            )
            conn.executemany(
                "INSERT INTO raw_enquiries VALUES (?, ?, ?)",
                [
                    ("ENQ-001", "ACCT-01", "Cong ty A"),
                    ("ENQ-002", "ACCT-02", "Cong ty B"),
                    ("ENQ-003", "ACCT-03", "Cong ty C"),
                ],
            )
            conn.executemany(
                "INSERT INTO clean_enquiries VALUES (?, ?, ?, ?)",
                [
                    ("ENQ-001", "ACCT-01", "Cong ty A", 0.91),
                    ("ENQ-002", "ACCT-02", "Cong ty B", 0.78),
                    ("ENQ-003", "ACCT-03", "Cong ty C", 0.65),
                ],
            )


def test_plpt83_create_backup_wal_safe_sha256_and_35d_pruning(tmp_path: Path):
    db_path = tmp_path / "songnhat_prod.db"
    backup_dir = tmp_path / "data" / "backups"
    _seed_sample_db(db_path)

    # Bật WAL mode để kiểm chứng WAL-safe backup
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("INSERT INTO clean_enquiries VALUES ('ENQ-004', 'ACCT-04', 'Cong ty D', 0.85)")
        conn.commit()

    t_old = datetime(2026, 10, 1, 2, 0, tzinfo=VN_TZ)
    old_meta = create_backup(db_path, backup_dir, now=t_old)
    old_backup_path = Path(old_meta["backup_file"])
    assert old_backup_path.exists()
    assert len(old_meta["sha256"]) == 64
    assert old_meta["retention_days"] == BACKUP_RETENTION_DAYS == 35
    assert old_meta["rto_hours"] == RTO_HOURS == 4
    assert old_meta["rpo_hours"] == RPO_HOURS == 24
    assert old_meta["annex_c_retention_policy"]["approved_storage_region"] == "VIETNAM_ONLY"
    assert ANNEX_C_RETENTION_POLICY["perfect_machine_unlearning_claimed"] is False

    # Tạo backup mới sau 36 ngày -> tự động dọn bản quá hạn 35 ngày
    t_new = t_old + timedelta(days=36)
    new_meta = create_backup(db_path, backup_dir, now=t_new)
    assert Path(new_meta["backup_file"]).exists()
    assert not old_backup_path.exists()
    assert str(old_backup_path) in new_meta["pruned_expired_files"]


def test_plpt83_backup_blocked_during_active_incident_hold(tmp_path: Path):
    db_path = tmp_path / "held.db"
    _seed_sample_db(db_path)
    activate_emergency_hold(
        db_path,
        reason="Active security incident blocks backup",
        triggered_by="admin_ops",
        severity="CRITICAL",
    )
    with pytest.raises(RuntimeError, match="khóa khẩn cấp"):
        create_backup(db_path, tmp_path / "backups")


def test_plpt84_restore_and_replay_enforces_zero_reappearance_and_audit_log(tmp_path: Path):
    db_path = tmp_path / "prod.db"
    backup_dir = tmp_path / "data" / "backups"
    restored_db = tmp_path / "restored_prod.db"
    _seed_sample_db(db_path)

    t_backup = datetime(2026, 12, 1, 1, 0, tzinfo=VN_TZ)
    meta = create_backup(db_path, backup_dir, now=t_backup)

    # Phát sinh lệnh chặn khẩn cấp và yêu cầu xóa dữ liệu SAU thời điểm backup
    restriction_ledger = [
        {
            "enquiry_id": "ENQ-001",
            "account_key": None,
            "reason": "Customer opt-out post-backup",
            "blocked_at": (t_backup + timedelta(hours=2)).isoformat(),
            "created_by": "SUPERVISOR_01",
        },
        {
            "enquiry_id": None,
            "account_key": "ACCT-03",
            "reason": "Account emergency block post-backup",
            "blocked_at": (t_backup + timedelta(hours=3)).isoformat(),
            "created_by": "ADMINISTRATOR",
        },
    ]
    deletion_ledger = [
        {
            "enquiry_id": "ENQ-002",
            "account_key": "ACCT-02",
            "request_type": "EXPLICIT_DELETION",
            "reason": "Data subject deletion request post-backup",
            "requested_at": (t_backup + timedelta(hours=4)).isoformat(),
            "requested_by": "DATA_STEWARD_01",
        }
    ]

    result = restore_and_replay(
        meta["backup_file"],
        restriction_ledger=restriction_ledger,
        deletion_ledger=deletion_ledger,
        target_db_path=restored_db,
        expected_sha256=meta["sha256"],
        operator="ADMINISTRATOR",
        now=t_backup + timedelta(hours=5),
    )

    assert result["status"] == "RESTORED_AND_VERIFIED"
    assert result["within_rto_sla"] is True
    assert result["replayed_blocks_count"] == 2
    assert result["replayed_deletions_count"] == 1
    assert result["resurfacing_records_count"] == 0
    assert result["serving_endpoints_unlocked"] is True
    assert set(LOCKED_SERVING_ENDPOINTS) == {"/api/v1/workspace/queue", "/api/queue", "/api/export"}

    # Kiểm tra trạng thái DB sau phục hồi: không còn active maintenance hold & không tái xuất hiện dữ liệu bị xóa/chặn
    assert get_active_incident_hold(restored_db) is None

    with contextlib.closing(sqlite3.connect(str(restored_db))) as conn:
        clean_ids = {r[0] for r in conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall()}
        raw_ids = {r[0] for r in conn.execute("SELECT enquiry_id FROM raw_enquiries").fetchall()}
        assert "ENQ-002" not in clean_ids
        assert "ENQ-002" not in raw_ids

        blocked_rows = conn.execute("SELECT enquiry_id, account_key FROM blocked_accounts").fetchall()
        assert ("ENQ-001", None) in blocked_rows
        assert (None, "ACCT-03") in blocked_rows

        audit = conn.execute(
            "SELECT operator, checksum, replayed_blocks_count, replayed_deletions_count, resurfacing_records_count, status FROM recovery_audit_logs"
        ).fetchone()
        assert audit is not None
        assert audit == ("ADMINISTRATOR", meta["sha256"], 2, 1, 0, "RESTORED_AND_VERIFIED")


def test_plpt84_restore_rejects_corrupted_checksum(tmp_path: Path):
    db_path = tmp_path / "prod.db"
    _seed_sample_db(db_path)
    meta = create_backup(db_path, tmp_path / "backups")

    with pytest.raises(ValueError, match="SHA-256"):
        restore_and_replay(
            meta["backup_file"],
            target_db_path=tmp_path / "corrupt_target.db",
            expected_sha256="0" * 64,
        )
