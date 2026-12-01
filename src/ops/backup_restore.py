"""Sprint 5 / PLPT-75 (US-19) / OPS-07 / SEC-07 / Annex C:
SQLite Backup Restoration, Restriction & Deletion Replay, Data Rights & Recovery SLA."""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time
from typing import Any

from src.security.incident_hold import ensure_incident_tables, require_no_active_incident_hold

VN_TZ = timezone(timedelta(hours=7))
BACKUP_RETENTION_DAYS = 35
RTO_HOURS = 4
RPO_HOURS = 24
RTO_MAX_SECONDS = RTO_HOURS * 3600

# Annex C: Proposed Operational Retention Ceilings (baselines pending Purchaser sign-off)
ANNEX_C_RETENTION_POLICY: dict[str, Any] = {
    "policy_classification": "PROPOSED_OPERATIONAL_BASELINE_NOT_STATUTORY",
    "approved_storage_region": "VIETNAM_ONLY",
    "backup_rolling_days": BACKUP_RETENTION_DAYS,
    "raw_staging_csv_delete_after_days": 30,
    "queue_exposure_override_audit_logs_months": 12,
    "frozen_enquiry_decision_snapshots_max_months": 24,
    "rto_covered_hours": RTO_HOURS,
    "rpo_hours": RPO_HOURS,
    "availability_target_pct": 99.5,
    "perfect_machine_unlearning_claimed": False,
    "ml_artifact_impact_policy": (
        "Source deletion/restriction does not guarantee perfect machine unlearning from previously "
        "trained weights; evaluate retraining, artifact restriction, or model retirement per SEC 07."
    ),
}

LOCKED_SERVING_ENDPOINTS: tuple[str, ...] = (
    "/api/v1/workspace/queue",
    "/api/queue",
    "/api/export",
)


def _now_vn(now: datetime | None = None) -> datetime:
    dt = now or datetime.now(VN_TZ)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ).replace(microsecond=0)


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_recovery_tables(conn: sqlite3.Connection) -> None:
    """Tạo các bảng phục vụ OPS-07 & SEC-07 nếu chưa tồn tại."""
    ensure_incident_tables(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS deletion_withdrawal_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT,
            account_key TEXT,
            request_type TEXT NOT NULL DEFAULT 'EXPLICIT_DELETION',
            reason TEXT,
            requested_at TEXT NOT NULL,
            requested_by TEXT DEFAULT 'DATA_STEWARD',
            ml_artifact_action TEXT DEFAULT 'EVALUATE_RETRAIN_OR_RETIRE_NO_PERFECT_UNLEARNING'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS recovery_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drill_timestamp TEXT NOT NULL,
            operator TEXT NOT NULL,
            backup_file TEXT,
            checksum TEXT NOT NULL,
            rto_elapsed_sec REAL NOT NULL,
            replayed_blocks_count INTEGER NOT NULL DEFAULT 0,
            replayed_deletions_count INTEGER NOT NULL DEFAULT 0,
            resurfacing_records_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            notes TEXT
        )
        """
    )

    # PLPT-85: Additive migration for RPO audit; preserve existing records.
    audit_columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(recovery_audit_logs)").fetchall()
    }
    if "rpo_age_sec" not in audit_columns:
        conn.execute(
            "ALTER TABLE recovery_audit_logs ADD COLUMN rpo_age_sec REAL"
        )


def prune_expired_backups(
    backup_dir: str | Path,
    *,
    now: datetime | None = None,
    retention_days: int = BACKUP_RETENTION_DAYS,
) -> list[str]:
    """OPS-07 / Annex C: Xóa các bản sao lưu và manifest quá hạn 35 ngày."""
    out_dir = Path(backup_dir)
    if not out_dir.exists():
        return []
    ref_now = _now_vn(now)
    cutoff = ref_now - timedelta(days=retention_days)
    pruned: list[str] = []

    for db_file in sorted(out_dir.glob("songnhat_backup_*.db")):
        manifest_file = db_file.with_suffix(".manifest.json")
        created_dt: datetime | None = None
        expires_dt: datetime | None = None
        if manifest_file.exists():
            try:
                meta = json.loads(manifest_file.read_text(encoding="utf-8"))
                created_dt = _parse_iso_dt(meta.get("created_at"))
                expires_dt = _parse_iso_dt(meta.get("expires_at"))
            except (json.JSONDecodeError, OSError):
                created_dt = None

        if expires_dt is not None:
            is_expired = ref_now >= expires_dt
        elif created_dt is not None:
            is_expired = created_dt < cutoff
        else:
            mtime = datetime.fromtimestamp(db_file.stat().st_mtime, tz=VN_TZ)
            is_expired = mtime < cutoff

        if is_expired:
            db_file.unlink(missing_ok=True)
            pruned.append(str(db_file))
            if manifest_file.exists():
                manifest_file.unlink(missing_ok=True)
                pruned.append(str(manifest_file))

    return pruned


def create_backup(
    db_path: str | Path,
    backup_dir: str | Path,
    *,
    now: datetime | None = None,
    operator: str = "OPS_BACKUP_SCHEDULER",
) -> dict[str, Any]:
    """
    PLPT-83 / Spec 12 (OPS-07, Annex C):
    Tạo bản sao lưu SQLite nhất quán (WAL-safe) vào `data/backups/`, tính SHA-256 checksum,
    tự động dọn bản quá 35 ngày và khóa metadata lịch lưu trữ Annex C.
    """
    src_path = Path(db_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Database not found: {src_path}")
    require_no_active_incident_hold(src_path)

    out_dir = Path(backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = _now_vn(now)
    stamp = ts.strftime("%Y%m%dT%H%M%S")
    backup_file = out_dir / f"songnhat_backup_{stamp}.db"
    if backup_file.exists():
        backup_file = out_dir / f"songnhat_backup_{ts.strftime('%Y%m%dT%H%M%S')}_{int(time.time() * 1000) % 1000:03d}.db"

    # WAL-safe consistent SQLite backup API
    with contextlib.closing(sqlite3.connect(str(src_path))) as src_conn:
        with contextlib.closing(sqlite3.connect(str(backup_file))) as dst_conn:
            src_conn.backup(dst_conn)

    pruned_files = prune_expired_backups(out_dir, now=ts, retention_days=BACKUP_RETENTION_DAYS)

    checksum = _sha256_file(backup_file)
    expires_at = (ts + timedelta(days=BACKUP_RETENTION_DAYS)).isoformat()
    meta: dict[str, Any] = {
        "backup_file": str(backup_file),
        "source_db": str(src_path),
        "operator": operator,
        "sha256": checksum,
        "created_at": ts.isoformat(),
        "expires_at": expires_at,
        "retention_days": BACKUP_RETENTION_DAYS,
        "rto_hours": RTO_HOURS,
        "rpo_hours": RPO_HOURS,
        "pruned_expired_files": pruned_files,
        "annex_c_retention_policy": ANNEX_C_RETENTION_POLICY,
    }
    meta_path = backup_file.with_suffix(".manifest.json")
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    meta["manifest_file"] = str(meta_path)
    return meta


# Backward-compatible alias for earlier Sprint 4/5 tests
create_sqlite_backup = create_backup


def _read_backup_created_at(src_backup: Path) -> datetime | None:
    manifest_file = src_backup.with_suffix(".manifest.json")
    if not manifest_file.exists():
        return None
    try:
        meta = json.loads(manifest_file.read_text(encoding="utf-8"))
        return _parse_iso_dt(meta.get("created_at"))
    except (json.JSONDecodeError, OSError):
        return None


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _load_ledger_rows(
    ledger: str | Path | list[dict[str, Any]] | None,
    *,
    table_name: str,
) -> list[dict[str, Any]]:
    if ledger is None:
        return []
    if isinstance(ledger, list):
        return [dict(item) for item in ledger]
    ledger_path = Path(ledger)
    if not ledger_path.exists():
        return []
    if ledger_path.suffix.lower() == ".json":
        raw = json.loads(ledger_path.read_text(encoding="utf-8"))
        return [dict(item) for item in raw] if isinstance(raw, list) else []
    with contextlib.closing(sqlite3.connect(str(ledger_path))) as conn:
        if not _table_exists(conn, table_name):
            return []
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(f"SELECT * FROM {table_name}").fetchall()]


def _set_maintenance_hold(conn: sqlite3.Connection, *, operator: str, now_iso: str, reason: str) -> int:
    ensure_incident_tables(conn)
    deadline_iso = (_parse_iso_dt(now_iso) + timedelta(hours=RTO_HOURS)).isoformat()  # type: ignore[operator]
    cur = conn.execute(
        """
        INSERT INTO incident_holds (
            hold_code, status, severity, affected_scope, reason,
            triggered_by, triggered_at, notify_deadline_at
        )
        VALUES ('HOLD_BACKUP_RESTORE', 'ACTIVE', 'HIGH', 'ALL_QUEUES_AND_EXPORTS', ?, ?, ?, ?)
        """,
        (reason, operator, now_iso, deadline_iso),
    )
    return int(cur.lastrowid)


def _release_maintenance_hold(
    conn: sqlite3.Connection,
    *,
    hold_id: int,
    operator: str,
    now_iso: str,
    note: str,
) -> None:
    conn.execute(
        """
        UPDATE incident_holds
        SET status = 'RESOLVED',
            released_by = ?,
            released_at = ?,
            resolution_note = ?
        WHERE incident_id = ?
        """,
        (operator, now_iso, note, hold_id),
    )


def restore_and_replay(
    backup_file: str | Path,
    restriction_ledger: str | Path | list[dict[str, Any]] | None = None,
    deletion_ledger: str | Path | list[dict[str, Any]] | None = None,
    *,
    target_db_path: str | Path | None = None,
    expected_sha256: str | None = None,
    operator: str = "ADMINISTRATOR",
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    PLPT-84 / Spec 12 (OPS-07, SEC-07):
    1. Khóa các serving endpoints (`/api/v1/workspace/queue`, `/api/queue`, `/api/export`) ở chế độ
       maintenance/hold trong suốt quá trình phục hồi.
    2. Phục hồi snapshot SQLite và tái áp dụng transactionally toàn bộ:
       - `blocked_accounts` phát sinh sau thời điểm backup (`restriction_ledger`)
       - `deletion_withdrawal_logs` phát sinh sau thời điểm backup (`deletion_ledger`)
    3. Xác minh Zero Reappearance Guarantee (0 bản ghi bị chặn/xóa tái xuất hiện).
    4. Ghi log bất biến vào `recovery_audit_logs` rồi mới mở khóa serving endpoints.
    """
    started = time.perf_counter()
    src_backup = Path(backup_file)
    if not src_backup.exists():
        raise FileNotFoundError(f"Backup file not found: {src_backup}")

    actual_sha = _sha256_file(src_backup)
    if expected_sha256 and actual_sha != expected_sha256:
        raise ValueError("Checksum SHA-256 của bản sao lưu không khớp; từ chối khôi phục.")

    if target_db_path is None:
        dst_path = src_backup.parent / f"restored_{src_backup.name}"
    else:
        dst_path = Path(target_db_path)

    if dst_path.exists():
        require_no_active_incident_hold(dst_path)

    ts = _now_vn(now)
    now_iso = ts.isoformat()
    backup_created_dt = _read_backup_created_at(src_backup)

    rpo_age_sec = None
    if backup_created_dt is not None:
        calculated_age = (ts - backup_created_dt).total_seconds()
        if calculated_age >= 0:
            rpo_age_sec = round(calculated_age, 4)

    within_rpo_sla = (
        rpo_age_sec is not None
        and rpo_age_sec <= RPO_HOURS * 3600
    )

    restriction_rows = _load_ledger_rows(restriction_ledger, table_name="blocked_accounts")
    deletion_rows = _load_ledger_rows(deletion_ledger, table_name="deletion_withdrawal_logs")

    # Bước 1: Đặt khóa maintenance/hold lên target DB trước khi restore & replay
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    # Bước 2: Phục hồi snapshot vào target DB (giữ trạng thái maintenance hold bên trong DB phục hồi)
    with contextlib.closing(sqlite3.connect(str(src_backup))) as src_conn:
        with contextlib.closing(sqlite3.connect(str(dst_path))) as dst_conn:
            src_conn.backup(dst_conn)

    # PLPT-85: Commit maintenance hold independently of replay transaction.
    with contextlib.closing(sqlite3.connect(str(dst_path))) as hold_conn:
        with hold_conn:
            ensure_recovery_tables(hold_conn)
            hold_id = _set_maintenance_hold(
                hold_conn,
                operator=operator,
                now_iso=now_iso,
                reason="Maintenance hold remains active until recovery replay is verified",
            )

    replayed_blocks_count = 0
    replayed_deletions_count = 0
    blocked_enq_ids: set[str] = set()
    blocked_acct_keys: set[str] = set()
    deleted_enq_ids: set[str] = set()
    deleted_acct_keys: set[str] = set()

    # Bước 3: Tái áp dụng transactionally toàn bộ restriction & deletion sau thời điểm snapshot
    with contextlib.closing(sqlite3.connect(str(dst_path))) as conn:
        with conn:

            for item in restriction_rows:
                action = str(item.get("action") or "BLOCK").strip().upper()
                if action == "DELETE":
                    deletion_rows.append(item)
                    continue
                blocked_at_str = str(item.get("blocked_at") or now_iso)
                blocked_at_dt = _parse_iso_dt(blocked_at_str)
                if backup_created_dt is not None and blocked_at_dt is not None and blocked_at_dt < backup_created_dt:
                    continue

                enq_id = str(item.get("enquiry_id") or "").strip() or None
                acct_key = str(item.get("account_key") or "").strip() or None
                if not enq_id and not acct_key:
                    continue
                reason = str(item.get("reason") or "Replayed restriction after backup restore").strip()
                created_by = str(item.get("created_by") or operator).strip()

                exists = conn.execute(
                    """
                    SELECT 1 FROM blocked_accounts
                    WHERE COALESCE(enquiry_id, '') = COALESCE(?, '')
                      AND COALESCE(account_key, '') = COALESCE(?, '')
                    LIMIT 1
                    """,
                    (enq_id, acct_key),
                ).fetchone()
                if exists is None:
                    conn.execute(
                        """
                        INSERT INTO blocked_accounts (enquiry_id, account_key, reason, blocked_at, created_by)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (enq_id, acct_key, reason, blocked_at_str, created_by),
                    )
                    replayed_blocks_count += 1

                if enq_id:
                    blocked_enq_ids.add(enq_id)
                if acct_key:
                    blocked_acct_keys.add(acct_key)

            for item in deletion_rows:
                req_at_str = str(item.get("requested_at") or item.get("blocked_at") or now_iso)
                req_at_dt = _parse_iso_dt(req_at_str)
                if backup_created_dt is not None and req_at_dt is not None and req_at_dt < backup_created_dt:
                    continue

                enq_id = str(item.get("enquiry_id") or "").strip() or None
                acct_key = str(item.get("account_key") or "").strip() or None
                if not enq_id and not acct_key:
                    continue
                req_type = str(item.get("request_type") or "EXPLICIT_DELETION").strip()
                reason = str(item.get("reason") or "Replayed deletion/withdrawal after backup restore").strip()
                req_by = str(item.get("requested_by") or item.get("created_by") or operator).strip()

                exists_del = conn.execute(
                    """
                    SELECT 1 FROM deletion_withdrawal_logs
                    WHERE COALESCE(enquiry_id, '') = COALESCE(?, '')
                      AND COALESCE(account_key, '') = COALESCE(?, '')
                      AND request_type = ?
                    LIMIT 1
                    """,
                    (enq_id, acct_key, req_type),
                ).fetchone()
                if exists_del is None:
                    conn.execute(
                        """
                        INSERT INTO deletion_withdrawal_logs (
                            enquiry_id, account_key, request_type, reason, requested_at, requested_by
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (enq_id, acct_key, req_type, reason, req_at_str, req_by),
                    )

                deleted_any = False
                for table in ("raw_enquiries", "clean_enquiries", "enquiry_scores", "daily_queue_snapshots"):
                    if not _table_exists(conn, table):
                        continue
                    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                    if enq_id and "enquiry_id" in cols:
                        cur = conn.execute(f"DELETE FROM {table} WHERE enquiry_id = ?", (enq_id,))
                        if cur.rowcount > 0:
                            deleted_any = True
                    if acct_key and "account_key" in cols:
                        cur = conn.execute(f"DELETE FROM {table} WHERE account_key = ?", (acct_key,))
                        if cur.rowcount > 0:
                            deleted_any = True

                if exists_del is None or deleted_any:
                    replayed_deletions_count += 1
                if enq_id:
                    deleted_enq_ids.add(enq_id)
                if acct_key:
                    deleted_acct_keys.add(acct_key)

            # Bước 4: Xác minh Zero Reappearance Guarantee trên clean_enquiries & raw_enquiries
            resurfacing_records_count = 0
            for table in ("clean_enquiries", "raw_enquiries"):
                if not _table_exists(conn, table):
                    continue
                cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                for enq_id in deleted_enq_ids:
                    if "enquiry_id" in cols:
                        cnt = conn.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE enquiry_id = ?",
                            (enq_id,),
                        ).fetchone()[0]
                        resurfacing_records_count += int(cnt)
                for acct_key in deleted_acct_keys:
                    if "account_key" in cols:
                        cnt = conn.execute(
                            f"SELECT COUNT(*) FROM {table} WHERE account_key = ?",
                            (acct_key,),
                        ).fetchone()[0]
                        resurfacing_records_count += int(cnt)

            for enq_id in blocked_enq_ids:
                present = conn.execute(
                    "SELECT COUNT(*) FROM blocked_accounts WHERE enquiry_id = ?",
                    (enq_id,),
                ).fetchone()[0]
                if present == 0:
                    resurfacing_records_count += 1
            for acct_key in blocked_acct_keys:
                present = conn.execute(
                    "SELECT COUNT(*) FROM blocked_accounts WHERE account_key = ?",
                    (acct_key,),
                ).fetchone()[0]
                if present == 0:
                    resurfacing_records_count += 1

            if resurfacing_records_count > 0:
                raise RuntimeError(
                    f"Zero Reappearance Guarantee violated: {resurfacing_records_count} restricted/deleted records resurfaced."
                )

            rto_elapsed_sec = round(max(time.perf_counter() - started, 0.001), 4)
            within_rto_sla = rto_elapsed_sec <= RTO_MAX_SECONDS
            within_all_slas = within_rto_sla and within_rpo_sla

            if not within_rto_sla:
                status = "RTO_SLA_BREACHED"
            elif rpo_age_sec is None:
                status = "RPO_UNKNOWN"
            elif not within_rpo_sla:
                status = "RPO_SLA_BREACHED"
            else:
                status = "RESTORED_AND_VERIFIED"

            conn.execute(
                """
                INSERT INTO recovery_audit_logs (
                    drill_timestamp, operator, backup_file, checksum,
                    rto_elapsed_sec, rpo_age_sec,
                    replayed_blocks_count, replayed_deletions_count,
                    resurfacing_records_count, status, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now_iso,
                    operator,
                    str(src_backup),
                    actual_sha,
                    rto_elapsed_sec,
                    rpo_age_sec,
                    replayed_blocks_count,
                    replayed_deletions_count,
                    resurfacing_records_count,
                    status,
                    (
                        f"RTO within SLA: {within_rto_sla}; "
                        f"RPO within SLA: {within_rpo_sla}; "
                        "Verified zero resurfacing records; "
                        "no promise of perfect machine unlearning from previously trained weights (SEC 07)."
                    ),
                ),
            )

            # Chỉ mở lại maintenance hold khi cả RTO và RPO đều đạt.
            serving_endpoints_unlocked = False
            if within_all_slas:
                _release_maintenance_hold(
                    conn,
                    hold_id=hold_id,
                    operator=operator,
                    now_iso=now_iso,
                    note="Restore, restriction/deletion replay, RTO and RPO verified.",
                )
                serving_endpoints_unlocked = True

    return {
        "status": status,
        "drill_timestamp": now_iso,
        "restored_at": now_iso,
        "operator": operator,
        "target_db": str(dst_path),
        "backup_file": str(src_backup),
        "checksum": actual_sha,
        "sha256_verified": actual_sha,
        "rto_elapsed_sec": rto_elapsed_sec,
        "rto_sla_hours": RTO_HOURS,
        "within_rto_sla": within_rto_sla,
        "rpo_age_sec": rpo_age_sec,
        "rpo_sla_hours": RPO_HOURS,
        "within_rpo_sla": within_rpo_sla,
        "within_all_slas": within_all_slas,
        "replayed_blocks_count": replayed_blocks_count,
        "replayed_blocks": replayed_blocks_count,
        "replayed_deletions_count": replayed_deletions_count,
        "replayed_deletions": replayed_deletions_count,
        "resurfacing_records_count": resurfacing_records_count,
        "locked_endpoints_during_restore": list(LOCKED_SERVING_ENDPOINTS),
        "serving_endpoints_unlocked": serving_endpoints_unlocked,
        "perfect_machine_unlearning_claimed": False,
    }


def restore_backup_with_restriction_replay(
    backup_path: str | Path,
    target_db_path: str | Path,
    *,
    restriction_events: list[dict[str, Any]] | None = None,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Backward-compatible wrapper giữ nguyên chữ ký hàm cũ."""
    restrictions = [e for e in (restriction_events or []) if str(e.get("action") or "BLOCK").upper() != "DELETE"]
    deletions = [e for e in (restriction_events or []) if str(e.get("action") or "BLOCK").upper() == "DELETE"]
    return restore_and_replay(
        backup_path,
        restriction_ledger=restrictions,
        deletion_ledger=deletions,
        target_db_path=target_db_path,
        expected_sha256=expected_sha256,
    )
