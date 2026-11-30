"""PLPT-57 & PLPT-68: Pilot Assignment, Effort Telemetry & 20-Business-Day Summary."""

import contextlib
from datetime import date, datetime, timedelta, timezone
import hashlib
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

from src.config.vn_holidays import is_vn_business_day

VN_TZ = timezone(timedelta(hours=7))
MIN_PILOT_BUSINESS_DAYS = 20
TARGET_EFFORT_REDUCTION_PCT = 20.0
DEFAULT_BASELINE_TRIAGE_MINUTES = 6.0


def _open_pilot_db(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=5.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def _assignment_key(
    account_key: str | None = None,
    project_ref_code: str | None = None,
) -> tuple[str, str]:
    acct = str(account_key or "").strip().upper()
    proj = str(project_ref_code or "").strip().upper()
    if proj:
        return ("PROJECT", proj)
    if acct:
        return ("ACCOUNT", acct)
    raise ValueError("Cần cung cấp account_key hoặc project_ref_code khi phân bổ thí điểm.")


def assign_account_treatment(
    account_key: str,
    *,
    salt: str = "songnhat-pilot-v1",
    control_ratio: float = 0.5,
    project_ref_code: str | None = None,
) -> str:
    """
    RFP Mục 10 & WP 05: Phân bổ nhóm thí điểm ở cấp độ tài khoản (`account_key`)
    hoặc mã dự án (`project_ref_code`) bằng hàm băm tất định.
    """
    scope_type, scope_val = _assignment_key(
        account_key=account_key,
        project_ref_code=project_ref_code,
    )
    if not (0.0 <= control_ratio <= 1.0):
        raise ValueError("control_ratio phải nằm trong [0.0, 1.0].")

    digest = hashlib.sha256(f"{salt}:{scope_type}:{scope_val}".encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) / 0xFFFFFFFF
    return "RULES_CONTROL" if bucket < control_ratio else "SUPERVISED_TREATMENT"


def assign_cohort_by_account(
    enquiries_df: pd.DataFrame,
    *,
    salt: str = "songnhat-pilot-v1",
    control_ratio: float = 0.5,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Gắn nhãn `treatment_arm` nhất quán theo `account_key` (hoặc `project_ref_code`) và xác minh không xung đột."""
    out = enquiries_df.copy()
    if out.empty:
        out["treatment_arm"] = pd.Series(dtype=str)
        return out, {
            "total_rows": 0,
            "unique_accounts": 0,
            "conflicting_accounts": 0,
            "account_assignment_conflict_count": 0,
            "arm_counts": {},
        }

    has_proj = "project_ref_code" in out.columns

    def _row_arm(row: pd.Series) -> str:
        proj = (
            str(row["project_ref_code"])
            if has_proj and pd.notna(row["project_ref_code"])
            else None
        )
        acct = (
            str(row["account_key"])
            if "account_key" in out.columns and pd.notna(row["account_key"])
            else ""
        )
        return assign_account_treatment(
            acct or (proj or ""),
            salt=salt,
            control_ratio=control_ratio,
            project_ref_code=proj if proj else None,
        )

    out["treatment_arm"] = out.apply(_row_arm, axis=1)

    group_col = (
        "project_ref_code"
        if has_proj and out["project_ref_code"].notna().any()
        else "account_key"
    )
    per_group_arms = out.groupby(group_col)["treatment_arm"].nunique()
    conflicting = int((per_group_arms > 1).sum())
    arm_counts = {
        str(k): int(v) for k, v in out["treatment_arm"].value_counts().to_dict().items()
    }

    return out, {
        "total_rows": int(len(out)),
        "unique_accounts": int(out[group_col].nunique()),
        "conflicting_accounts": conflicting,
        "account_assignment_conflict_count": conflicting,
        "arm_counts": arm_counts,
    }


def ensure_pilot_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pilot_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_scope TEXT NOT NULL DEFAULT 'ACCOUNT',
            assignment_key TEXT NOT NULL UNIQUE,
            account_key TEXT,
            project_ref_code TEXT,
            treatment_arm TEXT NOT NULL,
            assigned_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pilot_effort_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            business_date TEXT NOT NULL,
            staff_id TEXT NOT NULL,
            treatment_arm TEXT NOT NULL DEFAULT 'RULES_CONTROL',
            enquiries_reviewed INTEGER NOT NULL,
            queue_prep_minutes REAL NOT NULL,
            triage_minutes REAL NOT NULL,
            triage_duration_seconds REAL NOT NULL DEFAULT 0.0,
            stewardship_resolution_minutes REAL NOT NULL DEFAULT 0.0,
            batch_failure_recovery_minutes REAL NOT NULL DEFAULT 0.0,
            due_total INTEGER NOT NULL DEFAULT 0,
            due_on_time INTEGER NOT NULL DEFAULT 0,
            override_count INTEGER NOT NULL DEFAULT 0,
            logged_at TEXT NOT NULL
        )
        """
    )
    existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(pilot_effort_logs)").fetchall()}
    if "triage_duration_seconds" not in existing_cols:
        conn.execute("ALTER TABLE pilot_effort_logs ADD COLUMN triage_duration_seconds REAL NOT NULL DEFAULT 0.0")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pilot_assignments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_key TEXT UNIQUE NOT NULL,
            account_key TEXT,
            project_ref_code TEXT,
            treatment_arm TEXT NOT NULL,
            assigned_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS exposure_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            account_key TEXT,
            staff_id TEXT NOT NULL,
            treatment_arm TEXT NOT NULL DEFAULT 'RULES_CONTROL',
            scoring_mode TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            model_rank INTEGER,
            exposed_at TEXT NOT NULL
        )
        """
    )


def log_pilot_effort_session(
    db_path: str | Path,
    *,
    business_date: str | date,
    staff_id: str,
    enquiries_reviewed: int,
    queue_prep_minutes: float = 0.0,
    triage_minutes: float | None = None,
    triage_duration_seconds: float | None = None,
    due_total: int = 0,
    due_on_time: int = 0,
    override_count: int = 0,
    treatment_arm: str = "RULES_CONTROL",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Ghi nhận nhật ký công sức chuẩn bị hàng đợi & phân loại hàng ngày trong đợt thí điểm 20 ngày làm việc."""
    b_date = business_date if isinstance(business_date, date) else date.fromisoformat(str(business_date)[:10])
    eff_seconds = float(triage_duration_seconds) if triage_duration_seconds is not None else float((triage_minutes or 0.0) * 60.0)
    eff_triage_min = float(triage_minutes) if triage_minutes is not None else round(eff_seconds / 60.0, 4)
    eff_steward_min = 0.0
    eff_recovery_min = 0.0
    if enquiries_reviewed < 0 or queue_prep_minutes < 0 or eff_triage_min < 0 or eff_seconds < 0:
        raise ValueError("Số lượng hồ sơ và thời gian xử lý phải >= 0.")
    if due_on_time > due_total:
        raise ValueError("due_on_time không được lớn hơn due_total.")

    logged_at = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(_open_pilot_db(db_path)) as conn:
        with conn:
            ensure_pilot_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO pilot_effort_logs (
                    business_date, staff_id, treatment_arm, enquiries_reviewed,
                    queue_prep_minutes, triage_minutes, due_total, due_on_time,
                    override_count, triage_duration_seconds, logged_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    b_date.isoformat(),
                    str(staff_id or "sales_staff").strip(),
                    str(treatment_arm or "RULES_CONTROL").strip().upper(),
                    int(enquiries_reviewed),
                    float(queue_prep_minutes),
                    float(eff_triage_min),
                    int(due_total),
                    int(due_on_time),
                    int(override_count),
                    float(eff_seconds),
                    logged_at,
                ),
            )
            row_id = int(cur.lastrowid)

    total_effort_min = round(
        float(queue_prep_minutes) + eff_triage_min + eff_steward_min + eff_recovery_min,
        2,
    )
    return {
        "id": row_id,
        "business_date": b_date.isoformat(),
        "is_vn_business_day": is_vn_business_day(b_date),
        "staff_id": str(staff_id or "sales_staff").strip(),
        "enquiries_reviewed": int(enquiries_reviewed),
        "triage_duration_seconds": round(eff_seconds, 2),
        "total_effort_minutes": round(float(queue_prep_minutes + eff_triage_min), 2),
        "logged_at": logged_at,
    }


def summarize_pilot_20bd(
    db_path: str | Path,
    *,
    baseline_minutes_per_lead: float = DEFAULT_BASELINE_TRIAGE_MINUTES,
    baseline_on_time_rate: float | None = None,
) -> dict[str, Any]:
    """
    RFP Mục 8 & Spec 10: Tổng hợp giai đoạn thí điểm >= 20 ngày làm việc VN,
    đối chiếu mục tiêu giảm >= 20% công sức và tỷ lệ đúng hạn SLA.
    """
    with contextlib.closing(_open_pilot_db(db_path)) as conn:
        with conn:
            ensure_pilot_tables(conn)
            df = pd.read_sql_query("SELECT * FROM pilot_effort_logs", conn)
            assign_rows = conn.execute("SELECT treatment_arm, COUNT(*) FROM pilot_assignments GROUP BY treatment_arm").fetchall()
            exposure_count = int(conn.execute("SELECT COUNT(*) FROM exposure_logs").fetchone()[0])

    if df.empty:
        return {
            "observed_business_days": 0,
            "business_days_elapsed": 0,
            "min_business_days_required": MIN_PILOT_BUSINESS_DAYS,
            "min_20bd_met": False,
            "total_enquiries_reviewed": 0,
            "avg_minutes_per_lead": None,
            "pilot_minutes_per_enquiry": None,
            "baseline_minutes_per_lead": baseline_minutes_per_lead,
            "baseline_minutes_per_enquiry": baseline_minutes_per_lead,
            "effort_reduction_pct": None,
            "effort_target_20pct_met": False,
            "due_on_time_rate": None,
            "on_time_sla_rate_pct": None,
            "due_date_non_inferior": None,
            "total_overrides": 0,
            "pilot_assignments_count": sum(int(r[1]) for r in assign_rows),
            "treatment_arm_counts": {str(r[0]): int(r[1]) for r in assign_rows},
            "exposure_logs_count": exposure_count,
        }

    unique_dates = [
        date.fromisoformat(str(d)[:10]) for d in df["business_date"].dropna().unique()
    ]
    observed_bd = sum(1 for d in unique_dates if is_vn_business_day(d))

    total_enq = int(df["enquiries_reviewed"].sum())
    extra_cols = [
        c
        for c in ("stewardship_resolution_minutes", "batch_failure_recovery_minutes")
        if c in df.columns
    ]
    extra_sum = float(df[extra_cols].fillna(0.0).sum().sum()) if extra_cols else 0.0
    total_effort = float((df["queue_prep_minutes"] + df["triage_minutes"]).sum()) + extra_sum
    avg_min = round(total_effort / total_enq, 3) if total_enq > 0 else None

    if avg_min is not None and baseline_minutes_per_lead > 0:
        reduction_pct = round(
            (baseline_minutes_per_lead - avg_min) / baseline_minutes_per_lead * 100.0,
            2,
        )
    else:
        reduction_pct = None

    total_due = int(df["due_total"].sum())
    total_on_time = int(df["due_on_time"].sum())
    on_time_rate = round(total_on_time / total_due, 4) if total_due > 0 else None
    on_time_sla_rate_pct = round(on_time_rate * 100.0, 2) if on_time_rate is not None else None

    if baseline_on_time_rate is None or on_time_rate is None:
        due_non_inferior = None
    else:
        due_non_inferior = on_time_rate >= baseline_on_time_rate

    return {
        "observed_business_days": observed_bd,
        "business_days_elapsed": observed_bd,
        "min_business_days_required": MIN_PILOT_BUSINESS_DAYS,
        "min_20bd_met": observed_bd >= MIN_PILOT_BUSINESS_DAYS,
        "total_enquiries_reviewed": total_enq,
        "avg_minutes_per_lead": avg_min,
        "pilot_minutes_per_enquiry": avg_min,
        "baseline_minutes_per_lead": baseline_minutes_per_lead,
        "baseline_minutes_per_enquiry": baseline_minutes_per_lead,
        "effort_reduction_pct": reduction_pct,
        "effort_target_20pct_met": (reduction_pct is not None)
        and (reduction_pct >= TARGET_EFFORT_REDUCTION_PCT),
        "due_on_time_rate": on_time_rate,
        "on_time_sla_rate_pct": on_time_sla_rate_pct,
        "due_date_non_inferior": due_non_inferior,
        "total_overrides": int(df["override_count"].sum()),
        "pilot_assignments_count": sum(int(r[1]) for r in assign_rows),
        "treatment_arm_counts": {str(r[0]): int(r[1]) for r in assign_rows},
        "exposure_logs_count": exposure_count,
    }



def assign_or_get_pilot_treatment(
    db_path: str | Path,
    *,
    account_key: str | None = None,
    project_ref_code: str | None = None,
    salt: str = "songnhat-pilot-v1",
    control_ratio: float = 0.5,
    now: datetime | None = None,
) -> dict[str, Any]:
    """PLPT-68: Phân bổ nhất quán theo project_ref_code / account_key và lưu vào pilot_assignments."""
    proj = str(project_ref_code or "").strip().upper()
    acct = str(account_key or "").strip().upper()
    if not proj and not acct:
        raise ValueError("Cần cung cấp account_key hoặc project_ref_code để phân bổ pilot.")
    assignment_key = f"PROJ:{proj}" if proj else f"ACCT:{acct}"
    arm = assign_account_treatment(assignment_key, salt=salt, control_ratio=control_ratio)
    assigned_at = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()

    scope = "PROJECT" if proj else "ACCOUNT"
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_pilot_tables(conn)
            existing = conn.execute(
                "SELECT treatment_arm, assigned_at FROM pilot_assignments WHERE assignment_key = ? LIMIT 1",
                (assignment_key,),
            ).fetchone()
            if existing is not None:
                return {
                    "assignment_key": assignment_key,
                    "account_key": acct or None,
                    "project_ref_code": proj or None,
                    "treatment_arm": str(existing[0]),
                    "assigned_at": str(existing[1]),
                }
            conn.execute(
                """
                INSERT INTO pilot_assignments (assignment_scope, assignment_key, account_key, project_ref_code, treatment_arm, assigned_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (scope, assignment_key, acct or None, proj or None, arm, assigned_at),
            )
            conn.commit()
    return {
        "assignment_key": assignment_key,
        "account_key": acct or None,
        "project_ref_code": proj or None,
        "treatment_arm": arm,
        "assigned_at": assigned_at,
    }


def record_exposure_log(
    db_path: str | Path,
    *,
    enquiry_id: str,
    account_key: str = "",
    staff_id: str = "sales_staff",
    treatment_arm: str = "RULES_CONTROL",
    scoring_mode: str = "RULES_BASELINE",
    model_rank: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """PLPT-68 / PLPT-69: Ghi nhận exposure_logs tách biệt hoàn toàn khỏi outcome_events."""
    exposed_at = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_pilot_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO exposure_logs (
                    enquiry_id, account_key, staff_id, treatment_arm, scoring_mode, model_rank, exposed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(enquiry_id),
                    str(account_key or ""),
                    str(staff_id or "sales_staff"),
                    str(treatment_arm or "RULES_CONTROL").upper(),
                    str(scoring_mode or "RULES_BASELINE"),
                    int(model_rank) if model_rank is not None else None,
                    exposed_at,
                ),
            )
            row_id = int(cur.lastrowid)
            conn.commit()
    return {"id": row_id, "enquiry_id": enquiry_id, "exposed_at": exposed_at}
