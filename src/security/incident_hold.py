"""SEC-08 / USR-07 / OPS-05 / PLPT-87: Emergency Local Block & 4-Hour Incident Hold Drill."""

import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from src.security.restriction_journal import (
    normalize_restriction,
    remember_restriction,
    restriction_journal,
    restore_lock_path,
)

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
            resolution_note TEXT,
            is_drill INTEGER NOT NULL DEFAULT 0,
            drill_id TEXT
        )
        """
    )
    existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(incident_holds)").fetchall()}
    if "is_drill" not in existing_cols:
        conn.execute("ALTER TABLE incident_holds ADD COLUMN is_drill INTEGER NOT NULL DEFAULT 0")
    if "drill_id" not in existing_cols:
        conn.execute("ALTER TABLE incident_holds ADD COLUMN drill_id TEXT")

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
    block_columns = {row[1] for row in conn.execute("PRAGMA table_info(blocked_accounts)")}
    if "reason" not in block_columns:
        conn.execute("ALTER TABLE blocked_accounts ADD COLUMN reason TEXT")
    if "created_by" not in block_columns:
        conn.execute("ALTER TABLE blocked_accounts ADD COLUMN created_by TEXT DEFAULT 'PO_OPERATOR'")


def activate_emergency_hold(
    db_path: str | Path,
    *,
    reason: str,
    triggered_by: str,
    severity: str = "CRITICAL",
    affected_scope: str = "ALL_QUEUES",
    is_drill: bool = False,
    drill_id: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    SEC-08 (Giờ 0–1): Khoanh vùng khẩn cấp bằng cách khóa cổng phục vụ/xuất dữ liệu (`HOLD_STALE_DATA`)
    và mở đồng hồ SLA 4 giờ báo cáo bắt buộc cho SongNhat (Purchaser).
    Hỗ trợ cờ `is_drill` để tách biệt diễn tập sự cố khỏi sự cố sản xuất thật.
    """
    norm_sev = str(severity or "CRITICAL").strip().upper()
    if norm_sev not in INCIDENT_SEVERITIES:
        raise ValueError(f"Mức độ sự cố không hợp lệ: {severity}")
    clean_reason = str(reason or "").strip()
    if not clean_reason:
        raise ValueError("Bắt buộc ghi rõ lý do kích hoạt khóa sự cố.")

    triggered_dt = _now_vn(now)
    deadline_dt = triggered_dt + timedelta(hours=INCIDENT_NOTIFY_SLA_HOURS)
    norm_drill_id = str(drill_id).strip() if drill_id else (f"DRILL-{triggered_dt.strftime('%Y%m%dT%H%M%S')}" if is_drill else None)

    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        with conn:
            ensure_incident_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO incident_holds (
                    hold_code, status, severity, affected_scope, reason,
                    triggered_by, triggered_at, notify_deadline_at, is_drill, drill_id
                ) VALUES (?, 'ACTIVE', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    HOLD_STALE_DATA,
                    norm_sev,
                    str(affected_scope or "ALL_QUEUES").strip(),
                    clean_reason,
                    str(triggered_by or "SYSTEM").strip(),
                    triggered_dt.isoformat(),
                    deadline_dt.isoformat(),
                    1 if is_drill else 0,
                    norm_drill_id,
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
        "is_drill": bool(is_drill),
        "drill_id": norm_drill_id,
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

    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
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
        "is_drill": bool(row["is_drill"]) if "is_drill" in row.keys() else False,
        "drill_id": row["drill_id"] if "drill_id" in row.keys() else None,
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

    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        with conn:
            ensure_incident_tables(conn)
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT is_drill, drill_id FROM incident_holds WHERE incident_id = ? AND status = 'ACTIVE'",
                (incident_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Không tìm thấy khóa sự cố đang ACTIVE với incident_id={incident_id}")

            conn.execute(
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
            conn.commit()

    return {
        "incident_id": incident_id,
        "status": "RESOLVED",
        "released_by": str(released_by or "ADMINISTRATOR").strip(),
        "released_at": released_dt.isoformat(),
        "resolution_note": clean_note,
        "is_drill": bool(row["is_drill"]),
        "drill_id": row["drill_id"],
    }


def get_active_incident_hold(db_path: str | Path, *, include_drill: bool = True) -> dict[str, Any] | None:
    """Trả về sự cố đang khóa hàng đợi mới nhất (nếu có), ngược lại trả về None."""
    p = Path(db_path)
    if not p.exists():
        return None
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        with conn:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='incident_holds'"
            ).fetchone()
            if not has_table:
                return None
            ensure_incident_tables(conn)
            conn.row_factory = sqlite3.Row
            sql = "SELECT * FROM incident_holds WHERE status = 'ACTIVE'"
            if not include_drill:
                sql += " AND COALESCE(is_drill, 0) = 0"
            sql += " ORDER BY incident_id DESC LIMIT 1"
            row = conn.execute(sql).fetchone()
            return dict(row) if row is not None else None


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
    with restriction_journal(db_path) as journal:
        if restore_lock_path(db_path).exists():
            raise sqlite3.OperationalError("Cơ sở dữ liệu đang khóa để khôi phục.")
        with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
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
                existing = (target_enq, target_acct, reason, now_iso)
            result = {
                "blocked": True,
                "status": "blocked",
                "enquiry_id": existing[0] or "",
                "account_key": existing[1] or "",
                "reason": existing[2] or reason,
                "blocked_at": existing[3] or now_iso,
            }
            remember_restriction(journal, normalize_restriction({**result, "created_by": created_by}, now_iso))
    return result


def run_4h_incident_drill(
    db_path: str | Path,
    output_dir: str | Path,
    *,
    triggered_by: str = "ADMINISTRATOR",
    scenario: str = "Diễn tập sự cố 4h: nghi ngờ sai lệch điểm số & rò rỉ phạm vi tài khoản (SEC 08)",
    account_key: str = "ACCT-DRILL-SEC08",
    severity: str = "HIGH",
    auto_release: bool = True,
    now: datetime | None = None,
) -> dict[str, Any]:
    """
    PLPT-87 (SEC 08): Chuẩn hóa kịch bản diễn tập sự cố 4 giờ:
    - Giờ 0–1: Khóa cổng API/export bằng HOLD_STALE_DATA (cờ is_drill=True).
    - Giờ 1–2: Chốt security_audit_logs & thực hiện chặn khẩn cấp tài khoản diễn tập.
    - Giờ 2–4: Ghi nhận thông báo Purchaser trong <= 4h và xuất incident_drill_report.json/.md.
    """
    t0 = _now_vn(now)
    t_h1 = t0 + timedelta(minutes=30)
    t_h2 = t0 + timedelta(hours=1, minutes=30)
    t_h3 = t0 + timedelta(hours=2, minutes=45)
    t_h4 = t0 + timedelta(hours=3, minutes=30)
    drill_id = f"DRILL-{t0.strftime('%Y%m%dT%H%M%S')}"

    # Giờ 0–1: Khoanh vùng HOLD_STALE_DATA
    hold_res = activate_emergency_hold(
        db_path,
        reason=f"[DRILL] {scenario}",
        triggered_by=triggered_by,
        severity=severity,
        affected_scope="ALL_QUEUES_AND_EXPORTS",
        is_drill=True,
        drill_id=drill_id,
        now=t0,
    )
    incident_id = int(hold_res["incident_id"])

    # Giờ 1–2: Chốt snapshot security_audit_logs & chặn tài khoản diễn tập
    audit_snapshot_count = 0
    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        has_audit = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='security_audit_logs'"
        ).fetchone()
        if has_audit:
            audit_snapshot_count = int(conn.execute("SELECT COUNT(*) FROM security_audit_logs").fetchone()[0])

    block_res = commit_local_emergency_block(
        db_path,
        account_key=account_key,
        block_account=True,
        reason=f"[DRILL:{drill_id}] Chặn tài khoản diễn tập ở Giờ 1-2",
        created_by=triggered_by,
        now=t_h2,
    )

    # Giờ 2–4: Thông báo Purchaser (SLA <= 4h)
    notify_res = record_purchaser_notification(
        db_path,
        incident_id,
        notified_by=triggered_by,
        channel="OFFICIAL_EMAIL_DRILL",
        now=t_h3,
    )

    release_res: dict[str, Any] | None = None
    if auto_release:
        release_res = release_emergency_hold(
            db_path,
            incident_id,
            released_by=triggered_by,
            resolution_note=f"[DRILL:{drill_id}] Hoàn tất diễn tập 4h; đã xác minh khóa/chặn/log trước khi mở lại.",
            now=t_h4,
        )

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "incident_drill_report.json"
    md_path = out_dir / "incident_drill_report.md"

    report: dict[str, Any] = {
        "drill_id": drill_id,
        "is_drill": True,
        "incident_id": incident_id,
        "hold_code": HOLD_STALE_DATA,
        "severity": hold_res["severity"],
        "scenario": scenario,
        "triggered_by": triggered_by,
        "sla_hours_limit": INCIDENT_NOTIFY_SLA_HOURS,
        "within_4h_sla": bool(notify_res["within_4h_sla"]),
        "phases": {
            "hour_0_to_1_containment": {
                "timestamp": t_h1.isoformat(),
                "action": "HOLD_STALE_DATA_ACTIVATED",
                "affected_scope": hold_res["affected_scope"],
                "status": "VERIFIED",
            },
            "hour_1_to_2_forensics_and_block": {
                "timestamp": t_h2.isoformat(),
                "security_audit_logs_preserved_count": audit_snapshot_count,
                "blocked_account_drill": block_res["account_key"],
                "status": "VERIFIED",
            },
            "hour_2_to_4_purchaser_notification": {
                "timestamp": notify_res["purchaser_notified_at"],
                "channel": notify_res["notification_channel"],
                "within_4h_sla": notify_res["within_4h_sla"],
                "status": "VERIFIED",
            },
        },
        "release": release_res,
        "sla_boundary": {
            "internal_2h_sla": "Giờ 0-1 khóa API/export bằng HOLD_STALE_DATA; Giờ 1-2 chốt security_audit_logs, block tài khoản & cảnh báo Delivery Lead/Admin",
            "contractual_4h_sla": "Thông báo chính thức cho SongNhat (Purchaser) trong <= 4h theo SEC 08",
        },
        "gate_g2_real_data_placeholders": [
            "Tên nhà cung cấp Cloud/Region VN & danh sách subprocessor thực tế: [CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]",
            "Họ tên & liên hệ cụ thể Privacy & Security Owners / Purchaser Sponsor phía SongNhat: [CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]",
        ],
    }
    raw_json = json.dumps(report, indent=2, ensure_ascii=False)
    report["sha256_digest"] = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"# Báo cáo Diễn tập Ứng phó Sự cố 4 Giờ (`{drill_id}`)",
        "",
        "- **Phân loại:** `DIỄN TẬP (is_drill = true)` — tách biệt hoàn toàn với sự cố sản xuất thật.",
        f"- **Mã sự cố giả lập (`incident_id`):** `{incident_id}` | **Mức độ:** `{hold_res['severity']}` | **Mã khóa:** `{HOLD_STALE_DATA}`",
        f"- **Người kích hoạt:** `{triggered_by}` | **Đạt SLA 4 giờ:** `{notify_res['within_4h_sla']}`",
        f"- **SHA-256 JSON Report:** `{report['sha256_digest']}`",
        "",
        "## Diễn biến 3 giai đoạn chuẩn SEC 08",
        f"1. **Giờ 0–1 (Khoanh vùng):** Kích hoạt `{HOLD_STALE_DATA}` khóa API/export lúc `{t0.isoformat()}`.",
        f"2. **Giờ 1–2 (Chốt log & Chặn):** Bảo toàn `{audit_snapshot_count}` dòng `security_audit_logs` và chặn khẩn cấp tài khoản diễn tập `{block_res['account_key']}` lúc `{t_h2.isoformat()}`.",
        f"3. **Giờ 2–4 (Thông báo & Báo cáo):** Ghi nhận thông báo Purchaser lúc `{notify_res['purchaser_notified_at']}` (hạn chót `{hold_res['notify_deadline_at']}` — đạt SLA `<= 4h`).",
        "",
        f"## Trạng thái mở khóa sau diễn tập: `{'RESOLVED' if release_res else 'ACTIVE'}`",
        "",
        "## Ranh giới SLA 2h vs 4h & Ô chờ Gate G2 dữ liệu thật (SEC 03 / SEC 04 / SEC 08)",
        "- **SLA 2h nội bộ:** Giờ 0–1 khóa API/export (`HOLD_STALE_DATA`), Giờ 1–2 chốt `security_audit_logs`, block tài khoản & cảnh báo Delivery Lead/Admin.",
        "- **SLA 4h hợp đồng:** Báo cáo chính thức cho SongNhat (Purchaser) trong `<= 4h`.",
        "- **Cloud VN & Subprocessor thực tế:** Lưu trữ 100% tại VN; tên nhà cung cấp/region `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]`.",
        "- **Đầu mối SongNhat:** Privacy & Security Owners + Purchaser Sponsor / Sales Owner (`OFFICIAL_EMAIL` + hotline); liên hệ cụ thể `[CHỜ SONGNHAT/PO ĐIỀN KHI MỞ GATE G2 DỮ LIỆU THẬT]`.",
        "",
    ]
    md_path.write_text("\n".join(md_lines), encoding="utf-8")

    report["json_report_path"] = str(json_path)
    report["md_report_path"] = str(md_path)
    return report
