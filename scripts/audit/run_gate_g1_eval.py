"""PLPT-28 / MOD 04: Runner đánh giá Temporal Benchmark, Paired Bootstrap (B=10,000) & Gate G1."""

import argparse
from pathlib import Path
import sys
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.evaluation.gate_g1_decider import decide_gate_g1
from src.evaluation.paired_bootstrap import run_paired_cluster_bootstrap
from src.evaluation.temporal_benchmark import evaluate_temporal_cohort
from src.features.pre_t0_store import build_pre_t0_features
from src.ingest.deduplicator import deduplicate_dataframe_with_steward
from src.models.train_candidates import train_candidate_models
from src.rules.rules_engine import calculate_rules_score


def attach_dedup_cluster_columns(
    raw_enq_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """
    Chạy nhận diện/khử trùng đa kênh từ src/ingest/deduplicator.py và gắn
    `canonical_enquiry_id` + `cluster_id` cho mọi hồ sơ trước khi huấn luyện/đánh giá:
    - Các bản trùng đã gộp chỉ còn 1 hồ sơ canonical duy nhất (tránh đếm đúp).
    - Các cặp nghi trùng nằm trong steward_review_queue được gắn chung `cluster_id`
      để luôn đi cùng nhau trong cùng cụm bootstrap (MOD 04).
    """
    clean_df, merge_logs_df, steward_df = deduplicate_dataframe_with_steward(raw_enq_df)
    clean_df = clean_df.copy()
    clean_df["canonical_enquiry_id"] = clean_df["enquiry_id"].astype(str).str.strip()

    # Liên kết các cặp steward_review_queue vào chung cluster_id (union-find)
    enq_ids = clean_df["canonical_enquiry_id"].tolist()
    parent: dict[str, str] = {eid: eid for eid in enq_ids}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        if a not in parent:
            parent[a] = a
        if b not in parent:
            parent[b] = b
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    if not steward_df.empty:
        for _, row in steward_df.iterrows():
            ea = str(row.get("enquiry_id_a") or "").strip()
            eb = str(row.get("enquiry_id_b") or "").strip()
            if ea and eb:
                union(ea, eb)

    steward_roots: dict[str, set[str]] = {}
    for eid in enq_ids:
        steward_roots.setdefault(find(eid), set()).add(eid)

    cluster_ids = []
    for eid in enq_ids:
        root = find(eid)
        if len(steward_roots[root]) > 1:
            cluster_ids.append(f"STEWARD_CLUSTER::{root}")
        else:
            cluster_ids.append(eid)
    clean_df["cluster_id"] = cluster_ids

    summary = {
        "raw_count": int(len(raw_enq_df)),
        "clean_count": int(len(clean_df)),
        "merged_duplicates_count": int(len(merge_logs_df)),
        "steward_review_pairs_count": int(len(steward_df)),
    }
    return clean_df, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chạy đánh giá Temporal Benchmark & Gate G1.")
    parser.add_argument(
        "--allow-synthetic-refresh",
        action="store_true",
        help="Chỉ dùng khi tái sinh báo cáo SYNTHETIC mẫu mà không làm đổi sealed_cohort_locks.json.",
    )
    args = parser.parse_args(argv)

    enq_path = PROJECT_ROOT / "data" / "raw" / "enquiries_snapshot.csv"
    out_path = PROJECT_ROOT / "data" / "raw" / "outcome_events.csv"
    if not enq_path.exists() or not out_path.exists():
        print("Không tìm thấy CSV trong data/raw/")
        return 1

    enq_df = pd.read_csv(enq_path, dtype=str).fillna("")
    out_df = pd.read_csv(out_path, dtype=str).fillna("")

    # Lọc các dòng hợp lệ có t0_time và product_family chuẩn
    enq_df = enq_df.drop(columns=[c for c in enq_df.columns if c.endswith("_DO_NOT_USE")])
    enq_df = enq_df[
        (enq_df["t0_time"].str.strip() != "")
        & (enq_df["product_family"].isin({"Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"}))
    ].copy()

    # 2b (MOD 04): Khử trùng và gắn canonical_enquiry_id + cluster_id trước khi huấn luyện/chấm điểm
    enq_df, dedup_summary = attach_dedup_cluster_columns(enq_df)

    cutoff = "2026-08-31T23:59:59+07:00"
    trained = train_candidate_models(
        enq_df,
        out_df,
        training_cutoff_t0=cutoff,
        artifact_dir=PROJECT_ROOT / "artifacts" / "models",
        enforce_g0_gate=False,
        data_origin="SYNTHETIC",
    )

    merged = enq_df.merge(out_df[["enquiry_id", "label"]], on="enquiry_id", how="inner")
    feat_df, _ = build_pre_t0_features(merged, strict_leakage=False, drop_post_t0_rows=True)
    merged = merged[merged["enquiry_id"].isin(set(feat_df["enquiry_id"]))].copy()

    x_mat = trained["preprocessor"].transform(feat_df)
    merged["model_score"] = trained["logreg"].predict_scores(x_mat)
    merged["baseline_score"] = [
        float(calculate_rules_score(r)["rules_score"]) for r in merged.to_dict(orient="records")
    ]

    lock_file: Path | None = (
        None
        if args.allow_synthetic_refresh
        else (PROJECT_ROOT / "artifacts" / "gate_g1" / "sealed_cohort_locks.json")
    )
    bench = evaluate_temporal_cohort(
        merged,
        training_cutoff_t0=cutoff,
        capacity_k=25,
        lock_file=lock_file,
    )
    boot = run_paired_cluster_bootstrap(
        bench["sealed_df"],
        set(bench["baseline_selected_df"]["enquiry_id"]),
        set(bench["model_selected_df"]["enquiry_id"]),
        n_bootstrap=10000,
        random_state=42,
    )
    report_path = PROJECT_ROOT / "artifacts" / "gate_g1" / "gate_g1_benchmark_report.json"
    rep = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=bench,
        bootstrap_result=boot,
        g1_c7_reviewer_signed_off=False,
        data_origin="SYNTHETIC",
        model_version=trained["manifest"]["model_version"],
        report_path=report_path,
        train_manifest=trained["manifest"],
    )
    print(
        f"Gate G1 Report written to {report_path}: "
        f"decision={rep['gate_g1_decision']}, mode={rep['active_serving_mode']}, "
        f"dedup={dedup_summary}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
