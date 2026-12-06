"""PLPT-28 / MOD 04: Dual-Scheme Conservative Paired Cluster Bootstrap CI (B=10,000, random_state=42)."""

from datetime import datetime, timedelta, timezone
import math
from typing import Any

import numpy as np
import pandas as pd

VN_TZ = timezone(timedelta(hours=7))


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


def _parse_iso_to_vn(val: Any) -> datetime | None:
    if _is_missing(val):
        return None
    s = str(val).strip()
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=VN_TZ)
        return dt.astimezone(VN_TZ)
    except ValueError:
        return None


def _format_time_block(val: Any, freq: str = "D") -> str:
    dt_vn = _parse_iso_to_vn(val)
    if dt_vn is None:
        raw = "" if _is_missing(val) else str(val).strip()
        return raw[:10] if len(raw) >= 10 else (raw or "UNKNOWN_DATE")
    if str(freq).strip().upper() == "W":
        iso_year, iso_week, _ = dt_vn.isocalendar()
        return f"{iso_year:04d}-W{iso_week:02d}"
    return dt_vn.date().isoformat()


def _parse_utc_ts(val: Any) -> float:
    dt_vn = _parse_iso_to_vn(val)
    if dt_vn is None:
        return float("inf")
    return dt_vn.astimezone(timezone.utc).timestamp()


def _safe_float(val: float, digits: int = 4) -> float:
    if not math.isfinite(val):
        return 0.0
    return round(float(val), digits)


def _run_cluster_bootstrap_matrix(
    cluster_matrix: np.ndarray,
    *,
    n_bootstrap: int,
    random_state: int,
) -> tuple[float, float, float]:
    """
    Thực hiện bootstrap trên ma trận cụm shape=(n_clusters, 4) với các cột:
    [in_base, base_tp, in_model, model_tp].
    Trả về (mean_diff, ci_low, ci_high).
    """
    n_clusters = len(cluster_matrix)
    if n_clusters == 0 or n_bootstrap <= 0:
        return 0.0, 0.0, 0.0

    rng = np.random.default_rng(random_state)
    diffs = np.empty(n_bootstrap, dtype=float)
    chunk_size = max(1, min(n_bootstrap, 250_000 // max(1, n_clusters)))

    offset = 0
    while offset < n_bootstrap:
        cur = min(chunk_size, n_bootstrap - offset)
        idx = rng.integers(0, n_clusters, size=(cur, n_clusters))
        sample_sums = cluster_matrix[idx].sum(axis=1)
        base_n = sample_sums[:, 0]
        base_tp = sample_sums[:, 1]
        model_n = sample_sums[:, 2]
        model_tp = sample_sums[:, 3]
        p_base = np.where(base_n > 0.0, base_tp / np.where(base_n > 0.0, base_n, 1.0), 0.0)
        p_model = np.where(model_n > 0.0, model_tp / np.where(model_n > 0.0, model_n, 1.0), 0.0)
        diffs[offset : offset + cur] = p_model - p_base
        offset += cur

    ci_low = float(np.percentile(diffs, 2.5))
    ci_high = float(np.percentile(diffs, 97.5))
    mean_diff = float(np.mean(diffs))
    return _safe_float(mean_diff), _safe_float(ci_low), _safe_float(ci_high)


def _build_account_cluster_ids(
    account_keys: list[str],
    dup_cluster_ids: list[str],
) -> list[str]:
    """
    Hợp nhất thành phần liên thông theo cả account_key (xuyên ngày) và dup_cluster_id (bản trùng cùng enquiry).
    Đảm bảo:
    - Mọi enquiry cùng account_key ở các ngày khác nhau nằm chung 1 cụm tài khoản.
    - Mọi bản trùng của cùng enquiry (chia sẻ canonical_enquiry_id / cluster_id) luôn nằm chung 1 cụm.
    - Bản ghi thiếu account_key (NaN / rỗng) được gán cụm riêng theo dup_cluster_id, không bị loại bỏ
      và không bị gom nhầm vào chung 1 cụm giả "".
    """
    n = len(account_keys)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    acct_first: dict[str, int] = {}
    dup_first: dict[str, int] = {}

    for i in range(n):
        dup_id = dup_cluster_ids[i]
        acct_raw = account_keys[i]
        acct_token = f"MISSING_ACCT::{dup_id}" if _is_missing(acct_raw) else f"ACCT::{acct_raw.strip()}"

        if acct_token in acct_first:
            union(acct_first[acct_token], i)
        else:
            acct_first[acct_token] = i

        if dup_id in dup_first:
            union(dup_first[dup_id], i)
        else:
            dup_first[dup_id] = i

    root_to_label: dict[int, str] = {}
    result: list[str] = []
    for i in range(n):
        r = find(i)
        if r not in root_to_label:
            acct_raw = account_keys[r]
            dup_id = dup_cluster_ids[r]
            root_to_label[r] = (
                f"MISSING_ACCT::{dup_id}" if _is_missing(acct_raw) else f"ACCT::{acct_raw.strip()}"
            )
        result.append(root_to_label[r])
    return result


def run_paired_cluster_bootstrap(
    sealed_df: pd.DataFrame,
    baseline_selected_ids: set[str],
    model_selected_ids: set[str],
    *,
    n_bootstrap: int = 10000,
    random_state: int = 42,
    min_clusters: int = 10,
    time_block_freq: str = "D",
) -> dict[str, Any]:
    """
    Paired Cluster Bootstrap bảo thủ kép (Dual-scheme conservative paired bootstrap):
    - Quy đổi t0_time sang giờ VN (UTC+7) trước khi tạo cohort_date_block.
    - Xử lý an toàn account_key bị NaN/rỗng bằng khóa riêng MISSING_ACCT::<dup_cluster_id>.
    - Ánh xạ bản trùng cùng enquiry qua canonical_enquiry_id / cluster_id (fallback enquiry_id)
      để khử đếm đúp và giữ các bản trùng ở chung cụm trong CẢ 2 cơ chế resample:
        1. Time-block resample (khối ngày/tuần VN — toàn bộ tài khoản trong khối đi cùng nhau)
        2. Account-cluster resample (toàn bộ enquiry của cùng account_key xuyên ngày đi cùng nhau)
    - 95% CI chính thức lấy bảo thủ kép:
        ci_low = min(time_block_low, account_low), ci_high = max(time_block_high, account_high).
      Chỉ xác nhận vượt 0 khi vững dưới CẢ 2 cấu trúc tương quan và đạt >= min_clusters ở cả 2 chiều.
    """
    if sealed_df is None or sealed_df.empty or "enquiry_id" not in sealed_df.columns:
        return {
            "status": "EMPTY_COHORT",
            "bootstrap_scheme": "DUAL_CONSERVATIVE_TIME_BLOCK_AND_ACCOUNT_CLUSTER",
            "n_bootstrap": n_bootstrap,
            "random_state": random_state,
            "min_clusters": min_clusters,
            "n_clusters": 0,
            "n_time_blocks": 0,
            "n_account_clusters": 0,
            "n_unique_enquiries": 0,
            "sufficient_clusters": False,
            "mean_diff": 0.0,
            "paired_diff_mean": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "paired_95_ci": [0.0, 0.0],
            "time_block_ci": [0.0, 0.0],
            "account_cluster_ci": [0.0, 0.0],
            "time_block_mean_diff": 0.0,
            "account_cluster_mean_diff": 0.0,
            "beats_zero": False,
            "ci_lower_bound_exceeds_zero": False,
        }

    df = sealed_df.copy()
    base_sel_str = {str(x).strip() for x in baseline_selected_ids if not _is_missing(x)}
    model_sel_str = {str(x).strip() for x in model_selected_ids if not _is_missing(x)}

    enq_ids = [
        "" if _is_missing(v) else str(v).strip()
        for v in df["enquiry_id"].tolist()
    ]
    if "canonical_enquiry_id" in df.columns:
        canon_raw = df["canonical_enquiry_id"].tolist()
        canon_ids = [
            enq_ids[i] if _is_missing(canon_raw[i]) else str(canon_raw[i]).strip()
            for i in range(len(enq_ids))
        ]
    else:
        canon_ids = list(enq_ids)

    if "cluster_id" in df.columns:
        clust_raw = df["cluster_id"].tolist()
        dup_cluster_ids = [
            canon_ids[i] if _is_missing(clust_raw[i]) else str(clust_raw[i]).strip()
            for i in range(len(canon_ids))
        ]
    else:
        dup_cluster_ids = list(canon_ids)

    t0_vals = df["t0_time"].tolist() if "t0_time" in df.columns else [None] * len(df)
    acct_vals = df["account_key"].tolist() if "account_key" in df.columns else [None] * len(df)
    label_vals = df["label"].tolist() if "label" in df.columns else ["UNKNOWN"] * len(df)

    work = pd.DataFrame(
        {
            "enquiry_id": enq_ids,
            "_canonical_id": canon_ids,
            "_dup_cluster_id": dup_cluster_ids,
            "_t0_utc_ts": [_parse_utc_ts(v) for v in t0_vals],
            "cohort_date_block": [_format_time_block(v, freq=time_block_freq) for v in t0_vals],
            "_account_key": ["" if _is_missing(v) else str(v).strip() for v in acct_vals],
            "_label_norm": [
                str(v).strip().upper() if not _is_missing(v) else "UNKNOWN" for v in label_vals
            ],
            "_in_base_row": [
                (enq_ids[i] in base_sel_str) or (canon_ids[i] in base_sel_str)
                for i in range(len(enq_ids))
            ],
            "_in_model_row": [
                (enq_ids[i] in model_sel_str) or (canon_ids[i] in model_sel_str)
                for i in range(len(enq_ids))
            ],
        }
    )

    # Sắp xếp nhất quán theo thời gian t0 UTC + enquiry_id trước khi gộp theo canonical_enquiry_id
    work = work.sort_values(
        by=["_t0_utc_ts", "_canonical_id", "enquiry_id"],
        ascending=[True, True, True],
        kind="mergesort",
    )

    # Khử trùng theo _canonical_id (chỉ đếm mỗi enquiry duy nhất tối đa 1 lần - first selection only / MOD 04)
    canonical_rows: list[dict[str, Any]] = []
    for cid, grp in work.groupby("_canonical_id", sort=True):
        # Ưu tiên nhãn đã biết đầu tiên (POSITIVE/NEGATIVE) nếu có bản trùng kèm nhãn
        known_labels = [lbl for lbl in grp["_label_norm"].tolist() if lbl in {"POSITIVE", "NEGATIVE"}]
        resolved_label = known_labels[0] if known_labels else "UNKNOWN"
        non_empty_accts = [a for a in grp["_account_key"].tolist() if not _is_missing(a)]
        resolved_acct = non_empty_accts[0] if non_empty_accts else ""
        first_row = grp.iloc[0]
        in_base = 1.0 if bool(grp["_in_base_row"].any()) else 0.0
        in_model = 1.0 if bool(grp["_in_model_row"].any()) else 0.0
        is_pos = 1.0 if resolved_label == "POSITIVE" else 0.0

        canonical_rows.append(
            {
                "_canonical_id": cid,
                "_dup_cluster_id": str(first_row["_dup_cluster_id"]),
                "_t0_utc_ts": float(first_row["_t0_utc_ts"]),
                "cohort_date_block": str(first_row["cohort_date_block"]),
                "_account_key": resolved_acct,
                "is_pos": is_pos,
                "in_base": in_base,
                "in_model": in_model,
                "base_tp": in_base * is_pos,
                "model_tp": in_model * is_pos,
            }
        )

    dedup_df = pd.DataFrame(canonical_rows)
    dedup_df = dedup_df.sort_values(
        by=["_t0_utc_ts", "_canonical_id"], ascending=[True, True], kind="mergesort"
    ).reset_index(drop=True)

    # Giữ các bản trùng (chung _dup_cluster_id) ở chung khối thời gian (neo theo khối sớm nhất của cụm)
    earliest_block_by_dup: dict[str, str] = {}
    for _, row in dedup_df.iterrows():
        dup_id = str(row["_dup_cluster_id"])
        if dup_id not in earliest_block_by_dup:
            earliest_block_by_dup[dup_id] = str(row["cohort_date_block"])
    dedup_df["_effective_time_block"] = [
        earliest_block_by_dup[str(d)] for d in dedup_df["_dup_cluster_id"].tolist()
    ]

    # Gom cụm tài khoản xuyên ngày + giữ các bản trùng cùng cụm (và bảo vệ account_key NaN/rỗng)
    dedup_df["_effective_account_cluster"] = _build_account_cluster_ids(
        dedup_df["_account_key"].tolist(),
        dedup_df["_dup_cluster_id"].tolist(),
    )

    time_grouped = (
        dedup_df.groupby("_effective_time_block", sort=True, dropna=False)[
            ["in_base", "base_tp", "in_model", "model_tp"]
        ]
        .sum()
        .to_numpy(dtype=float)
    )
    acct_grouped = (
        dedup_df.groupby("_effective_account_cluster", sort=True, dropna=False)[
            ["in_base", "base_tp", "in_model", "model_tp"]
        ]
        .sum()
        .to_numpy(dtype=float)
    )

    n_time_blocks = int(len(time_grouped))
    n_account_clusters = int(len(acct_grouped))
    n_clusters = min(n_time_blocks, n_account_clusters)

    if n_time_blocks < min_clusters or n_account_clusters < min_clusters:
        return {
            "status": "INSUFFICIENT_CLUSTERS",
            "bootstrap_scheme": "DUAL_CONSERVATIVE_TIME_BLOCK_AND_ACCOUNT_CLUSTER",
            "n_bootstrap": n_bootstrap,
            "random_state": random_state,
            "min_clusters": min_clusters,
            "n_clusters": n_clusters,
            "n_time_blocks": n_time_blocks,
            "n_account_clusters": n_account_clusters,
            "n_unique_enquiries": int(len(dedup_df)),
            "sufficient_clusters": False,
            "mean_diff": 0.0,
            "paired_diff_mean": 0.0,
            "ci_low": 0.0,
            "ci_high": 0.0,
            "paired_95_ci": [0.0, 0.0],
            "time_block_ci": [0.0, 0.0],
            "account_cluster_ci": [0.0, 0.0],
            "time_block_mean_diff": 0.0,
            "account_cluster_mean_diff": 0.0,
            "beats_zero": False,
            "ci_lower_bound_exceeds_zero": False,
        }

    tb_mean, tb_low, tb_high = _run_cluster_bootstrap_matrix(
        time_grouped,
        n_bootstrap=n_bootstrap,
        random_state=random_state,
    )
    acct_mean, acct_low, acct_high = _run_cluster_bootstrap_matrix(
        acct_grouped,
        n_bootstrap=n_bootstrap,
        random_state=random_state + 1,
    )

    ci_low = _safe_float(min(tb_low, acct_low))
    ci_high = _safe_float(max(tb_high, acct_high))
    mean_diff = _safe_float(0.5 * (tb_mean + acct_mean))
    beats_zero = bool(ci_low > 0.0)

    return {
        "status": "OK",
        "bootstrap_scheme": "DUAL_CONSERVATIVE_TIME_BLOCK_AND_ACCOUNT_CLUSTER",
        "n_bootstrap": n_bootstrap,
        "random_state": random_state,
        "min_clusters": min_clusters,
        "n_clusters": n_clusters,
        "n_time_blocks": n_time_blocks,
        "n_account_clusters": n_account_clusters,
        "n_unique_enquiries": int(len(dedup_df)),
        "sufficient_clusters": True,
        "mean_diff": mean_diff,
        "paired_diff_mean": mean_diff,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "paired_95_ci": [ci_low, ci_high],
        "time_block_ci": [tb_low, tb_high],
        "account_cluster_ci": [acct_low, acct_high],
        "time_block_mean_diff": tb_mean,
        "account_cluster_mean_diff": acct_mean,
        "beats_zero": beats_zero,
        "ci_lower_bound_exceeds_zero": beats_zero,
    }
