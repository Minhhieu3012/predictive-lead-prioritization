"""TDD tests for Gate G1 dual baseline (RULES_BASELINE vs CURRENT_LAWFUL_FIFO) & unscored-row preservation."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.evaluation.gate_g1_decider import decide_gate_g1
from src.evaluation.temporal_benchmark import (
    compute_current_lawful_fifo_scores,
    evaluate_temporal_cohort,
)

VN_TZ = timezone(timedelta(hours=7))


def _make_eval_dataset(n_train: int = 160, n_test: int = 40, *, inject_post_t0_leak_count: int = 0):
    rng = np.random.default_rng(7)
    base_train = datetime(2026, 4, 1, 8, 0, 0, tzinfo=VN_TZ)
    base_test = datetime(2026, 9, 5, 8, 0, 0, tzinfo=VN_TZ)

    enq_rows = []
    out_rows = []

    for i in range(n_train + n_test):
        is_train = i < n_train
        t0 = (base_train + timedelta(days=i % 45, minutes=i)) if is_train else (
            base_test + timedelta(days=(i - n_train) % 10, minutes=i)
        )
        spec = "Full" if (i % 3 == 0) else ("Partial" if i % 3 == 1 else "Minimal")
        prior = None if (i % 5 == 0) else int(i % 4 + 1)
        pos_prob = 0.65 if spec == "Full" else (0.25 if spec == "Partial" else 0.10)
        label = "POSITIVE" if rng.random() < pos_prob else "NEGATIVE"

        is_leaked_test_row = (not is_train) and ((i - n_train) < inject_post_t0_leak_count)
        feat_avail = (t0 + timedelta(hours=2)).isoformat() if is_leaked_test_row else t0.isoformat()

        enq_id = f"DUAL-{i:04d}"
        enq_rows.append(
            {
                "enquiry_id": enq_id,
                "account_key": f"ACCT-{i % 70:03d}",
                "t0_time": t0.isoformat(),
                "extraction_time": (t0 + timedelta(hours=1)).isoformat(),
                "product_family": ["Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"][i % 3],
                "spec_completeness": spec,
                "is_urgent_replacement": "Urgent" if i % 15 == 0 else "Normal",
                "contract_due_date": (t0 + timedelta(days=20)).date().isoformat(),
                "industry_at_t0": "Manufacturing",
                "enquiry_channel_at_t0": "WEB_FORM" if i % 2 == 0 else "DIRECT_EMAIL",
                "region_at_t0": "South",
                "account_age_days_at_t0": "365",
                "prior_purchase_count_at_t0": "" if prior is None else str(prior),
                "estimated_value_band_at_t0": "HIGH" if spec == "Full" else "LOW",
                "workflow_state": "Open",
                "feature_event_time": t0.isoformat(),
                "feature_available_at": feat_avail,
            }
        )
        out_rows.append({"enquiry_id": enq_id, "label": label})

    return pd.DataFrame(enq_rows), pd.DataFrame(out_rows)


def test_compute_current_lawful_fifo_scores_tier0_and_fifo_ordering():
    """TIER_0 (Urgent or due<=7d) luôn xếp trên non-TIER_0; cùng tier thì t0_time sớm hơn điểm cao hơn."""
    df = pd.DataFrame(
        [
            # Non-TIER_0 đến rất sớm (07:00+07)
            {
                "enquiry_id": "STD-EARLY",
                "t0_time": "2026-09-01T07:00:00+07:00",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "workflow_state": "Open",
            },
            # Non-TIER_0 đến muộn hơn (09:00+07)
            {
                "enquiry_id": "STD-LATE",
                "t0_time": "2026-09-01T09:00:00+07:00",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "workflow_state": "Open",
            },
            # TIER_0 vì is_urgent_replacement='Urgent', đến 10:00+07
            {
                "enquiry_id": "T0-URGENT-LATE",
                "t0_time": "2026-09-01T10:00:00+07:00",
                "is_urgent_replacement": "Urgent",
                "contract_due_date": "2026-09-30",
                "workflow_state": "Open",
            },
            # TIER_0 vì contract_due_date trong 7 ngày, đến 08:00+07 (01:00Z)
            {
                "enquiry_id": "T0-DUE-EARLY",
                "t0_time": "2026-09-01T01:00:00Z",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-04",
                "workflow_state": "Open",
            },
            # Closed dù urgent không được lên TIER_0
            {
                "enquiry_id": "CLOSED-URGENT",
                "t0_time": "2026-09-01T06:00:00+07:00",
                "is_urgent_replacement": "Urgent",
                "contract_due_date": "2026-09-02",
                "workflow_state": "Closed",
            },
            # Thiếu t0_time vẫn phải trả float hữu hạn (không NaN/inf)
            {
                "enquiry_id": "MISSING-T0",
                "t0_time": "",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "workflow_state": "Open",
            },
        ]
    )

    scores = compute_current_lawful_fifo_scores(df, now_reference="2026-09-01T08:00:00+07:00")
    assert isinstance(scores, np.ndarray)
    assert len(scores) == len(df)
    assert np.all(np.isfinite(scores))

    by_id = dict(zip(df["enquiry_id"], scores))
    # TIER_0 > non-TIER_0 bất kể non-TIER_0 đến sớm hơn
    assert by_id["T0-DUE-EARLY"] > by_id["T0-URGENT-LATE"]
    assert by_id["T0-URGENT-LATE"] > by_id["CLOSED-URGENT"]
    assert by_id["T0-URGENT-LATE"] > by_id["STD-EARLY"]
    # Trong non-TIER_0: FIFO theo t0_time tăng dần (sớm hơn điểm cao hơn)
    assert by_id["CLOSED-URGENT"] > by_id["STD-EARLY"] > by_id["STD-LATE"] > by_id["MISSING-T0"]

    # Empty DataFrame an toàn
    empty_scores = compute_current_lawful_fifo_scores(pd.DataFrame())
    assert len(empty_scores) == 0


def test_evaluate_temporal_cohort_picks_fifo_when_stronger_and_blocks_inflated_lift():
    """Khi CURRENT_LAWFUL_FIFO mạnh hơn RULES_BASELINE, lift & baseline_selected_df phải lấy theo FIFO."""
    cutoff = "2026-08-31T23:59:59+07:00"
    # Cùng 1 ngày, capacity_k = 2:
    # - E1 (08:00, POSITIVE), E2 (08:30, POSITIVE): FIFO chọn {E1, E2} -> prec = 1.0
    # - E3 (09:00, NEGATIVE), E4 (09:30, NEGATIVE): Rules ưu tiên E3, E4 -> prec = 0.0 (hoặc 0.5)
    # Chỉnh E3=POSITIVE, E4=NEGATIVE và E2=POSITIVE, E1=POSITIVE:
    # - FIFO (t0 sớm nhất): chọn E1 (POS), E2 (POS) -> prec = 1.00
    # - RULES (baseline_score cao nhất): chọn E4 (NEG), E3 (POS) -> prec = 0.50
    # - MODEL (model_score cao nhất): chọn E1 (POS), E3 (POS) -> prec = 1.00
    # Nếu so với Rules yếu: lift = 1.00 / 0.50 = 2.00 (>= 1.20, gian lận!)
    # So với baseline mạnh hơn (FIFO = 1.00): lift = 1.00 / 1.00 = 1.00 (< 1.20, chặn gian lận!)
    df = pd.DataFrame(
        [
            {
                "enquiry_id": "E1",
                "account_key": "A1",
                "t0_time": "2026-09-01T08:00:00+07:00",
                "label": "POSITIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "baseline_score": 20.0,
                "model_score": 95.0,
            },
            {
                "enquiry_id": "E2",
                "account_key": "A2",
                "t0_time": "2026-09-01T08:30:00+07:00",
                "label": "POSITIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "baseline_score": 10.0,
                "model_score": 30.0,
            },
            {
                "enquiry_id": "E3",
                "account_key": "A3",
                "t0_time": "2026-09-01T09:00:00+07:00",
                "label": "POSITIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "baseline_score": 80.0,
                "model_score": 90.0,
            },
            {
                "enquiry_id": "E4",
                "account_key": "A4",
                "t0_time": "2026-09-01T09:30:00+07:00",
                "label": "NEGATIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "baseline_score": 95.0,
                "model_score": 10.0,
            },
        ]
    )

    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=2)

    assert bench["stronger_baseline_name"] == "CURRENT_LAWFUL_FIFO"
    assert bench["stronger_baseline_precision_at_k"] == 1.0
    assert bench["baselines_comparison"]["stronger_baseline_name"] == "CURRENT_LAWFUL_FIFO"
    assert bench["baselines_comparison"]["RULES_BASELINE"]["precision_at_k_conservative"] == 0.5
    assert bench["baselines_comparison"]["CURRENT_LAWFUL_FIFO"]["precision_at_k_conservative"] == 1.0
    # Lift phải tính theo CURRENT_LAWFUL_FIFO (1.0 / 1.0 = 1.0), KHÔNG phải 1.0 / 0.5 = 2.0
    assert bench["precision_at_k_lift"] == 1.0
    # baseline_selected_df phải là tập của CURRENT_LAWFUL_FIFO ({E1, E2})
    assert bench["baseline_selected_df"]["enquiry_id"].tolist() == ["E1", "E2"]


def test_evaluate_temporal_cohort_picks_rules_when_stronger_or_tied():
    """Khi RULES_BASELINE mạnh hơn hoặc hòa CURRENT_LAWFUL_FIFO, chọn RULES_BASELINE."""
    cutoff = "2026-08-31T23:59:59+07:00"
    # FIFO (t0 sớm): E1 (NEG), E2 (NEG) -> prec = 0.0
    # Rules: E3 (POS), E4 (NEG) -> prec = 0.5
    # Model: E3 (POS), E5 (POS) -> prec = 1.0 -> lift = 1.0 / 0.5 = 2.0
    df = pd.DataFrame(
        [
            {"enquiry_id": "E1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "NEGATIVE", "baseline_score": 10.0, "model_score": 10.0},
            {"enquiry_id": "E2", "account_key": "A2", "t0_time": "2026-09-01T08:30:00+07:00", "label": "NEGATIVE", "baseline_score": 20.0, "model_score": 20.0},
            {"enquiry_id": "E3", "account_key": "A3", "t0_time": "2026-09-01T09:00:00+07:00", "label": "POSITIVE", "baseline_score": 95.0, "model_score": 95.0},
            {"enquiry_id": "E4", "account_key": "A4", "t0_time": "2026-09-01T09:30:00+07:00", "label": "NEGATIVE", "baseline_score": 85.0, "model_score": 30.0},
            {"enquiry_id": "E5", "account_key": "A5", "t0_time": "2026-09-01T10:00:00+07:00", "label": "POSITIVE", "baseline_score": 5.0, "model_score": 90.0},
        ]
    )
    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=2)
    assert bench["stronger_baseline_name"] == "RULES_BASELINE"
    assert bench["stronger_baseline_precision_at_k"] == 0.5
    assert bench["precision_at_k_lift"] == 2.0
    assert bench["baseline_selected_df"]["enquiry_id"].tolist() == ["E3", "E4"]

    # Hòa precision -> ưu tiên RULES_BASELINE
    tied_df = pd.DataFrame(
        [
            {"enquiry_id": "T1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE", "baseline_score": 10.0, "model_score": 90.0},
            {"enquiry_id": "T2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "label": "POSITIVE", "baseline_score": 90.0, "model_score": 80.0},
        ]
    )
    tied_bench = evaluate_temporal_cohort(tied_df, training_cutoff_t0=cutoff, capacity_k=1)
    assert tied_bench["stronger_baseline_name"] == "RULES_BASELINE"
    assert tied_bench["baseline_selected_df"]["enquiry_id"].tolist() == ["T2"]


def test_unscored_rows_preserved_in_cohort_denominator_and_score_coverage():
    """Dòng thiếu feature (model_score=NaN) vẫn nằm trong mẫu số cohort -> score_coverage_pct < 100%."""
    cutoff = "2026-08-31T23:59:59+07:00"
    df = pd.DataFrame(
        [
            {"enquiry_id": "U1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE", "baseline_score": 80.0, "model_score": 90.0},
            {"enquiry_id": "U2", "account_key": "A2", "t0_time": "2026-09-01T08:30:00+07:00", "label": "NEGATIVE", "baseline_score": 70.0, "model_score": 40.0},
            {"enquiry_id": "U3", "account_key": "A3", "t0_time": "2026-09-01T09:00:00+07:00", "label": "POSITIVE", "baseline_score": 60.0, "model_score": float("nan")},
            {"enquiry_id": "U4", "account_key": "A4", "t0_time": "2026-09-01T09:30:00+07:00", "label": "NEGATIVE", "baseline_score": 50.0, "model_score": float("nan")},
        ]
    )
    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=2)
    assert bench["cohort_counts"]["total_eligible"] == 4
    assert bench["candidate_model_metrics"]["score_coverage_pct"] == 50.0
    assert bench["score_coverage"]["candidate_model_score_coverage_pct"] == 50.0
    assert bench["score_coverage"]["candidate_model_valid_scores"] == 2


def test_decide_gate_g1_records_dual_baseline_and_model_artifact_sha256(tmp_path: Path):
    """Gate G1 JSON report ghi nhận stronger_baseline_name, baselines_comparison và model_artifact_sha256."""
    cutoff = "2026-08-31T23:59:59+07:00"
    df = pd.DataFrame(
        [
            {"enquiry_id": "G1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE", "baseline_score": 10.0, "model_score": 90.0},
            {"enquiry_id": "G2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "label": "NEGATIVE", "baseline_score": 90.0, "model_score": 10.0},
        ]
    )
    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=1)
    report_path = tmp_path / "g1_report.json"
    rep = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=bench,
        bootstrap_result={"sufficient_clusters": False, "ci_lower_bound_exceeds_zero": False},
        data_origin="SYNTHETIC",
        train_manifest={
            "training_row_count": 1200,
            "positive_count": 200,
            "negative_count": 1000,
            "mature_horizon_days": 60,
            "model_artifact_sha256": "sha256:abc123def456",
        },
        report_path=report_path,
    )
    assert rep["stronger_baseline_name"] == "CURRENT_LAWFUL_FIFO"
    assert "RULES_BASELINE" in rep["baselines_comparison"]
    assert "CURRENT_LAWFUL_FIFO" in rep["baselines_comparison"]
    assert rep["model_artifact_sha256"] == "sha256:abc123def456"

    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert saved["stronger_baseline_name"] == "CURRENT_LAWFUL_FIFO"
    assert saved["model_artifact_sha256"] == "sha256:abc123def456"


def test_run_gate_g1_evaluation_reads_control_fixtures_and_preserves_unscored_rows(tmp_path: Path):
    """run_gate_g1_evaluation đọc control_fixtures_report.json (39/40 -> fail G1-C3) và giữ dòng lỗi feature."""
    from scripts.audit.run_gate_g1_eval import run_gate_g1_evaluation

    enq_df, out_df = _make_eval_dataset(n_train=120, n_test=20, inject_post_t0_leak_count=4)

    # Report 39/40 -> G1-C3 phải fail -> FALLBACK_RULES_BASELINE
    cf_39_path = tmp_path / "cf_39.json"
    cf_39_path.write_text(
        json.dumps({"total_fixtures": 40, "passed_count": 39, "failed_count": 1}),
        encoding="utf-8",
    )
    rep_path = tmp_path / "gate_g1_report.json"

    res = run_gate_g1_evaluation(
        enq_df=enq_df,
        out_df=out_df,
        training_cutoff_t0="2026-08-31T23:59:59+07:00",
        capacity_k=5,
        n_bootstrap=100,
        artifact_dir=None,
        lock_file=None,
        control_fixtures_report_path=cf_39_path,
        report_path=rep_path,
        data_origin="SYNTHETIC",
    )

    report = res["report"]
    # 4 dòng post-t0 leak không bị xóa khỏi cohort đánh giá -> tổng sealed vẫn đủ 20 và score_coverage < 100%
    assert report["cohort_counts"]["total_eligible"] == 20
    assert report["score_coverage"]["candidate_model_valid_scores"] == 16
    assert report["score_coverage"]["candidate_model_score_coverage_pct"] == 80.0
    assert report["score_coverage"]["rules_baseline_score_coverage_pct"] == 100.0
    # Đọc đúng 39/40 -> G1-C3 fail -> FALLBACK_RULES_BASELINE
    assert report["criteria_results"]["G1-C1"] is True
    assert report["criteria_results"]["G1-C2"] is True
    assert report["criteria_results"]["G1-C3"] is False
    assert "G1-C3" in report["failed_criteria"]
    assert report["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"
    assert report["stronger_baseline_name"] in {"RULES_BASELINE", "CURRENT_LAWFUL_FIFO"}
    assert "CURRENT_LAWFUL_FIFO" in report["baselines_comparison"]
    assert "RULES_BASELINE" in report["baselines_comparison"]

    # File control_fixtures_report.json không tồn tại -> G1-C3 fail (0 passed)
    res_missing = run_gate_g1_evaluation(
        enq_df=enq_df,
        out_df=out_df,
        training_cutoff_t0="2026-08-31T23:59:59+07:00",
        capacity_k=5,
        n_bootstrap=50,
        artifact_dir=None,
        lock_file=None,
        control_fixtures_report_path=tmp_path / "does_not_exist.json",
        report_path=None,
        data_origin="SYNTHETIC",
    )
    assert res_missing["controls_passed_count"] == 0
    assert res_missing["report"]["criteria_results"]["G1-C3"] is False
    assert res_missing["report"]["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"

    # File 40/40 passed -> G1-C3 pass
    cf_40_path = tmp_path / "cf_40.json"
    cf_40_path.write_text(
        json.dumps({"total_fixtures": 40, "passed_count": 40, "failed_count": 0}),
        encoding="utf-8",
    )
    res_40 = run_gate_g1_evaluation(
        enq_df=enq_df,
        out_df=out_df,
        training_cutoff_t0="2026-08-31T23:59:59+07:00",
        capacity_k=5,
        n_bootstrap=50,
        artifact_dir=None,
        lock_file=None,
        control_fixtures_report_path=cf_40_path,
        report_path=None,
        data_origin="SYNTHETIC",
    )
    assert res_40["controls_passed_count"] == 40
    assert res_40["report"]["criteria_results"]["G1-C3"] is True


def test_evaluate_temporal_cohort_accepts_explicit_current_baseline_col_and_tier0_due_replay():
    """Truyền current_baseline_score_col tường minh được tôn trọng và replay FIFO đặt TIER_0 (due<=7d) lên đầu."""
    cutoff = "2026-08-31T23:59:59+07:00"
    df = pd.DataFrame(
        [
            {
                "enquiry_id": "R-STD-EARLY",
                "account_key": "A1",
                "t0_time": "2026-09-01T08:00:00+07:00",
                "label": "NEGATIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-30",
                "baseline_score": 90.0,
                "model_score": 10.0,
            },
            {
                "enquiry_id": "R-DUE-LATE",
                "account_key": "A2",
                "t0_time": "2026-09-01T11:00:00+07:00",
                "label": "POSITIVE",
                "is_urgent_replacement": "Normal",
                "contract_due_date": "2026-09-04",
                "baseline_score": 20.0,
                "model_score": 95.0,
            },
        ]
    )
    df["current_lawful_fifo_score"] = compute_current_lawful_fifo_scores(df)
    bench = evaluate_temporal_cohort(
        df,
        training_cutoff_t0=cutoff,
        capacity_k=1,
        current_baseline_score_col="current_lawful_fifo_score",
    )
    # R-DUE-LATE có contract_due_date còn 3 ngày -> TIER_0 nên được chọn trước R-STD-EARLY
    assert bench["baselines_comparison"]["CURRENT_LAWFUL_FIFO"]["precision_at_k_conservative"] == 1.0
    assert bench["baseline_selected_df"]["enquiry_id"].tolist() == ["R-DUE-LATE"]
    assert bench["score_coverage"]["current_lawful_fifo_score_coverage_pct"] == 100.0

