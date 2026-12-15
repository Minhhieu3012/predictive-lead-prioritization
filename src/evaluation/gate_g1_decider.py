"""PLPT-28 / 1b / 2e-2g: Gate G1 Release Decider (G1-C1 to G1-C7) & Mandatory Rules Fallback."""

import json
import math
from pathlib import Path
from typing import Any

MIN_LIFT_THRESHOLD = 1.20
MIN_SEALED_TOTAL = 200
MIN_SEALED_POS = 40
MIN_SEALED_NEG = 40
MIN_TRAIN_TOTAL = 1000
MIN_TRAIN_POS = 100
MIN_TRAIN_NEG = 100
MIN_MATURE_HORIZON_DAYS = 60

DISCLAIMER = (
    "Offline ranking lift reflects historical qualification association "
    "and does not establish causal sales uplift."
)


def _sanitize_json_value(obj: Any) -> Any:
    """Đảm bảo không có bất kỳ giá trị NaN hoặc inf nào lọt vào JSON đầu ra."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize_json_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize_json_value(v) for v in obj]
    if isinstance(obj, tuple):
        return [_sanitize_json_value(v) for v in obj]
    return obj


def _extract_train_cohort_counts(
    *,
    train_cohort_counts: dict[str, Any] | None,
    train_manifest: dict[str, Any] | None,
    benchmark_result: dict[str, Any],
) -> dict[str, Any] | None:
    raw: dict[str, Any] | None = None
    if isinstance(train_cohort_counts, dict):
        raw = train_cohort_counts
    elif isinstance(train_manifest, dict):
        if isinstance(train_manifest.get("train_cohort_counts"), dict):
            raw = train_manifest["train_cohort_counts"]
        elif any(
            k in train_manifest for k in ("training_row_count", "positive_count", "negative_count")
        ):
            raw = {
                "total": train_manifest.get("training_row_count"),
                "positive": train_manifest.get("positive_count"),
                "negative": train_manifest.get("negative_count"),
                "mature_horizon_days": train_manifest.get("mature_horizon_days", MIN_MATURE_HORIZON_DAYS),
            }
    elif isinstance(benchmark_result.get("train_cohort_counts"), dict):
        raw = benchmark_result["train_cohort_counts"]

    if raw is None:
        return None

    def _to_int(val: Any, default: int = 0) -> int:
        if val is None:
            return default
        try:
            f = float(val)
            return int(f) if math.isfinite(f) else default
        except (TypeError, ValueError):
            return default

    total = _to_int(raw.get("total", raw.get("training_row_count", 0)))
    pos = _to_int(raw.get("positive", raw.get("positive_count", 0)))
    neg = _to_int(raw.get("negative", raw.get("negative_count", 0)))
    horizon = _to_int(raw.get("mature_horizon_days", MIN_MATURE_HORIZON_DAYS))
    reported_flag = bool(raw.get("g0_floor_met", True))
    verified = (
        reported_flag
        and total >= MIN_TRAIN_TOTAL
        and pos >= MIN_TRAIN_POS
        and neg >= MIN_TRAIN_NEG
        and horizon >= MIN_MATURE_HORIZON_DAYS
    )
    return {
        "total": total,
        "positive": pos,
        "negative": neg,
        "mature_horizon_days": horizon,
        "g0_floor_met": verified,
    }


def _verify_sealed_floor(benchmark_result: dict[str, Any]) -> bool:
    reported_floor_met = bool(benchmark_result.get("floor_met", False))
    if not reported_floor_met:
        return False

    cohort_counts = benchmark_result.get("cohort_counts")
    if not isinstance(cohort_counts, dict):
        return False

    try:
        total = int(cohort_counts.get("total_eligible", 0) or 0)
        pos = int(cohort_counts.get("verified_positive", 0) or 0)
        neg = int(cohort_counts.get("verified_negative", 0) or 0)
    except (TypeError, ValueError):
        return False

    return (
        total >= MIN_SEALED_TOTAL
        and pos >= MIN_SEALED_POS
        and neg >= MIN_SEALED_NEG
    )


def _verify_concentrated_missing_labels(benchmark_result: dict[str, Any]) -> bool:
    cml = benchmark_result.get("concentrated_missing_labels")
    if isinstance(cml, dict):
        if "concentrated_missing_labels_detected" in cml:
            return not bool(cml["concentrated_missing_labels_detected"])
        if "concentrated_missing_labels_ok" in cml:
            return bool(cml["concentrated_missing_labels_ok"])
    if "concentrated_missing_labels_ok" in benchmark_result:
        return bool(benchmark_result["concentrated_missing_labels_ok"])
    return True


def decide_gate_g1(
    *,
    g1_c1_pipeline_audit_passed: bool,
    g1_c2_baseline_ready: bool,
    g1_c3_controls_passed_count: int,
    benchmark_result: dict[str, Any],
    bootstrap_result: dict[str, Any],
    g1_c7_reviewer_signed_off: bool = False,
    data_origin: str = "SYNTHETIC",
    model_version: str = "plpt-logreg-v1.0.0",
    report_path: str | Path | None = None,
    train_cohort_counts: dict[str, Any] | None = None,
    train_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Đánh giá đồng thời cả 7 tiêu chí G1-C1..G1-C7 + ràng buộc sàn train/test & thiếu nhãn tập trung:
    - Tự đối chiếu lại cohort_counts sealed test (>=200, >=40P, >=40N) đồng thời tôn trọng floor_met=False.
    - Kiểm tra sàn tập train chín (>=1.000, >=100P, >=100N, mature_horizon_days >= 60); nếu thiếu bằng chứng
      hoặc không đạt khi data_origin == "REAL" -> fail G1-C4 và TRAIN_FLOOR_VERIFIED=False.
    - Kiểm tra math.isfinite(float(lift)) chống NaN/inf.
    - Nối concentrated_missing_labels_ok vào tiêu chí Gate G1 (G1-C4 & CONCENTRATED_MISSING_LABELS_OK).
    - Nếu là dữ liệu SYNTHETIC hoặc bất kỳ tiêu chí nào không đạt -> FALLBACK_RULES_BASELINE.
    """
    raw_lift = benchmark_result.get("precision_at_k_lift")
    lift: float | None = None
    if raw_lift is not None:
        try:
            cand_lift = float(raw_lift)
            if math.isfinite(cand_lift):
                lift = cand_lift
        except (TypeError, ValueError):
            lift = None

    sufficient_clusters = bool(bootstrap_result.get("sufficient_clusters", True))
    ci_exceeds_zero = bool(bootstrap_result.get("ci_lower_bound_exceeds_zero", False)) and sufficient_clusters
    coverage_met = bool(benchmark_result.get("coverage_gate_met", False))
    sealed_floor_verified = _verify_sealed_floor(benchmark_result)
    concentrated_missing_ok = _verify_concentrated_missing_labels(benchmark_result)

    normalized_train_counts = _extract_train_cohort_counts(
        train_cohort_counts=train_cohort_counts,
        train_manifest=train_manifest,
        benchmark_result=benchmark_result,
    )
    train_floor_verified = bool(
        normalized_train_counts is not None and normalized_train_counts.get("g0_floor_met", False)
    )
    is_real_data = str(data_origin).strip().upper() == "REAL"

    criteria = {
        "G1-C1": bool(g1_c1_pipeline_audit_passed),
        "G1-C2": bool(g1_c2_baseline_ready),
        "G1-C3": int(g1_c3_controls_passed_count) == 40,
        "G1-C4": (
            coverage_met
            and sealed_floor_verified
            and train_floor_verified
            and concentrated_missing_ok
        ),
        "G1-C5": (lift is not None) and math.isfinite(lift) and (lift >= MIN_LIFT_THRESHOLD),
        "G1-C6": ci_exceeds_zero,
        "G1-C7": bool(g1_c7_reviewer_signed_off),
        "TRAIN_FLOOR_VERIFIED": train_floor_verified,
        "CONCENTRATED_MISSING_LABELS_OK": concentrated_missing_ok,
        "REAL_DATA_VERIFIED": is_real_data,
    }

    failed_reasons = [k for k, passed in criteria.items() if not passed]
    all_passed = len(failed_reasons) == 0

    decision = "APPROVED_PREDICTIVE_ML" if all_passed else "FALLBACK_RULES_BASELINE"
    active_serving_mode = "PREDICTIVE_ML" if all_passed else "RULES_BASELINE"

    baselines_comparison = benchmark_result.get("baselines_comparison")
    stronger_baseline_name = benchmark_result.get("stronger_baseline_name")
    if stronger_baseline_name is None and isinstance(baselines_comparison, dict):
        stronger_baseline_name = baselines_comparison.get("stronger_baseline_name")
    model_artifact_sha256 = (
        train_manifest.get("model_artifact_sha256")
        if isinstance(train_manifest, dict)
        else None
    )

    report = _sanitize_json_value(
        {
            "evaluation_version": "gate-g1-eval-v1.1.0",
            "data_origin": data_origin,
            "model_version": model_version,
            "model_artifact_sha256": model_artifact_sha256,
            "capacity_k": benchmark_result.get("capacity_k"),
            "train_cohort_counts": normalized_train_counts,
            "cohort_counts": benchmark_result.get("cohort_counts"),
            "prevalence": benchmark_result.get("prevalence"),
            "score_coverage": benchmark_result.get("score_coverage"),
            "concentrated_missing_labels": benchmark_result.get("concentrated_missing_labels"),
            "sealed_cohort_fingerprint": benchmark_result.get("sealed_cohort_fingerprint"),
            "stronger_baseline_name": stronger_baseline_name,
            "baselines_comparison": baselines_comparison,
            "rules_baseline_metrics": benchmark_result.get("rules_baseline_metrics"),
            "candidate_model_metrics": benchmark_result.get("candidate_model_metrics"),
            "segment_breakdown": benchmark_result.get("segment_breakdown"),
            "lift_and_uncertainty": {
                "precision_at_k_lift": lift,
                "bootstrap_scheme": bootstrap_result.get("bootstrap_scheme"),
                "sufficient_clusters": bootstrap_result.get("sufficient_clusters"),
                "n_clusters": bootstrap_result.get("n_clusters"),
                "n_time_blocks": bootstrap_result.get("n_time_blocks"),
                "n_account_clusters": bootstrap_result.get("n_account_clusters"),
                "paired_diff_mean": bootstrap_result.get("paired_diff_mean"),
                "paired_95_ci": bootstrap_result.get("paired_95_ci"),
                "time_block_ci": bootstrap_result.get("time_block_ci"),
                "account_cluster_ci": bootstrap_result.get("account_cluster_ci"),
                "ci_lower_bound_exceeds_zero": ci_exceeds_zero,
            },
            "criteria_results": criteria,
            "failed_criteria": failed_reasons,
            "gate_g1_decision": decision,
            "active_serving_mode": active_serving_mode,
            "disclaimer": DISCLAIMER,
        }
    )

    if report_path is not None:
        out = Path(report_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False),
            encoding="utf-8",
        )

    return report
