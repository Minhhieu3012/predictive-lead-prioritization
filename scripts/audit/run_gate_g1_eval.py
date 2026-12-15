"""PLPT-28 / MOD 04: Runner đánh giá Temporal Benchmark, Paired Bootstrap (B=10,000) & Gate G1."""

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from src.evaluation.gate_g1_decider import decide_gate_g1
from src.evaluation.paired_bootstrap import run_paired_cluster_bootstrap
from src.evaluation.temporal_benchmark import (
    compute_current_lawful_fifo_scores,
    evaluate_temporal_cohort,
)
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


def _read_control_fixtures_passed_count(report_path: Path | None) -> int:
    """Đọc số lượng control fixtures đạt thực tế từ control_fixtures_report.json (không hardcode 40)."""
    if report_path is None or not report_path.exists():
        return 0
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        passed_count = int(payload.get("passed_count", 0))
        failed_count = int(payload.get("failed_count", 0))
    except (TypeError, ValueError):
        return 0
    if failed_count > 0:
        return max(0, passed_count) if passed_count < 40 else 0
    return max(0, passed_count)


def run_gate_g1_evaluation(
    *,
    enq_path: Path | None = None,
    out_path: Path | None = None,
    enq_df: pd.DataFrame | None = None,
    out_df: pd.DataFrame | None = None,
    training_cutoff_t0: str = "2026-08-31T23:59:59+07:00",
    capacity_k: int = 25,
    n_bootstrap: int = 10000,
    random_state: int = 42,
    artifact_dir: Path | None = None,
    lock_file: Path | None = None,
    control_fixtures_report_path: Path | None = None,
    report_path: Path | None = None,
    data_origin: str = "SYNTHETIC",
    g1_c7_reviewer_signed_off: bool = False,
    enforce_g0_gate: bool = False,
) -> dict[str, Any]:
    """
    Chạy đầy đủ pipeline đánh giá Temporal Benchmark (so sánh với baseline mạnh hơn giữa
    RULES_BASELINE & CURRENT_LAWFUL_FIFO), Paired Bootstrap và quyết định Gate G1.
    - Không loại bỏ dòng thiếu/lỗi feature khỏi cohort đánh giá trước khi đo.
    - Đọc G1-C3 thực tế từ control_fixtures_report.json và tính G1-C1/G1-C2 từ điều kiện thật.
    """
    if enq_df is None:
        if enq_path is None or not enq_path.exists():
            raise FileNotFoundError(f"Không tìm thấy enquiries CSV: {enq_path}")
        raw_enq = pd.read_csv(enq_path, dtype=str).fillna("")
    else:
        raw_enq = enq_df.copy()

    if out_df is None:
        if out_path is None or not out_path.exists():
            raise FileNotFoundError(f"Không tìm thấy outcomes CSV: {out_path}")
        raw_out = pd.read_csv(out_path, dtype=str).fillna("")
    else:
        raw_out = out_df.copy()

    # Lọc các dòng hợp lệ có t0_time và product_family chuẩn
    raw_enq = raw_enq.drop(columns=[c for c in raw_enq.columns if c.endswith("_DO_NOT_USE")])
    raw_enq = raw_enq[
        (raw_enq["t0_time"].astype(str).str.strip() != "")
        & (raw_enq["product_family"].isin({"Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"}))
    ].copy()

    # 2b (MOD 04): Khử trùng và gắn canonical_enquiry_id + cluster_id trước khi huấn luyện/chấm điểm
    clean_enq, dedup_summary = attach_dedup_cluster_columns(raw_enq)

    trained = train_candidate_models(
        clean_enq,
        raw_out,
        training_cutoff_t0=training_cutoff_t0,
        artifact_dir=artifact_dir,
        enforce_g0_gate=enforce_g0_gate,
        data_origin=data_origin,
    )

    out_dedup = raw_out[["enquiry_id", "label"]].drop_duplicates(subset=["enquiry_id"], keep="first")
    merged = clean_enq.merge(out_dedup, on="enquiry_id", how="inner")

    # Giữ nguyên toàn bộ tập merged; chỉ chấm model_score cho dòng có feature hợp lệ,
    # gán NaN cho dòng không chấm được để score_coverage_pct & mẫu số cohort trung thực.
    feat_df, _ = build_pre_t0_features(merged, strict_leakage=False, drop_post_t0_rows=True)
    score_by_id: dict[str, float] = {}
    if not feat_df.empty:
        x_mat = trained["preprocessor"].transform(feat_df)
        pred_scores = trained["logreg"].predict_scores(x_mat)
        score_by_id = {
            str(eid): float(score)
            for eid, score in zip(feat_df["enquiry_id"].astype(str), pred_scores)
        }
    merged["model_score"] = [
        score_by_id.get(eid, float("nan")) for eid in merged["enquiry_id"].astype(str)
    ]

    merged["baseline_score"] = [
        float(calculate_rules_score(r)["rules_score"]) for r in merged.to_dict(orient="records")
    ]
    merged["current_lawful_fifo_score"] = compute_current_lawful_fifo_scores(merged)

    bench = evaluate_temporal_cohort(
        merged,
        training_cutoff_t0=training_cutoff_t0,
        capacity_k=capacity_k,
        current_baseline_score_col="current_lawful_fifo_score",
        lock_file=lock_file,
    )
    boot = run_paired_cluster_bootstrap(
        bench["sealed_df"],
        set(bench["baseline_selected_df"]["enquiry_id"]),
        set(bench["model_selected_df"]["enquiry_id"]),
        n_bootstrap=n_bootstrap,
        random_state=random_state,
    )

    controls_passed_count = _read_control_fixtures_passed_count(control_fixtures_report_path)
    g1_c1_pipeline_audit_passed = bool(dedup_summary["clean_count"] > 0)
    base_scores = pd.to_numeric(merged["baseline_score"], errors="coerce").to_numpy(dtype=float)
    fifo_scores = pd.to_numeric(merged["current_lawful_fifo_score"], errors="coerce").to_numpy(dtype=float)
    g1_c2_baseline_ready = bool(
        len(merged) > 0 and np.all(np.isfinite(base_scores)) and np.all(np.isfinite(fifo_scores))
    )

    rep = decide_gate_g1(
        g1_c1_pipeline_audit_passed=g1_c1_pipeline_audit_passed,
        g1_c2_baseline_ready=g1_c2_baseline_ready,
        g1_c3_controls_passed_count=controls_passed_count,
        benchmark_result=bench,
        bootstrap_result=boot,
        g1_c7_reviewer_signed_off=g1_c7_reviewer_signed_off,
        data_origin=data_origin,
        model_version=trained["manifest"]["model_version"],
        report_path=report_path,
        train_manifest=trained["manifest"],
    )
    return {
        "report": rep,
        "benchmark": bench,
        "bootstrap": boot,
        "dedup_summary": dedup_summary,
        "controls_passed_count": controls_passed_count,
    }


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

    lock_file: Path | None = (
        None
        if args.allow_synthetic_refresh
        else (PROJECT_ROOT / "artifacts" / "gate_g1" / "sealed_cohort_locks.json")
    )
    report_path = PROJECT_ROOT / "artifacts" / "gate_g1" / "gate_g1_benchmark_report.json"
    result = run_gate_g1_evaluation(
        enq_path=enq_path,
        out_path=out_path,
        training_cutoff_t0="2026-08-31T23:59:59+07:00",
        capacity_k=25,
        n_bootstrap=10000,
        random_state=42,
        artifact_dir=PROJECT_ROOT / "artifacts" / "models",
        lock_file=lock_file,
        control_fixtures_report_path=PROJECT_ROOT / "artifacts" / "gate_g1" / "control_fixtures_report.json",
        report_path=report_path,
        data_origin="SYNTHETIC",
        g1_c7_reviewer_signed_off=False,
        enforce_g0_gate=False,
    )
    rep = result["report"]
    print(
        f"Gate G1 Report written to {report_path}: "
        f"decision={rep['gate_g1_decision']}, mode={rep['active_serving_mode']}, "
        f"stronger_baseline={rep.get('stronger_baseline_name')}, dedup={result['dedup_summary']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
