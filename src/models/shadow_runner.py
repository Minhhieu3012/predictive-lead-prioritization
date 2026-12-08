"""PLPT-26 / PLPT-56 / CF-06: Shadow Batch Scoring Runner Isolated from outcome_events."""

import contextlib
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
import uuid

import numpy as np
import pandas as pd

from src.features.pre_t0_store import build_pre_t0_features, guard_no_outcome_join
from src.models.train_candidates import RegularizedLogisticRegressionModel, TabularPreprocessor

VN_TZ = timezone(timedelta(hours=7))
SHADOW_SCORING_MODE = "SHADOW_ONLY"
DEFAULT_LOCKED_SERVING_MODE = "RULES_BASELINE"


def run_shadow_batch(
    db_path: str | Path,
    manifest_path: str | Path,
    model: RegularizedLogisticRegressionModel,
    preprocessor: TabularPreprocessor,
    *,
    requested_tables: list[str] | None = None,
    persist_logs: bool = False,
) -> pd.DataFrame:
    """
    Chạy chấm điểm ngầm (Shadow Scoring) tách biệt hoàn toàn khỏi hàng đợi phục vụ chính:
    - CHỈ được phép đọc `clean_enquiries` + `pre_t0_store` + `manifest.json`.
    - Tuyệt đối KHÔNG truy vấn `outcome_events` hoặc `raw_outcomes` (nâng LeakageError nếu cố tình).
    - Không thay đổi thứ tự hàng đợi đang hiển thị cho Sales (`is_visible_to_staff = False`).
    """
    if requested_tables:
        for tbl in requested_tables:
            if "outcome" in tbl.lower():
                guard_no_outcome_join(["label"])

    m_path = Path(manifest_path)
    if not m_path.exists():
        raise FileNotFoundError(f"Manifest not found: {m_path}")
    manifest = json.loads(m_path.read_text(encoding="utf-8"))

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            df = pd.read_sql_query(
                "SELECT * FROM clean_enquiries WHERE COALESCE(LOWER(TRIM(workflow_state)), '') NOT IN ('closed', 'withdrawn')",
                conn,
            )

    empty_cols = [
        "enquiry_id",
        "shadow_score",
        "model_score",
        "model_version",
        "scoring_mode",
        "serving_mode_locked",
        "is_visible_to_staff",
        "scored_at",
    ]
    if df.empty:
        return pd.DataFrame(columns=empty_cols)

    guard_no_outcome_join(list(df.columns))
    feat_df, _ = build_pre_t0_features(df, strict_leakage=True)
    x_mat = preprocessor.transform(feat_df)
    scores = model.predict_scores(x_mat)
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    locked_mode = str(manifest.get("serving_mode_locked", DEFAULT_LOCKED_SERVING_MODE))

    out = pd.DataFrame(
        {
            "enquiry_id": feat_df["enquiry_id"].astype(str),
            "shadow_score": scores,
            "model_score": scores,
            "model_version": str(manifest.get("model_version", "unknown")),
            "scoring_mode": SHADOW_SCORING_MODE,
            "serving_mode_locked": locked_mode,
            "is_visible_to_staff": False,
            "scored_at": now_iso,
        }
    )

    if persist_logs:
        persist_shadow_scores(db_path, out)

    return out


def ensure_shadow_score_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS shadow_score_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_run_id TEXT,
            enquiry_id TEXT NOT NULL,
            shadow_score REAL NOT NULL,
            model_version TEXT NOT NULL,
            scoring_mode TEXT NOT NULL DEFAULT 'SHADOW_ONLY',
            serving_mode_locked TEXT NOT NULL DEFAULT 'RULES_BASELINE',
            is_visible_to_staff INTEGER NOT NULL DEFAULT 0,
            scored_at TEXT NOT NULL
        )
        """
    )
    existing_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(shadow_score_logs)").fetchall()
    }
    if "batch_run_id" not in existing_cols:
        conn.execute("ALTER TABLE shadow_score_logs ADD COLUMN batch_run_id TEXT")


def persist_shadow_scores(
    db_path: str | Path,
    shadow_df: pd.DataFrame,
    *,
    batch_run_id: str | None = None,
) -> int:
    """Lưu điểm chạy ngầm vào bảng `shadow_score_logs` phục vụ giám sát hậu kiểm."""
    if shadow_df.empty:
        return 0

    enq_col = shadow_df["enquiry_id"].astype(str).tolist()
    score_col = pd.to_numeric(shadow_df["shadow_score"], errors="raise").astype(float).tolist()
    if any(not np.isfinite(s) for s in score_col):
        raise ValueError("FAILED_PARTIAL: Tồn tại điểm shadow_score không hữu hạn (NaN/Inf); từ chối lưu.")
    ver_col = shadow_df["model_version"].astype(str).tolist()
    mode_col = (
        shadow_df["scoring_mode"].astype(str).tolist()
        if "scoring_mode" in shadow_df.columns
        else [SHADOW_SCORING_MODE] * len(enq_col)
    )
    lock_col = (
        shadow_df["serving_mode_locked"].astype(str).tolist()
        if "serving_mode_locked" in shadow_df.columns
        else [DEFAULT_LOCKED_SERVING_MODE] * len(enq_col)
    )
    ts_col = shadow_df["scored_at"].astype(str).tolist()
    run_id_col = (
        [batch_run_id] * len(enq_col)
        if batch_run_id is not None
        else (
            shadow_df["batch_run_id"].astype(str).tolist()
            if "batch_run_id" in shadow_df.columns
            else [None] * len(enq_col)
        )
    )

    rows: list[tuple[Any, ...]] = [
        (rid, eid, sc, ver, mode, locked, 0, scored_at)
        for rid, eid, sc, ver, mode, locked, scored_at in zip(
            run_id_col, enq_col, score_col, ver_col, mode_col, lock_col, ts_col
        )
    ]
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_shadow_score_table(conn)
            conn.executemany(
                """
                INSERT INTO shadow_score_logs (
                    batch_run_id, enquiry_id, shadow_score, model_version, scoring_mode,
                    serving_mode_locked, is_visible_to_staff, scored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()
    return len(rows)


# Alias hỗ trợ tên hàm rõ nghĩa shadow scoring
score_shadow_batch = run_shadow_batch



BATCH_SLA_SECONDS = 900.0  # OPS-02: <= 15 phút cho tối đa 5.000 bản ghi


def ensure_batch_run_table(conn: sqlite3.Connection) -> None:
    """PLPT-64 / OPS-02: Tạo bảng batch_run_logs theo dõi batch_run_id nguyên tử, thời lượng và trạng thái lô chạy ngầm."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS batch_run_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_run_id TEXT,
            batch_type TEXT NOT NULL DEFAULT 'SHADOW_SCORING',
            status TEXT NOT NULL,
            total_records INTEGER NOT NULL,
            processed_records INTEGER NOT NULL,
            failed_records INTEGER NOT NULL DEFAULT 0,
            duration_seconds REAL NOT NULL,
            sla_limit_seconds REAL NOT NULL DEFAULT 900.0,
            sla_met INTEGER NOT NULL,
            model_version TEXT NOT NULL,
            error_detail TEXT,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL
        )
        """
    )
    existing_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(batch_run_logs)").fetchall()
    }
    if "batch_run_id" not in existing_cols:
        conn.execute("ALTER TABLE batch_run_logs ADD COLUMN batch_run_id TEXT")


def get_latest_batch_run_status(db_path: str | Path) -> dict[str, Any]:
    """
    OPS-02: Đọc dòng mới nhất từ `batch_run_logs` để phục vụ bộ định tuyến phục vụ (`serving_router`).
    Trả về ít nhất: {"status": ..., "batch_run_id": ..., "failed_partial": bool}.
    """
    p = Path(db_path)
    empty_status: dict[str, Any] = {
        "status": None,
        "batch_run_id": None,
        "failed_partial": False,
        "total_records": 0,
        "processed_records": 0,
        "failed_records": 0,
        "duration_seconds": None,
        "sla_met": None,
        "finished_at": None,
        "error_detail": None,
    }
    if not p.exists():
        return empty_status
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='batch_run_logs'"
        ).fetchone()
        if not has_tbl:
            return empty_status
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT * FROM batch_run_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return empty_status
        row_dict = dict(row)
        status_val = str(row_dict.get("status") or "").strip().upper() or None
        run_id = row_dict.get("batch_run_id") or f"batch-{row_dict.get('id')}"
        return {
            "status": status_val,
            "batch_run_id": str(run_id),
            "failed_partial": status_val == "FAILED_PARTIAL",
            "total_records": int(row_dict.get("total_records") or 0),
            "processed_records": int(row_dict.get("processed_records") or 0),
            "failed_records": int(row_dict.get("failed_records") or 0),
            "duration_seconds": row_dict.get("duration_seconds"),
            "sla_met": bool(row_dict.get("sla_met")) if row_dict.get("sla_met") is not None else None,
            "finished_at": row_dict.get("finished_at"),
            "error_detail": row_dict.get("error_detail"),
        }


def _count_eligible_shadow_records(db_path: str | Path) -> int:
    p = Path(db_path)
    if not p.exists():
        return 0
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='clean_enquiries'"
        ).fetchone()
        if not has_tbl:
            return 0
        row = conn.execute(
            "SELECT COUNT(*) FROM clean_enquiries WHERE COALESCE(LOWER(TRIM(workflow_state)), '') NOT IN ('closed', 'withdrawn')"
        ).fetchone()
        return int(row[0]) if row else 0


def run_shadow_batch_with_audit(
    db_path: str | Path,
    manifest_path: str | Path,
    model: RegularizedLogisticRegressionModel,
    preprocessor: TabularPreprocessor,
    *,
    requested_tables: list[str] | None = None,
    simulate_partial_failure: bool = False,
) -> dict[str, Any]:
    """
    PLPT-64 / OPS-02: Chạy chấm điểm ngầm kèm batch_run_id nguyên tử & ghi batch_run_logs (SLA <= 15p/5.000 dòng).
    Chặn tuyệt đối FAILED_PARTIAL:
    - Tự phát hiện lỗi một phần thực tế (tồn tại điểm NaN/không hữu hạn hoặc số bản ghi chấm được < tổng bản ghi hợp lệ)
      bên cạnh cờ `simulate_partial_failure=True`.
    - Khi xảy ra FAILED_PARTIAL: giữ nguyên `total_records` và `failed_records` trung thực, KHÔNG gọi `persist_shadow_scores`
      (`scores_persisted=False`), và ghi rõ trạng thái `FAILED_PARTIAL` vào `batch_run_logs`.
    """
    import time
    t_start = time.perf_counter()
    now_dt = datetime.now(VN_TZ).replace(microsecond=0)
    started_iso = now_dt.isoformat()
    batch_run_id = f"SHADOW-{now_dt.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}"
    m_path = Path(manifest_path)
    manifest = json.loads(m_path.read_text(encoding="utf-8")) if m_path.exists() else {}
    model_version = str(manifest.get("model_version", "unknown"))

    expected_records = _count_eligible_shadow_records(db_path)
    total_records = expected_records
    processed = 0
    failed = 0
    scores_persisted = False
    err_detail: str | None = None

    try:
        shadow_df = run_shadow_batch(
            db_path,
            manifest_path,
            model,
            preprocessor,
            requested_tables=requested_tables,
            persist_logs=False,
        )
        scored_count = int(len(shadow_df))
        total_records = max(expected_records, scored_count)

        invalid_scores_count = 0
        if scored_count > 0 and "shadow_score" in shadow_df.columns:
            numeric_scores = pd.to_numeric(shadow_df["shadow_score"], errors="coerce")
            invalid_mask = ~np.isfinite(numeric_scores.to_numpy(dtype=float))
            invalid_scores_count = int(invalid_mask.sum())
        elif scored_count > 0:
            invalid_scores_count = scored_count

        missing_records_count = max(0, expected_records - scored_count)
        actual_failed_records = invalid_scores_count + missing_records_count
        valid_scored_records = max(0, scored_count - invalid_scores_count)

        if actual_failed_records > 0:
            status = "FAILED_PARTIAL"
            failed = actual_failed_records
            processed = valid_scored_records
            scores_persisted = False
            err_detail = (
                f"FAILED_PARTIAL: Phát hiện {invalid_scores_count} điểm NaN/không hữu hạn và "
                f"{missing_records_count} bản ghi bị rớt trên tổng {total_records} bản ghi hợp lệ "
                f"(batch_run_id={batch_run_id}); hủy lưu điểm để bảo toàn hàng đợi."
            )
        elif simulate_partial_failure and total_records > 0:
            status = "FAILED_PARTIAL"
            failed = 1
            processed = max(0, total_records - failed)
            scores_persisted = False
            err_detail = (
                f"FAILED_PARTIAL: Lỗi một phần lô chấm điểm ngầm (batch_run_id={batch_run_id}), "
                f"hủy ghi nhận để bảo toàn hàng đợi."
            )
        else:
            if total_records > 0:
                persist_shadow_scores(db_path, shadow_df, batch_run_id=batch_run_id)
                scores_persisted = True
            status = "SUCCESS"
            processed = total_records
            failed = 0
            err_detail = None

        duration = round(time.perf_counter() - t_start, 4)
        sla_met = duration <= BATCH_SLA_SECONDS
    except Exception as exc:
        duration = round(time.perf_counter() - t_start, 4)
        sla_met = duration <= BATCH_SLA_SECONDS
        status = "FAILED_PARTIAL" if "FAILED_PARTIAL" in str(exc) else "FAILED"
        err_detail = str(exc)
        total_records = expected_records
        processed = 0
        failed = expected_records if expected_records > 0 else 1
        scores_persisted = False

    finished_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_batch_run_table(conn)
            conn.execute(
                """
                INSERT INTO batch_run_logs (
                    batch_run_id, batch_type, status, total_records, processed_records, failed_records,
                    duration_seconds, sla_limit_seconds, sla_met, model_version,
                    error_detail, started_at, finished_at
                ) VALUES (?, 'SHADOW_SCORING', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_run_id,
                    status,
                    total_records,
                    processed,
                    failed,
                    duration,
                    BATCH_SLA_SECONDS,
                    1 if sla_met else 0,
                    model_version,
                    err_detail,
                    started_iso,
                    finished_iso,
                ),
            )
            conn.commit()

    return {
        "batch_run_id": batch_run_id,
        "status": status,
        "total_records": total_records,
        "processed_records": processed,
        "failed_records": failed,
        "duration_seconds": duration,
        "sla_limit_seconds": BATCH_SLA_SECONDS,
        "sla_met": sla_met,
        "model_version": model_version,
        "error_detail": err_detail,
        "scores_persisted": scores_persisted,
    }

