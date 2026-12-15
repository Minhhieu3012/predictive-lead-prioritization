"""Sprint 5 / OPS-07 / Annex C: SQLite Backup & Restore with Mandatory Restriction Replay & Recovery Drill."""

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any
from uuid import uuid4

from src.security.restriction_journal import (
    journal_restrictions,
    normalize_restriction,
    remember_restriction,
    restriction_journal,
    restore_lock_path,
)
from src.security.incident_hold import ensure_incident_tables

VN_TZ = timezone(timedelta(hours=7))
BACKUP_RETENTION_DAYS = 35
RTO_HOURS = 4
RPO_HOURS = 24
AVAILABILITY_TARGET_PCT = 99.5

OPS07_SLA_TARGETS = {
    "availability_target_pct": AVAILABILITY_TARGET_PCT,
    "rto_hours": RTO_HOURS,
    "rpo_hours": RPO_HOURS,
    "backup_retention_days": BACKUP_RETENTION_DAYS,
}

ANNEX_C_RETENTION_POLICY = {
    "raw_exports_retention_days": 30,
    "audit_and_queue_logs_retention_months": 12,
    "enquiry_decision_snapshots": "24 tháng",
    "backup_rotation_days": BACKUP_RETENTION_DAYS,
    "storage_region": "Vietnam",
}

SEC07_LIMITATION_NOTE = (
    "SEC 07: Việc khôi phục chỉ tái áp dụng trạng thái chặn (blocked_accounts) và xóa/rút đồng ý "
    "(deletion_withdrawal_logs) trên cơ sở dữ liệu vận hành; hệ thống KHÔNG cam kết xóa tuyệt đối "
    "dữ liệu khỏi artifact mô hình đã huấn luyện (no perfect machine unlearning)."
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_ops_recovery_tables(conn: sqlite3.Connection) -> None:
    """Khởi tạo bảng deletion_withdrawal_logs, recovery_audit_logs và system_maintenance_locks."""
    ensure_incident_tables(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS deletion_withdrawal_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT,
            account_key TEXT,
            reason TEXT NOT NULL,
            requested_by TEXT NOT NULL DEFAULT 'DATA_STEWARD',
            requested_at TEXT NOT NULL,
            replayed_at TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS recovery_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drill_id TEXT NOT NULL,
            backup_file TEXT NOT NULL,
            target_db TEXT NOT NULL,
            sha256_verified TEXT NOT NULL,
            replayed_blocks INTEGER NOT NULL DEFAULT 0,
            replayed_deletions INTEGER NOT NULL DEFAULT 0,
            rto_elapsed_seconds REAL NOT NULL,
            rpo_hours_estimate REAL NOT NULL,
            rto_passed INTEGER NOT NULL,
            rpo_passed INTEGER NOT NULL,
            api_locked_during_restore INTEGER NOT NULL DEFAULT 1,
            triggered_by TEXT NOT NULL,
            executed_at TEXT NOT NULL,
            status TEXT NOT NULL,
            sec07_limitation_note TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS system_maintenance_locks (
            lock_key TEXT PRIMARY KEY,
            locked INTEGER NOT NULL DEFAULT 0,
            reason TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )


def is_restore_in_progress(db_path: str | Path) -> bool:
    """Kiểm tra xem DB có đang bị khóa phục hồi/replay hay không."""
    p = Path(db_path)
    if restore_lock_path(p).exists():
        return True
    if not p.exists():
        return False
    try:
        with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='system_maintenance_locks'"
            ).fetchone()
            if not has_tbl:
                return False
            row = conn.execute(
                "SELECT locked FROM system_maintenance_locks WHERE lock_key = 'RESTORE_IN_PROGRESS' LIMIT 1"
            ).fetchone()
            return bool(row and int(row[0]) == 1)
    except sqlite3.Error:
        return True


def prune_expired_backups(
    backup_dir: str | Path,
    *,
    retention_days: int = BACKUP_RETENTION_DAYS,
    now: datetime | None = None,
) -> list[str]:
    """OPS-07 / Annex C: Tự động xóa các bản sao lưu (.db và .manifest.json) quá 35 ngày."""
    out_dir = Path(backup_dir)
    if not out_dir.exists():
        return []
    current = (now or datetime.now(VN_TZ)).astimezone(VN_TZ)
    cutoff = current - timedelta(days=retention_days)
    removed: list[str] = []

    for manifest_path in sorted(out_dir.glob("songnhat_backup_*.manifest.json")):
        created_dt: datetime | None = None
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if data.get("created_at"):
                created_dt = datetime.fromisoformat(str(data["created_at"]))
                if created_dt.tzinfo is None:
                    created_dt = created_dt.replace(tzinfo=VN_TZ)
        except Exception:
            created_dt = None

        if created_dt is None:
            created_dt = datetime.fromtimestamp(manifest_path.stat().st_mtime, tz=VN_TZ)

        if created_dt < cutoff:
            stem = manifest_path.name.replace(".manifest.json", "")
            db_candidate = out_dir / f"{stem}.db"
            if db_candidate.exists():
                db_candidate.unlink()
                removed.append(db_candidate.name)
            manifest_path.unlink()
            removed.append(manifest_path.name)

    # Xử lý thêm file .db mồ côi không có manifest
    for db_file in sorted(out_dir.glob("songnhat_backup_*.db")):
        stem = db_file.stem
        manifest_candidate = out_dir / f"{stem}.manifest.json"
        if not manifest_candidate.exists():
            mtime_dt = datetime.fromtimestamp(db_file.stat().st_mtime, tz=VN_TZ)
            if mtime_dt < cutoff:
                db_file.unlink()
                removed.append(db_file.name)

    return removed


def create_sqlite_backup(
    db_path: str | Path,
    backup_dir: str | Path,
    *,
    now: datetime | None = None,
    prune_expired: bool = True,
) -> dict[str, Any]:
    """
    OPS-07: Tạo bản sao lưu SQLite WAL-safe nhất quán kèm checksum SHA-256,
    tự động dọn bản quá 35 ngày và khóa lịch lưu trữ Annex C.
    """
    src_path = Path(db_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Database not found: {src_path}")

    out_dir = Path(backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0)
    stamp = ts.strftime("%Y%m%dT%H%M%S")
    backup_file = out_dir / f"songnhat_backup_{stamp}.db"

    with contextlib.closing(sqlite3.connect(str(src_path), timeout=30.0)) as src_conn:
        with contextlib.closing(sqlite3.connect(str(backup_file), timeout=30.0)) as dst_conn:
            src_conn.backup(dst_conn)

    checksum = _sha256_file(backup_file)
    expires_at = (ts + timedelta(days=BACKUP_RETENTION_DAYS)).isoformat()
    pruned_files = prune_expired_backups(out_dir, retention_days=BACKUP_RETENTION_DAYS, now=ts) if prune_expired else []

    meta = {
        "backup_file": str(backup_file),
        "source_db": str(src_path.resolve()),
        "sha256": checksum,
        "created_at": ts.isoformat(),
        "expires_at": expires_at,
        "retention_days": BACKUP_RETENTION_DAYS,
        "availability_target_pct": AVAILABILITY_TARGET_PCT,
        "rto_hours": RTO_HOURS,
        "rpo_hours": RPO_HOURS,
        "wal_safe": True,
        "pruned_expired_files": pruned_files,
        "annex_c_retention_policy": ANNEX_C_RETENTION_POLICY,
        "sla_targets": dict(OPS07_SLA_TARGETS),
    }
    meta_path = out_dir / f"songnhat_backup_{stamp}.manifest.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    meta["manifest_file"] = str(meta_path)
    return meta


def _database_restrictions(db_path: Path, now_iso: str) -> list[dict[str, str]]:
    if not db_path.exists():
        return []
    events = []
    try:
        with contextlib.closing(sqlite3.connect(db_path, timeout=30.0)) as conn:
            for table, action, actor, timestamp in (
                ("blocked_accounts", "BLOCK", "created_by", "blocked_at"),
                ("deletion_withdrawal_logs", "DELETE", "requested_by", "requested_at"),
            ):
                columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
                if not columns:
                    continue
                fields = [
                    column if column in columns else "NULL"
                    for column in ("enquiry_id", "account_key", "reason", actor, timestamp)
                ]
                for enquiry_id, account_key, reason, created_by, requested_at in conn.execute(
                    f"SELECT {', '.join(fields)} FROM {table}"
                ):
                    if enquiry_id or account_key:
                        events.append(normalize_restriction({
                            "action": action,
                            "enquiry_id": enquiry_id,
                            "account_key": account_key,
                            "reason": reason,
                            "created_by": created_by,
                            "requested_at": requested_at,
                        }, now_iso))
    except sqlite3.DatabaseError as error:
        # A damaged source may still be restored from a valid backup and sidecar.
        code = getattr(error, "sqlite_errorcode", 0) & 0xFF
        if code not in {sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB}:
            raise
    return events


def _apply_restrictions(
    conn: sqlite3.Connection,
    events: list[dict[str, str]],
    now_iso: str,
) -> tuple[int, int]:
    replayed_blocks = 0
    replayed_deletions = 0
    available_tables = {
        row[0] for row in conn.execute(
            """
            SELECT name FROM sqlite_master
            WHERE type='table' AND name IN ('raw_enquiries', 'clean_enquiries', 'raw_outcomes', 'raw_outcome_events')
            """
        )
    }
    enquiry_tables = sorted(available_tables & {"raw_enquiries", "clean_enquiries"})
    outcome_tables = sorted(available_tables & {"raw_outcomes", "raw_outcome_events"})
    for event in events:
        enq_id = event["enquiry_id"] or None
        acct_key = event["account_key"] or None
        keys = (enq_id or "", acct_key or "")
        reason = event["reason"]
        actor = event["created_by"]
        requested_at = event["requested_at"]
        if event["action"] == "BLOCK":
            replayed_blocks += conn.execute(
                """
                INSERT INTO blocked_accounts (enquiry_id, account_key, reason, blocked_at, created_by)
                SELECT ?, ?, ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM blocked_accounts
                    WHERE COALESCE(enquiry_id, '') = ? AND COALESCE(account_key, '') = ?
                )
                """,
                (enq_id, acct_key, reason, requested_at, actor, *keys),
            ).rowcount
            continue

        previous = conn.execute(
            """
            SELECT id FROM deletion_withdrawal_logs
            WHERE COALESCE(enquiry_id, '') = ? AND COALESCE(account_key, '') = ?
            """,
            keys,
        ).fetchone()
        if previous:
            conn.execute("UPDATE deletion_withdrawal_logs SET replayed_at = ? WHERE id = ?", (now_iso, previous[0]))
        else:
            conn.execute(
                """
                INSERT INTO deletion_withdrawal_logs (enquiry_id, account_key, reason, requested_by, requested_at, replayed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (enq_id, acct_key, reason, actor, requested_at, now_iso),
            )

        column, value = ("enquiry_id", enq_id) if enq_id else ("account_key", acct_key)
        for table in outcome_tables:
            if enq_id:
                conn.execute(f"DELETE FROM {table} WHERE enquiry_id = ?", (enq_id,))
            else:
                for enquiry_table in enquiry_tables:
                    conn.execute(
                        f"DELETE FROM {table} WHERE enquiry_id IN (SELECT enquiry_id FROM {enquiry_table} WHERE account_key = ?)",
                        (acct_key,),
                    )
        for table in enquiry_tables:
            replayed_deletions += conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (value,)).rowcount
    return replayed_blocks, replayed_deletions


def restore_backup_with_restriction_replay(
    backup_path: str | Path,
    target_db_path: str | Path,
    *,
    restriction_events: list[dict[str, Any]] | None = None,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Restore the snapshot, then replay durable restrictions before unlocking."""
    src_backup = Path(backup_path).resolve()
    dst_path = Path(target_db_path)
    if src_backup == dst_path.resolve():
        raise ValueError("Bản sao lưu phải khác cơ sở dữ liệu đích.")
    actual_sha = _sha256_file(src_backup)
    if expected_sha256 and actual_sha != expected_sha256:
        raise ValueError("Checksum SHA-256 của bản sao lưu không khớp; từ chối khôi phục.")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = restore_lock_path(dst_path)
    restore_token = uuid4().hex
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    with restriction_journal(dst_path) as journal:
        lock_file.write_text(restore_token, encoding="ascii")
        legacy_events = _database_restrictions(dst_path, now_iso)
        if legacy_events:
            for event in legacy_events:
                remember_restriction(journal, event)
            journal.commit()
            journal.execute("BEGIN IMMEDIATE")
            lock_file.write_text(restore_token, encoding="ascii")
        events = journal_restrictions(journal)
        events.extend(_database_restrictions(src_backup, now_iso))
        events.extend(normalize_restriction(event, now_iso) for event in restriction_events or [])

        with contextlib.closing(sqlite3.connect(src_backup, timeout=30.0)) as source:
            with contextlib.closing(sqlite3.connect(dst_path, timeout=30.0)) as target:
                source.backup(target)
                with target:
                    ensure_ops_recovery_tables(target)
                    replayed_blocks, replayed_deletions = _apply_restrictions(target, events, now_iso)
                    target.execute(
                        "DELETE FROM system_maintenance_locks WHERE lock_key = 'RESTORE_IN_PROGRESS'"
                    )

        for event in events:
            remember_restriction(journal, event)
        journal.commit()
        journal.execute("BEGIN IMMEDIATE")
        # A queued restore may have taken over after the commit.
        if lock_file.exists() and lock_file.read_text(encoding="ascii") == restore_token:
            lock_file.unlink()

    return {
        "status": "RESTORED_AND_VERIFIED",
        "target_db": str(dst_path),
        "sha256_verified": actual_sha,
        "replayed_blocks": replayed_blocks,
        "replayed_deletions": replayed_deletions,
        "api_locked_during_restore": True,
        "sec07_limitation_note": SEC07_LIMITATION_NOTE,
        "restored_at": now_iso,
    }


def _latest_drill_backup(db_path: str | Path, backup_dir: str | Path, now: datetime) -> dict[str, Any] | None:
    source_db = str(Path(db_path).resolve())
    backups = []
    for manifest_path in Path(backup_dir).glob("songnhat_backup_*.manifest.json"):
        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        if meta.get("source_db") != source_db:
            continue
        created_at = datetime.fromisoformat(meta["created_at"])
        if created_at <= now:
            meta["backup_file"] = str(manifest_path.with_suffix("").with_suffix(".db"))
            backups.append((created_at, meta))
    return max(backups, key=lambda backup: backup[0])[1] if backups else None


def run_recovery_drill(
    db_path: str | Path,
    backup_dir: str | Path,
    *,
    triggered_by: str = "ADMINISTRATOR",
    restriction_events: list[dict[str, Any]] | None = None,
    target_db_path: str | Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    PLPT-85: Diễn tập khôi phục định kỳ (OPS-07 / SEC-07), đo RTO/RPO thực tế
    và ghi biên bản bất biến vào `recovery_audit_logs`.
    """
    t0 = time.perf_counter()
    ts = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0)
    drill_id = f"DRILL-{ts.strftime('%Y%m%dT%H%M%S')}"

    backup_meta = _latest_drill_backup(db_path, backup_dir, ts)
    prior_backup_used = backup_meta is not None
    if backup_meta is None:
        backup_meta = create_sqlite_backup(db_path, backup_dir, now=ts, prune_expired=True)
    drill_target = Path(target_db_path) if target_db_path else Path(backup_dir) / f"drill_restored_{ts.strftime('%Y%m%dT%H%M%S')}.db"
    if drill_target.resolve() == Path(db_path).resolve():
        raise ValueError("Cơ sở dữ liệu diễn tập phải khác cơ sở dữ liệu vận hành.")

    with restriction_journal(db_path) as journal:
        for event in _database_restrictions(Path(db_path), ts.isoformat()):
            remember_restriction(journal, event)
        current_restrictions = journal_restrictions(journal)

    restore_res = restore_backup_with_restriction_replay(
        backup_meta["backup_file"],
        drill_target,
        restriction_events=[*current_restrictions, *(restriction_events or [])],
        expected_sha256=backup_meta["sha256"],
    )
    elapsed_sec = round(time.perf_counter() - t0, 4)
    backup_created = datetime.fromisoformat(backup_meta["created_at"])
    rpo_hours_est = round(max(0.0, (ts - backup_created).total_seconds() / 3600.0), 4)
    rto_passed = elapsed_sec <= RTO_HOURS * 3600.0
    rpo_passed = rpo_hours_est <= float(RPO_HOURS)
    status = "PASSED" if (rto_passed and rpo_passed) else "FAILED"

    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        with conn:
            ensure_ops_recovery_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO recovery_audit_logs (
                    drill_id, backup_file, target_db, sha256_verified,
                    replayed_blocks, replayed_deletions,
                    rto_elapsed_seconds, rpo_hours_estimate,
                    rto_passed, rpo_passed, api_locked_during_restore,
                    triggered_by, executed_at, status, sec07_limitation_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    drill_id,
                    backup_meta["backup_file"],
                    str(drill_target),
                    restore_res["sha256_verified"],
                    restore_res["replayed_blocks"],
                    restore_res["replayed_deletions"],
                    elapsed_sec,
                    rpo_hours_est,
                    1 if rto_passed else 0,
                    1 if rpo_passed else 0,
                    1 if restore_res["api_locked_during_restore"] else 0,
                    triggered_by,
                    ts.isoformat(),
                    status,
                    SEC07_LIMITATION_NOTE,
                ),
            )
            audit_id = int(cur.lastrowid)
            conn.commit()

    return {
        "audit_id": audit_id,
        "drill_id": drill_id,
        "status": status,
        "backup_file": backup_meta["backup_file"],
        "target_db": str(drill_target),
        "sha256_verified": restore_res["sha256_verified"],
        "replayed_blocks": restore_res["replayed_blocks"],
        "replayed_deletions": restore_res["replayed_deletions"],
        "availability_target_pct": AVAILABILITY_TARGET_PCT,
        "rto_elapsed_seconds": elapsed_sec,
        "rto_target_hours": RTO_HOURS,
        "rto_passed": rto_passed,
        "rpo_hours_estimate": rpo_hours_est,
        "rpo_target_hours": RPO_HOURS,
        "rpo_passed": rpo_passed,
        "prior_backup_used": prior_backup_used,
        "sla_targets": dict(OPS07_SLA_TARGETS),
        "api_locked_during_restore": restore_res["api_locked_during_restore"],
        "triggered_by": triggered_by,
        "executed_at": ts.isoformat(),
        "sec07_limitation_note": SEC07_LIMITATION_NOTE,
    }
