"""Technical Spec 11 (OPS 06, OPS 08): Daily Data Drift, Missingness & Coverage Monitor."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

MISSINGNESS_RISE_THRESHOLD_PP = 10.0
MIN_SCORE_COVERAGE_PCT = 90.0
MATURITY_DAYS = 60
MATURE_HORIZON_DAYS = MATURITY_DAYS
VN_TZ = timezone(timedelta(hours=7))

APPROVED_PRE_T0_FEATURES = [
    "spec_completeness",
    "contract_due_date",
    "industry_at_t0",
    "account_age_days_at_t0",
    "prior_purchase_count_at_t0",
    "product_family",
]

DEFAULT_BASELINE_PATH = Path("artifacts/reference/drift_reference_baseline.json")


def load_reference_baseline(
    columns: list[str] | None = None,
    baseline_path: Path = DEFAULT_BASELINE_PATH,
) -> dict[str, float]:
    """Đọc reference baseline được phê duyệt; fallback 0.0 nếu chưa có file."""
    base: dict[str, float] = {}
    if baseline_path.exists():
        with open(baseline_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
            ref = data.get("feature_missing_pct", {})
            if isinstance(ref, dict):
                base = {str(k): float(v) for k, v in ref.items()}
    for col in (columns or APPROVED_PRE_T0_FEATURES):
        base.setdefault(col, 0.0)
    return base


def _compute_col_missing_pct(series: pd.Series) -> float:
    if len(series) == 0:
        return 0.0
    is_null = series.isna()
    stripped = series.fillna("").astype(str).str.strip().str.lower()
    is_null = is_null | stripped.isin(["", "null", "none", "nan", "unknown"])
    return round(float(is_null.mean() * 100.0), 2)


def persist_monitoring_snapshot(
    db_path: Path,
    snapshot: dict[str, Any],
    alerts: list[dict[str, Any]],
) -> None:
    """Lưu lịch sử snapshot & investigation alerts vào SQLite (OPS 06)."""
    if not db_path.exists():
        return
    with sqlite3.connect(str(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS daily_drift_snapshots (
                snapshot_date TEXT PRIMARY KEY,
                daily_volume INTEGER NOT NULL,
                score_coverage_pct REAL NOT NULL,
                missingness_json TEXT NOT NULL,
                channel_mix_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS drift_investigation_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date TEXT NOT NULL,
                alert_code TEXT NOT NULL,
                feature_name TEXT,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'OPEN',
                created_at TEXT NOT NULL
            );
            """
        )
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO daily_drift_snapshots
            (snapshot_date, daily_volume, score_coverage_pct, missingness_json, channel_mix_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                snapshot["as_of_date"],
                int(snapshot["daily_volume"]),
                float(snapshot["score_coverage_pct"]),
                json.dumps(snapshot.get("missingness_table", [])),
                json.dumps(snapshot.get("channel_mix_pct", {})),
                now_iso,
            ),
        )
        conn.execute(
            "DELETE FROM drift_investigation_alerts WHERE snapshot_date = ?",
            (snapshot["as_of_date"],),
        )
        for alert in alerts:
            conn.execute(
                """
                INSERT INTO drift_investigation_alerts
                (snapshot_date, alert_code, feature_name, message, status, created_at)
                VALUES (?, ?, ?, ?, 'OPEN', ?)
                """,
                (
                    snapshot["as_of_date"],
                    alert["code"],
                    alert.get("feature"),
                    alert["message"],
                    now_iso,
                ),
            )
        conn.commit()


def compute_daily_monitoring_snapshot(
    enquiries_df: pd.DataFrame,
    reference_missingness_pct: dict[str, float] | None = None,
    as_of_date: str | None = None,
    scored_column: str | None = None,
) -> dict[str, Any]:
    """Tính toán daily volume, per-feature missingness delta, coverage và channel mix."""
    snap_date = as_of_date or datetime.now(timezone.utc).date().isoformat()
    total_rows = int(len(enquiries_df))

    if total_rows == 0:
        return {
            "as_of_date": snap_date,
            "daily_volume": 0,
            "score_coverage_pct": 0.0,
            "unscored_count": 0,
            "unscored_rate_pct": 0.0,
            "source_mix_pct": {},
            "missingness_pct": {},
            "missingness_delta_pp": {},
            "missingness_table": [],
            "channel_mix_pct": {},
            "alerts": [
                {
                    "code": "VOLUME_ZERO",
                    "detail": "Khối lượng hồ sơ trong ngày bằng 0; cần kiểm tra pipeline import.",
                }
            ],
            "investigation_triggered": True,
            "recommended_fallback_to_rules": True,
            "auto_retrain_allowed": False,
            "auto_retrain_enabled": False,
        }

    ref_map = reference_missingness_pct if reference_missingness_pct is not None else load_reference_baseline(list(enquiries_df.columns))
    target_cols = [c for c in APPROVED_PRE_T0_FEATURES if c in enquiries_df.columns]
    if not target_cols:
        target_cols = [
            c for c in enquiries_df.columns
            if c not in {"enquiry_id", "account_key", "cohort_id", "owner_id", "t0_time", "extraction_time", "workflow_state"}
        ]

    df = enquiries_df
    missingness_pct: dict[str, float] = {}
    missingness_delta_pp: dict[str, float] = {}
    missingness_table: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []

    for col in target_cols:
        if col not in df.columns:
            continue
        miss_pct = _compute_col_missing_pct(df[col])
        missingness_pct[col] = miss_pct
        delta = round(miss_pct - float(ref_map.get(col, 0.0)), 2)
        missingness_delta_pp[col] = delta
        is_breach = delta >= MISSINGNESS_RISE_THRESHOLD_PP
        missingness_table.append({
            "feature": col,
            "baseline_missing_pct": float(ref_map.get(col, 0.0)),
            "current_missing_pct": miss_pct,
            "missing_pct": miss_pct,
            "reference_pct": float(ref_map.get(col, 0.0)),
            "delta_pp": delta,
            "is_drift_breach": is_breach,
        })
        if is_breach:
            alerts.append(
                {
                    "code": "MISSINGNESS_SPIKE",
                    "column": col,
                    "feature": col,
                    "current_pct": miss_pct,
                    "reference_pct": float(ref_map.get(col, 0.0)),
                    "delta_pp": delta,
                    "threshold_pp": MISSINGNESS_RISE_THRESHOLD_PP,
                    "detail": f"Cột {col} tăng tỷ lệ thiếu +{delta:.2f} điểm phần trăm (>= {MISSINGNESS_RISE_THRESHOLD_PP}pp).",
                    "message": f"Cột {col} tăng tỷ lệ thiếu +{delta:.2f} điểm phần trăm (>= {MISSINGNESS_RISE_THRESHOLD_PP}pp).",
                }
            )

    if scored_column and scored_column in df.columns:
        unscored_mask = df[scored_column].isna()
    elif "workflow_state" in df.columns and (df["workflow_state"].fillna("").astype(str).str.strip().str.upper() == "UNSCORED").any():
        unscored_mask = df["workflow_state"].fillna("").astype(str).str.strip().str.upper() == "UNSCORED"
    elif "spec_completeness" in df.columns:
        # Theo quy ước Workspace & Quyết định PO #4: thiếu hoặc 'Minimal' (không phân biệt hoa thường) bị coi là unscored
        spec_norm = df["spec_completeness"].fillna("").astype(str).str.strip().str.lower()
        unscored_mask = df["spec_completeness"].isna() | spec_norm.isin({"", "minimal"})
    else:
        unscored_mask = pd.Series([False] * total_rows, index=df.index)

    unscored_count = int(unscored_mask.sum())
    score_coverage_pct = round(float((total_rows - unscored_count) / total_rows * 100.0), 2)
    unscored_rate_pct = round(float(unscored_count / total_rows * 100.0), 2)

    if score_coverage_pct < MIN_SCORE_COVERAGE_PCT:
        alerts.append({
            "code": "LOW_COVERAGE",
            "spec_code": "COVERAGE_BELOW_90PCT",
            "score_coverage_pct": score_coverage_pct,
            "threshold_pct": MIN_SCORE_COVERAGE_PCT,
            "detail": f"Độ bao phủ chấm điểm {score_coverage_pct:.2f}% dưới ngưỡng {MIN_SCORE_COVERAGE_PCT:.0f}%.",
            "message": f"Score coverage giảm còn {score_coverage_pct}% (< ngưỡng tối thiểu {MIN_SCORE_COVERAGE_PCT}%).",
        })

    # Phân bổ kênh thu hút (Channel Mix)
    channel_mix_pct: dict[str, float] = {}
    channel_col = "enquiry_channel_at_t0" if "enquiry_channel_at_t0" in enquiries_df.columns else (
        "source" if "source" in enquiries_df.columns else (
            "product_family" if "product_family" in enquiries_df.columns else None
        )
    )
    if channel_col:
        vc = enquiries_df[channel_col].fillna("Unknown").replace("", "Unknown").value_counts(normalize=True) * 100.0
        channel_mix_pct = {str(k): round(float(v), 2) for k, v in vc.items()}

    source_mix_pct = channel_mix_pct
    investigation_triggered = len(alerts) > 0

    return {
        "as_of_date": snap_date,
        "daily_volume": total_rows,
        "score_coverage_pct": score_coverage_pct,
        "unscored_count": unscored_count,
        "unscored_rate_pct": unscored_rate_pct,
        "missingness_pct": missingness_pct,
        "missingness_delta_pp": missingness_delta_pp,
        "missingness_table": missingness_table,
        "source_mix_pct": source_mix_pct,
        "channel_mix_pct": channel_mix_pct,
        "investigation_triggered": investigation_triggered,
        "recommended_fallback_to_rules": investigation_triggered,
        "alerts": alerts,
        "auto_retrain_enabled": False,
        "auto_retrain_allowed": False,
    }


def assess_mature_ranking_drift(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    as_of_dt: datetime | None = None,
) -> dict[str, Any]:
    """Trì hoãn đánh giá ranking accuracy cho đến khi đủ 60 ngày dương lịch (OPS 06)."""
    now_dt = as_of_dt or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    if enquiries_df.empty or "t0_time" not in enquiries_df.columns:
        return {
            "status": "DEFERRED_UNTIL_60D_MATURITY",
            "mature_eligible_count": 0,
            "immature_excluded_count": int(len(enquiries_df)),
            "known_mature_count": 0,
            "unknown_mature_count": 0,
            "mature_label_coverage_pct": 0.0,
            "ranking_drift_assessable": False,
            "ranking_drift_status": "DEFERRED_UNTIL_60D_MATURITY",
            "reason": "EMPTY_COHORT",
            "auto_retrain_allowed": False,
            "auto_retrain_enabled": False,
        }

    t0_parsed = pd.to_datetime(enquiries_df["t0_time"], errors="coerce", utc=True)
    now_utc = pd.Timestamp(now_dt).tz_convert("UTC")
    elapsed_days = (now_utc - t0_parsed).dt.total_seconds() / 86400.0

    mature_mask = t0_parsed.notna() & (elapsed_days >= MATURITY_DAYS)
    mature_enq = enquiries_df[mature_mask]
    immature_count = int((~mature_mask).sum())
    mature_count = int(len(mature_enq))

    if mature_count == 0 or outcomes_df is None or outcomes_df.empty or "enquiry_id" not in outcomes_df.columns:
        return {
            "status": "DEFERRED_UNTIL_60D_MATURITY",
            "mature_eligible_count": mature_count,
            "immature_excluded_count": immature_count,
            "known_mature_count": 0,
            "unknown_mature_count": mature_count,
            "mature_label_coverage_pct": 0.0,
            "ranking_drift_assessable": False,
            "ranking_drift_status": "DEFERRED_UNTIL_60D_MATURITY",
            "reason": "DEFERRED_UNTIL_60D_MATURITY",
            "auto_retrain_allowed": False,
            "auto_retrain_enabled": False,
        }

    merged = mature_enq.merge(outcomes_df, on="enquiry_id", how="left")
    raw_labels = merged.get("label", pd.Series(dtype=object))
    known_mask = raw_labels.notna() & ~raw_labels.astype(str).str.strip().str.upper().isin({"", "UNKNOWN", "NAN", "NONE"})
    known_count = int(known_mask.sum())
    unknown_count = mature_count - known_count
    coverage_pct = round((known_count / mature_count) * 100.0, 2) if mature_count else 0.0

    assessable = known_count > 0
    labels_str = raw_labels.astype(str).str.strip().str.upper()
    pos_mask = labels_str.isin({"POSITIVE", "1", "1.0", "TRUE"})
    positive_rate = round(float(pos_mask[known_mask].mean()), 4) if known_count else None

    ranking_status = (
        "READY_FOR_MATURE_ASSESSMENT"
        if assessable
        else "DEFERRED_UNTIL_60D_MATURITY"
    )

    return {
        "status": "READY" if known_count > 0 else "DEFERRED_UNTIL_60D_MATURITY",
        "mature_eligible_count": mature_count,
        "immature_excluded_count": immature_count,
        "known_mature_count": known_count,
        "unknown_mature_count": unknown_count,
        "mature_label_coverage_pct": coverage_pct,
        "observed_positive_rate": positive_rate,
        "ranking_drift_assessable": assessable,
        "ranking_drift_status": ranking_status,
        "reason": "MATURE_60D_LABELS_AVAILABLE" if assessable else "DEFERRED_UNTIL_60D_MATURITY",
        "auto_retrain_allowed": False,
        "auto_retrain_enabled": False,
    }


def ensure_drift_tables(conn) -> None:
    """PLPT-71: Tạo bảng daily_drift_snapshots và drift_investigation_alerts lưu giám sát trôi dạt hằng ngày."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_drift_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            as_of_date TEXT NOT NULL,
            daily_volume INTEGER NOT NULL,
            score_coverage_pct REAL NOT NULL,
            unscored_count INTEGER NOT NULL,
            missingness_json TEXT NOT NULL,
            missingness_delta_json TEXT NOT NULL,
            source_mix_json TEXT NOT NULL,
            alerts_json TEXT NOT NULL,
            investigation_triggered INTEGER NOT NULL,
            recommended_fallback_to_rules INTEGER NOT NULL,
            auto_retrain_allowed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS drift_investigation_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            snapshot_id INTEGER NOT NULL,
            as_of_date TEXT NOT NULL,
            alert_code TEXT NOT NULL,
            column_name TEXT,
            detail TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            created_at TEXT NOT NULL
        )
        """
    )


def persist_daily_drift_snapshot(db_path: str, snapshot: dict[str, Any]) -> int:
    """PLPT-71: Lưu snapshot giám sát hằng ngày và tự động ghi cảnh báo vào drift_investigation_alerts."""
    import contextlib, json, sqlite3
    created_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            ensure_drift_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO daily_drift_snapshots (
                    as_of_date, daily_volume, score_coverage_pct, unscored_count,
                    missingness_json, missingness_delta_json, source_mix_json, alerts_json,
                    investigation_triggered, recommended_fallback_to_rules,
                    auto_retrain_allowed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    str(snapshot["as_of_date"]),
                    int(snapshot["daily_volume"]),
                    float(snapshot["score_coverage_pct"]),
                    int(snapshot["unscored_count"]),
                    json.dumps(snapshot.get("missingness_pct", {}), ensure_ascii=False),
                    json.dumps(snapshot.get("missingness_delta_pp", {}), ensure_ascii=False),
                    json.dumps(snapshot.get("source_mix_pct", {}), ensure_ascii=False),
                    json.dumps(snapshot.get("alerts", []), ensure_ascii=False),
                    1 if snapshot.get("investigation_triggered") else 0,
                    1 if snapshot.get("recommended_fallback_to_rules") else 0,
                    created_at,
                ),
            )
            row_id = int(cur.lastrowid)
            for alert in snapshot.get("alerts") or []:
                conn.execute(
                    """
                    INSERT INTO drift_investigation_alerts (
                        snapshot_id, as_of_date, alert_code, column_name, detail, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'OPEN', ?)
                    """,
                    (
                        row_id,
                        str(snapshot["as_of_date"]),
                        str(alert.get("code") or "DRIFT_ALERT"),
                        str(alert.get("column")) if alert.get("column") else None,
                        str(alert.get("detail") or ""),
                        created_at,
                    ),
                )
            conn.commit()
            return row_id
