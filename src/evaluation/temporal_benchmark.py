"""PLPT-28 / MOD 04: Frozen Temporal Evaluation Benchmark."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd

from src.rules.rules_engine import is_tier0_urgent

VN_TZ = timezone(timedelta(hours=7))

_FIFO_TIER0_BONUS = 1e12
_FIFO_TS_CAP = 1e11

MIN_SEALED_TOTAL = 200
MIN_SEALED_POS = 40
MIN_SEALED_NEG = 40
MIN_OUTCOME_COVERAGE_PCT = 90.0

CONCENTRATED_MISSING_MIN_SEGMENT_SIZE = 10
CONCENTRATED_MISSING_ABS_THRESHOLD_PCT = 20.0
CONCENTRATED_MISSING_DIFF_THRESHOLD_PP = 15.0


class SealedCohortAlreadyUsedError(RuntimeError):
    """Ngoại lệ khi tái sử dụng tập sealed test cohort đã đánh giá trước đó."""


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    try:
        if pd.isna(val):
            return True
    except (TypeError, ValueError):
        pass
    s = str(val).strip()
    return s == "" or s.lower() in {"nan", "none", "null"}


def _safe_round(val: float, digits: int = 4) -> float:
    if not math.isfinite(val):
        return 0.0
    return round(float(val), digits)


def _compute_cohort_fingerprint(df: pd.DataFrame, training_cutoff_t0: str) -> str:
    ids = sorted(df["enquiry_id"].astype(str).tolist()) if "enquiry_id" in df.columns else []
    payload = {"training_cutoff_t0": training_cutoff_t0, "enquiry_ids": ids}
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def verify_and_lock_sealed_cohort(
    df: pd.DataFrame,
    training_cutoff_t0: str,
    lock_file: str | Path | None = None,
) -> str:
    fp = _compute_cohort_fingerprint(df, training_cutoff_t0)
    if lock_file is None:
        return fp
    lp = Path(lock_file)
    locks: dict[str, dict] = {}
    if lp.exists():
        locks = json.loads(lp.read_text(encoding="utf-8"))
    if fp in locks:
        raise SealedCohortAlreadyUsedError(
            f"Sealed test cohort {fp[:12]} đã được sử dụng tại {locks[fp].get('locked_at')}; "
            "theo quy tắc single-use không được đánh giá lặp lại."
        )
    lp.parent.mkdir(parents=True, exist_ok=True)
    locks[fp] = {
        "training_cutoff_t0": training_cutoff_t0,
        "row_count": int(len(df)),
        "locked_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
    }
    lp.write_text(json.dumps(locks, indent=2, ensure_ascii=False), encoding="utf-8")
    return fp


def _parse_iso(val: Any) -> datetime | None:
    if _is_missing(val):
        return None
    s = str(val).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt
    except ValueError:
        return None


def _parse_iso_to_utc_ts(val: Any) -> float:
    dt = _parse_iso(val)
    if dt is None:
        return float("inf")
    return dt.astimezone(timezone.utc).timestamp()


def _format_vn_date(val: Any) -> str:
    dt = _parse_iso(val)
    if dt is not None:
        return dt.astimezone(VN_TZ).date().isoformat()
    raw = "" if _is_missing(val) else str(val).strip()
    return raw[:10] if len(raw) >= 10 else (raw or "UNKNOWN_DATE")


def _format_vn_week(val: Any) -> str:
    dt = _parse_iso(val)
    if dt is not None:
        iso_year, iso_week, _ = dt.astimezone(VN_TZ).isocalendar()
        return f"{iso_year:04d}-W{iso_week:02d}"
    return "UNKNOWN_WEEK"


def _resolve_canonical_ids(df: pd.DataFrame) -> list[str]:
    enq_ids = [
        "" if _is_missing(v) else str(v).strip()
        for v in (df["enquiry_id"].tolist() if "enquiry_id" in df.columns else [""] * len(df))
    ]
    if "canonical_enquiry_id" not in df.columns:
        return enq_ids
    canon_raw = df["canonical_enquiry_id"].tolist()
    return [
        enq_ids[i] if _is_missing(canon_raw[i]) else str(canon_raw[i]).strip()
        for i in range(len(enq_ids))
    ]


def _normalize_label_series(df: pd.DataFrame) -> pd.Series:
    if "label_norm" in df.columns:
        s = df["label_norm"].astype(str).str.strip().str.upper()
    elif "label" in df.columns:
        s = df["label"].astype(str).str.strip().str.upper()
    else:
        s = pd.Series(["UNKNOWN"] * len(df), index=df.index, dtype="object")
    s = s.where(s.isin({"POSITIVE", "NEGATIVE"}), "UNKNOWN")
    return s


def _build_canonical_unique_df(df: pd.DataFrame) -> pd.DataFrame:
    """
    Khử trùng theo _canonical_id để tính các thống kê cấp cohort (prevalence, floor counts,
    score_coverage, AP, concentrated missing labels) mà không bao giờ đếm đúp bản trùng
    hoặc bản ghi lặp nhiều ngày queue_date.
    """
    if df.empty:
        return df.copy()

    work = df.copy()
    if "_canonical_id" not in work.columns:
        work["_canonical_id"] = _resolve_canonical_ids(work)
    if "_t0_utc_ts" not in work.columns:
        work["_t0_utc_ts"] = [_parse_iso_to_utc_ts(t) for t in work["t0_time"]]
    if "label_norm" not in work.columns:
        work["label_norm"] = _normalize_label_series(work)

    # Sắp xếp nhất quán: nhãn đã biết (POSITIVE/NEGATIVE) ưu tiên khi có cùng canonical_id,
    # sau đó theo t0 UTC sớm nhất và enquiry_id tăng dần.
    work["_has_known_label"] = work["label_norm"].isin({"POSITIVE", "NEGATIVE"})
    work = work.sort_values(
        by=["_canonical_id", "_has_known_label", "_t0_utc_ts", "enquiry_id"],
        ascending=[True, False, True, True],
        kind="mergesort",
    )
    dedup = work.drop_duplicates(subset=["_canonical_id"], keep="first").drop(columns=["_has_known_label"])
    dedup = dedup.sort_values(
        by=["_t0_utc_ts", "_canonical_id", "enquiry_id"],
        ascending=[True, True, True],
        kind="mergesort",
    ).reset_index(drop=True)
    return dedup


def compute_average_precision(
    labels: np.ndarray,
    scores: np.ndarray,
    *,
    tie_break_keys: Sequence[Sequence[Any]] | None = None,
) -> float:
    """
    Tính Average Precision (PR-AUC) bất biến với hoán vị (shuffle-invariant) khi hòa điểm:
    - Khi không truyền tie_break_keys: dùng công thức PR-AUC gom nhóm theo mức điểm hòa
      (tương đương sklearn.metrics.average_precision_score), hoàn toàn bất biến với thứ tự
      dòng đầu vào kể cả khi có nhiều bản ghi hòa điểm.
    - Khi truyền tie_break_keys (vd: [t0_ts_list, enquiry_id_list]): phá hòa nhất quán theo
      (-score, *tie_break_keys), hoàn toàn bất biến với hoán vị hàng đầu vào.
    - Xử lý an toàn điểm NaN/inf bằng cách đẩy xuống cuối thứ hạng mà không sinh NaN/inf.
    """
    labels_arr = np.asarray(labels, dtype=float)
    scores_arr = np.asarray(scores, dtype=float)
    n = len(labels_arr)
    if n == 0 or len(scores_arr) != n:
        return 0.0

    labels_bin = (labels_arr > 0.0).astype(float)
    total_pos = float(np.sum(labels_bin))
    if total_pos <= 0.0:
        return 0.0

    finite_mask = np.isfinite(scores_arr)
    if np.any(finite_mask):
        min_finite = float(np.min(scores_arr[finite_mask]))
        missing_sentinel = min_finite - 1.0
    else:
        missing_sentinel = -1e18
    scores_clean = np.where(finite_mask, scores_arr, missing_sentinel)

    if tie_break_keys is not None:
        key_cols = [list(col) for col in tie_break_keys]
        indices = list(range(n))
        indices.sort(
            key=lambda i: (
                -float(scores_clean[i]),
                *(col[i] for col in key_cols),
            )
        )
        sorted_labels = labels_bin[indices]
        tp_cumsum = np.cumsum(sorted_labels)
        ranks = np.arange(1, n + 1, dtype=float)
        precisions = tp_cumsum / ranks
        ap = float(np.sum(precisions * sorted_labels) / total_pos)
        return ap if math.isfinite(ap) else 0.0

    # Tie-grouped exact PR-AUC (100% shuffle-invariant under tied scores)
    order = np.argsort(-scores_clean, kind="mergesort")
    sorted_scores = scores_clean[order]
    sorted_labels = labels_bin[order]
    distinct_mask = np.r_[np.diff(sorted_scores) != 0.0, True]
    end_indices = np.flatnonzero(distinct_mask)
    tp_cum = np.cumsum(sorted_labels)[end_indices]
    ranks = (end_indices + 1).astype(float)
    tp_prev = np.r_[0.0, tp_cum[:-1]]
    delta_tp = tp_cum - tp_prev
    precisions = tp_cum / ranks
    ap = float(np.sum(precisions * delta_tp) / total_pos)
    return ap if math.isfinite(ap) else 0.0


def _compute_score_coverage(df: pd.DataFrame, score_col: str) -> tuple[int, float]:
    n = len(df)
    if n == 0 or score_col not in df.columns:
        return 0, 0.0
    numeric_scores = pd.to_numeric(df[score_col], errors="coerce").to_numpy(dtype=float)
    valid_count = int(np.sum(np.isfinite(numeric_scores)))
    pct = _safe_round((valid_count / n) * 100.0, 2)
    return valid_count, pct


def _compute_prevalence_breakdown(canonical_df: pd.DataFrame) -> dict[str, Any]:
    total = int(len(canonical_df))
    if total == 0:
        empty_seg = {
            "total": 0,
            "known_labels": 0,
            "positive": 0,
            "overall_prevalence": 0.0,
            "known_label_prevalence": 0.0,
        }
        return {
            "overall_prevalence": 0.0,
            "known_label_prevalence": 0.0,
            "segment_prevalence": {
                "new_accounts": dict(empty_seg),
                "returning_accounts": dict(empty_seg),
            },
        }

    labels = canonical_df["label_norm"]
    pos = int((labels == "POSITIVE").sum())
    neg = int((labels == "NEGATIVE").sum())
    known = pos + neg

    prior_series = (
        pd.to_numeric(canonical_df["prior_purchase_count_at_t0"], errors="coerce")
        if "prior_purchase_count_at_t0" in canonical_df.columns
        else pd.Series([float("nan")] * total, index=canonical_df.index)
    )
    is_new = prior_series.isna() | (prior_series <= 0)

    def _seg_stats(sub: pd.DataFrame) -> dict[str, Any]:
        s_total = int(len(sub))
        if s_total == 0:
            return {
                "total": 0,
                "known_labels": 0,
                "positive": 0,
                "overall_prevalence": 0.0,
                "known_label_prevalence": 0.0,
            }
        s_pos = int((sub["label_norm"] == "POSITIVE").sum())
        s_neg = int((sub["label_norm"] == "NEGATIVE").sum())
        s_known = s_pos + s_neg
        return {
            "total": s_total,
            "known_labels": s_known,
            "positive": s_pos,
            "overall_prevalence": _safe_round(s_pos / s_total, 4),
            "known_label_prevalence": _safe_round(s_pos / s_known, 4) if s_known > 0 else 0.0,
        }

    return {
        "overall_prevalence": _safe_round(pos / total, 4),
        "known_label_prevalence": _safe_round(pos / known, 4) if known > 0 else 0.0,
        "segment_prevalence": {
            "new_accounts": _seg_stats(canonical_df[is_new]),
            "returning_accounts": _seg_stats(canonical_df[~is_new]),
        },
    }


def check_concentrated_missing_labels(
    df: pd.DataFrame,
    *,
    min_segment_size: int = CONCENTRATED_MISSING_MIN_SEGMENT_SIZE,
    abs_threshold_pct: float = CONCENTRATED_MISSING_ABS_THRESHOLD_PCT,
    diff_threshold_pp: float = CONCENTRATED_MISSING_DIFF_THRESHOLD_PP,
) -> dict[str, Any]:
    """
    2g: Kiểm tra tình trạng thiếu nhãn tập trung (concentrated missing labels) theo:
    - khối thời gian (_cohort_date theo ngày VN và _cohort_week theo tuần VN),
    - kênh nguồn (enquiry_channel_at_t0),
    - dòng sản phẩm (product_family),
    - khu vực (region_at_t0),
    - tài khoản mới vs cũ (new_accounts vs returning_accounts).
    Cảnh báo & đánh dấu concentrated_missing_labels_detected=True nếu bất kỳ phân khúc
    có quy mô hợp lệ (n >= min_segment_size, mặc định 10) có tỷ lệ thiếu nhãn > 20%
    HOẶC cao hơn trung bình chung >= 15pp.
    """
    if df is None or df.empty:
        return {
            "concentrated_missing_labels_detected": False,
            "concentrated_missing_labels_ok": True,
            "overall_missing_pct": 0.0,
            "min_segment_size": min_segment_size,
            "abs_threshold_pct": abs_threshold_pct,
            "diff_threshold_pp": diff_threshold_pp,
            "alerts": [],
            "dimensions_checked": [],
            "dimension_summaries": {},
        }

    work = df.copy()
    work["label_norm"] = _normalize_label_series(work)
    work["_is_missing_label"] = work["label_norm"] == "UNKNOWN"

    if "_cohort_date" not in work.columns and "t0_time" in work.columns:
        work["_cohort_date"] = [_format_vn_date(t) for t in work["t0_time"]]
    if "_cohort_week" not in work.columns and "t0_time" in work.columns:
        work["_cohort_week"] = [_format_vn_week(t) for t in work["t0_time"]]

    if "prior_purchase_count_at_t0" in work.columns:
        prior = pd.to_numeric(work["prior_purchase_count_at_t0"], errors="coerce")
        work["_account_segment"] = np.where(prior.isna() | (prior <= 0), "new_accounts", "returning_accounts")

    overall_missing_pct = _safe_round(float(work["_is_missing_label"].mean()) * 100.0, 2)

    candidate_dims = [
        ("cohort_date", "_cohort_date"),
        ("cohort_week", "_cohort_week"),
        ("enquiry_channel_at_t0", "enquiry_channel_at_t0"),
        ("product_family", "product_family"),
        ("region_at_t0", "region_at_t0"),
        ("account_segment", "_account_segment"),
    ]

    alerts: list[dict[str, Any]] = []
    dimensions_checked: list[str] = []
    dimension_summaries: dict[str, list[dict[str, Any]]] = {}

    for dim_name, col_name in candidate_dims:
        if col_name not in work.columns:
            continue
        dimensions_checked.append(dim_name)
        seg_series = pd.Series(
            ["MISSING" if _is_missing(v) else str(v).strip() for v in work[col_name].tolist()],
            index=work.index,
        )
        summaries: list[dict[str, Any]] = []
        for seg_val, grp in work.groupby(seg_series, sort=True):
            n_seg = int(len(grp))
            n_miss = int(grp["_is_missing_label"].sum())
            miss_pct = _safe_round((n_miss / n_seg) * 100.0, 2) if n_seg > 0 else 0.0
            diff_pp = _safe_round(miss_pct - overall_missing_pct, 2)
            eligible = n_seg >= min_segment_size

            reasons: list[str] = []
            if eligible:
                if miss_pct > abs_threshold_pct:
                    reasons.append(f"MISSING_PCT_GT_{abs_threshold_pct:g}PCT")
                if diff_pp >= diff_threshold_pp:
                    reasons.append(f"DIFF_GE_{diff_threshold_pp:g}PP_ABOVE_OVERALL")

            entry = {
                "segment": str(seg_val),
                "total_count": n_seg,
                "missing_count": n_miss,
                "missing_pct": miss_pct,
                "diff_from_overall_pp": diff_pp,
                "eligible_size": eligible,
                "flagged": len(reasons) > 0,
            }
            summaries.append(entry)
            if reasons:
                alerts.append(
                    {
                        "dimension": dim_name,
                        "segment": str(seg_val),
                        "total_count": n_seg,
                        "missing_count": n_miss,
                        "missing_pct": miss_pct,
                        "overall_missing_pct": overall_missing_pct,
                        "diff_from_overall_pp": diff_pp,
                        "reasons": reasons,
                    }
                )
        dimension_summaries[dim_name] = summaries

    detected = len(alerts) > 0
    return {
        "concentrated_missing_labels_detected": detected,
        "concentrated_missing_labels_ok": not detected,
        "overall_missing_pct": overall_missing_pct,
        "min_segment_size": min_segment_size,
        "abs_threshold_pct": abs_threshold_pct,
        "diff_threshold_pp": diff_threshold_pp,
        "alerts": alerts,
        "dimensions_checked": dimensions_checked,
        "dimension_summaries": dimension_summaries,
    }


def compute_current_lawful_fifo_scores(
    df: pd.DataFrame,
    now_reference: str | None = None,
) -> np.ndarray:
    """
    Tính điểm cho baseline hiện hành hợp lệ (CURRENT_LAWFUL_FIFO):
    - Ưu tiên TIER_0 trước (is_urgent_replacement == 'Urgent' hoặc contract_due_date
      trong hạn gấp/quá hạn theo is_tier0_urgent của rules_engine).
    - Sau đó FIFO theo t0_time tăng dần (hồ sơ đến sớm hơn có điểm cao hơn).
    - Luôn trả về mảng float hữu hạn (không NaN/inf) và bất biến với thứ tự dòng.
    """
    if df is None or df.empty:
        return np.array([], dtype=float)

    fixed_ref_dt = _parse_iso(now_reference) if now_reference is not None else None
    scores = np.empty(len(df), dtype=float)

    for idx, row in enumerate(df.to_dict(orient="records")):
        ref_dt = (
            fixed_ref_dt
            if fixed_ref_dt is not None
            else (_parse_iso(row.get("queue_date")) or _parse_iso(row.get("t0_time")))
        )
        tier0, _ = is_tier0_urgent(row, now=ref_dt)
        t0_ts = _parse_iso_to_utc_ts(row.get("t0_time"))
        if math.isfinite(t0_ts):
            clamped_ts = max(-_FIFO_TS_CAP, min(_FIFO_TS_CAP, t0_ts))
            fifo_component = _FIFO_TS_CAP - clamped_ts
        else:
            fifo_component = 0.0
        scores[idx] = (_FIFO_TIER0_BONUS if tier0 else 0.0) + fifo_component

    return scores


def _evaluate_method_metrics(
    cohort_df: pd.DataFrame,
    score_col: str,
    capacity_k: int,
    *,
    canonical_df: pd.DataFrame | None = None,
    carry_over_backlog: bool = True,
) -> dict[str, Any]:
    if cohort_df is None or cohort_df.empty:
        empty_df = cohort_df.copy() if cohort_df is not None else pd.DataFrame()
        return {
            "selected_count": 0,
            "precision_at_k_conservative": 0.0,
            "precision_at_k_upper_bound": 0.0,
            "recall_at_k": 0.0,
            "average_precision": 0.0,
            "selected_outcome_coverage_pct": 0.0,
            "score_coverage_pct": 0.0,
            "valid_score_count": 0,
            "new_account_precision_at_k": 0.0,
            "returning_account_precision_at_k": 0.0,
            "selected_df": empty_df,
        }

    df = cohort_df.copy()
    if "_canonical_id" not in df.columns:
        df["_canonical_id"] = _resolve_canonical_ids(df)
    if "_t0_utc_ts" not in df.columns:
        df["_t0_utc_ts"] = [_parse_iso_to_utc_ts(t) for t in df["t0_time"]]
    if "_cohort_date" not in df.columns:
        df["_cohort_date"] = [_format_vn_date(t) for t in df["t0_time"]]
    if "label_norm" not in df.columns:
        df["label_norm"] = _normalize_label_series(df)

    # Ép numeric cho score_col trước khi sort và đo score_coverage_pct trước khi fillna
    if score_col in df.columns:
        numeric_scores = pd.to_numeric(df[score_col], errors="coerce")
    else:
        numeric_scores = pd.Series([float("nan")] * len(df), index=df.index, dtype=float)
    finite_scores = np.isfinite(numeric_scores.to_numpy(dtype=float))
    df["_has_score"] = finite_scores
    df["_sort_score"] = np.where(finite_scores, numeric_scores.to_numpy(dtype=float), -1e18)

    tier0_fields = (
        "is_urgent_replacement",
        "urgency_flag_at_t0",
        "urgency_flag",
        "contract_due_date",
        "sla_due_date",
        "commitment_due_date",
    )
    if any(col in df.columns for col in tier0_fields):
        df["_is_tier0"] = [
            is_tier0_urgent(
                row,
                now=_parse_iso(row.get("queue_date")) or _parse_iso(row.get("t0_time")),
            )[0]
            for row in df.to_dict(orient="records")
        ]
    else:
        df["_is_tier0"] = False

    canon_ref = canonical_df if canonical_df is not None else _build_canonical_unique_df(df)
    valid_score_count, score_coverage_pct = _compute_score_coverage(canon_ref, score_col)

    has_queue_date = "queue_date" in df.columns and df["queue_date"].notna().any()
    if has_queue_date:
        df["_replay_date"] = [_format_vn_date(q) for q in df["queue_date"]]
    else:
        df["_replay_date"] = df["_cohort_date"]

    # Replay theo từng ngày (VN_TZ):
    # - Khử trùng theo _canonical_id ngay trong cùng 1 ngày TRƯỚC .head(capacity_k)
    # - Duy trì seen_enq xuyên suốt các ngày (first selection only)
    # - Hỗ trợ queue_date rõ ràng hoặc carry-over backlog nhiều ngày khi không có queue_date
    selected_parts: list[pd.DataFrame] = []
    seen_enq: set[str] = set()
    backlog_df = df.iloc[0:0].copy()

    sort_cols = ["_is_tier0", "_has_score", "_sort_score", "_t0_utc_ts", "_canonical_id", "enquiry_id"]
    sort_asc = [False, False, False, True, True, True]

    for _, day_df in df.groupby("_replay_date", sort=True):
        if has_queue_date or not carry_over_backlog:
            pool_df = day_df
        else:
            pool_df = pd.concat([backlog_df, day_df], ignore_index=True) if not backlog_df.empty else day_df

        pool_df = pool_df[~pool_df["_canonical_id"].isin(seen_enq)].copy()
        if pool_df.empty:
            backlog_df = df.iloc[0:0].copy()
            continue

        # Sort nhất quán (deterministic & shuffle-invariant) rồi khử trùng cùng ngày trước .head(capacity_k)
        pool_sorted = pool_df.sort_values(by=sort_cols, ascending=sort_asc, kind="mergesort")
        pool_unique = pool_sorted.drop_duplicates(subset=["_canonical_id"], keep="first")

        if capacity_k > 0:
            day_selected = pool_unique.head(capacity_k).copy()
        else:
            day_selected = pool_unique.iloc[0:0].copy()

        selected_ids_today = set(day_selected["_canonical_id"].tolist())
        seen_enq.update(selected_ids_today)
        if not day_selected.empty:
            selected_parts.append(day_selected)

        if not has_queue_date and carry_over_backlog:
            backlog_df = pool_unique[~pool_unique["_canonical_id"].isin(seen_enq)].copy()

    helper_cols = ["_has_score", "_sort_score", "_replay_date"]
    selected_df = (
        pd.concat(selected_parts, ignore_index=True).drop(columns=helper_cols, errors="ignore")
        if selected_parts
        else df.iloc[0:0].drop(columns=helper_cols, errors="ignore").copy()
    )

    known_df = canon_ref[canon_ref["label_norm"].isin({"POSITIVE", "NEGATIVE"})]
    if not known_df.empty and score_col in known_df.columns:
        known_scores = pd.to_numeric(known_df[score_col], errors="coerce").to_numpy(dtype=float)
        ap = compute_average_precision(
            (known_df["label_norm"] == "POSITIVE").astype(float).to_numpy(),
            known_scores,
        )
    else:
        ap = 0.0

    n_sel = int(len(selected_df))
    if n_sel == 0:
        return {
            "selected_count": 0,
            "precision_at_k_conservative": 0.0,
            "precision_at_k_upper_bound": 0.0,
            "recall_at_k": 0.0,
            "average_precision": _safe_round(ap, 4),
            "selected_outcome_coverage_pct": 0.0,
            "score_coverage_pct": score_coverage_pct,
            "valid_score_count": valid_score_count,
            "new_account_precision_at_k": 0.0,
            "returning_account_precision_at_k": 0.0,
            "selected_df": selected_df,
        }

    sel_labels = selected_df["label_norm"].to_numpy()
    sel_pos = int(np.sum(sel_labels == "POSITIVE"))
    sel_neg = int(np.sum(sel_labels == "NEGATIVE"))
    sel_unk = int(np.sum(sel_labels == "UNKNOWN"))

    prec_cons = sel_pos / n_sel
    prec_upper = (sel_pos + sel_unk) / n_sel
    sel_cov = ((sel_pos + sel_neg) / n_sel) * 100.0

    total_pos = int((canon_ref["label_norm"] == "POSITIVE").sum())
    recall_k = (sel_pos / total_pos) if total_pos > 0 else 0.0

    prior_series = (
        pd.to_numeric(selected_df["prior_purchase_count_at_t0"], errors="coerce")
        if "prior_purchase_count_at_t0" in selected_df.columns
        else pd.Series([float("nan")] * n_sel, index=selected_df.index)
    )
    is_new = prior_series.isna() | (prior_series <= 0)
    new_sel = selected_df[is_new]
    ret_sel = selected_df[~is_new]
    new_prec = float((new_sel["label_norm"] == "POSITIVE").mean()) if len(new_sel) > 0 else 0.0
    ret_prec = float((ret_sel["label_norm"] == "POSITIVE").mean()) if len(ret_sel) > 0 else 0.0

    return {
        "selected_count": n_sel,
        "precision_at_k_conservative": _safe_round(prec_cons, 4),
        "precision_at_k_upper_bound": _safe_round(prec_upper, 4),
        "recall_at_k": _safe_round(recall_k, 4),
        "average_precision": _safe_round(ap, 4),
        "selected_outcome_coverage_pct": _safe_round(sel_cov, 2),
        "score_coverage_pct": score_coverage_pct,
        "valid_score_count": valid_score_count,
        "new_account_precision_at_k": _safe_round(new_prec, 4),
        "returning_account_precision_at_k": _safe_round(ret_prec, 4),
        "selected_df": selected_df,
    }


def evaluate_temporal_cohort(
    sealed_df: pd.DataFrame,
    *,
    training_cutoff_t0: str,
    capacity_k: int = 25,
    baseline_score_col: str = "baseline_score",
    model_score_col: str = "model_score",
    current_baseline_score_col: str | None = None,
    lock_file: str | Path | None = None,
    carry_over_backlog: bool = True,
) -> dict[str, Any]:
    """
    Kiểm định trên tập sealed cohort sau training_cutoff_t0:
    - Tối thiểu 200 hồ sơ, >= 40 POSITIVE, >= 40 NEGATIVE, >= 90% độ phủ nhãn trưởng thành.
    - So sánh mô hình với baseline phi dự đoán mạnh hơn giữa RULES_BASELINE và CURRENT_LAWFUL_FIFO.
    - Xử lý an toàn DataFrame rỗng hoàn toàn (không có cột) và baseline = 0 không sinh NaN/inf.
    - Trả về đầy đủ metrics conservative, upper bound, Recall@K, AP shuffle-invariant,
      prevalence, score_coverage_pct, concentrated_missing_labels và phân tích New vs Returning.
    """
    cutoff_dt = _parse_iso(training_cutoff_t0)
    if cutoff_dt is None:
        raise ValueError(f"Invalid training_cutoff_t0: {training_cutoff_t0}")
    cutoff_utc_ts = cutoff_dt.astimezone(timezone.utc).timestamp()

    if sealed_df is None or sealed_df.empty or "t0_time" not in sealed_df.columns:
        fifo_score_col = current_baseline_score_col or "_current_lawful_fifo_score"
        empty_cols = [
            "enquiry_id",
            "t0_time",
            "label",
            "label_norm",
            baseline_score_col,
            model_score_col,
        ]
        if fifo_score_col not in empty_cols:
            empty_cols.append(fifo_score_col)
        df = pd.DataFrame(columns=empty_cols)
    else:
        df = sealed_df.copy()
        if "enquiry_id" not in df.columns:
            df["enquiry_id"] = [f"ROW-{i}" for i in range(len(df))]
        t0_ts_list = [_parse_iso_to_utc_ts(t) for t in df["t0_time"]]
        valid_time_mask = [math.isfinite(ts) and ts > cutoff_utc_ts for ts in t0_ts_list]
        df = df.loc[valid_time_mask].copy()
        df["_t0_utc_ts"] = [ts for ts, ok in zip(t0_ts_list, valid_time_mask) if ok]
        df["_cohort_date"] = [_format_vn_date(t) for t in df["t0_time"]]
        df["_cohort_week"] = [_format_vn_week(t) for t in df["t0_time"]]
        df["_canonical_id"] = _resolve_canonical_ids(df)
        df["label_norm"] = _normalize_label_series(df)
        if current_baseline_score_col and current_baseline_score_col in df.columns:
            fifo_score_col = current_baseline_score_col
        else:
            fifo_score_col = "_current_lawful_fifo_score"
            df[fifo_score_col] = (
                compute_current_lawful_fifo_scores(df)
                if not df.empty
                else pd.Series(dtype=float)
            )

    canonical_df = _build_canonical_unique_df(df)

    total_eligible = int(len(canonical_df))
    verified_pos = int((canonical_df["label_norm"] == "POSITIVE").sum()) if total_eligible > 0 else 0
    verified_neg = int((canonical_df["label_norm"] == "NEGATIVE").sum()) if total_eligible > 0 else 0
    unknown_imm = int((canonical_df["label_norm"] == "UNKNOWN").sum()) if total_eligible > 0 else 0
    coverage_pct = (
        _safe_round(((verified_pos + verified_neg) / total_eligible) * 100.0, 2)
        if total_eligible > 0
        else 0.0
    )

    floor_met = (
        total_eligible >= MIN_SEALED_TOTAL
        and verified_pos >= MIN_SEALED_POS
        and verified_neg >= MIN_SEALED_NEG
    )
    coverage_met = coverage_pct >= MIN_OUTCOME_COVERAGE_PCT

    prevalence = _compute_prevalence_breakdown(canonical_df)
    concentrated_missing = check_concentrated_missing_labels(canonical_df)

    base_metrics = _evaluate_method_metrics(
        df,
        baseline_score_col,
        capacity_k,
        canonical_df=canonical_df,
        carry_over_backlog=carry_over_backlog,
    )
    fifo_metrics = _evaluate_method_metrics(
        df,
        fifo_score_col,
        capacity_k,
        canonical_df=canonical_df,
        carry_over_backlog=carry_over_backlog,
    )
    model_metrics = _evaluate_method_metrics(
        df,
        model_score_col,
        capacity_k,
        canonical_df=canonical_df,
        carry_over_backlog=carry_over_backlog,
    )

    rules_p = base_metrics["precision_at_k_conservative"]
    fifo_p = fifo_metrics["precision_at_k_conservative"]
    if fifo_p > rules_p:
        stronger_baseline_name = "CURRENT_LAWFUL_FIFO"
        stronger_metrics = fifo_metrics
    else:
        stronger_baseline_name = "RULES_BASELINE"
        stronger_metrics = base_metrics
    stronger_p = stronger_metrics["precision_at_k_conservative"]

    model_p = model_metrics["precision_at_k_conservative"]
    if stronger_p > 0.0 and math.isfinite(stronger_p) and math.isfinite(model_p):
        raw_lift = model_p / stronger_p
        lift = round(raw_lift, 4) if math.isfinite(raw_lift) else None
    else:
        lift = None

    rules_metrics_public = {k: v for k, v in base_metrics.items() if k != "selected_df"}
    fifo_metrics_public = {k: v for k, v in fifo_metrics.items() if k != "selected_df"}
    baselines_comparison = {
        "stronger_baseline_name": stronger_baseline_name,
        "stronger_baseline_precision_at_k": stronger_p,
        "RULES_BASELINE": rules_metrics_public,
        "CURRENT_LAWFUL_FIFO": fifo_metrics_public,
    }

    return {
        "capacity_k": capacity_k,
        "cohort_counts": {
            "total_eligible": total_eligible,
            "verified_positive": verified_pos,
            "verified_negative": verified_neg,
            "unknown_immature": unknown_imm,
            "outcome_coverage_pct": coverage_pct,
            "overall_prevalence": prevalence["overall_prevalence"],
            "known_label_prevalence": prevalence["known_label_prevalence"],
        },
        "prevalence": prevalence,
        "score_coverage": {
            "rules_baseline_score_coverage_pct": base_metrics["score_coverage_pct"],
            "current_lawful_fifo_score_coverage_pct": fifo_metrics["score_coverage_pct"],
            "candidate_model_score_coverage_pct": model_metrics["score_coverage_pct"],
            "rules_baseline_valid_scores": base_metrics["valid_score_count"],
            "current_lawful_fifo_valid_scores": fifo_metrics["valid_score_count"],
            "candidate_model_valid_scores": model_metrics["valid_score_count"],
            "total_eligible": total_eligible,
        },
        "concentrated_missing_labels": concentrated_missing,
        "concentrated_missing_labels_ok": concentrated_missing["concentrated_missing_labels_ok"],
        "floor_met": floor_met,
        "coverage_gate_met": coverage_met
        and stronger_metrics["selected_outcome_coverage_pct"] >= MIN_OUTCOME_COVERAGE_PCT
        and model_metrics["selected_outcome_coverage_pct"] >= MIN_OUTCOME_COVERAGE_PCT,
        "sealed_cohort_fingerprint": verify_and_lock_sealed_cohort(df, training_cutoff_t0, lock_file=lock_file),
        "stronger_baseline_name": stronger_baseline_name,
        "stronger_baseline_precision_at_k": stronger_p,
        "baselines_comparison": baselines_comparison,
        "rules_baseline_metrics": rules_metrics_public,
        "candidate_model_metrics": {k: v for k, v in model_metrics.items() if k != "selected_df"},
        "segment_breakdown": {
            "new_accounts": {
                "rules_baseline_precision_at_k": base_metrics["new_account_precision_at_k"],
                "candidate_model_precision_at_k": model_metrics["new_account_precision_at_k"],
                "overall_prevalence": prevalence["segment_prevalence"]["new_accounts"]["overall_prevalence"],
                "known_label_prevalence": prevalence["segment_prevalence"]["new_accounts"]["known_label_prevalence"],
            },
            "returning_accounts": {
                "rules_baseline_precision_at_k": base_metrics["returning_account_precision_at_k"],
                "candidate_model_precision_at_k": model_metrics["returning_account_precision_at_k"],
                "overall_prevalence": prevalence["segment_prevalence"]["returning_accounts"]["overall_prevalence"],
                "known_label_prevalence": prevalence["segment_prevalence"]["returning_accounts"]["known_label_prevalence"],
            },
        },
        "precision_at_k_lift": lift,
        "sealed_df": df,
        "baseline_selected_df": stronger_metrics["selected_df"],
        "model_selected_df": model_metrics["selected_df"],
    }
