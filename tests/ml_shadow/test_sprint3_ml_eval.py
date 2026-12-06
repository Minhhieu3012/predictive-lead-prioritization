"""Tests cho PLPT-26 & PLPT-28: Pre-t0 Feature Store, Candidate ML Training, Explainer & Gate G1 Decider."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import json

import numpy as np
import pandas as pd

from src.evaluation.gate_g1_decider import decide_gate_g1
from src.evaluation.paired_bootstrap import run_paired_cluster_bootstrap
from src.evaluation.temporal_benchmark import (
    check_concentrated_missing_labels,
    compute_average_precision,
    evaluate_temporal_cohort,
)
from src.features.pre_t0_store import (
    MAX_FEATURE_COLUMNS,
    LeakageError,
    build_pre_t0_features,
    guard_no_outcome_join,
)
from src.models.explainer import explain_logreg_row, explain_tree_row
from src.models.train_candidates import (
    GateG0NotMetError,
    split_training_and_sealed_cohort,
    train_candidate_models,
)

VN_TZ = timezone(timedelta(hours=7))


def _make_synthetic_dataset(n_train: int = 240, n_test: int = 220):
    rng = np.random.default_rng(42)
    base_train = datetime(2026, 4, 1, 8, 0, 0, tzinfo=VN_TZ)
    base_test = datetime(2026, 9, 5, 8, 0, 0, tzinfo=VN_TZ)

    enq_rows = []
    out_rows = []

    for i in range(n_train + n_test):
        is_train = i < n_train
        t0 = (base_train + timedelta(days=i % 45)) if is_train else (base_test + timedelta(days=i % 20))
        spec = "Full" if (i % 3 == 0) else ("Partial" if i % 3 == 1 else "Minimal")
        prior = None if (i % 5 == 0) else int(i % 4 + 1)
        pos_prob = 0.65 if spec == "Full" else (0.25 if spec == "Partial" else 0.10)
        label = "POSITIVE" if rng.random() < pos_prob else "NEGATIVE"

        enq_id = f"SYN-{i:04d}"
        enq_rows.append(
            {
                "enquiry_id": enq_id,
                "account_key": f"ACCT-{i % 80:03d}",
                "t0_time": t0.isoformat(),
                "extraction_time": (t0 + timedelta(hours=1)).isoformat(),
                "product_family": ["Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"][i % 3],
                "spec_completeness": spec,
                "is_urgent_replacement": "Urgent" if i % 15 == 0 else "Normal",
                "contract_due_date": (t0 + timedelta(days=20)).date().isoformat(),
                "industry_at_t0": "Manufacturing",
                "enquiry_channel_at_t0": "WEB_FORM" if i % 2 == 0 else "DIRECT_EMAIL",
                "region_at_t0": "South",
                "account_age_days_at_t0": 365,
                "prior_purchase_count_at_t0": prior,
                "estimated_value_band_at_t0": "HIGH" if spec == "Full" else "LOW",
                "feature_event_time": t0.isoformat(),
                "feature_available_at": t0.isoformat(),
            }
        )
        out_rows.append(
            {
                "enquiry_id": enq_id,
                "label": label,
            }
        )

    return pd.DataFrame(enq_rows), pd.DataFrame(out_rows)


def test_pre_t0_store_leakage_and_pii_guards():
    df = pd.DataFrame([
        {
            "enquiry_id": "E-1",
            "account_key": "A-1",
            "t0_time": "2026-10-01T10:00:00+07:00",
            "product_family": "Motor_DongCo",
            "spec_completeness": "Full",
            "feature_event_time": "2026-10-01T10:00:00+07:00",
            "feature_available_at": "2026-10-01T10:00:00+07:00",
        },
        {
            "enquiry_id": "E-2",
            "account_key": "A-1",
            "t0_time": "2026-10-02T10:00:00+07:00",
            "product_family": "Motor_DongCo",
            "spec_completeness": "Minimal",
            "feature_event_time": "2026-10-02T10:00:00+07:00",
            "feature_available_at": "2026-10-02T10:00:00+07:00",
        },
    ])
    feat_df, feat_cols = build_pre_t0_features(df, strict_leakage=True)
    assert len(feat_cols) <= MAX_FEATURE_COLUMNS
    assert "account_key" not in feat_cols
    assert "enquiry_id" not in feat_cols
    assert list(feat_df["pre_t0_account_enquiry_count"]) == [0, 1]

    # CF-02: post-t0 feature_available_at > t0_time bị chặn
    leak_df = df.copy()
    leak_df.loc[0, "feature_available_at"] = "2026-10-01T10:00:01+07:00"
    try:
        build_pre_t0_features(leak_df, strict_leakage=True)
        assert False, "Expected LeakageError"
    except LeakageError:
        pass

    # CF-06: outcome join guard
    try:
        guard_no_outcome_join(["product_family", "label"])
        assert False, "Expected LeakageError"
    except LeakageError:
        pass


def test_ml_training_explainer_and_gate_g1_pipeline(tmp_path: Path):
    enq_df, out_df = _make_synthetic_dataset(n_train=240, n_test=220)
    cutoff = "2026-08-31T23:59:59+07:00"

    # Gate G0 strict chặn khi < 1,000 mẫu
    try:
        train_candidate_models(enq_df, out_df, training_cutoff_t0=cutoff, enforce_g0_gate=True)
        assert False, "Expected GateG0NotMetError"
    except GateG0NotMetError:
        pass

    # Chạy pipeline kiểm thử trên dữ liệu giả lập với enforce_g0_gate=False
    trained = train_candidate_models(
        enq_df,
        out_df,
        training_cutoff_t0=cutoff,
        artifact_dir=tmp_path / "models",
        enforce_g0_gate=False,
        data_origin="SYNTHETIC",
    )
    manifest = trained["manifest"]
    assert manifest["serving_mode_locked"] == "RULES_BASELINE"
    assert manifest["train_cohort_counts"]["mature_horizon_days"] == 60
    assert manifest["train_cohort_counts"]["g0_floor_met"] is False
    assert (tmp_path / "models" / manifest["model_version"] / "manifest.json").exists()

    # Explainer top-3
    sealed_raw = enq_df.merge(out_df, on="enquiry_id")
    sealed_feat, _ = build_pre_t0_features(sealed_raw, strict_leakage=True)
    exp_lr = explain_logreg_row(trained["logreg"], trained["preprocessor"], sealed_feat.iloc[[0]], sealed_raw.iloc[0].to_dict())
    exp_dt = explain_tree_row(trained["dtree"], trained["preprocessor"], sealed_feat.iloc[[0]], sealed_raw.iloc[0].to_dict())
    assert len(exp_lr["contributing_factors"]) == 3
    assert len(exp_dt["contributing_factors"]) <= 3
    assert "not causal proof" in exp_lr["disclaimer"]

    # Temporal benchmark + paired bootstrap + Gate G1 decider
    x_sealed = trained["preprocessor"].transform(sealed_feat)
    sealed_raw["model_score"] = trained["logreg"].predict_scores(x_sealed)
    sealed_raw["baseline_score"] = 50.0

    bench = evaluate_temporal_cohort(
        sealed_raw,
        training_cutoff_t0=cutoff,
        capacity_k=10,
    )
    assert bench["floor_met"] is True
    assert bench["coverage_gate_met"] is True

    boot = run_paired_cluster_bootstrap(
        bench["sealed_df"],
        set(bench["baseline_selected_df"]["enquiry_id"]),
        set(bench["model_selected_df"]["enquiry_id"]),
        n_bootstrap=200,
        random_state=42,
    )
    assert len(boot["paired_95_ci"]) == 2

    # Trên dữ liệu SYNTHETIC bắt buộc FALLBACK_RULES_BASELINE
    g1_syn = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=bench,
        bootstrap_result=boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="SYNTHETIC",
        report_path=tmp_path / "gate_g1_report.json",
    )
    assert g1_syn["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"
    assert g1_syn["active_serving_mode"] == "RULES_BASELINE"
    assert "REAL_DATA_VERIFIED" in g1_syn["failed_criteria"]
    assert (tmp_path / "gate_g1_report.json").exists()

    # Mô phỏng dữ liệu REAL đạt đủ G1-C1..G1-C7 + sàn train/test -> APPROVED_PREDICTIVE_ML
    fake_bench = {
        "capacity_k": 20,
        "cohort_counts": bench["cohort_counts"],
        "floor_met": True,
        "coverage_gate_met": True,
        "concentrated_missing_labels_ok": True,
        "rules_baseline_metrics": bench["rules_baseline_metrics"],
        "candidate_model_metrics": bench["candidate_model_metrics"],
        "precision_at_k_lift": 1.29,
    }
    fake_boot = {
        "sufficient_clusters": True,
        "paired_diff_mean": 0.08,
        "paired_95_ci": [0.02, 0.15],
        "ci_lower_bound_exceeds_zero": True,
    }
    valid_train_counts = {
        "total": 1050,
        "positive": 150,
        "negative": 900,
        "mature_horizon_days": 60,
        "g0_floor_met": True,
    }
    g1_real = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=fake_bench,
        bootstrap_result=fake_boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
        train_cohort_counts=valid_train_counts,
    )
    assert g1_real["gate_g1_decision"] == "APPROVED_PREDICTIVE_ML"
    assert g1_real["active_serving_mode"] == "PREDICTIVE_ML"


def test_gate_g1_failure_modes_and_single_use_lock(tmp_path: Path):
    from src.evaluation.temporal_benchmark import SealedCohortAlreadyUsedError

    enq_df, out_df = _make_synthetic_dataset(n_train=240, n_test=220)
    cutoff = "2026-08-31T23:59:59+07:00"
    trained = train_candidate_models(enq_df, out_df, training_cutoff_t0=cutoff, enforce_g0_gate=False)
    merged = enq_df.merge(out_df, on="enquiry_id")
    feat_df, _ = build_pre_t0_features(merged, strict_leakage=True)
    merged["model_score"] = trained["logreg"].predict_scores(trained["preprocessor"].transform(feat_df))
    merged["baseline_score"] = 50.0

    lock_file = tmp_path / "locks.json"
    bench = evaluate_temporal_cohort(merged, training_cutoff_t0=cutoff, capacity_k=10, lock_file=lock_file)

    # Khóa single-use: chạy lại cùng tập sealed cohort phải ném SealedCohortAlreadyUsedError
    try:
        evaluate_temporal_cohort(merged, training_cutoff_t0=cutoff, capacity_k=10, lock_file=lock_file)
        assert False, "Expected SealedCohortAlreadyUsedError"
    except SealedCohortAlreadyUsedError:
        pass

    # Ca thiếu dữ liệu / coverage thấp / lift < 1.20 / CI <= 0 / thiếu phê duyệt đều phải fallback
    for overrides in (
        {"floor_met": False},
        {"coverage_gate_met": False},
        {"precision_at_k_lift": 1.15},
    ):
        b = {**bench, **overrides}
        if "precision_at_k_lift" not in overrides:
            b["precision_at_k_lift"] = 1.25
        rep = decide_gate_g1(
            g1_c1_pipeline_audit_passed=True,
            g1_c2_baseline_ready=True,
            g1_c3_controls_passed_count=40,
            benchmark_result=b,
            bootstrap_result={"paired_diff_mean": 0.05, "paired_95_ci": [0.01, 0.09], "ci_lower_bound_exceeds_zero": True},
            g1_c7_reviewer_signed_off=True,
            data_origin="REAL",
        )
        assert rep["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"

    # CI lower bound <= 0 -> fallback
    rep_ci = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result={**bench, "precision_at_k_lift": 1.25},
        bootstrap_result={"paired_diff_mean": 0.02, "paired_95_ci": [-0.01, 0.05], "ci_lower_bound_exceeds_zero": False},
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
    )
    assert rep_ci["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"

    # Thiếu phê duyệt Model Reviewer (G1-C7=False) -> fallback
    rep_rev = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result={**bench, "precision_at_k_lift": 1.25},
        bootstrap_result={"paired_diff_mean": 0.05, "paired_95_ci": [0.01, 0.09], "ci_lower_bound_exceeds_zero": True},
        g1_c7_reviewer_signed_off=False,
        data_origin="REAL",
    )
    assert rep_rev["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"


def test_paired_bootstrap_insufficient_clusters():
    # 3 clusters (< min_clusters=10): model chọn toàn POSITIVE, baseline chọn toàn NEGATIVE
    sealed_df = pd.DataFrame([
        {"enquiry_id": "C1-M", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "C1-B", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "NEGATIVE"},
        {"enquiry_id": "C2-M", "account_key": "A2", "t0_time": "2026-09-02T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "C2-B", "account_key": "A2", "t0_time": "2026-09-02T08:00:00+07:00", "label": "NEGATIVE"},
        {"enquiry_id": "C3-M", "account_key": "A3", "t0_time": "2026-09-03T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "C3-B", "account_key": "A3", "t0_time": "2026-09-03T08:00:00+07:00", "label": "NEGATIVE"},
    ])
    res_low = run_paired_cluster_bootstrap(
        sealed_df,
        baseline_selected_ids={"C1-B", "C2-B", "C3-B"},
        model_selected_ids={"C1-M", "C2-M", "C3-M"},
        n_bootstrap=200,
        random_state=42,
        min_clusters=10,
    )
    assert res_low["n_clusters"] == 3
    assert res_low["sufficient_clusters"] is False
    assert res_low["ci_lower_bound_exceeds_zero"] is False

    res_ok = run_paired_cluster_bootstrap(
        sealed_df,
        baseline_selected_ids={"C1-B", "C2-B", "C3-B"},
        model_selected_ids={"C1-M", "C2-M", "C3-M"},
        n_bootstrap=200,
        random_state=42,
        min_clusters=3,
    )
    assert res_ok["n_clusters"] == 3
    assert res_ok["sufficient_clusters"] is True
    assert res_ok["ci_lower_bound_exceeds_zero"] is True


def test_pre_t0_store_lineage_and_account_masking(tmp_path: Path):
    import contextlib
    import sqlite3
    from src.features.pre_t0_store import build_pre_t0_store

    db_path = tmp_path / "feat_store.db"
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE clean_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT,
                    t0_time TEXT,
                    product_family TEXT,
                    spec_completeness TEXT,
                    is_urgent_replacement TEXT,
                    contract_due_date TEXT,
                    industry_at_t0 TEXT,
                    enquiry_channel_at_t0 TEXT,
                    region_at_t0 TEXT,
                    account_age_days_at_t0 INTEGER,
                    prior_purchase_count_at_t0 INTEGER,
                    estimated_value_band_at_t0 TEXT,
                    feature_event_time TEXT,
                    feature_available_at TEXT
                )
                """
            )
            conn.executemany(
                "INSERT INTO clean_enquiries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        "E-OK-1", "ACCT-1", "2026-10-01T08:00:00+07:00",
                        "Motor_DongCo", "Full", "Normal", "2026-10-20",
                        "Manufacturing", "WEB_FORM", "South", 100, 1, "HIGH",
                        "2026-10-01T08:00:00+07:00", "2026-10-01T08:00:00+07:00",
                    ),
                    (
                        "E-OK-2", "ACCT-1", "2026-10-05T08:00:00+07:00",
                        "Drive_BienTan", "Partial", "Normal", "2026-10-25",
                        "Manufacturing", "DIRECT_EMAIL", "South", 104, 1, "MEDIUM",
                        "2026-10-05T08:00:00+07:00", "2026-10-05T08:00:00+07:00",
                    ),
                    (
                        "E-NO-ACCT", "", "2026-10-06T08:00:00+07:00",
                        "Motor_DongCo", "Full", "Normal", "2026-10-26",
                        "Manufacturing", "WEB_FORM", "North", None, None, "LOW",
                        "2026-10-06T08:00:00+07:00", "2026-10-06T08:00:00+07:00",
                    ),
                    (
                        "E-LEAK", "ACCT-9", "2026-10-01T08:00:00+07:00",
                        "Motor_DongCo", "Full", "Normal", "2026-10-20",
                        "Manufacturing", "WEB_FORM", "South", 50, 0, "HIGH",
                        "2026-10-01T09:00:00+07:00", "2026-10-01T08:00:00+07:00",
                    ),
                ],
            )
            conn.commit()

    res = build_pre_t0_store(db_path)
    assert res["status"] == "SUCCESS"
    assert res["feature_count"] == 3
    assert res["rejected_count"] == 1

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.row_factory = sqlite3.Row
            feat_cols = {r["name"] for r in conn.execute("PRAGMA table_info(pre_t0_features)").fetchall()}
            lin_cols = {r["name"] for r in conn.execute("PRAGMA table_info(pre_t0_feature_lineage)").fetchall()}
            assert "account_key" not in feat_cols
            assert "account_key" not in lin_cols

            feats = {r["enquiry_id"]: dict(r) for r in conn.execute("SELECT * FROM pre_t0_features").fetchall()}
            assert feats["E-OK-1"]["account_history_status"] == "NO_PRIOR_ENQUIRY_OBSERVED"
            assert feats["E-OK-2"]["account_history_status"] == "HISTORY_FOUND"
            assert feats["E-NO-ACCT"]["account_history_status"] == "UNKNOWN"
            assert "E-LEAK" not in feats

            lin = {r["enquiry_id"]: dict(r) for r in conn.execute("SELECT * FROM pre_t0_feature_lineage").fetchall()}
            assert lin["E-LEAK"]["feature_status"] == "REJECTED"
            assert lin["E-LEAK"]["rejection_code"] == "FEATURE_EVENT_AFTER_T0"
            assert lin["E-OK-1"]["feature_status"] == "READY"
            assert lin["E-OK-1"]["rejection_code"] is None


def test_1b_runtime_floors_train_gate_and_natural_prevalence(tmp_path: Path):
    """1b: Runtime floor_met=False khi <200/<40P/<40N, giữ UNKNOWN trong sealed test, và chặn sàn train tại Gate G1."""
    cutoff = "2026-08-31T23:59:59+07:00"
    base_test = datetime(2026, 9, 1, 9, 0, tzinfo=VN_TZ)

    def _build_sealed(n_pos: int, n_neg: int, n_unk: int = 0) -> pd.DataFrame:
        rows = []
        idx = 0
        for lbl, cnt in (("POSITIVE", n_pos), ("NEGATIVE", n_neg), ("UNKNOWN", n_unk)):
            for _ in range(cnt):
                t0 = base_test + timedelta(days=idx % 20, minutes=idx)
                rows.append(
                    {
                        "enquiry_id": f"F1B-{idx:04d}",
                        "account_key": f"ACCT-{idx % 60:03d}",
                        "t0_time": t0.isoformat(),
                        "label": lbl,
                        "baseline_score": 50.0,
                        "model_score": 80.0 if lbl == "POSITIVE" else 30.0,
                    }
                )
                idx += 1
        return pd.DataFrame(rows)

    # Runtime floor_met=False cho từng ca vi phạm: <200 tổng, <40P, <40N
    assert evaluate_temporal_cohort(_build_sealed(50, 50), training_cutoff_t0=cutoff)["floor_met"] is False
    assert evaluate_temporal_cohort(_build_sealed(39, 170), training_cutoff_t0=cutoff)["floor_met"] is False
    assert evaluate_temporal_cohort(_build_sealed(170, 39), training_cutoff_t0=cutoff)["floor_met"] is False
    ok_bench = evaluate_temporal_cohort(_build_sealed(60, 140), training_cutoff_t0=cutoff)
    assert ok_bench["floor_met"] is True

    # split_training_and_sealed_cohort KHÔNG lọc bỏ nhãn UNKNOWN khỏi SEALED_LATER_TEST
    enq_df, out_df = _make_synthetic_dataset(n_train=120, n_test=60)
    post_ids = enq_df.iloc[120:135]["enquiry_id"].tolist()
    out_df.loc[out_df["enquiry_id"].isin(post_ids), "label"] = "UNKNOWN"

    train_split, sealed_split = split_training_and_sealed_cohort(
        enq_df,
        out_df,
        training_cutoff_t0=cutoff,
        train_target_count=1000,
        sealed_test_count=200,
    )
    assert len(sealed_split) == 60
    assert int((sealed_split["label_norm"] == "UNKNOWN").sum()) == 15
    meta = sealed_split.attrs["split_metadata"]
    assert meta["natural_prevalence_preserved"] is True
    assert meta["train_floor_met"] is False
    assert meta["sealed_floor_met"] is False
    assert train_split.attrs["natural_prevalence_preserved"] is True

    # decide_gate_g1 tự đối chiếu cohort_counts và sàn train khi data_origin == "REAL"
    valid_boot = {"sufficient_clusters": True, "paired_diff_mean": 0.1, "paired_95_ci": [0.02, 0.18], "ci_lower_bound_exceeds_zero": True}
    # (a) Spoof floor_met=True nhưng cohort_counts chỉ có 150 dòng -> fail G1-C4
    spoof_bench = {
        **ok_bench,
        "floor_met": True,
        "precision_at_k_lift": 1.35,
        "cohort_counts": {"total_eligible": 150, "verified_positive": 60, "verified_negative": 90},
    }
    rep_spoof = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=spoof_bench,
        bootstrap_result=valid_boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
        train_cohort_counts={"total": 1200, "positive": 200, "negative": 1000, "mature_horizon_days": 60, "g0_floor_met": True},
    )
    assert rep_spoof["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"
    assert "G1-C4" in rep_spoof["failed_criteria"]

    # (b) Thiếu bằng chứng sàn train trên REAL -> fail TRAIN_FLOOR_VERIFIED và G1-C4
    rep_no_train = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result={**ok_bench, "precision_at_k_lift": 1.35},
        bootstrap_result=valid_boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
    )
    assert rep_no_train["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"
    assert rep_no_train["criteria_results"]["TRAIN_FLOOR_VERIFIED"] is False
    assert "G1-C4" in rep_no_train["failed_criteria"]

    # (c) Sàn train < 1,000 hoặc < 100P -> fail TRAIN_FLOOR_VERIFIED
    rep_low_train = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result={**ok_bench, "precision_at_k_lift": 1.35},
        bootstrap_result=valid_boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
        train_cohort_counts={"total": 999, "positive": 120, "negative": 879, "mature_horizon_days": 60},
    )
    assert rep_low_train["criteria_results"]["TRAIN_FLOOR_VERIFIED"] is False
    assert rep_low_train["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"


def test_2a_dual_bootstrap_vn_tz_and_missing_account_key():
    """2a: Dual time-block + account-aware CI, quy đổi VN_TZ, và xử lý an toàn account_key NaN/rỗng."""
    # 1. Kiểm chứng quy đổi VN_TZ: 2026-09-01T17:30:00Z == 2026-09-02T00:30:00+07:00 -> chung khối ngày VN 2026-09-02
    tz_df = pd.DataFrame([
        {"enquiry_id": "TZ-1", "account_key": "A1", "t0_time": "2026-09-01T17:30:00Z", "label": "POSITIVE"},
        {"enquiry_id": "TZ-2", "account_key": "A2", "t0_time": "2026-09-02T09:00:00+07:00", "label": "NEGATIVE"},
    ])
    tz_res = run_paired_cluster_bootstrap(tz_df, {"TZ-2"}, {"TZ-1"}, n_bootstrap=100, min_clusters=1)
    assert tz_res["n_time_blocks"] == 1
    assert tz_res["n_account_clusters"] == 2

    # 2. Kiểm chứng NaN / "" / None account_key KHÔNG bị loại bỏ và KHÔNG bị gom vào 1 cụm giả ""
    missing_vals = [None, float("nan"), "", "   ", "nan", "null"]
    miss_rows = []
    base_sel, model_sel = set(), set()
    for i in range(12):
        day = f"2026-09-{i + 1:02d}T10:00:00+07:00"
        m_id = f"M-{i:02d}"
        b_id = f"B-{i:02d}"
        miss_rows.append({"enquiry_id": m_id, "account_key": missing_vals[i % len(missing_vals)], "t0_time": day, "label": "POSITIVE"})
        miss_rows.append({"enquiry_id": b_id, "account_key": missing_vals[(i + 1) % len(missing_vals)], "t0_time": day, "label": "NEGATIVE"})
        model_sel.add(m_id)
        base_sel.add(b_id)

    miss_res = run_paired_cluster_bootstrap(
        pd.DataFrame(miss_rows),
        base_sel,
        model_sel,
        n_bootstrap=300,
        random_state=42,
        min_clusters=10,
    )
    assert miss_res["status"] == "OK"
    assert miss_res["n_unique_enquiries"] == 24
    assert miss_res["n_time_blocks"] == 12
    assert miss_res["n_account_clusters"] == 24
    assert miss_res["sufficient_clusters"] is True
    assert miss_res["ci_low"] == min(miss_res["time_block_ci"][0], miss_res["account_cluster_ci"][0])
    assert miss_res["ci_high"] == max(miss_res["time_block_ci"][1], miss_res["account_cluster_ci"][1])
    assert miss_res["beats_zero"] is True
    assert miss_res["ci_lower_bound_exceeds_zero"] is True

    # 3. Kiểm chứng bảo thủ kép: 12 ngày nhưng chỉ có 3 tài khoản xuyên ngày -> không đủ cụm account-aware
    few_acct_rows = []
    for i in range(12):
        day = f"2026-09-{i + 1:02d}T10:00:00+07:00"
        acct = f"ACCT-{i % 3}"
        few_acct_rows.append({"enquiry_id": f"FM-{i}", "account_key": acct, "t0_time": day, "label": "POSITIVE"})
        few_acct_rows.append({"enquiry_id": f"FB-{i}", "account_key": acct, "t0_time": day, "label": "NEGATIVE"})
    few_res = run_paired_cluster_bootstrap(
        pd.DataFrame(few_acct_rows),
        {f"FB-{i}" for i in range(12)},
        {f"FM-{i}" for i in range(12)},
        n_bootstrap=200,
        random_state=42,
        min_clusters=10,
    )
    assert few_res["n_time_blocks"] == 12
    assert few_res["n_account_clusters"] == 3
    assert few_res["n_clusters"] == 3
    assert few_res["sufficient_clusters"] is False
    assert few_res["ci_lower_bound_exceeds_zero"] is False


def test_2b_duplicates_stay_in_same_cluster_and_runner_dedup():
    """2b (MOD 04): Bản trùng của cùng enquiry ở chung cụm (không đếm đúp) & runner gắn canonical_enquiry_id/cluster_id."""
    from scripts.audit.run_gate_g1_eval import attach_dedup_cluster_columns

    # Bản trùng khác ngày có cùng canonical_enquiry_id -> phải gộp còn 1 enquiry duy nhất & không đếm đúp
    dup_df = pd.DataFrame([
        {"enquiry_id": "E-1", "canonical_enquiry_id": "E-1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "E-1-DUP", "canonical_enquiry_id": "E-1", "account_key": "A1", "t0_time": "2026-09-05T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "E-1-BASE", "canonical_enquiry_id": "E-1-BASE", "account_key": "A1", "t0_time": "2026-09-01T09:00:00+07:00", "label": "NEGATIVE"},
        # Cặp steward nghi trùng khác ngày nhưng chung cluster_id -> phải ở chung time-block & account-cluster
        {"enquiry_id": "E-2A", "canonical_enquiry_id": "E-2A", "cluster_id": "CL-2", "account_key": "A2", "t0_time": "2026-09-02T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "E-2B", "canonical_enquiry_id": "E-2B", "cluster_id": "CL-2", "account_key": "", "t0_time": "2026-09-08T08:00:00+07:00", "label": "POSITIVE"},
        {"enquiry_id": "E-2-BASE", "canonical_enquiry_id": "E-2-BASE", "cluster_id": "CL-2", "account_key": "A2", "t0_time": "2026-09-02T09:00:00+07:00", "label": "NEGATIVE"},
    ])
    res = run_paired_cluster_bootstrap(
        dup_df,
        baseline_selected_ids={"E-1-BASE", "E-2-BASE"},
        model_selected_ids={"E-1", "E-1-DUP", "E-2A", "E-2B"},
        n_bootstrap=200,
        random_state=42,
        min_clusters=2,
    )
    assert res["n_unique_enquiries"] == 5  # E-1 + E-1-DUP chỉ tính 1 enquiry (6 dòng -> 5 canonical)
    assert res["n_time_blocks"] == 2       # 2026-09-01 (E-1, E-1-BASE) và 2026-09-02 (CL-2 gồm cả E-2A, E-2B, E-2-BASE)
    assert res["n_account_clusters"] == 2  # A1 và cụm liên thông {A2, CL-2}
    assert res["sufficient_clusters"] is True
    assert res["ci_lower_bound_exceeds_zero"] is True

    # Runner helper attach_dedup_cluster_columns dùng deduplicator.py
    raw_df = pd.DataFrame([
        {
            "enquiry_id": "RAW-1",
            "account_key": "ACCT-D1",
            "product_family": "Motor_DongCo",
            "t0_time": "2026-09-01T08:00:00+07:00",
            "extraction_time": "2026-09-01T09:00:00+07:00",
            "enquiry_channel_at_t0": "WEB_FORM",
            "spec_completeness": "Full",
            "is_urgent_replacement": "Normal",
            "workflow_state": "Open",
        },
        {
            "enquiry_id": "RAW-1-DUP",
            "account_key": "ACCT-D1",
            "product_family": "Motor_DongCo",
            "t0_time": "2026-09-03T08:00:00+07:00",
            "extraction_time": "2026-09-03T09:00:00+07:00",
            "enquiry_channel_at_t0": "DIRECT_EMAIL",
            "spec_completeness": "Full",
            "is_urgent_replacement": "Normal",
            "workflow_state": "Open",
        },
        # Xung đột Full vs Minimal -> vào steward_review_queue và nhận chung cluster_id
        {
            "enquiry_id": "STW-A",
            "account_key": "ACCT-D2",
            "product_family": "Drive_BienTan",
            "t0_time": "2026-09-02T08:00:00+07:00",
            "extraction_time": "2026-09-02T09:00:00+07:00",
            "enquiry_channel_at_t0": "WEB_FORM",
            "spec_completeness": "Full",
            "is_urgent_replacement": "Normal",
            "workflow_state": "Open",
        },
        {
            "enquiry_id": "STW-B",
            "account_key": "ACCT-D2",
            "product_family": "Drive_BienTan",
            "t0_time": "2026-09-04T08:00:00+07:00",
            "extraction_time": "2026-09-04T09:00:00+07:00",
            "enquiry_channel_at_t0": "DIRECT_EMAIL",
            "spec_completeness": "Minimal",
            "is_urgent_replacement": "Normal",
            "workflow_state": "Open",
        },
    ])
    clean_df, summary = attach_dedup_cluster_columns(raw_df)
    assert summary["merged_duplicates_count"] == 1
    assert summary["steward_review_pairs_count"] == 1
    assert "RAW-1-DUP" not in set(clean_df["enquiry_id"])
    stw_clusters = clean_df[clean_df["enquiry_id"].isin({"STW-A", "STW-B"})]["cluster_id"].unique().tolist()
    assert len(stw_clusters) == 1
    assert stw_clusters[0].startswith("STEWARD_CLUSTER::")


def test_2c_first_selection_only_same_day_and_multi_day_carryover():
    """2c: Khử trùng cùng ngày trước .head(K), carry-over backlog và queue_date first-selection-only."""
    cutoff = "2026-08-31T23:59:59+07:00"

    # 1. Cùng ngày có 2 bản ghi trùng canonical_enquiry_id -> chỉ chiếm 1 slot trong capacity_k=2;
    #    hồ sơ chưa chọn ngày 1 carry-over sang ngày 2 và chỉ đếm đúng 1 lần đầu tiên.
    df_carry = pd.DataFrame([
        {"enquiry_id": "E1", "canonical_enquiry_id": "E1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE", "baseline_score": 90, "model_score": 95},
        {"enquiry_id": "E1-DUP", "canonical_enquiry_id": "E1", "account_key": "A1", "t0_time": "2026-09-01T09:00:00+07:00", "label": "POSITIVE", "baseline_score": 89, "model_score": 94},
        {"enquiry_id": "E2", "canonical_enquiry_id": "E2", "account_key": "A2", "t0_time": "2026-09-01T10:00:00+07:00", "label": "NEGATIVE", "baseline_score": 80, "model_score": 80},
        {"enquiry_id": "E3", "canonical_enquiry_id": "E3", "account_key": "A3", "t0_time": "2026-09-01T11:00:00+07:00", "label": "POSITIVE", "baseline_score": 70, "model_score": 75},
        # Ngày 2 chỉ có E4 (điểm thấp hơn E3 carry-over) -> capacity_k=2 chọn E3 (carry-over) & E4, KHÔNG chọn lại E1/E2
        {"enquiry_id": "E4", "canonical_enquiry_id": "E4", "account_key": "A4", "t0_time": "2026-09-02T08:00:00+07:00", "label": "NEGATIVE", "baseline_score": 50, "model_score": 50},
    ])
    res_carry = evaluate_temporal_cohort(df_carry, training_cutoff_t0=cutoff, capacity_k=2)
    sel_ids = res_carry["model_selected_df"]["_canonical_id"].tolist()
    assert sel_ids == ["E1", "E2", "E3", "E4"]
    assert len(sel_ids) == len(set(sel_ids)) == 4
    assert res_carry["cohort_counts"]["total_eligible"] == 4

    # 2. Hỗ trợ cột queue_date rõ ràng (replay nhiều ngày): E1 đã chọn ngày 1 không bị chọn lại ngày 2
    df_qd = pd.DataFrame([
        {"enquiry_id": "Q1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "queue_date": "2026-09-01", "label": "POSITIVE", "baseline_score": 95, "model_score": 95},
        {"enquiry_id": "Q2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "queue_date": "2026-09-01", "label": "POSITIVE", "baseline_score": 70, "model_score": 70},
        # Ngày 2: Q1 vẫn xuất hiện trong snapshot nhưng đã được chọn ngày 1 -> phải bỏ qua Q1, chọn Q2!
        {"enquiry_id": "Q1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "queue_date": "2026-09-02", "label": "POSITIVE", "baseline_score": 95, "model_score": 95},
        {"enquiry_id": "Q2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "queue_date": "2026-09-02", "label": "POSITIVE", "baseline_score": 70, "model_score": 70},
    ])
    res_qd = evaluate_temporal_cohort(df_qd, training_cutoff_t0=cutoff, capacity_k=1)
    assert res_qd["model_selected_df"]["enquiry_id"].tolist() == ["Q1", "Q2"]
    assert res_qd["candidate_model_metrics"]["selected_count"] == 2
    assert res_qd["cohort_counts"]["total_eligible"] == 2


def test_2d_ties_deterministic_and_shuffle_invariant():
    """2d: AP và Precision@K bất biến tuyệt đối với hoán vị hàng khi hòa điểm và trộn múi giờ."""
    labels = np.array([1, 0, 1, 0, 1, 0, 0, 1], dtype=float)
    scores = np.array([80.0, 80.0, 50.0, 50.0, 50.0, 50.0, 20.0, 20.0], dtype=float)
    t0_keys = [100, 101, 102, 103, 104, 105, 106, 107]
    id_keys = [f"E-{i}" for i in range(8)]

    ref_ap = compute_average_precision(labels, scores)
    ref_ap_tb = compute_average_precision(labels, scores, tie_break_keys=[t0_keys, id_keys])
    rng = np.random.default_rng(123)
    for _ in range(10):
        perm = rng.permutation(len(labels))
        assert compute_average_precision(labels[perm], scores[perm]) == ref_ap
        assert compute_average_precision(
            labels[perm],
            scores[perm],
            tie_break_keys=[[t0_keys[i] for i in perm], [id_keys[i] for i in perm]],
        ) == ref_ap_tb

    # Toàn bộ evaluate_temporal_cohort bất biến khi xáo trộn dòng, trộn UTC/UTC+7 và điểm dạng chuỗi
    cutoff = "2026-08-31T23:59:59+07:00"
    tied_df = pd.DataFrame([
        {"enquiry_id": "T-1", "account_key": "A1", "t0_time": "2026-09-01T01:00:00Z", "label": "POSITIVE", "baseline_score": "50.0", "model_score": "60.0"},
        {"enquiry_id": "T-2", "account_key": "A2", "t0_time": "2026-09-01T08:05:00+07:00", "label": "NEGATIVE", "baseline_score": "50.0", "model_score": "60.0"},
        {"enquiry_id": "T-3", "account_key": "A3", "t0_time": "2026-09-01T08:05:00+07:00", "label": "POSITIVE", "baseline_score": "50.0", "model_score": "60.0"},
        {"enquiry_id": "T-4", "account_key": "A4", "t0_time": "2026-09-01T09:00:00+07:00", "label": "NEGATIVE", "baseline_score": "50.0", "model_score": "60.0"},
        {"enquiry_id": "T-5", "account_key": "A5", "t0_time": "2026-09-01T10:00:00+07:00", "label": "POSITIVE", "baseline_score": "40.0", "model_score": "40.0"},
    ])
    ref_bench = evaluate_temporal_cohort(tied_df, training_cutoff_t0=cutoff, capacity_k=2)
    for seed in (1, 7, 42, 99):
        shuf = tied_df.sample(frac=1.0, random_state=seed).reset_index(drop=True)
        b = evaluate_temporal_cohort(shuf, training_cutoff_t0=cutoff, capacity_k=2)
        assert b["rules_baseline_metrics"] == ref_bench["rules_baseline_metrics"]
        assert b["candidate_model_metrics"] == ref_bench["candidate_model_metrics"]
        assert b["model_selected_df"]["enquiry_id"].tolist() == ref_bench["model_selected_df"]["enquiry_id"].tolist()


def test_2e_empty_cohorts_and_zero_baseline_no_nan_or_inf(tmp_path: Path):
    """2e: DataFrame rỗng không có cột & zero baseline không ném KeyError và không sinh NaN/inf."""
    cutoff = "2026-08-31T23:59:59+07:00"

    empty_df = pd.DataFrame()
    empty_bench = evaluate_temporal_cohort(empty_df, training_cutoff_t0=cutoff, capacity_k=10)
    empty_boot = run_paired_cluster_bootstrap(empty_df, set(), set(), n_bootstrap=100)
    assert empty_bench["floor_met"] is False
    assert empty_bench["precision_at_k_lift"] is None
    assert empty_boot["status"] == "EMPTY_COHORT"
    assert empty_boot["ci_lower_bound_exceeds_zero"] is False

    rep_empty = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=empty_bench,
        bootstrap_result=empty_boot,
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
        report_path=tmp_path / "empty_report.json",
    )
    # Bảo đảm không có bất kỳ NaN/Infinity nào khi tuần tự hóa JSON nghiêm ngặt
    json.dumps(rep_empty, allow_nan=False)
    assert rep_empty["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"

    # Zero baseline (base_p == 0, model_p > 0) -> precision_at_k_lift is None, không inf/NaN
    zero_base_df = pd.DataFrame([
        {"enquiry_id": "Z-1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "NEGATIVE", "baseline_score": 99.0, "model_score": 10.0},
        {"enquiry_id": "Z-2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "label": "POSITIVE", "baseline_score": 10.0, "model_score": 99.0},
    ])
    zb_bench = evaluate_temporal_cohort(zero_base_df, training_cutoff_t0=cutoff, capacity_k=1)
    assert zb_bench["rules_baseline_metrics"]["precision_at_k_conservative"] == 0.0
    assert zb_bench["candidate_model_metrics"]["precision_at_k_conservative"] == 1.0
    assert zb_bench["precision_at_k_lift"] is None

    # Guard math.isfinite(float(lift)) chống truyền inf/nan trực tiếp vào decide_gate_g1
    for bad_lift in (float("inf"), float("-inf"), float("nan")):
        rep_bad = decide_gate_g1(
            g1_c1_pipeline_audit_passed=True,
            g1_c2_baseline_ready=True,
            g1_c3_controls_passed_count=40,
            benchmark_result={**zb_bench, "precision_at_k_lift": bad_lift},
            bootstrap_result=empty_boot,
            g1_c7_reviewer_signed_off=True,
            data_origin="REAL",
        )
        assert rep_bad["criteria_results"]["G1-C5"] is False
        assert rep_bad["lift_and_uncertainty"]["precision_at_k_lift"] is None
        json.dumps(rep_bad, allow_nan=False)


def test_2f_prevalence_and_score_coverage_reported():
    """2f: Báo cáo đầy đủ prevalence (tổng/known/segment) & score_coverage_pct trước fillna."""
    cutoff = "2026-08-31T23:59:59+07:00"
    df = pd.DataFrame([
        {"enquiry_id": "P-1", "account_key": "A1", "t0_time": "2026-09-01T08:00:00+07:00", "label": "POSITIVE", "prior_purchase_count_at_t0": 0, "baseline_score": 80.0, "model_score": 90.0},
        {"enquiry_id": "P-2", "account_key": "A2", "t0_time": "2026-09-01T09:00:00+07:00", "label": "NEGATIVE", "prior_purchase_count_at_t0": 0, "baseline_score": None, "model_score": 40.0},
        {"enquiry_id": "P-3", "account_key": "A3", "t0_time": "2026-09-02T08:00:00+07:00", "label": "POSITIVE", "prior_purchase_count_at_t0": 3, "baseline_score": 70.0, "model_score": float("nan")},
        {"enquiry_id": "P-4", "account_key": "A4", "t0_time": "2026-09-02T09:00:00+07:00", "label": "NEGATIVE", "prior_purchase_count_at_t0": 2, "baseline_score": 60.0, "model_score": ""},
        {"enquiry_id": "P-5", "account_key": "A5", "t0_time": "2026-09-03T08:00:00+07:00", "label": "UNKNOWN", "prior_purchase_count_at_t0": 1, "baseline_score": 50.0, "model_score": 55.0},
    ])
    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=5)
    assert bench["prevalence"]["overall_prevalence"] == 0.4         # 2 / 5
    assert bench["prevalence"]["known_label_prevalence"] == 0.5     # 2 / 4
    assert bench["prevalence"]["segment_prevalence"]["new_accounts"]["overall_prevalence"] == 0.5
    assert bench["prevalence"]["segment_prevalence"]["returning_accounts"]["known_label_prevalence"] == 0.5

    # score_coverage_pct tính TRƯỚC khi fillna (4/5 = 80% baseline, 3/5 = 60% candidate model)
    assert bench["rules_baseline_metrics"]["score_coverage_pct"] == 80.0
    assert bench["candidate_model_metrics"]["score_coverage_pct"] == 60.0
    assert bench["score_coverage"]["rules_baseline_score_coverage_pct"] == 80.0
    assert bench["score_coverage"]["candidate_model_score_coverage_pct"] == 60.0

    rep = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result=bench,
        bootstrap_result={"sufficient_clusters": False, "ci_lower_bound_exceeds_zero": False},
        data_origin="SYNTHETIC",
    )
    assert rep["prevalence"]["known_label_prevalence"] == 0.5
    assert rep["score_coverage"]["candidate_model_score_coverage_pct"] == 60.0


def test_2g_concentrated_missing_labels_blocks_gate_g1():
    """2g: Thiếu nhãn tập trung theo phân khúc (n>=10, >20% hoặc >=15pp trên trung bình) phải chặn Gate G1."""
    cutoff = "2026-08-31T23:59:59+07:00"
    base_test = datetime(2026, 9, 1, 9, 0, tzinfo=VN_TZ)

    # 220 hồ sơ tổng thể có 93.64% coverage (>=90% toàn cục!), nhưng 14 UNKNOWN tập trung hết vào kênh ZALO (n=20 -> 70% thiếu!)
    rows = []
    for i in range(220):
        t0 = base_test + timedelta(days=i % 20, minutes=i)
        if i < 20:
            channel = "ZALO_OA"
            lbl = "UNKNOWN" if i < 14 else "POSITIVE"
        else:
            channel = "WEB_FORM" if i % 2 == 0 else "DIRECT_EMAIL"
            lbl = "POSITIVE" if (i % 3 == 0) else "NEGATIVE"
        rows.append(
            {
                "enquiry_id": f"CML-{i:04d}",
                "account_key": f"ACCT-{i % 50:03d}",
                "t0_time": t0.isoformat(),
                "label": lbl,
                "enquiry_channel_at_t0": channel,
                "product_family": ["Motor_DongCo", "Drive_BienTan", "Transmission_HopSo"][i % 3],
                "region_at_t0": "South" if i % 2 == 0 else "North",
                "prior_purchase_count_at_t0": 0 if i % 4 == 0 else 2,
                "baseline_score": 50.0,
                "model_score": 90.0 if lbl == "POSITIVE" else (10.0 if lbl == "NEGATIVE" else 5.0),
            }
        )
    df = pd.DataFrame(rows)
    cml = check_concentrated_missing_labels(df)
    assert cml["concentrated_missing_labels_detected"] is True
    assert cml["concentrated_missing_labels_ok"] is False
    assert any(a["dimension"] == "enquiry_channel_at_t0" and a["segment"] == "ZALO_OA" for a in cml["alerts"])

    bench = evaluate_temporal_cohort(df, training_cutoff_t0=cutoff, capacity_k=10)
    assert bench["floor_met"] is True
    assert bench["cohort_counts"]["outcome_coverage_pct"] >= 90.0
    assert bench["concentrated_missing_labels_ok"] is False

    # Dù mọi điều kiện khác đều đạt trên REAL, thiếu nhãn tập trung vẫn BẮT BUỘC chặn Gate G1
    rep = decide_gate_g1(
        g1_c1_pipeline_audit_passed=True,
        g1_c2_baseline_ready=True,
        g1_c3_controls_passed_count=40,
        benchmark_result={**bench, "precision_at_k_lift": 1.40, "coverage_gate_met": True},
        bootstrap_result={"sufficient_clusters": True, "paired_diff_mean": 0.15, "paired_95_ci": [0.05, 0.25], "ci_lower_bound_exceeds_zero": True},
        g1_c7_reviewer_signed_off=True,
        data_origin="REAL",
        train_cohort_counts={"total": 1200, "positive": 200, "negative": 1000, "mature_horizon_days": 60, "g0_floor_met": True},
    )
    assert rep["gate_g1_decision"] == "FALLBACK_RULES_BASELINE"
    assert rep["criteria_results"]["CONCENTRATED_MISSING_LABELS_OK"] is False
    assert rep["criteria_results"]["G1-C4"] is False
    assert "CONCENTRATED_MISSING_LABELS_OK" in rep["failed_criteria"]

    # Phân khúc quá nhỏ (n < 10) không gây báo động giả; dữ liệu đồng đều sạch đạt OK
    clean_df = df[df["enquiry_channel_at_t0"] != "ZALO_OA"].copy()
    tiny_rows = df[df["enquiry_channel_at_t0"] == "ZALO_OA"].head(5).copy()  # n=5 < 10
    cml_clean = check_concentrated_missing_labels(pd.concat([clean_df, tiny_rows], ignore_index=True))
    assert cml_clean["concentrated_missing_labels_detected"] is False
    assert cml_clean["concentrated_missing_labels_ok"] is True



