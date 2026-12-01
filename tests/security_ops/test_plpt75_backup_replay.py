"""PLPT-86: Backup recovery drill, RTO/RPO and 35-day retention."""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3

from src.ops.backup_restore import (
    RPO_HOURS,
    RTO_HOURS,
    VN_TZ,
    create_backup,
    prune_expired_backups,
    restore_and_replay,
)
from src.security.incident_hold import get_active_incident_hold


def _seed_db(path: Path) -> None:
    with contextlib.closing(sqlite3.connect(str(path))) as conn:
        with conn:
            conn.execute("""
                CREATE TABLE raw_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    customer_name TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE clean_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    customer_name TEXT NOT NULL,
                    priority_score REAL NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE blocked_accounts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    enquiry_id TEXT,
                    account_key TEXT,
                    reason TEXT,
                    blocked_at TEXT NOT NULL,
                    created_by TEXT DEFAULT 'PO_OPERATOR'
                )
            """)
            conn.executemany(
                "INSERT INTO raw_enquiries VALUES (?, ?, ?)",
                [
                    ("ENQ-101", "ACCT-101", "Company A"),
                    ("ENQ-102", "ACCT-102", "Company B"),
                ],
            )
            conn.executemany(
                "INSERT INTO clean_enquiries VALUES (?, ?, ?, ?)",
                [
                    ("ENQ-101", "ACCT-101", "Company A", 0.91),
                    ("ENQ-102", "ACCT-102", "Company B", 0.82),
                ],
            )


def test_plpt86_restore_replay_rto_rpo_and_zero_reappearance(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"
    _seed_db(source_db)

    backup_time = datetime(2026, 12, 1, 1, 0, tzinfo=VN_TZ)
    meta = create_backup(source_db, backup_dir, now=backup_time)

    restriction_ledger = [{
        "enquiry_id": "ENQ-101",
        "account_key": None,
        "reason": "Post-backup restriction",
        "blocked_at": (backup_time + timedelta(hours=1)).isoformat(),
        "created_by": "ADMINISTRATOR",
    }]
    deletion_ledger = [{
        "enquiry_id": "ENQ-102",
        "account_key": "ACCT-102",
        "request_type": "EXPLICIT_DELETION",
        "reason": "Post-backup deletion",
        "requested_at": (backup_time + timedelta(hours=2)).isoformat(),
        "requested_by": "DATA_STEWARD",
    }]

    result = restore_and_replay(
        meta["backup_file"],
        restriction_ledger=restriction_ledger,
        deletion_ledger=deletion_ledger,
        target_db_path=restored_db,
        expected_sha256=meta["sha256"],
        operator="ADMINISTRATOR",
        now=backup_time + timedelta(hours=5),
    )

    assert result["status"] == "RESTORED_AND_VERIFIED"
    assert result["within_rto_sla"] is True
    assert result["rto_sla_hours"] == RTO_HOURS == 4
    assert result["rpo_age_sec"] == 5 * 3600
    assert result["within_rpo_sla"] is True
    assert result["rpo_sla_hours"] == RPO_HOURS == 24
    assert result["within_all_slas"] is True
    assert result["replayed_blocks_count"] == 1
    assert result["replayed_deletions_count"] == 1
    assert result["resurfacing_records_count"] == 0
    assert result["serving_endpoints_unlocked"] is True
    assert get_active_incident_hold(restored_db) is None

    with contextlib.closing(sqlite3.connect(str(restored_db))) as conn:
        raw_ids = {
            row[0]
            for row in conn.execute(
                "SELECT enquiry_id FROM raw_enquiries"
            ).fetchall()
        }
        clean_ids = {
            row[0]
            for row in conn.execute(
                "SELECT enquiry_id FROM clean_enquiries"
            ).fetchall()
        }

        assert "ENQ-102" not in raw_ids
        assert "ENQ-102" not in clean_ids

        audit = conn.execute("""
            SELECT rto_elapsed_sec, rpo_age_sec,
                   resurfacing_records_count, status
            FROM recovery_audit_logs
        """).fetchone()

        assert audit is not None
        assert audit[0] <= RTO_HOURS * 3600
        assert audit[1] == 5 * 3600
        assert audit[2] == 0
        assert audit[3] == "RESTORED_AND_VERIFIED"


def test_plpt86_rpo_over_24_hours_keeps_maintenance_hold(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"
    _seed_db(source_db)

    backup_time = datetime(2026, 12, 1, 1, 0, tzinfo=VN_TZ)
    meta = create_backup(source_db, backup_dir, now=backup_time)

    result = restore_and_replay(
        meta["backup_file"],
        target_db_path=restored_db,
        expected_sha256=meta["sha256"],
        operator="ADMINISTRATOR",
        now=backup_time + timedelta(hours=25),
    )

    assert result["status"] == "RPO_SLA_BREACHED"
    assert result["rpo_age_sec"] == 25 * 3600
    assert result["within_rpo_sla"] is False
    assert result["within_all_slas"] is False
    assert result["serving_endpoints_unlocked"] is False
    assert get_active_incident_hold(restored_db) is not None

    with contextlib.closing(sqlite3.connect(str(restored_db))) as conn:
        audit = conn.execute("""
            SELECT rpo_age_sec, status
            FROM recovery_audit_logs
        """).fetchone()

        assert audit == (25 * 3600, "RPO_SLA_BREACHED")


def test_plpt86_prunes_backup_and_manifest_after_35_days(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    _seed_db(source_db)

    backup_time = datetime(2026, 10, 1, 1, 0, tzinfo=VN_TZ)
    meta = create_backup(source_db, backup_dir, now=backup_time)

    backup_path = Path(meta["backup_file"])
    manifest_path = backup_path.with_suffix(".manifest.json")

    assert backup_path.exists()
    assert manifest_path.exists()

    removed = prune_expired_backups(
        backup_dir,
        now=backup_time + timedelta(days=36),
        retention_days=35,
    )

    assert str(backup_path) in removed
    assert not backup_path.exists()
    assert not manifest_path.exists()


def test_plpt86_unknown_rpo_keeps_maintenance_hold(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"
    _seed_db(source_db)

    backup_time = datetime(2026, 12, 1, 1, 0, tzinfo=VN_TZ)
    meta = create_backup(source_db, backup_dir, now=backup_time)

    manifest_path = Path(meta["backup_file"]).with_suffix(".manifest.json")
    manifest_path.unlink()

    result = restore_and_replay(
        meta["backup_file"],
        target_db_path=restored_db,
        expected_sha256=meta["sha256"],
        operator="ADMINISTRATOR",
        now=backup_time + timedelta(hours=1),
    )

    assert result["status"] == "RPO_UNKNOWN"
    assert result["rpo_age_sec"] is None
    assert result["within_rpo_sla"] is False
    assert result["within_all_slas"] is False
    assert result["serving_endpoints_unlocked"] is False
    assert get_active_incident_hold(restored_db) is not None


def test_plpt86_rejects_backup_with_invalid_sha256(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"
    _seed_db(source_db)

    meta = create_backup(
        source_db,
        backup_dir,
        now=datetime(2026, 12, 1, 1, 0, tzinfo=VN_TZ),
    )

    try:
        restore_and_replay(
            meta["backup_file"],
            target_db_path=restored_db,
            expected_sha256="0" * 64,
            operator="ADMINISTRATOR",
        )
    except ValueError as exc:
        assert "SHA-256" in str(exc)
    else:
        raise AssertionError("Expected checksum mismatch to reject recovery")

    assert not restored_db.exists()
