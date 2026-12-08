"""PLPT-58 / OPS-06: Daily Volume, Missingness, Coverage, Channel/Seasonality & Mature Drift Monitor."""

import contextlib
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

from src.config.vn_holidays import (
    VN_FIXED_PUBLIC_HOLIDAYS,
    VN_VARIABLE_PUBLIC_HOLIDAYS,
)

VN_TZ = timezone(timedelta(hours=7))
MISSINGNESS_RISE_THRESHOLD_PP = 10.0  # +10 điểm phần trăm so với mốc tham chiếu
CHANNEL_SHIFT_THRESHOLD_PP = 10.0     # +/-10 điểm phần trăm biến động tỷ trọng kênh tiếp nhận
MIN_SCORE_COVERAGE_PCT = 90.0         # Ngưỡng độ bao phủ chấm điểm tối thiểu 90%
MATURE_HORIZON_DAYS = 60

DEFAULT_MONITORED_COLUMNS = (
    "product_family",
    "spec_completeness",
    "is_urgent_replacement",
    "contract_due_date",
    "industry_at_t0",
    "enquiry_channel_at_t0",
    "region_at_t0",
    "estimated_value_band_at_t0",
)


def _is_missing_series(series: pd.Series) -> pd.Series:
    return series.isna() | series.astype(str).str.strip().isin({"", "none", "None", "null", "NULL", "nan", "NaN"})


def _parse_snapshot_date(as_of_date: str) -> date:
    try:
        return date.fromisoformat(str(as_of_date).strip()[:10])
    except ValueError:
        return datetime.now(VN_TZ).date()


def _build_seasonality_and_channel_context(
    snapshot_date: str,
    *,
    channel_col: str | None,
    reference_channel_mix_provided: bool,
    channel_shift_alerts: list[dict[str, Any]],
    context_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    dt = _parse_snapshot_date(snapshot_date)
    month = dt.month
    quarter = f"Q{(month - 1) // 3 + 1}"
    is_public_holiday = ((month, dt.day) in VN_FIXED_PUBLIC_HOLIDAYS) or (dt in VN_VARIABLE_PUBLIC_HOLIDAYS)

    if month in {1, 2}:
        seasonality_period = "VN_TET_AND_NEW_YEAR_SEASON"
        is_peak_or_holiday = True
    elif month in {4, 5}:
        seasonality_period = "VN_REUNIFICATION_LABOR_HOLIDAY_PERIOD"
        is_peak_or_holiday = True
    elif month == 9:
        seasonality_period = "VN_NATIONAL_DAY_PERIOD"
        is_peak_or_holiday = True
    elif month in {11, 12}:
        seasonality_period = "VN_YEAR_END_BUDGET_PEAK"
        is_peak_or_holiday = True
    else:
        seasonality_period = "REGULAR_OPERATING_PERIOD"
        is_peak_or_holiday = is_public_holiday

    notes_list = list(context_notes or [])
    return {
        "as_of_date": snapshot_date,
        "vn_year": dt.year,
        "vn_month": month,
        "vn_quarter": quarter,
        "seasonality_period": seasonality_period,
        "is_vn_public_holiday": is_public_holiday,
        "is_vn_holiday_or_peak_season": is_peak_or_holiday,
        "channel_column_used": channel_col,
        "reference_channel_mix_provided": reference_channel_mix_provided,
        "channel_shift_threshold_pp": CHANNEL_SHIFT_THRESHOLD_PP,
        "channel_shift_alerts_count": len(channel_shift_alerts),
        "recorded_notes_count": len(notes_list),
        "recorded_notes": notes_list,
    }


def compute_daily_monitoring_snapshot(
    df: pd.DataFrame,
    *,
    reference_missingness_pct: dict[str, float] | None = None,
    reference_channel_mix: dict[str, float] | None = None,
    monitored_columns: tuple[str, ...] = DEFAULT_MONITORED_COLUMNS,
    scored_column: str | None = None,
    as_of_date: str | None = None,
    context_notes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    OPS-06: Giám sát hằng ngày khối lượng, tỷ lệ thiếu dữ liệu, độ bao phủ chấm điểm,
    biến động cơ cấu kênh tiếp nhận (`CHANNEL_MIX_SHIFT >= 10pp`) và bối cảnh mùa vụ/lễ Tết VN.
    - Ngưỡng cảnh báo: tỷ lệ thiếu tăng >= 10 điểm phần trăm so với tham chiếu, độ bao phủ < 90%,
      hoặc kênh tiếp nhận biến động >= 10 điểm phần trăm so với baseline tham chiếu.
    - Quy tắc RFP: ngưỡng cảnh báo là tín hiệu điều tra (investigation trigger), tuyệt đối không tự động
      huấn luyện lại (`auto_retrain_allowed = False`, `auto_retrain_enabled = False`); khuyến nghị quay về Rules Baseline nếu vượt ngưỡng.
    """
    snapshot_date = as_of_date or datetime.now(VN_TZ).date().isoformat()
    total_rows = int(len(df))
    ref = reference_missingness_pct or {}
    ref_channel = {
        str(k).strip(): float(v)
        for k, v in (reference_channel_mix or {}).items()
        if str(k).strip()
    }

    if total_rows == 0:
        seasonality_ctx = _build_seasonality_and_channel_context(
            snapshot_date,
            channel_col=None,
            reference_channel_mix_provided=bool(ref_channel),
            channel_shift_alerts=[],
            context_notes=context_notes,
        )
        return {
            "as_of_date": snapshot_date,
            "daily_volume": 0,
            "missingness_pct": {},
            "missingness_delta_pp": {},
            "score_coverage_pct": 0.0,
            "unscored_count": 0,
            "source_mix_pct": {},
            "channel_mix_distribution": {},
            "channel_mix_delta_pp": {},
            "channel_shift_alerts": [],
            "seasonality_and_channel_context": seasonality_ctx,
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

    missingness_pct: dict[str, float] = {}
    missingness_delta_pp: dict[str, float] = {}
    alerts: list[dict[str, Any]] = []

    for col in monitored_columns:
        if col not in df.columns:
            continue
        miss_pct = round(float(_is_missing_series(df[col]).mean() * 100.0), 2)
        missingness_pct[col] = miss_pct
        if col in ref:
            delta = round(miss_pct - float(ref[col]), 2)
            missingness_delta_pp[col] = delta
            if delta >= MISSINGNESS_RISE_THRESHOLD_PP:
                alerts.append(
                    {
                        "code": "MISSINGNESS_SPIKE",
                        "column": col,
                        "current_pct": miss_pct,
                        "reference_pct": float(ref[col]),
                        "delta_pp": delta,
                        "detail": f"Cột {col} tăng tỷ lệ thiếu +{delta:.2f} điểm phần trăm (>= {MISSINGNESS_RISE_THRESHOLD_PP}pp).",
                    }
                )

    if scored_column and scored_column in df.columns:
        unscored_mask = _is_missing_series(df[scored_column])
    elif "spec_completeness" in df.columns:
        # Theo quy ước Workspace & Quyết định PO #4: thiếu hoặc 'Minimal' (không phân biệt hoa thường) bị coi là unscored
        spec_norm = df["spec_completeness"].fillna("").astype(str).str.strip().str.lower()
        unscored_mask = _is_missing_series(df["spec_completeness"]) | (spec_norm == "minimal")
    else:
        unscored_mask = pd.Series([False] * total_rows, index=df.index)

    unscored_count = int(unscored_mask.sum())
    score_coverage_pct = round(float((total_rows - unscored_count) / total_rows * 100.0), 2)

    if score_coverage_pct < MIN_SCORE_COVERAGE_PCT:
        alerts.append(
            {
                "code": "LOW_COVERAGE",
                "score_coverage_pct": score_coverage_pct,
                "threshold_pct": MIN_SCORE_COVERAGE_PCT,
                "detail": f"Độ bao phủ chấm điểm {score_coverage_pct:.2f}% dưới ngưỡng {MIN_SCORE_COVERAGE_PCT:.0f}%.",
            }
        )

    source_col = "source" if "source" in df.columns else ("enquiry_channel_at_t0" if "enquiry_channel_at_t0" in df.columns else None)
    source_mix_pct: dict[str, float] = {}
    if source_col is not None:
        cleaned_src = df[source_col].fillna("UNKNOWN").astype(str).str.strip().replace("", "UNKNOWN")
        counts = cleaned_src.value_counts(normalize=True) * 100.0
        source_mix_pct = {str(k): round(float(v), 2) for k, v in counts.items()}

    channel_col = (
        "enquiry_channel_at_t0"
        if "enquiry_channel_at_t0" in df.columns
        else ("source" if "source" in df.columns else None)
    )
    channel_mix_distribution: dict[str, float] = {}
    if channel_col is not None:
        cleaned_chan = df[channel_col].fillna("UNKNOWN").astype(str).str.strip().replace("", "UNKNOWN")
        chan_counts = cleaned_chan.value_counts(normalize=True) * 100.0
        channel_mix_distribution = {str(k): round(float(v), 2) for k, v in chan_counts.items()}

    channel_mix_delta_pp: dict[str, float] = {}
    channel_shift_alerts: list[dict[str, Any]] = []
    if ref_channel and channel_mix_distribution:
        all_channels = sorted(set(channel_mix_distribution.keys()) | set(ref_channel.keys()))
        for ch in all_channels:
            curr_pct = float(channel_mix_distribution.get(ch, 0.0))
            ref_pct = float(ref_channel.get(ch, 0.0))
            delta = round(curr_pct - ref_pct, 2)
            channel_mix_delta_pp[ch] = delta
            if abs(delta) >= CHANNEL_SHIFT_THRESHOLD_PP:
                shift_alert = {
                    "code": "CHANNEL_MIX_SHIFT",
                    "channel": ch,
                    "current_pct": curr_pct,
                    "reference_pct": ref_pct,
                    "delta_pp": delta,
                    "threshold_pp": CHANNEL_SHIFT_THRESHOLD_PP,
                    "detail": (
                        f"Kênh {ch} biến động tỷ trọng {delta:+.2f} điểm phần trăm "
                        f"(hiện tại {curr_pct:.2f}% vs tham chiếu {ref_pct:.2f}%, ngưỡng >= {CHANNEL_SHIFT_THRESHOLD_PP:.1f}pp)."
                    ),
                }
                channel_shift_alerts.append(shift_alert)
                alerts.append(shift_alert)

    seasonality_ctx = _build_seasonality_and_channel_context(
        snapshot_date,
        channel_col=channel_col,
        reference_channel_mix_provided=bool(ref_channel),
        channel_shift_alerts=channel_shift_alerts,
        context_notes=context_notes,
    )

    investigation_triggered = len(alerts) > 0
    return {
        "as_of_date": snapshot_date,
        "daily_volume": total_rows,
        "missingness_pct": missingness_pct,
        "missingness_delta_pp": missingness_delta_pp,
        "score_coverage_pct": score_coverage_pct,
        "unscored_count": unscored_count,
        "source_mix_pct": source_mix_pct,
        "channel_mix_distribution": channel_mix_distribution,
        "channel_mix_delta_pp": channel_mix_delta_pp,
        "channel_shift_alerts": channel_shift_alerts,
        "seasonality_and_channel_context": seasonality_ctx,
        "alerts": alerts,
        "investigation_triggered": investigation_triggered,
        "recommended_fallback_to_rules": investigation_triggered,
        "auto_retrain_allowed": False,
        "auto_retrain_enabled": False,
    }


def assess_mature_ranking_drift(
    enquiries_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    *,
    as_of_dt: datetime | None = None,
    min_mature_coverage_pct: float = MIN_SCORE_COVERAGE_PCT,
) -> dict[str, Any]:
    """
    OPS-06: Chỉ được phép đánh giá trôi dạt chất lượng xếp hạng SAU KHI nhãn đã chín đủ 60 ngày dương lịch.
    Bắt buộc công bố số lượng hồ sơ chưa trưởng thành (`Unknown`) và từ chối kết luận nếu thiếu độ phủ.
    """
    now_dt = as_of_dt or datetime.now(VN_TZ)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=VN_TZ)

    if enquiries_df.empty:
        return {
            "mature_eligible_count": 0,
            "immature_excluded_count": 0,
            "known_mature_count": 0,
            "unknown_mature_count": 0,
            "mature_label_coverage_pct": 0.0,
            "ranking_drift_assessable": False,
            "ranking_drift_status": "DEFERRED_UNTIL_60D_MATURITY",
            "reason": "EMPTY_COHORT",
            "auto_retrain_allowed": False,
            "auto_retrain_enabled": False,
        }

    if outcomes_df is None or outcomes_df.empty or "enquiry_id" not in outcomes_df.columns:
        merged = enquiries_df.copy()
        merged["label"] = "Unknown"
    else:
        merged = enquiries_df.merge(outcomes_df, on="enquiry_id", how="left", suffixes=("", "_out"))
    t0_parsed = pd.to_datetime(merged["t0_time"], errors="coerce", utc=True)
    now_utc = pd.Timestamp(now_dt).tz_convert("UTC")
    elapsed_days = (now_utc - t0_parsed).dt.total_seconds() / 86400.0

    mature_mask = elapsed_days >= MATURE_HORIZON_DAYS
    mature_df = merged[mature_mask].copy()
    immature_count = int((~mature_mask).sum())

    labels = mature_df.get("label", pd.Series(dtype=str)).fillna("Unknown").astype(str).str.strip().str.upper()
    known_mask = labels.isin({"POSITIVE", "NEGATIVE"})
    known_count = int(known_mask.sum())
    unknown_count = int(len(mature_df) - known_count)
    coverage_pct = round((known_count / len(mature_df) * 100.0), 2) if len(mature_df) else 0.0

    assessable = len(mature_df) > 0 and coverage_pct >= min_mature_coverage_pct
    positive_rate = round(float((labels[known_mask] == "POSITIVE").mean()), 4) if known_count else None

    ranking_status = (
        "DEFERRED_UNTIL_60D_MATURITY"
        if (not assessable or immature_count > 0)
        else "READY_FOR_MATURE_ASSESSMENT"
    )

    return {
        "mature_eligible_count": int(len(mature_df)),
        "immature_excluded_count": immature_count,
        "known_mature_count": known_count,
        "unknown_mature_count": unknown_count,
        "mature_label_coverage_pct": coverage_pct,
        "observed_positive_rate": positive_rate,
        "ranking_drift_assessable": assessable,
        "ranking_drift_status": ranking_status,
        "reason": None if assessable else "INSUFFICIENT_MATURE_LABELS_OR_COVERAGE",
        "auto_retrain_allowed": False,
        "auto_retrain_enabled": False,
    }


def ensure_drift_tables(conn) -> None:
    """PLPT-71 / OPS-06: Tạo bảng daily_drift_snapshots, drift_investigation_alerts và monitoring_context_notes."""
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
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS monitoring_context_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            note_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            actor_user_id TEXT,
            effective_date TEXT NOT NULL,
            channel TEXT,
            seasonality_tag TEXT,
            auto_retrain_enabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )


def record_seasonality_channel_note(
    db_path: str | Path,
    note_type: str,
    summary: str,
    actor_role: str,
    effective_date: str | None = None,
    channel: str | None = None,
    seasonality_tag: str | None = None,
    actor_user_id: str | None = None,
) -> dict[str, Any]:
    """
    OPS-06: Ghi nhận chính thức biến động mùa vụ, lễ Tết VN và thay đổi kênh tiếp nhận
    vào bảng `monitoring_context_notes` (khóa cứng `auto_retrain_enabled = False`).
    """
    norm_type = str(note_type or "").strip().upper()
    norm_summary = str(summary or "").strip()
    norm_role = str(actor_role or "").strip().upper()
    if not norm_type:
        raise ValueError("note_type là bắt buộc (ví dụ: SEASONALITY, CHANNEL_CHANGE, HOLIDAY_EFFECT).")
    if not norm_summary:
        raise ValueError("summary là bắt buộc để ghi nhận bối cảnh biến động mùa vụ/kênh.")
    if not norm_role:
        raise ValueError("actor_role là bắt buộc.")

    eff_date = str(effective_date or datetime.now(VN_TZ).date().isoformat()).strip()
    norm_channel = str(channel).strip() if channel is not None and str(channel).strip() else None
    norm_tag = str(seasonality_tag).strip() if seasonality_tag is not None and str(seasonality_tag).strip() else None
    norm_user = str(actor_user_id).strip() if actor_user_id is not None and str(actor_user_id).strip() else None
    created_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()

    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        with conn:
            ensure_drift_tables(conn)
            cur = conn.execute(
                """
                INSERT INTO monitoring_context_notes (
                    note_type, summary, actor_role, actor_user_id,
                    effective_date, channel, seasonality_tag,
                    auto_retrain_enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    norm_type,
                    norm_summary,
                    norm_role,
                    norm_user,
                    eff_date,
                    norm_channel,
                    norm_tag,
                    created_at,
                ),
            )
            note_id = int(cur.lastrowid)
            conn.commit()

    return {
        "id": note_id,
        "note_type": norm_type,
        "summary": norm_summary,
        "actor_role": norm_role,
        "actor_user_id": norm_user,
        "effective_date": eff_date,
        "channel": norm_channel,
        "seasonality_tag": norm_tag,
        "auto_retrain_enabled": False,
        "auto_retrain_allowed": False,
        "created_at": created_at,
    }


def list_seasonality_channel_notes(
    db_path: str | Path,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """OPS-06: Trả danh sách ghi chú biến động mùa vụ & kênh mới nhất từ bảng `monitoring_context_notes`."""
    p = Path(db_path)
    if not p.exists():
        return []
    safe_limit = max(1, min(int(limit), 200))
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        conn.row_factory = sqlite3.Row
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitoring_context_notes'"
        ).fetchone()
        if not has_tbl:
            return []
        rows = conn.execute(
            """
            SELECT id, note_type, summary, actor_role, actor_user_id,
                   effective_date, channel, seasonality_tag,
                   auto_retrain_enabled, created_at
            FROM monitoring_context_notes
            ORDER BY id DESC
            LIMIT ?
            """,
            (safe_limit,),
        ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "note_type": str(r["note_type"]),
                "summary": str(r["summary"]),
                "actor_role": str(r["actor_role"]),
                "actor_user_id": r["actor_user_id"],
                "effective_date": str(r["effective_date"]),
                "channel": r["channel"],
                "seasonality_tag": r["seasonality_tag"],
                "auto_retrain_enabled": False,
                "auto_retrain_allowed": False,
                "created_at": str(r["created_at"]),
            }
            for r in rows
        ]


def persist_daily_drift_snapshot(db_path: str, snapshot: dict[str, Any]) -> int:
    """PLPT-71: Lưu snapshot giám sát hằng ngày và tự động ghi cảnh báo vào drift_investigation_alerts."""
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
                col_or_chan = alert.get("column") or alert.get("channel")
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
                        str(col_or_chan) if col_or_chan else None,
                        str(alert.get("detail") or ""),
                        created_at,
                    ),
                )
            conn.commit()
            return row_id

