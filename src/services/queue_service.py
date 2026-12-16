"""PLPT-24 & PLPT-25: Shared Queue, Capacity K, 10% Fractional-Carry Exploration, Daily Snapshot, Overdue 2BD & Telemetry Service."""

import contextlib
import csv
from datetime import date, datetime
import json
import logging
import math
import os
from pathlib import Path
import random
import re
import sqlite3
import threading
from typing import Any
import unicodedata

from src.config.vn_holidays import count_vn_business_days, is_vn_business_day
from src.models.serving_router import (
    FALLBACK_SERVING_MODE as FALLBACK_MODE,
    PREDICTIVE_SERVING_MODE,
    get_active_scoring_mode,
    resolve_serving_route,
    route_queue_scoring,
)
from src.security.auth import filter_records_by_auth_scope
from src.security.contact_restrictions import (
    STALE_HOLD_HOURS,
    VN_TZ,
    get_current_contact_restrictions,
    read_contact_restrictions,
    read_source_freshness,
    remove_contact_restricted,
)
from src.security.incident_hold import get_active_incident_hold
from src.security.rbac import has_permission
from src.rules.rules_engine import (
    RULE_VERSION,
    RULES_LABEL,
    _parse_date,
    _parse_datetime,
    build_queue,
)

logger = logging.getLogger(__name__)

STALE_STATUS = "HOLD_STALE_DATA"
CANONICAL_PRODUCT_FAMILIES = ("Motor_DongCo", "Drive_BienTan", "Transmission_HopSo")

ALLOWED_OVERRIDE_REASON_CODES = {
    "CUSTOMER_URGENT_CALLBACK",
    "EXISTING_PROJECT_DEPENDENCY",
    "TECHNICAL_SPEC_CLARIFICATION",
    "OTHER_VERIFIED",
}

ALLOWED_REVIEW_DECISION_TYPES = {
    "ACCEPT_PRIORITY",
    "OVERRIDE_PRIORITY",
    "CONTACT_ATTEMPT",
    "QUALIFICATION_NOTE",
    "LOCAL_CLOSE",
}

CAUSAL_DISCLAIMER = (
    "Contributing factors reflect historical qualification associations at t0, "
    "not causal proof that contacting a lead will result in a sale."
)


def get_daily_capacity_k() -> int:
    raw = os.getenv("DAILY_CAPACITY_K", "25").strip()
    try:
        val = int(raw)
        return val if val > 0 else 25
    except ValueError:
        return 25


def get_db_path() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    return Path(os.getenv("DATABASE_PATH", str(project_root / "data" / "songnhat.db")))


def get_quarantine_dir() -> Path:
    project_root = Path(__file__).resolve().parents[2]
    return Path(os.getenv("QUARANTINE_DIR", str(project_root / "data" / "quarantine")))


def strip_vietnamese_diacritics(text: str) -> str:
    if not text:
        return ""
    s = str(text).replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", s)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()



_DB_WRITE_LOCK = threading.Lock()
_WAL_INITIALIZED_DBS: set[str] = set()

_SNAPSHOT_RANK_CACHE: dict[tuple[str, int, int, str, int, str, int, str, str], list[dict[str, Any]]] = {}


def _get_wal_mtime_ns(db_file: Path) -> int:
    wal_file = Path(f"{db_file}-wal")
    try:
        return int(wal_file.stat().st_mtime_ns)
    except (FileNotFoundError, OSError):
        return 0


def _get_latest_drift_fallback_triggered(db_path: Path) -> bool:
    if not db_path.exists():
        return False
    try:
        with contextlib.closing(_connect_sqlite(db_path)) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='daily_drift_snapshots'"
            ).fetchone()
            if not has_tbl:
                return False
            row = conn.execute(
                "SELECT recommended_fallback_to_rules FROM daily_drift_snapshots ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return bool(row and row[0])
    except sqlite3.Error:
        return False


def _load_latest_model_scores(db_path: Path, model_version: str | None) -> dict[str, float]:
    """Đọc điểm mô hình mới nhất mỗi enquiry_id cho đúng model_version từ shadow_score_logs (1 query)."""
    if not db_path.exists() or not model_version or not str(model_version).strip():
        return {}
    ver = str(model_version).strip()
    try:
        with contextlib.closing(_connect_sqlite(db_path)) as conn:
            rows = conn.execute(
                """
                SELECT enquiry_id, shadow_score
                FROM shadow_score_logs
                WHERE id IN (
                    SELECT MAX(id)
                    FROM shadow_score_logs
                    WHERE model_version = ?
                    GROUP BY enquiry_id
                )
                """,
                (ver,),
            ).fetchall()
    except sqlite3.Error:
        return {}

    scores: dict[str, float] = {}
    for enq_id, raw_score in rows:
        if enq_id is None or raw_score is None:
            continue
        try:
            val = float(raw_score)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val):
            scores[str(enq_id).strip()] = val
    return scores


def resolve_workspace_serving_route(
    db_path: Path,
    *,
    incident_hold_active: bool = False,
):
    """Định tuyến phục vụ kèm kiểm tra trạng thái batch FAILED_PARTIAL và drift fallback từ DB."""
    project_root = Path(__file__).resolve().parents[2]
    gate_g1_path = Path(
        os.getenv(
            "GATE_G1_REPORT_PATH",
            str(project_root / "artifacts" / "gate_g1" / "gate_g1_benchmark_report.json"),
        )
    )
    manifest_path = Path(
        os.getenv(
            "MODEL_MANIFEST_PATH",
            str(project_root / "artifacts" / "models" / "plpt-logreg-v1.0.0" / "manifest.json"),
        )
    )
    drift_fallback = _get_latest_drift_fallback_triggered(db_path)

    return resolve_serving_route(
        gate_g1_report=gate_g1_path if gate_g1_path.exists() else None,
        manifest=manifest_path if manifest_path.exists() else None,
        incident_hold_active=incident_hold_active,
        drift_fallback_triggered=drift_fallback,
        db_path=db_path,
    )


def _build_pagination(page: int, limit: int, total: int) -> tuple[int, dict[str, int]]:
    total_pages = math.ceil(total / limit) if total > 0 else 0
    return total_pages, {
        "page": page,
        "limit": limit,
        "total": total,
        "total_pages": total_pages,
    }


def _connect_sqlite(db_path: str | Path) -> sqlite3.Connection:
    """PLPT-67: Kết nối SQLite bật WAL mode, busy_timeout=30000 & synchronous=NORMAL để tối ưu đọc/ghi đồng thời."""
    resolved = str(Path(db_path).resolve())
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    try:
        conn.execute("PRAGMA busy_timeout = 30000;")
        if resolved not in _WAL_INITIALIZED_DBS:
            with _DB_WRITE_LOCK:
                if resolved not in _WAL_INITIALIZED_DBS:
                    conn.execute("PRAGMA journal_mode=WAL;")
                    conn.execute("PRAGMA synchronous=NORMAL;")
                    _WAL_INITIALIZED_DBS.add(resolved)
    except sqlite3.Error:
        pass
    return conn


def ensure_performance_indexes(conn: sqlite3.Connection) -> None:
    """PLPT-67: Tạo index cho các bảng truy vấn chính của Workspace."""
    index_stmts = [
        "CREATE INDEX IF NOT EXISTS idx_clean_enquiries_id ON clean_enquiries(enquiry_id)",
        "CREATE INDEX IF NOT EXISTS idx_clean_enquiries_acct ON clean_enquiries(account_key)",
        "CREATE INDEX IF NOT EXISTS idx_clean_enquiries_state ON clean_enquiries(workflow_state)",
        "CREATE INDEX IF NOT EXISTS idx_blocked_accounts_enq ON blocked_accounts(enquiry_id)",
        "CREATE INDEX IF NOT EXISTS idx_blocked_accounts_acct ON blocked_accounts(account_key)",
        "CREATE INDEX IF NOT EXISTS idx_staff_review_logs_enq ON staff_review_logs(enquiry_id)",
        "CREATE INDEX IF NOT EXISTS idx_staff_override_logs_enq ON staff_override_logs(enquiry_id)",
    ]
    for stmt in index_stmts:
        try:
            conn.execute(stmt)
        except sqlite3.Error:
            pass

def ensure_operational_tables(conn: sqlite3.Connection) -> None:
    with _DB_WRITE_LOCK:
        _ensure_operational_tables_unlocked(conn)


def _ensure_operational_tables_unlocked(conn: sqlite3.Connection) -> None:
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
    existing_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(blocked_accounts)").fetchall()
    }
    if "reason" not in existing_cols:
        conn.execute("ALTER TABLE blocked_accounts ADD COLUMN reason TEXT")
    if "created_by" not in existing_cols:
        conn.execute("ALTER TABLE blocked_accounts ADD COLUMN created_by TEXT DEFAULT 'PO_OPERATOR'")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS staff_review_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            contact_permission_verified INTEGER NOT NULL DEFAULT 0,
            contact_attempted INTEGER NOT NULL DEFAULT 0,
            review_completed INTEGER NOT NULL DEFAULT 0,
            next_step_note TEXT,
            reviewed_by TEXT,
            reviewed_at TEXT NOT NULL
        )
        """
    )

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS staff_override_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id TEXT NOT NULL,
            override_reason_code TEXT NOT NULL,
            justification TEXT NOT NULL,
            overridden_by TEXT,
            overridden_at TEXT NOT NULL
        )
        """
    )

    ensure_performance_indexes(conn)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_queue_allocations (
            business_date TEXT PRIMARY KEY,
            capacity_k INTEGER NOT NULL,
            mandatory_count INTEGER NOT NULL,
            discretionary_slots INTEGER NOT NULL,
            ranked_slots INTEGER NOT NULL,
            exploration_slots INTEGER NOT NULL,
            exploration_seed INTEGER NOT NULL,
            carry_in_tenths INTEGER NOT NULL,
            carry_out_tenths INTEGER NOT NULL,
            capacity_exceeded_by INTEGER NOT NULL,
            status TEXT NOT NULL,
            selected_json TEXT NOT NULL,
            scoring_mode TEXT,
            model_version TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    alloc_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(daily_queue_allocations)").fetchall()
    }
    if "scoring_mode" not in alloc_cols:
        conn.execute("ALTER TABLE daily_queue_allocations ADD COLUMN scoring_mode TEXT")
    if "model_version" not in alloc_cols:
        conn.execute("ALTER TABLE daily_queue_allocations ADD COLUMN model_version TEXT")
    conn.commit()


def count_quarantine_rows() -> int:
    quarantine_dir = get_quarantine_dir()
    unique_ids: set[str] = set()
    no_id_rows = 0
    for fname in ("quarantine_rows.csv", "quarantine_outcomes.csv"):
        fpath = quarantine_dir / fname
        if fpath.exists():
            with fpath.open("r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    enq_id = str(row.get("enquiry_id") or "").strip()
                    if enq_id:
                        unique_ids.add(enq_id)
                    elif any(str(v or "").strip() for v in row.values()):
                        no_id_rows += 1
    return len(unique_ids) + no_id_rows


def read_quarantine_records() -> list[dict[str, Any]]:
    quarantine_dir = get_quarantine_dir()
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for fname in ("quarantine_rows.csv", "quarantine_outcomes.csv"):
        fpath = quarantine_dir / fname
        if fpath.exists():
            with fpath.open("r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    enq_id = str(row.get("enquiry_id") or "").strip()
                    if enq_id and enq_id in seen_ids:
                        continue
                    if enq_id:
                        seen_ids.add(enq_id)
                    item = dict(row)
                    item["quarantine_source"] = fname
                    records.append(item)
    return records


def _read_account_owner_map(conn: sqlite3.Connection) -> dict[str, str]:
    """Đọc internal_accounts 1 lần/request để ánh xạ account_key -> user_id (ưu tiên SALES_READER/SUPERVISOR ACTIVE)."""
    has_tbl = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='internal_accounts'"
    ).fetchone()
    if not has_tbl:
        return {}
    rows = conn.execute(
        """
        SELECT user_id, role, assigned_accounts_json
        FROM internal_accounts
        WHERE UPPER(TRIM(COALESCE(status, ''))) = 'ACTIVE'
        ORDER BY CASE UPPER(TRIM(COALESCE(role, '')))
            WHEN 'SALES_READER' THEN 0
            WHEN 'SUPERVISOR' THEN 1
            ELSE 2
        END, user_id ASC
        """
    ).fetchall()
    owner_map: dict[str, str] = {}
    for row in rows:
        uid = str(row[0] or "").strip()
        raw_accts = row[2]
        if not uid or not raw_accts:
            continue
        try:
            accts = json.loads(raw_accts)
        except Exception:
            continue
        for acct in accts:
            key = str(acct or "").strip().upper()
            if key and key not in owner_map:
                owner_map[key] = uid
    return owner_map


def _resolve_owner(
    raw_row: dict[str, Any],
    account_key: str,
    account_owner_map: dict[str, str] | None = None,
) -> str:
    acct_norm = str(account_key or raw_row.get("account_key") or "").strip().upper()
    if acct_norm and account_owner_map and acct_norm in account_owner_map:
        return account_owner_map[acct_norm]
    raw_owner = str(raw_row.get("owner") or raw_row.get("assigned_owner") or "").strip()
    if raw_owner:
        return raw_owner
    raw_team = str(raw_row.get("team_id") or raw_row.get("assigned_team") or "").strip()
    if raw_team:
        return raw_team
    return "UNASSIGNED"


def _format_contract_due_date(raw_due: Any) -> str:
    if raw_due is None or str(raw_due).strip() == "":
        return ""
    s = str(raw_due).strip()
    d = _parse_date(s)
    if d is not None:
        return d.isoformat()
    dt = _parse_datetime(s)
    if dt is not None:
        return dt.astimezone(VN_TZ).date().isoformat()
    return ""


def load_enquiries_and_meta(
    now: datetime | None = None,
    *,
    include_cutoff: bool = False,
    include_owner_map: bool = False,
) -> tuple[Any, ...]:
    """
    Đọc clean_enquiries (hoặc fallback raw_enquiries), loại bỏ Closed/withdrawn,
    lấy blocked_accounts, reviewed_enquiries, overridden_enquiries, steward_review_count,
    và tính source_age_hours (cùng source_cutoff ISO khi include_cutoff=True, owner_map khi include_owner_map=True).
    """
    db_path = get_db_path()
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    with contextlib.closing(_connect_sqlite(db_path)) as conn:
        with conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()

            has_clean = cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='clean_enquiries'"
            ).fetchone()
            has_raw = cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='raw_enquiries'"
            ).fetchone()

            table_name = "clean_enquiries" if has_clean else ("raw_enquiries" if has_raw else None)
            if table_name is None:
                base_empty: list[Any] = [[], set(), set(), None, set(), set(), 0]
                if include_cutoff:
                    base_empty.append(None)
                if include_owner_map:
                    base_empty.append({})
                return tuple(base_empty)

            cursor.execute(
                f"SELECT * FROM {table_name} "
                f"WHERE COALESCE(LOWER(TRIM(workflow_state)), '') NOT IN ('closed', 'withdrawn')"
            )
            enquiries = [dict(row) for row in cursor.fetchall()]
            for row in enquiries:
                if row.get("current_urgency") is not None:
                    row["is_urgent_replacement"] = row["current_urgency"]
                if row.get("current_due_date") is not None:
                    row["contract_due_date"] = row["current_due_date"]

            blocked_enquiries, blocked_accounts = read_contact_restrictions(conn)

            reviewed_enquiries: set[str] = set()
            if cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='staff_review_logs'"
            ).fetchone():
                for row in cursor.execute(
                    "SELECT DISTINCT enquiry_id FROM staff_review_logs WHERE review_completed = 1"
                ).fetchall():
                    reviewed_enquiries.add(str(row["enquiry_id"]).strip())

            overridden_enquiries: set[str] = set()
            if cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='staff_override_logs'"
            ).fetchone():
                for row in cursor.execute("SELECT DISTINCT enquiry_id FROM staff_override_logs").fetchall():
                    overridden_enquiries.add(str(row["enquiry_id"]).strip())

            steward_count = 0
            if cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='steward_review_queue'"
            ).fetchone():
                steward_count = int(
                    cursor.execute(
                        "SELECT COUNT(*) FROM steward_review_queue WHERE status = 'DATA_STEWARD'"
                    ).fetchone()[0]
                )

            age_hours, source_cutoff = read_source_freshness(conn, enquiries, now)
            owner_map = _read_account_owner_map(conn) if include_owner_map else None

            result_items: list[Any] = [
                enquiries,
                blocked_enquiries,
                blocked_accounts,
                age_hours,
                reviewed_enquiries,
                overridden_enquiries,
                steward_count,
            ]
            if include_cutoff:
                result_items.append(source_cutoff)
            if include_owner_map:
                result_items.append(owner_map)
            return tuple(result_items)


def _format_sla_due_timestamp(raw_due: Any) -> str | None:
    if raw_due is None or str(raw_due).strip() == "":
        return None
    s = str(raw_due).strip()
    dt = _parse_datetime(s)
    if dt is not None and "T" in s:
        return dt.astimezone(VN_TZ).replace(microsecond=0).isoformat()
    d = _parse_date(s)
    if d is not None:
        return datetime(d.year, d.month, d.day, 17, 0, 0, tzinfo=VN_TZ).isoformat()
    return None


def _apply_overrides_and_reorder(
    selected: list[dict[str, Any]],
    non_mandatory_items: list[dict[str, Any]],
    ov_set: set[str],
    rev_set: set[str],
) -> list[dict[str, Any]]:
    selected_ids = {str(x.get("enquiry_id") or "").strip() for x in selected}
    outside_overrides = [
        item for item in non_mandatory_items
        if str(item.get("enquiry_id") or "").strip() in ov_set
        and str(item.get("enquiry_id") or "").strip() not in selected_ids
    ]
    for ov_item in outside_overrides:
        displace_candidates = [
            x for x in selected
            if x.get("allocation_type") != "TIER_0_MANDATORY"
            and str(x.get("enquiry_id") or "").strip() not in ov_set
            and str(x.get("enquiry_id") or "").strip() not in rev_set
        ]
        if not displace_candidates:
            displace_candidates = [
                x for x in selected
                if x.get("allocation_type") != "TIER_0_MANDATORY"
                and str(x.get("enquiry_id") or "").strip() not in ov_set
            ]
        if displace_candidates:
            victim = min(
                displace_candidates,
                key=lambda x: (float(x.get("rules_score", 0.0)), -int(x.get("final_rank") or 0)),
            )
            selected.remove(victim)
        copied = dict(ov_item)
        copied["allocation_type"] = "OVERRIDE_PROMOTED"
        selected.append(copied)

    if ov_set:
        tier0_part = [x for x in selected if x.get("allocation_type") == "TIER_0_MANDATORY"]
        ov_part = [
            x for x in selected
            if x.get("allocation_type") != "TIER_0_MANDATORY"
            and str(x.get("enquiry_id") or "").strip() in ov_set
        ]
        rest_part = [
            x for x in selected
            if x.get("allocation_type") != "TIER_0_MANDATORY"
            and str(x.get("enquiry_id") or "").strip() not in ov_set
        ]
        selected = tier0_part + ov_part + rest_part

    for idx, item in enumerate(selected, start=1):
        item["final_work_order"] = idx
    return selected


def allocate_daily_k_slots_with_carry(
    ranked_entries: list[dict[str, Any]],
    capacity_k: int,
    seed: int | None = None,
    overridden_enquiries: set[str] | None = None,
    reviewed_enquiries: set[str] | None = None,
    carry_in_tenths: int = 0,
) -> dict[str, Any]:
    """
    PLPT-24: Phân bổ K slot trong ngày kèm tích lũy phần lẻ 10% exploration (fractional carry):
    - Hồ sơ bắt buộc (TIER_0 hoặc quá hạn 2BD) luôn lên đầu.
    - Nếu M > K: giữ toàn bộ M hồ sơ bắt buộc trong hàng đợi, exploration = 0,
      giữ nguyên carry_out_tenths = carry_in_tenths, trả status = "CAPACITY_EXCEEDED"
      và capacity_exceeded_by = M - K.
    - Ngược lại: D = max(0, K - M), quota_tenths = carry_in_tenths + D,
      exploration_count = min(quota_tenths // 10, D), carry_out_tenths = quota_tenths - actual_explore * 10.
    """
    if seed is None:
        env_seed = os.getenv("EXPLORATION_SEED")
        if env_seed is not None and env_seed.strip().isdigit():
            seed = int(env_seed.strip())
        else:
            seed = int(datetime.now(VN_TZ).strftime("%Y%m%d"))

    ov_set = overridden_enquiries or set()
    rev_set = reviewed_enquiries or set()

    mandatory_items = [
        e for e in ranked_entries
        if bool(e.get("tier0_bypass")) or bool(e.get("is_overdue_2bd"))
    ]
    non_mandatory_items = [
        e for e in ranked_entries
        if not (bool(e.get("tier0_bypass")) or bool(e.get("is_overdue_2bd")))
    ]

    n_mandatory = len(mandatory_items)
    capacity_exceeded_by = max(0, n_mandatory - capacity_k)

    logger.info(
        "PLPT-24 K-slot allocation: K=%d, M=%d, carry_in_tenths=%d, seed=%d, eligible=%d",
        capacity_k,
        n_mandatory,
        carry_in_tenths,
        seed,
        len(ranked_entries),
    )

    if capacity_exceeded_by > 0:
        selected: list[dict[str, Any]] = []
        for item in mandatory_items:
            copied = dict(item)
            copied["allocation_type"] = "TIER_0_MANDATORY"
            selected.append(copied)
        selected_ids = {str(x.get("enquiry_id") or "").strip() for x in selected}
        for item in ranked_entries:
            eid = str(item.get("enquiry_id") or "").strip()
            if eid in ov_set and eid not in selected_ids:
                copied = dict(item)
                copied["allocation_type"] = "OVERRIDE_PROMOTED"
                selected.append(copied)
                selected_ids.add(eid)
        for idx, item in enumerate(selected, start=1):
            item["final_work_order"] = idx
        return {
            "selected": selected,
            "mandatory_count": n_mandatory,
            "discretionary_slots": 0,
            "ranked_slots": 0,
            "exploration_count": 0,
            "is_overloaded": True,
            "capacity_exceeded_by": capacity_exceeded_by,
            "status": "CAPACITY_EXCEEDED",
            "seed": seed,
            "carry_in_tenths": carry_in_tenths,
            "carry_out_tenths": carry_in_tenths,
        }

    k_disc = max(0, capacity_k - n_mandatory)
    quota_tenths = carry_in_tenths + k_disc
    k_explore = min(quota_tenths // 10, k_disc)
    k_ranked = k_disc - k_explore

    selected = []
    for item in mandatory_items:
        copied = dict(item)
        copied["allocation_type"] = "TIER_0_MANDATORY"
        selected.append(copied)

    top_ranked = non_mandatory_items[:k_ranked]
    remaining_pool = non_mandatory_items[k_ranked:]

    for item in top_ranked:
        copied = dict(item)
        copied["allocation_type"] = "TOP_RANKED"
        selected.append(copied)

    actual_explore = min(k_explore, len(remaining_pool))
    if actual_explore > 0:
        rng = random.Random(seed)
        sampled = rng.sample(remaining_pool, actual_explore)
        for item in sampled:
            copied = dict(item)
            copied["allocation_type"] = "EXPLORATION_10PCT"
            selected.append(copied)

    carry_out_tenths = quota_tenths - actual_explore * 10

    selected = _apply_overrides_and_reorder(selected, non_mandatory_items, ov_set, rev_set)
    actual_explore_final = sum(1 for x in selected if x.get("allocation_type") == "EXPLORATION_10PCT")

    return {
        "selected": selected,
        "mandatory_count": n_mandatory,
        "discretionary_slots": k_disc,
        "ranked_slots": len(top_ranked),
        "exploration_count": actual_explore_final,
        "is_overloaded": False,
        "capacity_exceeded_by": 0,
        "status": "OK",
        "seed": seed,
        "carry_in_tenths": carry_in_tenths,
        "carry_out_tenths": carry_out_tenths,
    }


def allocate_daily_k_slots(
    ranked_entries: list[dict[str, Any]],
    capacity_k: int,
    seed: int | None = None,
    overridden_enquiries: set[str] | None = None,
    reviewed_enquiries: set[str] | None = None,
    carry_in_tenths: int = 0,
) -> tuple[list[dict[str, Any]], int, bool, int]:
    res = allocate_daily_k_slots_with_carry(
        ranked_entries,
        capacity_k=capacity_k,
        seed=seed,
        overridden_enquiries=overridden_enquiries,
        reviewed_enquiries=reviewed_enquiries,
        carry_in_tenths=carry_in_tenths,
    )
    return (
        res["selected"],
        res["exploration_count"],
        res["is_overloaded"],
        res["seed"],
    )


def _get_or_create_daily_snapshot(
    *,
    db_path: Path,
    business_date: str,
    active_candidates: list[dict[str, Any]],
    capacity_k: int,
    overridden_enquiries: set[str],
    reviewed_enquiries: set[str],
    scoring_mode: str = RULES_LABEL,
    model_version: str | None = None,
) -> dict[str, Any]:
    candidate_by_id = {
        str(e.get("enquiry_id") or "").strip(): e
        for e in active_candidates
    }
    non_mandatory_items = [
        e for e in active_candidates
        if not (bool(e.get("tier0_bypass")) or bool(e.get("is_overdue_2bd")))
    ]
    norm_model_ver = str(model_version or "")

    with _DB_WRITE_LOCK:
      with contextlib.closing(_connect_sqlite(db_path)) as conn:
        with conn:
            conn.row_factory = sqlite3.Row
            _ensure_operational_tables_unlocked(conn)

            existing = conn.execute(
                "SELECT * FROM daily_queue_allocations WHERE business_date = ?",
                (business_date,),
            ).fetchone()

            existing_mode = str(existing["scoring_mode"] or RULES_LABEL) if existing is not None else None
            existing_ver = str(existing["model_version"] or "") if existing is not None else None
            if (
                existing is not None
                and int(existing["capacity_k"]) == capacity_k
                and existing_mode == scoring_mode
                and existing_ver == norm_model_ver
            ):
                locked_selected_meta = json.loads(existing["selected_json"])
                selected: list[dict[str, Any]] = []
                for meta in locked_selected_meta:
                    eid = str(meta.get("enquiry_id") or "").strip()
                    if eid in candidate_by_id:
                        copied = dict(candidate_by_id[eid])
                        copied["allocation_type"] = meta.get("allocation_type", "TOP_RANKED")
                        selected.append(copied)

                selected = _apply_overrides_and_reorder(
                    selected,
                    non_mandatory_items,
                    overridden_enquiries,
                    reviewed_enquiries,
                )
                explore_cnt = sum(
                    1 for x in selected if x.get("allocation_type") == "EXPLORATION_10PCT"
                )
                return {
                    "selected": selected,
                    "exploration_count": explore_cnt,
                    "is_overloaded": int(existing["capacity_exceeded_by"]) > 0,
                    "capacity_exceeded_by": int(existing["capacity_exceeded_by"]),
                    "status": str(existing["status"]),
                    "seed": int(existing["exploration_seed"]),
                    "carry_in_tenths": int(existing["carry_in_tenths"]),
                    "carry_out_tenths": int(existing["carry_out_tenths"]),
                }

            prev_row = conn.execute(
                """
                SELECT carry_out_tenths FROM daily_queue_allocations
                WHERE business_date < ?
                ORDER BY business_date DESC
                LIMIT 1
                """,
                (business_date,),
            ).fetchone()
            carry_in_tenths = int(prev_row["carry_out_tenths"]) if prev_row is not None else 0

            alloc = allocate_daily_k_slots_with_carry(
                active_candidates,
                capacity_k=capacity_k,
                overridden_enquiries=overridden_enquiries,
                reviewed_enquiries=reviewed_enquiries,
                carry_in_tenths=carry_in_tenths,
            )

            selected_meta = [
                {
                    "enquiry_id": str(item.get("enquiry_id") or "").strip(),
                    "allocation_type": item.get("allocation_type", "TOP_RANKED"),
                    "final_work_order": int(item.get("final_work_order") or idx),
                }
                for idx, item in enumerate(alloc["selected"], start=1)
            ]
            created_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()

            if existing is not None:
                conn.execute(
                    """
                    UPDATE daily_queue_allocations
                    SET capacity_k = ?, mandatory_count = ?, discretionary_slots = ?,
                        ranked_slots = ?, exploration_slots = ?, exploration_seed = ?,
                        carry_in_tenths = ?, carry_out_tenths = ?, capacity_exceeded_by = ?,
                        status = ?, selected_json = ?, scoring_mode = ?, model_version = ?, created_at = ?
                    WHERE business_date = ?
                    """,
                    (
                        capacity_k,
                        alloc["mandatory_count"],
                        alloc["discretionary_slots"],
                        alloc["ranked_slots"],
                        alloc["exploration_count"],
                        alloc["seed"],
                        alloc["carry_in_tenths"],
                        alloc["carry_out_tenths"],
                        alloc["capacity_exceeded_by"],
                        alloc["status"],
                        json.dumps(selected_meta),
                        scoring_mode,
                        norm_model_ver,
                        created_at,
                        business_date,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO daily_queue_allocations (
                        business_date, capacity_k, mandatory_count, discretionary_slots,
                        ranked_slots, exploration_slots, exploration_seed,
                        carry_in_tenths, carry_out_tenths, capacity_exceeded_by,
                        status, selected_json, scoring_mode, model_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        business_date,
                        capacity_k,
                        alloc["mandatory_count"],
                        alloc["discretionary_slots"],
                        alloc["ranked_slots"],
                        alloc["exploration_count"],
                        alloc["seed"],
                        alloc["carry_in_tenths"],
                        alloc["carry_out_tenths"],
                        alloc["capacity_exceeded_by"],
                        alloc["status"],
                        json.dumps(selected_meta),
                        scoring_mode,
                        norm_model_ver,
                        created_at,
                    ),
                )
            conn.commit()
            return alloc


def build_workspace_queue_payload(
    *,
    view: str = "active",
    page: int = 1,
    limit: int = 50,
    query_text: str | None = None,
    include_overflow: bool = False,
    capacity_k: int | None = None,
    now: datetime | None = None,
    auth_role: str | None = None,
    auth_team_id: str | None = None,
    auth_assigned_accounts: tuple[str, ...] = (),
) -> dict[str, Any]:
    now_vn = now or datetime.now(VN_TZ)
    (
        enquiries,
        blocked_enquiries,
        blocked_accounts,
        source_age_hours,
        reviewed_enquiries,
        overridden_enquiries,
        steward_count,
        source_cutoff,
        account_owner_map,
    ) = load_enquiries_and_meta(now=now_vn, include_cutoff=True, include_owner_map=True)
    k = capacity_k if capacity_k is not None else get_daily_capacity_k()
    db_file = get_db_path()
    active_hold = get_active_incident_hold(db_file)
    route_decision = resolve_workspace_serving_route(
        db_file,
        incident_hold_active=active_hold is not None,
    )
    scoring_mode = route_decision.active_mode
    rule_version = RULE_VERSION
    model_version = route_decision.model_version
    can_read_explanations = True if not auth_role else has_permission(auth_role, "explanations:read")
    explanations_redacted_for_role = not can_read_explanations
    quarantine_count = count_quarantine_rows()

    is_stale = (active_hold is not None) or (source_age_hours is None) or (source_age_hours > STALE_HOLD_HOURS)
    status = STALE_STATUS if is_stale else "OK"
    if active_hold is not None:
        warning = f"Hàng đợi đang bị khóa khẩn cấp (SEC 08 incident_id={active_hold['incident_id']}): {active_hold['reason']}"
    elif source_age_hours is None:
        warning = (
            "Không xác minh được độ tươi dữ liệu nguồn (tập dữ liệu rỗng hoặc thiếu/sai định dạng extraction_time). "
            "Hàng đợi tạm khóa (HOLD_STALE_DATA) để đảm bảo an toàn vận hành."
        )
    elif is_stale:
        warning = (
            f"Dữ liệu nguồn đã cũ {source_age_hours} giờ (vượt ngưỡng 24 giờ). "
            "Hàng đợi tạm khóa (HOLD_STALE_DATA) để đảm bảo an toàn vận hành."
        )
    else:
        warning = None

    cohort_id = now_vn.strftime("%Y-%m-%d")

    if view == "quarantine":
        # Chặn IDOR trên nhánh quarantine: lọc theo auth scope TRƯỚC khi tìm kiếm, phân trang và trả về
        q_records = filter_records_by_auth_scope(
            read_quarantine_records(),
            role=auth_role,
            team_id=auth_team_id,
            assigned_accounts=auth_assigned_accounts,
        )
        q_records = remove_contact_restricted(q_records, get_current_contact_restrictions(db_file))
        scoped_q_count = len(q_records)
        if query_text:
            needle = strip_vietnamese_diacritics(query_text)
            q_records = [
                r for r in q_records
                if needle in strip_vietnamese_diacritics(" ".join(str(v) for v in r.values()))
            ]
        start = (page - 1) * limit
        paged = q_records[start : start + limit]
        q_total = len(q_records)
        q_total_pages, q_pagination = _build_pagination(page, limit, q_total)
        return {
            "status": status,
            "locked": is_stale,
            "warning": warning,
            "view": "quarantine",
            "cohort_id": cohort_id,
            "scoring_mode": scoring_mode,
            "rule_version": rule_version,
            "model_version": model_version,
            "source_cutoff": source_cutoff,
            "explanations_redacted_for_role": explanations_redacted_for_role,
            "snapshot_age_hours": source_age_hours,
            "capacity_k": k,
            "exploration_slots_allocated": 0,
            "exploration_seed": None,
            "carry_in_tenths": 0,
            "carry_out_tenths": 0,
            "capacity_exceeded_by": 0,
            "overdue_2bd_count": 0,
            "overdue_2bd_items": [],
            "is_overloaded": False,
            "unscored_count": 0,
            "quarantine_count": scoped_q_count,
            "steward_review_count": steward_count,
            "total": q_total,
            "page": page,
            "limit": limit,
            "total_pages": q_total_pages,
            "pagination": q_pagination,
            "items": paged,
        }

    # Quyết định PO #2 (SEC 01): Lọc theo team_id / assigned_accounts trước khi xếp hạng & trả explanation
    enquiries = filter_records_by_auth_scope(
        enquiries,
        role=auth_role,
        team_id=auth_team_id,
        assigned_accounts=auth_assigned_accounts,
    )

    # Lọc hồ sơ bị chặn khẩn cấp
    unblocked_enquiries = remove_contact_restricted(enquiries, (blocked_enquiries, blocked_accounts))
    enq_by_id = {
        str(row["enquiry_id"]).strip(): row for row in unblocked_enquiries if row.get("enquiry_id")
    }

    try:
        db_mtime_ns = int(db_file.stat().st_mtime_ns)
    except (FileNotFoundError, OSError):
        db_mtime_ns = 0
    cache_key = (
        str(db_file),
        db_mtime_ns,
        _get_wal_mtime_ns(db_file),
        now_vn.date().isoformat(),
        len(unblocked_enquiries),
        cohort_id,
        k,
        scoring_mode,
        model_version or "",
    )
    is_scoped_pre = (auth_role in {"SALES_READER", "SUPERVISOR"}) and bool(auth_team_id or auth_assigned_accounts)
    if not is_scoped_pre and cache_key in _SNAPSHOT_RANK_CACHE:
        ranked = [dict(x) for x in _SNAPSHOT_RANK_CACHE[cache_key]]
        if ranked and ranked[0].get("serving_mode"):
            scoring_mode = str(ranked[0]["serving_mode"])
    else:
        model_scores_by_id = (
            _load_latest_model_scores(db_file, model_version)
            if route_decision.active_mode == PREDICTIVE_SERVING_MODE
            else None
        )
        routed = route_queue_scoring(
            unblocked_enquiries,
            now=now_vn,
            exclude_closed=True,
            route_decision=route_decision,
            model_scores_by_id=model_scores_by_id,
            queue_builder=build_queue,
        )
        scoring_mode = str(routed["route"]["active_mode"])
        ranked = routed["items"]
        if not is_scoped_pre:
            if len(_SNAPSHOT_RANK_CACHE) > 32:
                _SNAPSHOT_RANK_CACHE.clear()
            _SNAPSHOT_RANK_CACHE[cache_key] = [dict(x) for x in ranked]

    # Tính overdue 2 ngày làm việc trên toàn tập active hợp lệ thuộc scope
    overdue_2bd_raw: list[dict[str, Any]] = []
    for entry in ranked:
        enq_id = str(entry.get("enquiry_id") or "").strip()
        t0_dt = _parse_datetime(entry.get("t0_time"))
        is_reviewed = enq_id in reviewed_enquiries
        is_overdue = (
            t0_dt is not None
            and not is_reviewed
            and count_vn_business_days(t0_dt, now_vn) > 2
        )
        entry["is_overdue_2bd"] = is_overdue
        if is_overdue:
            raw_row = enq_by_id.get(enq_id, {})
            acct_key = str(entry.get("account_key") or "")
            overdue_2bd_raw.append(
                {
                    "enquiry_id": enq_id,
                    "account_key": acct_key,
                    "owner": _resolve_owner(raw_row, acct_key, account_owner_map),
                    "t0_time": str(entry.get("t0_time") or ""),
                    "sla_due_timestamp": _format_sla_due_timestamp(raw_row.get("contract_due_date")),
                }
            )
    overdue_2bd_count = len(overdue_2bd_raw)

    # Chốt Analyst PLPT-24: Tách rạch ròi Active và Unscored (không trùng hồ sơ giữa 2 tab)
    active_candidates: list[dict[str, Any]] = []
    unscored_only: list[dict[str, Any]] = []
    for entry in ranked:
        enq_id = str(entry.get("enquiry_id") or "").strip()
        raw_row = enq_by_id.get(enq_id, {})
        prod = str(raw_row.get("product_family") or "").strip()
        spec = str(raw_row.get("spec_completeness") or "").strip()
        is_tier0 = bool(entry.get("tier0_bypass"))
        if (prod not in CANONICAL_PRODUCT_FAMILIES or spec == "") and not is_tier0:
            unscored_only.append(entry)
        else:
            active_candidates.append(entry)

    is_scoped_user = (auth_role in {"SALES_READER", "SUPERVISOR"}) and bool(auth_team_id or auth_assigned_accounts)
    if is_stale or is_scoped_user:
        alloc = allocate_daily_k_slots_with_carry(
            active_candidates,
            capacity_k=k,
            overridden_enquiries=overridden_enquiries,
            reviewed_enquiries=reviewed_enquiries,
        )
    else:
        alloc = _get_or_create_daily_snapshot(
            db_path=get_db_path(),
            business_date=cohort_id,
            active_candidates=active_candidates,
            capacity_k=k,
            overridden_enquiries=overridden_enquiries,
            reviewed_enquiries=reviewed_enquiries,
            scoring_mode=scoring_mode,
            model_version=model_version,
        )

    allocated = alloc["selected"]
    explore_count = alloc["exploration_count"]
    used_seed = alloc["seed"]
    carry_in_tenths = alloc["carry_in_tenths"]
    carry_out_tenths = alloc["carry_out_tenths"]
    capacity_exceeded_by = alloc["capacity_exceeded_by"]
    allocated_ids = {str(e.get("enquiry_id") or "").strip() for e in allocated}
    is_overloaded = bool(alloc["is_overloaded"]) or (overdue_2bd_count > k)
    if not is_stale and capacity_exceeded_by > 0:
        status = "CAPACITY_EXCEEDED"

    unscored_entries = list(unscored_only)
    for entry in active_candidates:
        enq_id = str(entry.get("enquiry_id") or "").strip()
        if enq_id in allocated_ids:
            continue
        raw_row = enq_by_id.get(enq_id, {})
        if str(raw_row.get("spec_completeness") or "").strip() == "Minimal":
            unscored_entries.append(entry)
    unscored_count = len(unscored_entries)

    if view == "unscored":
        unscored_items = [
            _format_workspace_item(
                entry,
                enq_by_id.get(str(entry.get("enquiry_id") or "").strip(), {}),
                source_age_hours,
                scoring_mode,
                cohort_id,
                overridden_enquiries,
                rule_version=rule_version,
                model_version=model_version,
                source_cutoff=source_cutoff,
                include_explanations=can_read_explanations,
                account_owner_map=account_owner_map,
            )
            for entry in unscored_entries
        ]
        if query_text:
            unscored_items = _filter_by_vn_query(unscored_items, query_text)
        current_restrictions = get_current_contact_restrictions(db_file)
        unscored_items = remove_contact_restricted(unscored_items, current_restrictions)
        unscored_count = len(remove_contact_restricted(unscored_entries, current_restrictions))
        overdue_2bd_filtered = remove_contact_restricted(overdue_2bd_raw, current_restrictions)
        start = (page - 1) * limit
        unsc_total = len(unscored_items)
        unsc_total_pages, unsc_pagination = _build_pagination(page, limit, unsc_total)
        return {
            "status": status,
            "locked": is_stale,
            "warning": warning,
            "view": "unscored",
            "cohort_id": cohort_id,
            "scoring_mode": scoring_mode,
            "rule_version": rule_version,
            "model_version": model_version,
            "source_cutoff": source_cutoff,
            "explanations_redacted_for_role": explanations_redacted_for_role,
            "snapshot_age_hours": source_age_hours,
            "capacity_k": k,
            "exploration_slots_allocated": 0,
            "exploration_seed": None,
            "carry_in_tenths": carry_in_tenths,
            "carry_out_tenths": carry_out_tenths,
            "capacity_exceeded_by": capacity_exceeded_by,
            "overdue_2bd_count": len(overdue_2bd_filtered),
            "overdue_2bd_items": [] if is_stale else overdue_2bd_filtered,
            "is_overloaded": is_overloaded,
            "unscored_count": unscored_count,
            "quarantine_count": quarantine_count,
            "steward_review_count": steward_count,
            "total": unsc_total,
            "page": page,
            "limit": limit,
            "total_pages": unsc_total_pages,
            "pagination": unsc_pagination,
            "items": [] if is_stale else unscored_items[start : start + limit],
        }

    # view == "active": bổ sung overflow Full/Partial ngoài Top-K nếu include_overflow=True
    active_display = list(allocated)
    if include_overflow:
        next_order = len(active_display) + 1
        for entry in active_candidates:
            enq_id = str(entry.get("enquiry_id") or "").strip()
            if enq_id in allocated_ids:
                continue
            raw_row = enq_by_id.get(enq_id, {})
            if str(raw_row.get("spec_completeness") or "").strip() != "Minimal":
                copied = dict(entry)
                copied["allocation_type"] = "OVERFLOW_OUTSIDE_K"
                copied["final_work_order"] = next_order
                next_order += 1
                active_display.append(copied)

    formatted_items = [
        _format_workspace_item(
            entry,
            enq_by_id.get(str(entry.get("enquiry_id") or "").strip(), {}),
            source_age_hours,
            scoring_mode,
            cohort_id,
            overridden_enquiries,
            rule_version=rule_version,
            model_version=model_version,
            source_cutoff=source_cutoff,
            include_explanations=can_read_explanations,
            account_owner_map=account_owner_map,
        )
        for entry in active_display
    ]

    if query_text:
        formatted_items = _filter_by_vn_query(formatted_items, query_text)

    current_restrictions = get_current_contact_restrictions(db_file)
    formatted_items = remove_contact_restricted(formatted_items, current_restrictions)
    unscored_count = len(remove_contact_restricted(unscored_entries, current_restrictions))
    overdue_2bd_filtered = remove_contact_restricted(overdue_2bd_raw, current_restrictions)
    start = (page - 1) * limit
    paged_items = [] if is_stale else formatted_items[start : start + limit]
    active_total = len(formatted_items) if not is_stale else 0
    active_total_pages, active_pagination = _build_pagination(page, limit, active_total)

    return {
        "status": status,
        "locked": is_stale,
        "warning": warning,
        "view": "active",
        "cohort_id": cohort_id,
        "scoring_mode": scoring_mode,
        "rule_version": rule_version,
        "model_version": model_version,
        "source_cutoff": source_cutoff,
        "explanations_redacted_for_role": explanations_redacted_for_role,
        "snapshot_age_hours": source_age_hours,
        "capacity_k": k,
        "exploration_slots_allocated": explore_count if not is_stale else 0,
        "exploration_seed": used_seed,
        "carry_in_tenths": carry_in_tenths,
        "carry_out_tenths": carry_out_tenths,
        "capacity_exceeded_by": capacity_exceeded_by,
        "overdue_2bd_count": len(overdue_2bd_filtered),
        "overdue_2bd_items": [] if is_stale else overdue_2bd_filtered,
        "is_overloaded": is_overloaded,
        "unscored_count": unscored_count,
        "quarantine_count": quarantine_count,
        "steward_review_count": steward_count,
        "total": active_total,
        "page": page,
        "limit": limit,
        "total_pages": active_total_pages,
        "pagination": active_pagination,
        "items": paged_items,
    }


def _build_contributing_factors(
    entry: dict[str, Any],
    raw_row: dict[str, Any],
) -> list[dict[str, Any]]:
    src_ts = str(raw_row.get("feature_event_time") or entry.get("t0_time") or "")
    factors: list[dict[str, Any]] = []
    seen_features: set[str] = set()

    for r_text in list(entry.get("reasons") or []):
        if len(factors) >= 3:
            break
        r_str = str(r_text)
        if r_str.startswith("[TIER 0]"):
            r_low = r_str.lower()
            if (
                "thay thế khẩn cấp" in r_low
                or "thay the khan cap" in r_low
                or "urgent replacement" in r_low
            ):
                feat = "is_urgent_replacement"
                pval = str(raw_row.get("is_urgent_replacement") or "Urgent").strip()
            else:
                feat = "contract_due_date"
                pval = str(raw_row.get("contract_due_date") or "N/A").strip()
            if feat in seen_features:
                continue
            seen_features.add(feat)
            factors.append(
                {
                    "feature": feat,
                    "permitted_value": pval,
                    "factor": r_str,
                    "source_timestamp": src_ts,
                }
            )

    for tc in list(entry.get("top_contributors") or []):
        if len(factors) >= 3:
            break
        feat = str(tc.get("feature") or tc.get("factor") or "")
        if feat in seen_features:
            continue
        seen_features.add(feat)
        pval = tc.get("permitted_value")
        pval_str = str(pval).strip() if pval is not None and str(pval).strip() != "" else "N/A"
        factors.append(
            {
                "feature": feat,
                "permitted_value": pval_str,
                "factor": str(tc.get("reason") or ""),
                "source_timestamp": src_ts,
            }
        )

    if not factors:
        for r_text in list(entry.get("reasons") or [])[:3]:
            factors.append(
                {
                    "feature": "product_family",
                    "permitted_value": str(raw_row.get("product_family") or "N/A").strip(),
                    "factor": str(r_text),
                    "source_timestamp": src_ts,
                }
            )

    return factors[:3]


def _format_workspace_item(
    entry: dict[str, Any],
    raw_row: dict[str, Any],
    source_age_hours: float | None,
    scoring_mode: str,
    cohort_id: str,
    overridden_enquiries: set[str],
    *,
    rule_version: str = RULE_VERSION,
    model_version: str | None = None,
    source_cutoff: str | None = None,
    include_explanations: bool = True,
    account_owner_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    enq_id = str(entry.get("enquiry_id") or "").strip()
    acct_key = str(entry.get("account_key") or "")
    is_overridden = enq_id in overridden_enquiries
    reasons = list(entry.get("reasons") or [])[:3] if include_explanations else []
    contributing_factors = _build_contributing_factors(entry, raw_row) if include_explanations else []
    score_breakdown = list(entry.get("score_breakdown") or []) if include_explanations else []
    return {
        "enquiry_id": enq_id,
        "account_key": acct_key,
        "product_family": str(raw_row.get("product_family") or ""),
        "spec_completeness": str(raw_row.get("spec_completeness") or ""),
        "cohort_id": cohort_id,
        "owner": _resolve_owner(raw_row, acct_key, account_owner_map),
        "model_rank": int(entry.get("final_rank") or entry.get("queue_rank") or 0),
        "final_work_order": int(entry.get("final_work_order") or entry.get("final_rank") or 0),
        "snapshot_age_hours": source_age_hours,
        "scoring_mode": scoring_mode,
        "rule_version": rule_version,
        "model_version": model_version,
        "source_cutoff": source_cutoff,
        "contract_due_date": _format_contract_due_date(raw_row.get("contract_due_date")),
        "sla_due_timestamp": _format_sla_due_timestamp(raw_row.get("contract_due_date")),
        "rule_score": float(entry["rules_score"]),
        "model_score": entry.get("model_score"),
        "is_urgent": bool(entry.get("tier0_bypass")),
        "is_overdue_2bd": bool(entry.get("is_overdue_2bd", False)),
        "allocation_type": entry.get("allocation_type", "TOP_RANKED"),
        "rules_override": is_overridden,
        "reasons": reasons,
        "contributing_factors": contributing_factors,
        "score_breakdown": score_breakdown,
        "explanations_redacted": not include_explanations,
        "disclaimer": CAUSAL_DISCLAIMER,
        "non_causal_disclaimer": "Điểm ưu tiên chỉ mang tính hỗ trợ sắp xếp, không phải xác suất thắng đơn hay quan hệ nhân quả.",
        "t0_time": str(entry.get("t0_time") or ""),
    }


def _filter_by_vn_query(items: list[dict[str, Any]], query_text: str) -> list[dict[str, Any]]:
    needle = strip_vietnamese_diacritics(query_text).strip()
    if not needle:
        return items
    compact_needle = needle.replace(" ", "")
    reason_pattern = re.compile(rf"(?<!\w){re.escape(needle)}(?!\w)")
    matched = []
    for item in items:
        id_haystack = " ".join(
            [
                str(item.get("enquiry_id") or ""),
                str(item.get("account_key") or ""),
                str(item.get("product_family") or ""),
            ]
        )
        normalized_ids = strip_vietnamese_diacritics(id_haystack).replace("_", " ")
        compact_ids = normalized_ids.replace(" ", "")
        if needle in normalized_ids or (compact_needle and compact_needle in compact_ids):
            matched.append(item)
            continue
        normalized_reasons = strip_vietnamese_diacritics(" ".join(item.get("reasons") or [])).replace("_", " ")
        if reason_pattern.search(normalized_reasons):
            matched.append(item)
    return matched


class WorkspaceActionError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _assert_enquiry_actionable(enquiry_id: str) -> None:
    (
        enquiries,
        blocked_enquiries,
        blocked_accounts,
        source_age_hours,
        _rev,
        _ov,
        _stew,
    ) = load_enquiries_and_meta()
    is_stale = source_age_hours is None or source_age_hours > STALE_HOLD_HOURS
    if is_stale:
        raise WorkspaceActionError(
            423,
            "Hàng đợi đang tạm khóa (HOLD_STALE_DATA); không thể ghi nhận review/override.",
        )
    matched = [r for r in enquiries if str(r.get("enquiry_id") or "").strip() == enquiry_id]
    if not matched:
        raise WorkspaceActionError(404, f"Không tìm thấy hồ sơ hoạt động: {enquiry_id}")
    acct_key = str(matched[0].get("account_key") or "").strip()
    if enquiry_id in blocked_enquiries or (acct_key and acct_key in blocked_accounts):
        raise WorkspaceActionError(409, f"Hồ sơ {enquiry_id} đã bị chặn (blocked); từ chối thao tác.")


def record_workspace_review(payload: dict[str, Any], user_id: str) -> dict[str, Any]:
    enquiry_id = str(payload.get("enquiry_id") or "").strip()
    raw_decision = str(payload.get("decision_type") or payload.get("decision") or "ACCEPT_PRIORITY").strip().upper()
    decision_type = "ACCEPT_PRIORITY" if raw_decision == "ACCEPT" else raw_decision
    if not enquiry_id:
        raise ValueError("enquiry_id là bắt buộc.")
    _assert_enquiry_actionable(enquiry_id)
    if decision_type not in ALLOWED_REVIEW_DECISION_TYPES:
        raise ValueError(
            f"decision_type không hợp lệ ({decision_type}). Cho phép: {sorted(ALLOWED_REVIEW_DECISION_TYPES)}"
        )

    contact_permission_verified = bool(payload.get("contact_permission_verified", False))
    next_step_note = str(payload.get("next_step_note") or "").strip()

    if decision_type == "CONTACT_ATTEMPT":
        if not contact_permission_verified:
            raise ValueError(
                "Phải xác minh contact_permission_verified=true (quyền liên hệ gốc trên CRM) "
                "trước khi ghi nhận CONTACT_ATTEMPT."
            )
        contact_attempted = True
        review_completed = True
    elif decision_type in {"QUALIFICATION_NOTE", "LOCAL_CLOSE"}:
        if not next_step_note:
            raise ValueError(f"next_step_note không được để trống khi ghi nhận {decision_type}.")
        contact_attempted = False
        review_completed = True
    else:
        contact_attempted = bool(payload.get("contact_attempted", False))
        if (decision_type == "ACCEPT_PRIORITY" or contact_attempted) and not contact_permission_verified:
            raise ValueError(
                "Phải xác minh contact_permission_verified=true (quyền liên hệ gốc trên CRM) "
                "trước khi ghi nhận ACCEPT hoặc thực hiện liên hệ."
            )
        review_completed = bool(payload.get("review_completed", True))

    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()

    db_path = get_db_path()
    with contextlib.closing(_connect_sqlite(db_path)) as conn:
        with conn:
            ensure_operational_tables(conn)
            conn.execute(
                """
                INSERT INTO staff_review_logs (
                    enquiry_id, decision_type, contact_permission_verified,
                    contact_attempted, review_completed, next_step_note, reviewed_by, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    enquiry_id,
                    decision_type,
                    1 if contact_permission_verified else 0,
                    1 if contact_attempted else 0,
                    1 if review_completed else 0,
                    next_step_note,
                    user_id,
                    now_iso,
                ),
            )
            conn.commit()

    return {
        "status": "recorded",
        "enquiry_id": enquiry_id,
        "decision_type": decision_type,
        "contact_permission_verified": contact_permission_verified,
        "contact_attempted": contact_attempted,
        "review_completed": review_completed,
        "next_step_note": next_step_note,
        "reviewed_by": user_id,
        "reviewed_at": now_iso,
        "isolated_from_outcome_events": True,
    }


def record_workspace_override(payload: dict[str, Any], user_id: str) -> dict[str, Any]:
    enquiry_id = str(payload.get("enquiry_id") or "").strip()
    reason_code = str(payload.get("override_reason_code") or "").strip().upper()
    justification = str(payload.get("justification") or "").strip()

    if not enquiry_id:
        raise ValueError("enquiry_id là bắt buộc.")
    _assert_enquiry_actionable(enquiry_id)
    if reason_code not in ALLOWED_OVERRIDE_REASON_CODES:
        raise ValueError(
            f"override_reason_code không hợp lệ ({reason_code}). "
            f"Cho phép: {sorted(ALLOWED_OVERRIDE_REASON_CODES)}"
        )
    if not justification:
        raise ValueError("justification không được để trống khi ghi đè thứ tự.")

    contact_attempted = bool(payload.get("contact_attempted", False))
    contact_permission_verified = bool(payload.get("contact_permission_verified", False))
    if contact_attempted and not contact_permission_verified:
        raise ValueError(
            "Phải xác minh contact_permission_verified=true (quyền liên hệ gốc trên CRM) "
            "trước khi thực hiện liên hệ kèm ghi đè thứ tự."
        )

    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    db_path = get_db_path()
    with contextlib.closing(_connect_sqlite(db_path)) as conn:
        with conn:
            ensure_operational_tables(conn)
            conn.execute(
                """
                INSERT INTO staff_override_logs (
                    enquiry_id, override_reason_code, justification, overridden_by, overridden_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (enquiry_id, reason_code, justification, user_id, now_iso),
            )
            conn.commit()

    return {
        "status": "overridden",
        "enquiry_id": enquiry_id,
        "override_reason_code": reason_code,
        "justification": justification,
        "overridden_by": user_id,
        "overridden_at": now_iso,
        "isolated_from_outcome_events": True,
    }


