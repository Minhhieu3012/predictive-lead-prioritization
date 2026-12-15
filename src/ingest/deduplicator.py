"""PLPT-15 & CF-09: Multi-Channel Identity Deduplication Engine + Steward Review Queue."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import contextlib
import sqlite3
from typing import Any

import pandas as pd

VN_TZ = timezone(timedelta(hours=7))
WINDOW_DAYS = 60
INACTIVE_STATES = {"closed", "withdrawn"}
VALID_STEWARD_DECISIONS = {"MERGE", "KEEP_SEPARATE"}


def _normalize_pair(enquiry_id_a: Any, enquiry_id_b: Any) -> tuple[str, str]:
    a = str(enquiry_id_a or "").strip()
    b = str(enquiry_id_b or "").strip()
    return (a, b) if a <= b else (b, a)


def _default_db_path() -> str:
    project_root = Path(__file__).resolve().parents[2]
    return os.getenv(
        "DATABASE_PATH",
        str(project_root / "data" / "songnhat.db"),
    )


def _is_empty(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    s = str(val).strip()
    return s == "" or s.lower() in {"none", "null", "nan", "unknown"}


def _parse_iso(ts: Any) -> datetime:
    if _is_empty(ts):
        return datetime.max.replace(tzinfo=VN_TZ)
    try:
        dt = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt
    except ValueError:
        return datetime.max.replace(tzinfo=VN_TZ)


def _parse_iso_min(ts: Any) -> datetime:
    if _is_empty(ts):
        return datetime.min.replace(tzinfo=VN_TZ)
    try:
        dt = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt
    except ValueError:
        return datetime.min.replace(tzinfo=VN_TZ)


def _split_60d_windows(items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    windows: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    start_t0: datetime | None = None
    for row in items:
        row_t0 = _parse_iso(row.get("t0_time"))
        if not current:
            current = [row]
            start_t0 = row_t0
        else:
            if (
                start_t0 is not None
                and start_t0 != datetime.max.replace(tzinfo=VN_TZ)
                and row_t0 != datetime.max.replace(tzinfo=VN_TZ)
                and (row_t0 - start_t0).total_seconds() > WINDOW_DAYS * 86400
            ):
                windows.append(current)
                current = [row]
                start_t0 = row_t0
            else:
                current.append(row)
    if current:
        windows.append(current)
    return windows


def _detect_cluster_conflict(items: list[dict[str, Any]]) -> str | None:
    """
    CF-09: Phát hiện xung đột thuộc tính trong cùng nhóm ứng viên gộp trùng:
    - Xung đột is_urgent_replacement (ví dụ Urgent vs Normal)
    - Xung đột spec_completeness (Full vs Minimal)
    """
    urg_vals = {
        str(r.get("is_urgent_replacement") or "").strip().lower()
        for r in items
        if not _is_empty(r.get("is_urgent_replacement"))
    }
    if len(urg_vals) > 1 and ("urgent" in urg_vals):
        return "Conflicting is_urgent_replacement within 60-day window"

    spec_vals = {
        str(r.get("spec_completeness") or "").strip().lower()
        for r in items
        if not _is_empty(r.get("spec_completeness"))
    }
    if "full" in spec_vals and "minimal" in spec_vals:
        return "Conflicting spec_completeness (Full vs Minimal) within 60-day window"

    return None


def _merge_cluster(
    items: list[dict[str, Any]],
    acct: str,
    prod: str,
    proj: str | None,
    columns: list[str],
    now_iso: str,
    merge_reason_builder,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    ordered = sorted(
        items,
        key=lambda r: (_parse_iso(r.get("t0_time")), str(r.get("enquiry_id") or "")),
    )
    canonical = dict(ordered[0])
    latest_item = max(
        ordered,
        key=lambda r: (_parse_iso_min(r.get("extraction_time")), str(r.get("enquiry_id") or "")),
    )
    if not _is_empty(latest_item.get("extraction_time")):
        canonical["extraction_time"] = latest_item.get("extraction_time")
    if not _is_empty(latest_item.get("workflow_state")):
        canonical["workflow_state"] = latest_item.get("workflow_state")
    if "current_due_date" in columns:
        canonical["current_due_date"] = latest_item.get("current_due_date")

    if any(
        str(item.get("workflow_state") or "").strip().casefold().replace(" ", "_")
        == "restricted_contact"
        for item in ordered
    ):
        canonical["workflow_state"] = "restricted_contact"

    effective_proj = proj if proj else next(
        (
            str(r.get("project_ref_code") or "").strip()
            for r in ordered
            if not _is_empty(r.get("project_ref_code"))
        ),
        None,
    )

    cluster_audits: list[dict[str, Any]] = []
    for dup in ordered[1:]:
        urgency = dup.get("current_urgency")
        if urgency is None or pd.isna(urgency):
            urgency = dup.get("is_urgent_replacement")
        if str(urgency or "").strip() == "Urgent":
            canonical["current_urgency"] = "Urgent"

        canonical_channel = (
            canonical.get("enquiry_channel_at_t0")
            if not _is_empty(canonical.get("enquiry_channel_at_t0"))
            else canonical.get("source")
        )
        merged_channel = (
            dup.get("enquiry_channel_at_t0")
            if not _is_empty(dup.get("enquiry_channel_at_t0"))
            else dup.get("source")
        )

        cluster_audits.append(
            {
                "canonical_enquiry_id": canonical["enquiry_id"],
                "merged_enquiry_id": dup["enquiry_id"],
                "surviving_enquiry_id": canonical["enquiry_id"],
                "duplicate_enquiry_id": dup["enquiry_id"],
                "account_key": acct,
                "product_family": prod,
                "project_ref_code": effective_proj,
                "canonical_channel": canonical_channel,
                "merged_channel": merged_channel,
                "canonical_t0_time": canonical["t0_time"],
                "merged_t0_time": dup["t0_time"],
                "merged_at": now_iso,
                "merge_reason": merge_reason_builder(canonical, dup),
            }
        )
    return canonical, cluster_audits


def _resolve_uncertain_cluster(
    cluster_items: list[dict[str, Any]],
    acct: str,
    prod: str,
    proj: str | None,
    conflict_reason: str,
    columns: list[str],
    now_iso: str,
    decisions_map: dict[tuple[str, str], dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    n = len(cluster_items)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        id_i = str(cluster_items[i].get("enquiry_id") or "").strip()
        for j in range(i + 1, n):
            id_j = str(cluster_items[j].get("enquiry_id") or "").strip()
            meta = decisions_map.get(_normalize_pair(id_i, id_j))
            if meta and meta.get("decision") == "MERGE":
                union(i, j)

    comp_map: dict[int, list[dict[str, Any]]] = {}
    for idx, row in enumerate(cluster_items):
        comp_map.setdefault(find(idx), []).append(row)

    components = [
        sorted(comp, key=lambda r: (_parse_iso(r.get("t0_time")), str(r.get("enquiry_id") or "")))
        for comp in comp_map.values()
    ]
    components.sort(
        key=lambda comp: (_parse_iso(comp[0].get("t0_time")), str(comp[0].get("enquiry_id") or ""))
    )

    clean_out: list[dict[str, Any]] = []
    audit_out: list[dict[str, Any]] = []
    steward_out: list[dict[str, Any]] = []

    for comp in components:
        if len(comp) == 1:
            clean_out.append(dict(comp[0]))
            continue

        comp_ids = [str(r.get("enquiry_id") or "").strip() for r in comp]

        def _steward_reason(canonical: dict[str, Any], dup: dict[str, Any]) -> str:
            c_id = str(canonical.get("enquiry_id") or "").strip()
            d_id = str(dup.get("enquiry_id") or "").strip()
            meta = decisions_map.get(_normalize_pair(c_id, d_id))
            if not meta or meta.get("decision") != "MERGE":
                for other_id in comp_ids:
                    if other_id != d_id:
                        cand = decisions_map.get(_normalize_pair(d_id, other_id))
                        if cand and cand.get("decision") == "MERGE":
                            meta = cand
                            break
            decided_by = (meta or {}).get("decided_by") or "DATA_STEWARD"
            reason = (meta or {}).get("reason") or "Steward confirmed duplicate"
            return (
                f"Steward confirmed MERGE by {decided_by} ({reason}) "
                f"into canonical {canonical['enquiry_id']} "
                f"(preserved earliest t0: {canonical['t0_time']})"
            )

        canonical, comp_audits = _merge_cluster(
            comp, acct, prod, proj, columns, now_iso, _steward_reason
        )
        clean_out.append(canonical)
        audit_out.extend(comp_audits)

    if len(components) > 1:
        anchor_comp = components[0]
        anchor_id = str(anchor_comp[0].get("enquiry_id") or "")
        for other_comp in components[1:]:
            kept_separate = False
            for a_row in anchor_comp:
                a_id = str(a_row.get("enquiry_id") or "").strip()
                for b_row in other_comp:
                    b_id = str(b_row.get("enquiry_id") or "").strip()
                    meta = decisions_map.get(_normalize_pair(a_id, b_id))
                    if meta and meta.get("decision") == "KEEP_SEPARATE":
                        kept_separate = True
                        break
                if kept_separate:
                    break
            if not kept_separate:
                steward_out.append(
                    {
                        "enquiry_id_a": anchor_id,
                        "enquiry_id_b": str(other_comp[0].get("enquiry_id") or ""),
                        "account_key": acct,
                        "product_family": prod,
                        "conflict_reason": conflict_reason,
                        "status": "DATA_STEWARD",
                        "created_at": now_iso,
                    }
                )

    return clean_out, audit_out, steward_out


def deduplicate_dataframe_with_steward(
    raw_df: pd.DataFrame,
    steward_decisions: dict[tuple[str, str], dict[str, Any]] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Hợp nhất định danh đa kênh (PLPT-15 + CF-09):
    - Không gộp hồ sơ đang mở vào hồ sơ Closed/withdrawn.
    - Hai hồ sơ đang mở cùng (account_key, product_family) trong <= 60 ngày:
      + Khác project_ref_code (cả 2 đều khác rỗng) -> giữ 2 hồ sơ độc lập.
      + Một bên thiếu project_ref_code (một bên có, một bên rỗng) -> đưa vào steward_review_queue (DATA_STEWARD), không tự gộp.
      + Xung đột is_urgent_replacement hoặc spec_completeness (Full vs Minimal) -> đưa vào steward_review_queue (DATA_STEWARD), không tự gộp.
      + Khác kênh và khớp khóa, không xung đột -> gộp theo CF-07.
    """
    audit_columns = [
        "canonical_enquiry_id",
        "merged_enquiry_id",
        "surviving_enquiry_id",
        "duplicate_enquiry_id",
        "account_key",
        "product_family",
        "project_ref_code",
        "canonical_channel",
        "merged_channel",
        "canonical_t0_time",
        "merged_t0_time",
        "merged_at",
        "merge_reason",
    ]
    steward_columns = [
        "enquiry_id_a",
        "enquiry_id_b",
        "account_key",
        "product_family",
        "conflict_reason",
        "status",
        "created_at",
    ]

    if raw_df.empty:
        return (
            raw_df.copy(),
            pd.DataFrame(columns=audit_columns),
            pd.DataFrame(columns=steward_columns),
        )

    df = raw_df.copy()
    if "current_urgency" not in df.columns:
        df["current_urgency"] = None
    has_project_ref = "project_ref_code" in df.columns
    columns = list(df.columns)

    records = df.to_dict(orient="records")
    inactive_records: list[dict[str, Any]] = []
    active_records: list[dict[str, Any]] = []
    for row in records:
        state = str(row.get("workflow_state") or "").strip().lower()
        if state in INACTIVE_STATES:
            inactive_records.append(dict(row))
        else:
            active_records.append(row)

    active_records.sort(
        key=lambda r: (
            _parse_iso(r.get("t0_time")),
            str(r.get("enquiry_id") or ""),
        )
    )

    # Nhóm trước theo (account_key, product_family)
    acct_prod_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in active_records:
        acct = str(row.get("account_key") or "").strip()
        prod = str(row.get("product_family") or "").strip()
        acct_prod_groups.setdefault((acct, prod), []).append(row)

    clean_records: list[dict[str, Any]] = list(inactive_records)
    audit_rows: list[dict[str, Any]] = []
    steward_rows: list[dict[str, Any]] = []
    now_iso = datetime.now(VN_TZ).isoformat(timespec="seconds")
    decisions_map: dict[tuple[str, str], dict[str, Any]] = {}
    if steward_decisions:
        for (id_a, id_b), meta in steward_decisions.items():
            decisions_map[_normalize_pair(id_a, id_b)] = {
                **meta,
                "decision": str(meta.get("decision") or "").strip().upper(),
            }

    for (acct, prod), group_items in acct_prod_groups.items():
        windows = _split_60d_windows(group_items)
        for window_items in windows:
            if len(window_items) == 1:
                clean_records.append(dict(window_items[0]))
                continue

            proj_values = [
                str(r.get("project_ref_code") or "").strip()
                if (has_project_ref and not _is_empty(r.get("project_ref_code")))
                else ""
                for r in window_items
            ]
            has_non_empty_proj = any(p != "" for p in proj_values)
            has_empty_proj = any(p == "" for p in proj_values)

            # CF-09: Một bên có project_ref_code, một bên thiếu trong cùng 60 ngày -> DATA_STEWARD (hoặc áp quyết định Steward)
            if has_non_empty_proj and has_empty_proj:
                c_out, a_out, s_out = _resolve_uncertain_cluster(
                    window_items,
                    acct,
                    prod,
                    None,
                    "Missing project_ref_code on one side within 60-day window",
                    columns,
                    now_iso,
                    decisions_map,
                )
                clean_records.extend(c_out)
                audit_rows.extend(a_out)
                steward_rows.extend(s_out)
                continue

            # Tách theo project_ref_code (nếu khác nhau và đều khác rỗng -> giữ độc lập)
            subgroups: dict[str, list[dict[str, Any]]] = {}
            for r, p in zip(window_items, proj_values):
                subgroups.setdefault(p, []).append(r)

            for proj, items in subgroups.items():
                if len(items) == 1:
                    clean_records.append(dict(items[0]))
                    continue

                conflict_reason = _detect_cluster_conflict(items)
                if conflict_reason is not None:
                    c_out, a_out, s_out = _resolve_uncertain_cluster(
                        items,
                        acct,
                        prod,
                        proj if proj else None,
                        conflict_reason,
                        columns,
                        now_iso,
                        decisions_map,
                    )
                    clean_records.extend(c_out)
                    audit_rows.extend(a_out)
                    steward_rows.extend(s_out)
                    continue

                # Không xung đột -> gộp theo CF-07
                canonical, cluster_audits = _merge_cluster(
                    items,
                    acct,
                    prod,
                    proj if proj else None,
                    columns,
                    now_iso,
                    lambda c, _d: (
                        f"Multi-channel duplicate merged into canonical {c['enquiry_id']} "
                        f"(preserved earliest t0: {c['t0_time']})"
                    ),
                )
                audit_rows.extend(cluster_audits)
                clean_records.append(canonical)

    clean_df = pd.DataFrame(clean_records, columns=columns)
    merge_logs_df = pd.DataFrame(audit_rows, columns=audit_columns)
    steward_df = pd.DataFrame(steward_rows, columns=steward_columns)
    return clean_df, merge_logs_df, steward_df


def deduplicate_dataframe(raw_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Giữ nguyên chữ ký hàm tương thích ngược với bộ test cũ."""
    clean_df, merge_logs_df, _ = deduplicate_dataframe_with_steward(raw_df)
    return clean_df, merge_logs_df


def init_dedup_tables(conn: sqlite3.Connection) -> None:
    """
    Khởi tạo bảng clean_enquiries (giữ nguyên PK & schema),
    bảng merge_audit_log, VIEW merge_logs và bảng steward_review_queue (CF-09).
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS clean_enquiries (
            enquiry_id TEXT PRIMARY KEY,
            account_key TEXT NOT NULL,
            cohort TEXT,
            source TEXT,
            t0_time TEXT NOT NULL,
            extraction_time TEXT NOT NULL,
            product_family TEXT NOT NULL,
            project_ref_code TEXT,
            spec_completeness TEXT,
            is_urgent_replacement TEXT,
            contract_due_date TEXT,
            workflow_state TEXT,
            industry_at_t0 TEXT,
            enquiry_channel_at_t0 TEXT,
            region_at_t0 TEXT,
            account_age_days_at_t0 INTEGER,
            prior_purchase_count_at_t0 INTEGER,
            estimated_value_band_at_t0 TEXT,
            feature_event_time TEXT,
            feature_available_at TEXT
        )
        """
    )
    existing_clean_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(clean_enquiries)").fetchall()
    }
    for column in ("project_ref_code", "current_urgency", "current_due_date"):
        if column not in existing_clean_cols:
            conn.execute(f"ALTER TABLE clean_enquiries ADD COLUMN {column} TEXT")

    existing = conn.execute(
        "SELECT type FROM sqlite_master WHERE name='merge_logs'"
    ).fetchone()
    if existing:
        if existing[0] == "table":
            conn.execute("DROP TABLE merge_logs")
        elif existing[0] == "view":
            conn.execute("DROP VIEW merge_logs")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS merge_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            canonical_enquiry_id TEXT NOT NULL,
            merged_enquiry_id TEXT NOT NULL,
            surviving_enquiry_id TEXT,
            duplicate_enquiry_id TEXT,
            account_key TEXT NOT NULL,
            product_family TEXT NOT NULL,
            project_ref_code TEXT,
            canonical_channel TEXT,
            merged_channel TEXT,
            canonical_t0_time TEXT NOT NULL,
            merged_t0_time TEXT NOT NULL,
            merged_at TEXT NOT NULL,
            merge_reason TEXT
        )
        """
    )
    conn.execute("CREATE VIEW merge_logs AS SELECT * FROM merge_audit_log")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS steward_review_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id_a TEXT NOT NULL,
            enquiry_id_b TEXT NOT NULL,
            account_key TEXT NOT NULL,
            product_family TEXT NOT NULL,
            conflict_reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'DATA_STEWARD',
            created_at TEXT NOT NULL
        )
        """
    )
    _ensure_steward_decisions_table(conn)
    conn.commit()


def _ensure_steward_decisions_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS steward_merge_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            enquiry_id_a TEXT NOT NULL,
            enquiry_id_b TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('MERGE', 'KEEP_SEPARATE')),
            reason TEXT NOT NULL,
            decided_by TEXT NOT NULL,
            decided_at TEXT NOT NULL,
            UNIQUE(enquiry_id_a, enquiry_id_b)
        )
        """
    )


def _load_steward_decisions(conn: sqlite3.Connection) -> dict[tuple[str, str], dict[str, Any]]:
    _ensure_steward_decisions_table(conn)
    rows = conn.execute(
        """
        SELECT enquiry_id_a, enquiry_id_b, decision, reason, decided_by, decided_at
        FROM steward_merge_decisions
        """
    ).fetchall()
    return {
        _normalize_pair(r[0], r[1]): {
            "decision": str(r[2]).strip().upper(),
            "reason": str(r[3] or "").strip(),
            "decided_by": str(r[4] or "").strip(),
            "decided_at": str(r[5] or "").strip(),
        }
        for r in rows
    }


def record_steward_merge_decision(
    db_path: str | Path | None,
    enquiry_id_a: str,
    enquiry_id_b: str,
    decision: str,
    reason: str,
    decided_by: str,
) -> dict[str, Any]:
    """Lưu bền vững quyết định MERGE / KEEP_SEPARATE của Data Steward theo cặp ID chuẩn hóa."""
    id_a = str(enquiry_id_a or "").strip()
    id_b = str(enquiry_id_b or "").strip()
    if not id_a or not id_b:
        raise ValueError("enquiry_id_a và enquiry_id_b không được để trống.")
    if id_a == id_b:
        raise ValueError("enquiry_id_a và enquiry_id_b phải là 2 hồ sơ khác nhau.")

    norm_decision = str(decision or "").strip().upper()
    if norm_decision not in VALID_STEWARD_DECISIONS:
        raise ValueError(
            f"decision không hợp lệ: {decision!r}. Chỉ chấp nhận {sorted(VALID_STEWARD_DECISIONS)}."
        )

    norm_reason = str(reason or "").strip()
    if not norm_reason:
        raise ValueError("reason không được để trống.")

    norm_decided_by = str(decided_by or "").strip()
    if not norm_decided_by:
        raise ValueError("decided_by không được để trống.")

    norm_a, norm_b = _normalize_pair(id_a, id_b)
    now_iso = datetime.now(VN_TZ).isoformat(timespec="seconds")
    target_db = str(db_path or _default_db_path())

    with contextlib.closing(sqlite3.connect(target_db)) as conn:
        with conn:
            _ensure_steward_decisions_table(conn)
            conn.execute(
                """
                INSERT INTO steward_merge_decisions (
                    enquiry_id_a, enquiry_id_b, decision, reason, decided_by, decided_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(enquiry_id_a, enquiry_id_b) DO UPDATE SET
                    decision = excluded.decision,
                    reason = excluded.reason,
                    decided_by = excluded.decided_by,
                    decided_at = excluded.decided_at
                """,
                (norm_a, norm_b, norm_decision, norm_reason, norm_decided_by, now_iso),
            )

    return {
        "enquiry_id_a": norm_a,
        "enquiry_id_b": norm_b,
        "decision": norm_decision,
        "reason": norm_reason,
        "decided_by": norm_decided_by,
        "decided_at": now_iso,
    }


def deduplicate_enquiries(db_path: str | Path | None = None) -> dict[str, Any]:
    """
    Đọc raw_enquiries từ SQLite, chạy deduplicate_dataframe_with_steward,
    cập nhật clean_enquiries, merge_audit_log và steward_review_queue trong một transaction BEGIN IMMEDIATE.
    """
    target_db = str(db_path or _default_db_path())

    with contextlib.closing(sqlite3.connect(target_db)) as conn:
        with conn:
            init_dedup_tables(conn)
            conn.execute("BEGIN IMMEDIATE")
            raw_columns = {row[1] for row in conn.execute("PRAGMA table_info(raw_enquiries)")}
            where = "WHERE quarantined_at IS NULL" if "quarantined_at" in raw_columns else ""
            raw_df = pd.read_sql_query(f"SELECT * FROM raw_enquiries {where}", conn)
            steward_decisions = _load_steward_decisions(conn)
            clean_df, merge_logs_df, steward_df = deduplicate_dataframe_with_steward(
                raw_df,
                steward_decisions=steward_decisions,
            )

            table_cols = [
                row[1] for row in conn.execute("PRAGMA table_info(clean_enquiries)").fetchall()
            ]
            for col in table_cols:
                if col not in clean_df.columns:
                    clean_df[col] = None
            clean_insert_df = clean_df[table_cols]

            for table, frame in (
                ("clean_enquiries", clean_insert_df),
                ("merge_audit_log", merge_logs_df),
                ("steward_review_queue", steward_df),
            ):
                conn.execute(f"DELETE FROM {table}")
                if not frame.empty:
                    columns = ", ".join(frame.columns)
                    placeholders = ", ".join("?" for _ in frame.columns)
                    rows = frame.astype(object).where(frame.notna(), None)
                    conn.executemany(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})",
                                     rows.itertuples(index=False, name=None))
            conn.commit()

            clean_count = int(len(clean_df))
            raw_count = int(len(raw_df))
            dup_count = int(len(merge_logs_df))
            steward_count = int(len(steward_df))
            audit_count = int(
                conn.execute("SELECT COUNT(*) FROM merge_audit_log").fetchone()[0]
            )
            logs_count = int(
                conn.execute("SELECT COUNT(*) FROM merge_logs").fetchone()[0]
            )

    return {
        "status": "SUCCESS",
        "raw_count": raw_count,
        "clean_count": clean_count,
        "duplicates_count": dup_count,
        "merged_count": dup_count,
        "steward_review_count": steward_count,
        "merge_logs_count": logs_count,
        "merge_audit_log_count": audit_count,
        "math_check_passed": (raw_count - clean_count == dup_count),
    }


def run_deduplication(db_path: str | Path | None = None) -> dict[str, Any]:
    """Alias tương thích cho các script gọi run_deduplication."""
    return deduplicate_enquiries(db_path=db_path)


if __name__ == "__main__":
    summary = deduplicate_enquiries()
    print(
        f"[PLPT-15] Deduplication complete: "
        f"raw={summary['raw_count']}, "
        f"clean={summary['clean_count']}, "
        f"merged={summary['duplicates_count']}, "
        f"steward_review={summary['steward_review_count']}"
    )


