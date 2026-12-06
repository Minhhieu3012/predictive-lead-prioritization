"""SEC 05 (RFP Page 9): Automated Exclusionary Proxy & Feature Segment Review Analytics."""

from __future__ import annotations

import contextlib
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Optional

import numpy as np
import pandas as pd

from src.monitoring.drift_monitor import (
    DEFAULT_MONITORED_COLUMNS,
    MIN_SCORE_COVERAGE_PCT,
    MISSINGNESS_RISE_THRESHOLD_PP,
)

VN_TZ = timezone(timedelta(hours=7))

NON_CAUSAL_AND_SELECTION_BIAS_NOTICE = (
    "SEC 05 / DAT 08 / MOD 04: Các chỉ số theo phân khúc phản ánh mẫu thẩm định quan sát được "
    "dưới chính sách phân bổ sự chú ý lịch sử của đội Sales (historical selection & attention bias). "
    "Đây KHÔNG phải bằng chứng về nhu cầu tiềm ẩn thực sự (latent demand), KHÔNG phải tác động nhân quả "
    "của việc liên hệ bán hàng (non-causal), và KHÔNG cấu thành tuyên bố công bằng thiếu căn cứ "
    "(no unsupported fairness claims)."
)

SMALL_SAMPLE_POSITIVE_MIN = 40
SMALL_SAMPLE_COUNT_MIN = 40

MONITORED_PROXY_FEATURE_COLUMNS = tuple(DEFAULT_MONITORED_COLUMNS) + (
    "account_age_days_at_t0",
    "prior_purchase_count_at_t0",
    "prior_enquiries_count_at_t0",
)


def _is_missing_series(series: pd.Series) -> pd.Series:
    return series.isna() | series.astype(str).str.strip().isin(
        {"", "none", "None", "null", "NULL", "nan", "NaN", "N/A", "n/a"}
    )


def _infer_data_origin(
    db_path: Path | None,
    raw_csv_path: Path | None,
    explicit_data_origin: str | None,
) -> str:
    if explicit_data_origin and str(explicit_data_origin).strip():
        return str(explicit_data_origin).strip().upper()

    # Kiểm tra metadata Gate G1 nếu tồn tại trong workspace
    project_root = Path(__file__).resolve().parents[2]
    g1_report = project_root / "artifacts" / "gate_g1" / "gate_g1_benchmark_report.json"
    if g1_report.exists():
        try:
            data = json.loads(g1_report.read_text(encoding="utf-8"))
            origin = str(data.get("data_origin") or "").strip().upper()
            if origin:
                return origin
        except Exception:
            pass

    hint = f"{db_path or ''} {raw_csv_path or ''}".lower()
    if "real" in hint or "prod" in hint:
        return "REAL"
    return "SYNTHETIC"


def _load_clean_and_outcomes(
    db_path: str | Path | None,
    raw_csv_path: Optional[str | Path] = None,
    outcomes_csv_path: Optional[str | Path] = None,
) -> tuple[pd.DataFrame, pd.DataFrame | None, str, str]:
    """
    Đọc bảng `clean_enquiries` (hoặc `enquiries_clean`) từ SQLite kết hợp `raw_outcomes` / `outcome_events`
    nếu tồn tại; nếu DB chưa có hoặc bảng rỗng thì fallback sang `raw_csv_path`.
    """
    enq_df = pd.DataFrame()
    out_df: pd.DataFrame | None = None
    source_type = "empty"
    source_path = str(db_path) if db_path is not None else ""

    if db_path is not None:
        db_file = Path(db_path)
        if db_file.exists():
            with contextlib.closing(sqlite3.connect(str(db_file), timeout=30.0)) as conn:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                clean_table: str | None = None
                if "clean_enquiries" in tables:
                    clean_table = "clean_enquiries"
                elif "enquiries_clean" in tables:
                    clean_table = "enquiries_clean"

                if clean_table is not None:
                    enq_df = pd.read_sql_query(f"SELECT * FROM {clean_table}", conn)
                    if not enq_df.empty:
                        source_type = f"sqlite:{clean_table}"
                        source_path = str(db_file)

                outcome_table: str | None = None
                if "raw_outcomes" in tables:
                    outcome_table = "raw_outcomes"
                elif "outcome_events" in tables:
                    outcome_table = "outcome_events"

                if outcome_table is not None:
                    out_df = pd.read_sql_query(f"SELECT * FROM {outcome_table}", conn)

    if enq_df.empty and raw_csv_path is not None:
        csv_file = Path(raw_csv_path)
        if csv_file.exists():
            enq_df = pd.read_csv(csv_file)
            source_type = "csv"
            source_path = str(csv_file)
            if out_df is None or out_df.empty:
                candidate_outcomes = (
                    Path(outcomes_csv_path)
                    if outcomes_csv_path is not None
                    else csv_file.parent / "outcome_events.csv"
                )
                if candidate_outcomes.exists():
                    out_df = pd.read_csv(candidate_outcomes)

    return enq_df, out_df, source_type, source_path


def _attach_mature_outcomes(
    enq_df: pd.DataFrame,
    out_df: pd.DataFrame | None,
) -> pd.DataFrame:
    df = enq_df.copy()
    if df.empty:
        df["_is_known_mature"] = pd.Series(dtype=bool)
        df["_is_positive_mature"] = pd.Series(dtype=bool)
        return df

    merged = df
    if (
        out_df is not None
        and not out_df.empty
        and "enquiry_id" in df.columns
        and "enquiry_id" in out_df.columns
    ):
        keep_cols = [c for c in ("enquiry_id", "label", "maturity_state") if c in out_df.columns]
        if "label" in keep_cols:
            dedup_out = out_df[keep_cols].copy()
            dedup_out["enquiry_id"] = dedup_out["enquiry_id"].astype(str).str.strip()
            dedup_out = dedup_out.drop_duplicates(subset=["enquiry_id"], keep="last")
            merged["enquiry_id"] = merged["enquiry_id"].astype(str).str.strip()
            # Tránh xung đột nếu df đã có sẵn cột label/maturity_state
            overlap = [c for c in ("label", "maturity_state") if c in merged.columns and c in dedup_out.columns]
            if overlap:
                merged = merged.drop(columns=overlap)
            merged = merged.merge(dedup_out, on="enquiry_id", how="left")

    if "label" not in merged.columns:
        merged["_is_known_mature"] = False
        merged["_is_positive_mature"] = False
        return merged

    label_norm = merged["label"].fillna("").astype(str).str.strip().str.upper()
    if "maturity_state" in merged.columns:
        mat_norm = merged["maturity_state"].fillna("").astype(str).str.strip().str.upper()
        # Nếu maturity_state được điền rõ, chỉ tính các dòng MATURE; nếu để trống, chấp nhận POSITIVE/NEGATIVE
        mature_ok = mat_norm.isin({"MATURE", ""})
    else:
        mature_ok = pd.Series([True] * len(merged), index=merged.index)

    merged["_is_known_mature"] = mature_ok & label_norm.isin({"POSITIVE", "NEGATIVE"})
    merged["_is_positive_mature"] = mature_ok & (label_norm == "POSITIVE")
    return merged


def _compute_scorable_mask(df: pd.DataFrame) -> pd.Series:
    if df.empty:
        return pd.Series(dtype=bool)
    if "spec_completeness" in df.columns:
        spec_norm = df["spec_completeness"].fillna("").astype(str).str.strip().str.lower()
        return ~(_is_missing_series(df["spec_completeness"]) | (spec_norm == "minimal"))
    for col in ("shadow_score", "model_score"):
        if col in df.columns:
            num = pd.to_numeric(df[col], errors="coerce")
            return pd.Series(np.isfinite(num.to_numpy(dtype=float)), index=df.index)
    return pd.Series([True] * len(df), index=df.index)


def _compute_feature_missingness_pct(
    sub_df: pd.DataFrame,
    feature_cols: list[str],
) -> float:
    if sub_df.empty or not feature_cols:
        return 0.0
    col_rates = [float(_is_missing_series(sub_df[c]).mean() * 100.0) for c in feature_cols]
    return round(float(sum(col_rates) / len(col_rates)), 2)


def _derive_new_vs_returning(df: pd.DataFrame) -> tuple[pd.Series, str]:
    """
    Phân tách tài khoản mới vs. tài khoản cũ ưu tiên theo `prior_enquiries_count_at_t0`
    (hoặc fallback `prior_purchase_count_at_t0`, `pre_t0_account_enquiry_count`, `is_new_account_at_t0`).
    """
    for col in (
        "prior_enquiries_count_at_t0",
        "prior_purchase_count_at_t0",
        "pre_t0_account_enquiry_count",
    ):
        if col in df.columns:
            num = pd.to_numeric(df[col], errors="coerce")
            labels = pd.Series("UNKNOWN", index=df.index, dtype="object")
            labels.loc[num == 0] = "NEW_ACCOUNT"
            labels.loc[num > 0] = "RETURNING_ACCOUNT"
            return labels, col

    if "is_new_account_at_t0" in df.columns:
        num = pd.to_numeric(df["is_new_account_at_t0"], errors="coerce")
        labels = pd.Series("UNKNOWN", index=df.index, dtype="object")
        labels.loc[num == 1] = "NEW_ACCOUNT"
        labels.loc[num == 0] = "RETURNING_ACCOUNT"
        return labels, "is_new_account_at_t0"

    return pd.Series(["UNKNOWN"] * len(df), index=df.index, dtype="object"), "UNAVAILABLE"


def _normalize_category_series(series: pd.Series) -> pd.Series:
    missing = _is_missing_series(series)
    cleaned = series.fillna("").astype(str).str.strip()
    return cleaned.where(~missing, "MISSING")


def _summarize_dimension(
    df: pd.DataFrame,
    group_series: pd.Series,
    *,
    dimension: str,
    source_column: str,
    description: str,
    feature_cols: list[str],
    scorable_mask: pd.Series,
) -> dict[str, Any]:
    total_n = len(df)
    if total_n == 0:
        return {
            "dimension": dimension,
            "source_column": source_column,
            "description": description,
            "segments": [],
            "positive_yield_spread_pp": None,
            "segments_requiring_rules_baseline_review": [],
        }

    work = df.copy()
    work["_seg"] = group_series.values
    work["_scorable"] = scorable_mask.values

    segments_out: list[dict[str, Any]] = []
    yields_for_spread: list[float] = []
    flagged_segments: list[str] = []

    counts = work["_seg"].value_counts(dropna=False)
    for seg_val in counts.index.tolist():
        sub = work[work["_seg"] == seg_val]
        cnt = int(len(sub))
        share_pct = round(cnt / total_n * 100.0, 2)
        feat_miss_pct = _compute_feature_missingness_pct(sub, feature_cols)
        cov_pct = round(float(sub["_scorable"].mean() * 100.0), 2)
        known_cnt = int(sub["_is_known_mature"].sum())
        pos_cnt = int(sub["_is_positive_mature"].sum())
        pos_yield_pct: float | None = (
            round(pos_cnt / known_cnt * 100.0, 2) if known_cnt > 0 else None
        )
        if pos_yield_pct is not None:
            yields_for_spread.append(pos_yield_pct)

        small_sample_flag = (cnt < SMALL_SAMPLE_COUNT_MIN) or (
            known_cnt > 0 and pos_cnt < SMALL_SAMPLE_POSITIVE_MIN
        )
        low_coverage_flag = cov_pct < MIN_SCORE_COVERAGE_PCT
        high_missingness_flag = feat_miss_pct >= MISSINGNESS_RISE_THRESHOLD_PP
        if small_sample_flag or low_coverage_flag or high_missingness_flag:
            flagged_segments.append(str(seg_val))

        segments_out.append(
            {
                "segment": str(seg_val),
                "count": cnt,
                "share_pct": share_pct,
                "feature_missingness_pct": feat_miss_pct,
                "score_coverage_pct": cov_pct,
                "known_outcome_count": known_cnt,
                "positive_count": pos_cnt,
                "positive_yield_pct": pos_yield_pct,
                "small_sample_flag": small_sample_flag,
                "low_coverage_flag": low_coverage_flag,
            }
        )

    yield_spread_pp: float | None = (
        round(max(yields_for_spread) - min(yields_for_spread), 2)
        if len(yields_for_spread) >= 2
        else (0.0 if len(yields_for_spread) == 1 else None)
    )

    return {
        "dimension": dimension,
        "source_column": source_column,
        "description": description,
        "segments": segments_out,
        "positive_yield_spread_pp": yield_spread_pp,
        "segments_requiring_rules_baseline_review": flagged_segments,
    }


def compute_sec05_proxy_review(
    db_path: str | Path,
    raw_csv_path: Optional[str | Path] = None,
    *,
    outcomes_csv_path: Optional[str | Path] = None,
    data_origin: Optional[str] = None,
) -> dict[str, Any]:
    """
    SEC 05 (RFP Trang 9): Tự động tổng hợp bảng rà soát 5 nhóm đặc trưng đại diện có nguy cơ loại trừ:
      1. `region`: Khu vực địa lý (`region_at_t0`)
      2. `value_band`: Quy mô / dải giá trị (`estimated_value_band_at_t0`)
      3. `channel`: Kênh nguồn (`enquiry_channel_at_t0` / `source`)
      4. `product_family`: Dòng sản phẩm (`product_family`)
      5. `new_vs_returning`: Tài khoản mới vs. cũ (`prior_enquiries_count_at_t0 == 0` vs `> 0`
         hoặc fallback `prior_purchase_count_at_t0`)

    Mỗi phân khúc báo cáo: `count`, `share_pct`, `feature_missingness_pct`, `score_coverage_pct`,
    `known_outcome_count`, `positive_yield_pct` (None nếu không có outcome chín).
    """
    enq_df, out_df, source_type, source_path = _load_clean_and_outcomes(
        db_path, raw_csv_path=raw_csv_path, outcomes_csv_path=outcomes_csv_path
    )
    resolved_origin = _infer_data_origin(
        Path(db_path) if db_path is not None else None,
        Path(raw_csv_path) if raw_csv_path is not None else None,
        data_origin,
    )

    df = _attach_mature_outcomes(enq_df, out_df)
    total_records = int(len(df))
    feature_cols = [c for c in MONITORED_PROXY_FEATURE_COLUMNS if c in df.columns]
    scorable_mask = _compute_scorable_mask(df)

    overall_miss_pct = _compute_feature_missingness_pct(df, feature_cols)
    overall_cov_pct = round(float(scorable_mask.mean() * 100.0), 2) if total_records > 0 else 0.0
    overall_known = int(df["_is_known_mature"].sum()) if total_records > 0 else 0
    overall_pos = int(df["_is_positive_mature"].sum()) if total_records > 0 else 0
    overall_yield_pct: float | None = (
        round(overall_pos / overall_known * 100.0, 2) if overall_known > 0 else None
    )

    # 1. Khu vực địa lý (`region_at_t0`)
    if "region_at_t0" in df.columns:
        region_series = _normalize_category_series(df["region_at_t0"])
        region_col = "region_at_t0"
    else:
        region_series = pd.Series(["MISSING"] * total_records, index=df.index)
        region_col = "region_at_t0 (MISSING)"

    # 2. Quy mô / dải giá trị (`estimated_value_band_at_t0`)
    if "estimated_value_band_at_t0" in df.columns:
        val_series = _normalize_category_series(df["estimated_value_band_at_t0"])
        val_col = "estimated_value_band_at_t0"
    else:
        val_series = pd.Series(["MISSING"] * total_records, index=df.index)
        val_col = "estimated_value_band_at_t0 (MISSING)"

    # 3. Kênh nguồn (`enquiry_channel_at_t0` / `source`)
    if "enquiry_channel_at_t0" in df.columns:
        chan_series = _normalize_category_series(df["enquiry_channel_at_t0"])
        chan_col = "enquiry_channel_at_t0"
    elif "source" in df.columns:
        chan_series = _normalize_category_series(df["source"])
        chan_col = "source"
    else:
        chan_series = pd.Series(["MISSING"] * total_records, index=df.index)
        chan_col = "enquiry_channel_at_t0/source (MISSING)"

    # 4. Dòng sản phẩm (`product_family`)
    if "product_family" in df.columns:
        prod_series = _normalize_category_series(df["product_family"])
        prod_col = "product_family"
    else:
        prod_series = pd.Series(["MISSING"] * total_records, index=df.index)
        prod_col = "product_family (MISSING)"

    # 5. Tài khoản mới vs cũ
    nvr_series, nvr_col = _derive_new_vs_returning(df)

    proxy_groups = {
        "region": _summarize_dimension(
            df,
            region_series,
            dimension="region",
            source_column=region_col,
            description="Khu vực địa lý (region_at_t0)",
            feature_cols=feature_cols,
            scorable_mask=scorable_mask,
        ),
        "value_band": _summarize_dimension(
            df,
            val_series,
            dimension="value_band",
            source_column=val_col,
            description="Quy mô / dải giá trị (estimated_value_band_at_t0)",
            feature_cols=feature_cols,
            scorable_mask=scorable_mask,
        ),
        "channel": _summarize_dimension(
            df,
            chan_series,
            dimension="channel",
            source_column=chan_col,
            description="Kênh nguồn tiếp nhận (enquiry_channel_at_t0 / source)",
            feature_cols=feature_cols,
            scorable_mask=scorable_mask,
        ),
        "product_family": _summarize_dimension(
            df,
            prod_series,
            dimension="product_family",
            source_column=prod_col,
            description="Dòng sản phẩm (product_family)",
            feature_cols=feature_cols,
            scorable_mask=scorable_mask,
        ),
        "new_vs_returning": _summarize_dimension(
            df,
            nvr_series,
            dimension="new_vs_returning",
            source_column=nvr_col,
            description="Trạng thái tài khoản mới vs. cũ (prior == 0 vs > 0)",
            feature_cols=feature_cols,
            scorable_mask=scorable_mask,
        ),
    }

    return {
        "review_standard": "SEC 05 (RFP Page 9 — Exclusionary Proxy & Feature Segment Review)",
        "generated_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
        "data_origin": resolved_origin,
        "source_type": source_type,
        "source_path": source_path,
        "total_records": total_records,
        "monitored_feature_columns": feature_cols,
        "overall_feature_missingness_pct": overall_miss_pct,
        "overall_score_coverage_pct": overall_cov_pct,
        "overall_known_outcome_count": overall_known,
        "overall_positive_yield_pct": overall_yield_pct,
        "proxy_groups": proxy_groups,
        "non_causal_and_selection_bias_notice": NON_CAUSAL_AND_SELECTION_BIAS_NOTICE,
        "no_unsupported_fairness_claim": True,
    }
