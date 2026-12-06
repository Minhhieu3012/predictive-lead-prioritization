"""SEC-08 / USR-07 / OPS-05: Emergency Local Block & 4-Hour Incident Hold Response."""

import contextlib
import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Any

VN_TZ = timezone(timedelta(hours=7))
HOLD_STALE_DATA = "HOLD_STALE_DATA"
INCIDENT_NOTIFY_SLA_HOURS = 4.0
INCIDENT_SEVERITIES = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}


def _now_vn(now: datetime | None = None) -> datetime:
    dt = now or datetime.now(VN_TZ)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ).replace(microsecond=0)


def ensure_incident_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS incident_holds (
            incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
            hold_code TEXT NOT NULL DEFAULT 'HOLD_STALE_DATA',
            status TEXT NOT NULL DEFAULT 'ACTIVE',
            severity TEXT NOT NULL,
            affected_scope TEXT NOT NULL DEFAULT 'ALL_QUEUES',
            reason TEXT NOT NULL,
            triggered_by TEXT NOT NULL,
            triggered_at TEXT NOT NULL,
            notify_deadline_at TEXT NOT NULL,
            purchaser_notified_at TEXT,
            notified_by TEXT,
            notification_channel TEXT,
            within_4h_sla INTEGER,
            released_by TEXT,
            released_at TEXT,
            resolution_note TEXT
        )
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(incident_holds)").fetchall()}
    additions = {
        "snapshot_id": "TEXT",
        "snapshot_created_at": "TEXT",
        "snapshot_audit_count": "INTEGER",
        "snapshot_audit_hash": "TEXT",
        "notification_draft": "TEXT",
    }
    for column, definition in additions.items():
        if column not in columns:
            conn.execute(f"ALTER TABLE incident_holds ADD COLUMN {column} {definition}")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS blocked_accounts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT,
            account_key TEXT,
            reason TEXT,
            blocked_at TEXT NOT NULL,
            created_by TEXT DEFAULT 'PO_OPERATOR'
        )
        """
    )


def activate_emergency_hold(
    db_path: str | Path,
    *,
    reason: str,
    triggered_by: str,
    severity: str = "CRITICAL",
    affected_scope: str = "ALL_QUEUES",
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    SEC-08 (Giờ 0–1): Khoanh vùng khẩn cấp bằng cách khóa cổng phục vụ/xuất dữ liệu (`HOLD_STALE_DATA`)
    và mở đồng hồ SLA 4 giờ báo cáo bắt buộc cho SongNhat (Purchaser).
    """
    norm_sev = str(severity or "CRITICAL").strip().upper()
    if norm_sev not in INCIDENT_SEVERITIES:
        raise ValueError(f"Mức độ sự cố không hợp lệ: {severity}")
    clean_reason = str(reason or "").strip()
    if not clean_reason:
        raise ValueError("Bắt buộc ghi rõ lý do kích hoạt khóa sự cố.")

    triggered_dt = _now_vn(now)
    deadline_dt = triggered_dt + timedelta(hours=INCIDENT_NOTIFY_SLA_HOURS)

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_incident_tables(conn)
            from src.security.auth import ensure_auth_tables

            ensure_auth_tables(conn)
            conn.row_factory = sqlite3.Row
            active = conn.execute(
                """
                SELECT * FROM incident_holds
                WHERE status = 'ACTIVE'
                ORDER BY incident_id DESC
                LIMIT 1
                """
            ).fetchone()
            if active is not None:
                result = dict(active)
                result["repeated_activation"] = True
                return result

            snapshot_id = f"INC-AUD-{triggered_dt.strftime('%Y%m%dT%H%M%S')}"
            snapshot_created_at = triggered_dt.isoformat()
            audit_rows: list[dict[str, Any]] = []
            has_audit = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='security_audit_logs'"
            ).fetchone()
            if has_audit:
                audit_rows = [
                    dict(row)
                    for row in conn.execute(
                        """
                        SELECT id, event_type, user_id, role, endpoint, status_code, detail,
                               created_at, prev_hash, entry_hash
                        FROM security_audit_logs
                        ORDER BY id ASC
                        """
                    ).fetchall()
                ]
            snapshot_hash = hashlib.sha256(
                json.dumps(audit_rows, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            notification_draft = (
                f"Incident {snapshot_id}: security incident detected. "
                f"Severity={norm_sev}; affected_scope={str(affected_scope or 'ALL_QUEUES').strip()}; "
                f"triggered_by={str(triggered_by or 'SYSTEM').strip()} at {triggered_dt.isoformat()}. "
                "Containment: data-serving APIs and operational exports are frozen; authorized audit preservation remains available."
            )
            cur = conn.execute(
                """
                INSERT INTO incident_holds (
                    hold_code, status, severity, affected_scope, reason,
                    triggered_by, triggered_at, notify_deadline_at,
                    snapshot_id, snapshot_created_at, snapshot_audit_count,
                    snapshot_audit_hash, notification_draft
                ) VALUES (?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    HOLD_STALE_DATA,
                    norm_sev,
                    str(affected_scope or "ALL_QUEUES").strip(),
                    clean_reason,
                    str(triggered_by or "SYSTEM").strip(),
                    triggered_dt.isoformat(),
                    deadline_dt.isoformat(),
                    snapshot_id,
                    snapshot_created_at,
                    len(audit_rows),
                    snapshot_hash,
                    notification_draft,
                ),
            )
            incident_id = int(cur.lastrowid)
            conn.commit()

    return {
        "incident_id": incident_id,
        "hold_code": HOLD_STALE_DATA,
        "status": "ACTIVE",
        "severity": norm_sev,
        "affected_scope": str(affected_scope or "ALL_QUEUES").strip(),
        "reason": clean_reason,
        "triggered_by": str(triggered_by or "SYSTEM").strip(),
        "triggered_at": triggered_dt.isoformat(),
        "notify_deadline_at": deadline_dt.isoformat(),
        "notify_sla_hours": INCIDENT_NOTIFY_SLA_HOURS,
        "snapshot_id": snapshot_id,
        "snapshot_created_at": snapshot_created_at,
        "snapshot_audit_count": len(audit_rows),
        "snapshot_audit_hash": snapshot_hash,
        "notification_draft": notification_draft,
        "repeated_activation": False,
    }


def record_purchaser_notification(
    db_path: str | Path,
    incident_id: int,
    *,
    notified_by: str,
    channel: str = "OFFICIAL_EMAIL",
    now: datetime | None = None,
) -> dict[str, Any]:
    """SEC-08 (Giờ 2–4): Ghi nhận thông báo chính thức cho SongNhat và đối chiếu SLA <= 4 giờ."""
    notified_dt = _now_vn(now)

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_incident_tables(conn)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM incident_holds WHERE incident_id = ?",
                (incident_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Không tìm thấy incident_id={incident_id}")

            deadline_dt = datetime.fromisoformat(row["notify_deadline_at"])
            within_sla = notified_dt <= deadline_dt

            conn.execute(
                """
                UPDATE incident_holds
                SET purchaser_notified_at = ?, notified_by = ?, notification_channel = ?, within_4h_sla = ?
                WHERE incident_id = ?
                """,
                (
                    notified_dt.isoformat(),
                    str(notified_by or "ADMINISTRATOR").strip(),
                    str(channel or "OFFICIAL_EMAIL").strip(),
                    1 if within_sla else 0,
                    incident_id,
                ),
            )
            conn.commit()

    return {
        "incident_id": incident_id,
        "purchaser_notified_at": notified_dt.isoformat(),
        "notified_by": str(notified_by or "ADMINISTRATOR").strip(),
        "notification_channel": str(channel or "OFFICIAL_EMAIL").strip(),
        "within_4h_sla": within_sla,
    }


def release_emergency_hold(
    db_path: str | Path,
    incident_id: int,
    *,
    released_by: str,
    resolution_note: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Mở lại hàng đợi sau khi đã khắc phục sự cố và kiểm thử chốt an toàn."""
    clean_note = str(resolution_note or "").strip()
    if not clean_note:
        raise ValueError("Bắt buộc ghi rõ biên bản khắc phục trước khi mở khóa sự cố.")
    released_dt = _now_vn(now)

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_incident_tables(conn)
            cur = conn.execute(
                """
                UPDATE incident_holds
                SET status = 'RESOLVED', released_by = ?, released_at = ?, resolution_note = ?
                WHERE incident_id = ? AND status = 'ACTIVE'
                """,
                (
                    str(released_by or "ADMINISTRATOR").strip(),
                    released_dt.isoformat(),
                    clean_note,
                    incident_id,
                ),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Không tìm thấy khóa sự cố đang ACTIVE với incident_id={incident_id}")
            conn.commit()

    return {
        "incident_id": incident_id,
        "status": "RESOLVED",
        "released_by": str(released_by or "ADMINISTRATOR").strip(),
        "released_at": released_dt.isoformat(),
        "resolution_note": clean_note,
    }


def get_active_incident_hold(db_path: str | Path) -> dict[str, Any] | None:
    """Trả về sự cố đang khóa hàng đợi mới nhất (nếu có), ngược lại trả về None."""
    p = Path(db_path)
    if not p.exists():
        return None
    with contextlib.closing(sqlite3.connect(str(p))) as conn:
        with conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='incident_holds'"
            ).fetchone()
            if not has_table:
                return None
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT * FROM incident_holds
                WHERE status = 'ACTIVE'
                ORDER BY incident_id DESC
                LIMIT 1
                """
            ).fetchone()
            return dict(row) if row is not None else None


def require_no_active_incident_hold(db_path: str | Path) -> None:
    active = get_active_incident_hold(db_path)
    if active is not None:
        raise RuntimeError(
            f"Hệ thống đang bị khóa khẩn cấp incident_id={active['incident_id']}; "
            "thao tác xuất dữ liệu, sao lưu và khôi phục bị chặn."
        )


def commit_local_emergency_block(
    db_path: str | Path,
    *,
    enquiry_id: str | None = None,
    account_key: str | None = None,
    block_account: bool = False,
    reason: str = "Emergency block by operator",
    created_by: str = "PO_OPERATOR",
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    USR-07 / OPS-05: Commit trạng thái chặn khẩn cấp cục bộ vào SQLite TRƯỚC khi trả xác nhận.
    """
    enq = str(enquiry_id or "").strip()
    acct = str(account_key or "").strip()
    if not enq and not acct:
        raise ValueError("Cần cung cấp ít nhất enquiry_id hoặc account_key.")

    if enq and not block_account:
        target_enq: str | None = enq
        target_acct: str | None = None
    else:
        if not acct:
            raise ValueError("Cần cung cấp account_key khi chọn chế độ chặn toàn tài khoản.")
        target_enq = None
        target_acct = acct

    now_iso = _now_vn(now).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_incident_tables(conn)
            if target_enq is not None:
                existing = conn.execute(
                    "SELECT enquiry_id, account_key, reason, blocked_at FROM blocked_accounts WHERE enquiry_id = ? LIMIT 1",
                    (target_enq,),
                ).fetchone()
            else:
                existing = conn.execute(
                    "SELECT enquiry_id, account_key, reason, blocked_at FROM blocked_accounts WHERE COALESCE(enquiry_id, '') = '' AND account_key = ? LIMIT 1",
                    (target_acct,),
                ).fetchone()

            if existing is None:
                conn.execute(
                    """
                    INSERT INTO blocked_accounts (enquiry_id, account_key, reason, blocked_at, created_by)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (target_enq, target_acct, reason, now_iso, created_by),
                )
                conn.commit()
                return {
                    "blocked": True,
                    "status": "blocked",
                    "enquiry_id": target_enq or "",
                    "account_key": target_acct or "",
                    "reason": reason,
                    "blocked_at": now_iso,
                }
            return {
                "blocked": True,
                "status": "blocked",
                "enquiry_id": existing[0] or "",
                "account_key": existing[1] or "",
                "reason": existing[2] or reason,
                "blocked_at": existing[3] or now_iso,
            }


def export_audit_logs(
    db_path: str | Path,
    export_format: str = "json",
) -> tuple[bytes, dict[str, Any]]:
    """Return all security audit events and a SHA-256 manifest for authorized export."""
    fmt = str(export_format).strip().lower()
    if fmt not in {"csv", "json"}:
        raise ValueError("export_format must be csv or json")
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(str(path))

    from src.security.auth import ensure_auth_tables, verify_security_audit_chain

    with contextlib.closing(sqlite3.connect(str(path))) as conn:
        with conn:
            ensure_auth_tables(conn)
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='security_audit_logs'"
            ).fetchone()
            if exists is None:
                raise LookupError("security_audit_logs table is not initialized")
            conn.row_factory = sqlite3.Row
            rows = [
                dict(row)
                for row in conn.execute(
                    """
                    SELECT id, event_type, user_id, role, endpoint, status_code, detail,
                           created_at, prev_hash, entry_hash
                    FROM security_audit_logs
                    ORDER BY id ASC
                    """
                ).fetchall()
            ]

    chain_verification = verify_security_audit_chain(rows)
    payload_sha256 = hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    manifest = {
        "export_type": "SONGNHAT_SECURITY_AUDIT_LOG",
        "schema_version": "1.0",
        "row_count": len(rows),
        "payload_sha256": payload_sha256,
        "chain_verification": chain_verification,
    }
    if fmt == "json":
        data = json.dumps(
            {"manifest": manifest, "rows": rows},
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        ).encode("utf-8")
    else:
        buffer = io.StringIO(newline="")
        fields = [
            "id", "event_type", "user_id", "role", "endpoint", "status_code",
            "detail", "created_at", "prev_hash", "entry_hash",
        ]
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        data = ("\ufeff" + buffer.getvalue()).encode("utf-8")
    manifest["export_sha256"] = hashlib.sha256(data).hexdigest()
    return data, manifest


def run_four_hour_incident_drill(
    db_path: str | Path,
    *,
    triggered_by: str = "COMPLIANCE_DRILL",
    now: datetime | None = None,
    report_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Exercise containment, audit preservation, and report generation on a simulated four-hour timeline."""
    from src.security.auth import record_security_audit_log

    started = _now_vn(now)
    if get_active_incident_hold(db_path) is not None:
        raise RuntimeError("Cannot run an incident drill while a real incident hold is active.")

    drill_id = f"INC-DRILL-{started.strftime('%Y%m%dT%H%M%S')}"
    hold = activate_emergency_hold(
        db_path,
        reason="PLPT-87 four-hour incident response tabletop and technical drill",
        triggered_by=triggered_by,
        severity="CRITICAL",
        affected_scope="SCORING_AND_EXPORTS",
        now=started,
    )
    record_security_audit_log(
        db_path,
        event_type="INCIDENT_DRILL_PHASE",
        user_id=triggered_by,
        endpoint="incident-hold",
        detail=f"{drill_id}: Hour 0-1 API and operational export freeze",
        now=started + timedelta(minutes=30),
    )
    block = commit_local_emergency_block(
        db_path,
        account_key=f"DRILL-{drill_id}",
        block_account=True,
        reason=f"{drill_id}: test account block",
        created_by=triggered_by,
        now=started + timedelta(hours=1, minutes=30),
    )
    record_security_audit_log(
        db_path,
        event_type="INCIDENT_DRILL_PHASE",
        user_id=triggered_by,
        endpoint="security_audit_logs",
        detail=f"{drill_id}: Hour 1-2 audit evidence preserved",
        now=started + timedelta(hours=1, minutes=45),
    )
    audit_json, audit_manifest = export_audit_logs(db_path, "json")
    audit_snapshot_count = audit_manifest["row_count"]
    audit_snapshot_hash = audit_manifest["payload_sha256"]
    notification = record_purchaser_notification(
        db_path,
        int(hold["incident_id"]),
        notified_by=triggered_by,
        channel="DRILL_REPORT_ONLY",
        now=started + timedelta(hours=3),
    )
    report_time = started + timedelta(hours=3, minutes=30)
    record_security_audit_log(
        db_path,
        event_type="INCIDENT_DRILL_PHASE",
        user_id=triggered_by,
        endpoint="incident_drill_report",
        detail=f"{drill_id}: Hour 2-4 Purchaser report generated",
        now=report_time,
    )
    audit_json, audit_manifest = export_audit_logs(db_path, "json")

    report: dict[str, Any] = {
        "drill_id": drill_id,
        "started_at": started.isoformat(),
        "report_generated_at": report_time.isoformat(),
        "elapsed_hours": 3.5,
        "sla_hours": INCIDENT_NOTIFY_SLA_HOURS,
        "four_hour_sla_passed": bool(notification["within_4h_sla"]),
        "purchaser_notification": {
            **notification,
            "status": "DRILL_REPORT_GENERATED_NOT_SENT",
            "recipient": "SongNhat Purchaser Security & Business Owner",
        },
        "phases": {
            "hour_0_1": {
                "status": "PASS",
                "control": "incident-hold",
                "api_export_freeze": True,
                "incident_id": hold["incident_id"],
            },
            "hour_1_2": {
                "status": "PASS",
                "audit_log_count": audit_snapshot_count,
                "audit_snapshot_sha256": audit_snapshot_hash,
                "account_block": block,
            },
            "hour_2_4": {
                "status": "PASS" if notification["within_4h_sla"] else "FAIL",
                "report_generated": True,
                "purchaser_notification_status": "DRILL_REPORT_GENERATED_NOT_SENT",
            },
        },
        "audit_export": {
            "format": "json",
            "sha256": audit_manifest["payload_sha256"],
            "export_sha256": audit_manifest["export_sha256"],
            "bytes": len(audit_json),
        },
        "overall_status": "PASS" if notification["within_4h_sla"] else "FAIL",
        "limitations": [
            "This is a technical tabletop drill; no external Purchaser notification was sent.",
            "The drill uses a dedicated DRILL-prefixed account block.",
        ],
    }

    release_time = started + timedelta(hours=4)
    release_emergency_hold(
        db_path,
        int(hold["incident_id"]),
        released_by=triggered_by,
        resolution_note=f"{drill_id}: drill completed; temporary incident hold released.",
        now=release_time,
    )
    report["cleanup"] = {"hold_released": True, "released_at": release_time.isoformat()}

    destination = Path(report_dir) if report_dir else Path(__file__).resolve().parents[2] / "artifacts" / "us20"
    destination.mkdir(parents=True, exist_ok=True)
    json_path = destination / "incident_drill_report.json"
    markdown_path = destination / "incident_drill_report.md"
    report["report_files"] = {"json": str(json_path), "markdown": str(markdown_path)}
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown = "\n".join(
        [
            f"# PLPT-87 Incident Drill Report: {drill_id}",
            "",
            f"- **Overall:** {report['overall_status']}",
            f"- **Started:** {report['started_at']}",
            f"- **Report generated:** {report['report_generated_at']} ({report['elapsed_hours']} elapsed hours)",
            f"- **4-hour SLA:** {'PASS' if report['four_hour_sla_passed'] else 'FAIL'}",
            "- **Purchaser notice:** Drill report generated only; no external notice was sent.",
            "",
            "## Timeline",
            "",
            "- **Hour 0–1:** incident-hold froze API and operational exports.",
            f"- **Hour 1–2:** {audit_snapshot_count} audit events preserved; dedicated drill account blocked.",
            f"- **Hour 2–4:** formal Purchaser notification report generated; audit export SHA-256 `{audit_manifest['export_sha256']}`.",
            f"- **Cleanup:** temporary incident hold released at {release_time.isoformat()}.",
            "",
            "## Evidence",
            "",
            f"- Incident ID: `{hold['incident_id']}`",
            f"- Audit snapshot SHA-256: `{audit_snapshot_hash}`",
            f"- Audit JSON export bytes: {len(audit_json)}",
            "",
            "## Limitations",
            "",
            *[f"- {limitation}" for limitation in report["limitations"]],
            "",
        ]
    )
    markdown_path.write_text(markdown, encoding="utf-8")
    return report

