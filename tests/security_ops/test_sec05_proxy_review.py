"""Tests cho SEC 05 Proxy Review (6b), Annex C 24-tháng retention (6d) & Seed 20 tài khoản Pilot (6a)."""

from __future__ import annotations

import contextlib
from pathlib import Path
import sqlite3

import pandas as pd
import pytest

from scripts.ops.seed_pilot_accounts import (
    DEFAULT_DIRECTORY_PATH,
    ENV_SEED_PASSWORD_VAR,
    seed_pilot_accounts,
)
from src.monitoring.sec05_proxy_review import (
    EXCLUDED_SENSITIVE_AND_LEAKAGE_FEATURES,
    RETAINED_PRE_T0_FEATURE_JUSTIFICATIONS,
    compute_sec05_proxy_review,
)
from src.ops.backup_restore import (
    ANNEX_C_RETENTION_POLICY,
    AVAILABILITY_TARGET_PCT,
    BACKUP_RETENTION_DAYS,
    OPS07_SLA_TARGETS,
    RPO_HOURS,
    RTO_HOURS,
    create_sqlite_backup,
    run_recovery_drill,
)
from src.security.auth import list_internal_accounts, verify_internal_account_password
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

REQUIRED_PROXY_GROUPS = (
    "region",
    "value_band",
    "channel",
    "product_family",
    "new_vs_returning",
)

REQUIRED_SEGMENT_FIELDS = (
    "segment",
    "count",
    "share_pct",
    "feature_missingness_pct",
    "score_coverage_pct",
    "known_outcome_count",
    "positive_yield_pct",
)


def _seed_sample_db_with_outcomes(db_path: Path) -> None:
    rows = [
        make_cf_row(
            enquiry_id="SEC-001",
            account_key="ACCT-001",
            region_at_t0="North",
            estimated_value_band_at_t0="Over_500M",
            enquiry_channel_at_t0="Website",
            product_family="Motor_DongCo",
            spec_completeness="Full",
            prior_purchase_count_at_t0=0,
        ),
        make_cf_row(
            enquiry_id="SEC-002",
            account_key="ACCT-002",
            region_at_t0="North",
            estimated_value_band_at_t0="50M_200M",
            enquiry_channel_at_t0="Email",
            product_family="Drive_BienTan",
            spec_completeness="Minimal",
            prior_purchase_count_at_t0=3,
        ),
        make_cf_row(
            enquiry_id="SEC-003",
            account_key="ACCT-003",
            region_at_t0="South",
            estimated_value_band_at_t0="Under_50M",
            enquiry_channel_at_t0="Phone",
            product_family="Transmission_HopSo",
            spec_completeness="Full",
            prior_purchase_count_at_t0=2,
            industry_at_t0=None,
        ),
        make_cf_row(
            enquiry_id="SEC-004",
            account_key="ACCT-004",
            region_at_t0="Central",
            estimated_value_band_at_t0="200M_500M",
            enquiry_channel_at_t0="Referral",
            product_family="Motor_DongCo",
            spec_completeness="Full",
            prior_purchase_count_at_t0=0,
        ),
    ]
    create_clean_db(db_path, rows)

    outcomes_df = pd.DataFrame(
        [
            {"enquiry_id": "SEC-001", "label": "POSITIVE", "maturity_state": "MATURE"},
            {"enquiry_id": "SEC-002", "label": "NEGATIVE", "maturity_state": "MATURE"},
            {"enquiry_id": "SEC-003", "label": "POSITIVE", "maturity_state": "MATURE"},
            {"enquiry_id": "SEC-004", "label": "Unknown", "maturity_state": "IMMATURE"},
        ]
    )
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            outcomes_df.to_sql("raw_outcomes", conn, index=False, if_exists="replace")


def test_sec05_proxy_review_all_five_groups_and_metrics(tmp_path: Path):
    db_path = tmp_path / "sec05.db"
    _seed_sample_db_with_outcomes(db_path)

    report = compute_sec05_proxy_review(db_path, data_origin="SYNTHETIC")

    assert report["data_origin"] == "SYNTHETIC"
    assert report["source_type"] == "sqlite:clean_enquiries"
    assert report["total_records"] == 4
    assert report["overall_known_outcome_count"] == 3
    assert report["overall_positive_yield_pct"] == pytest.approx(66.67, abs=0.01)
    assert report["overall_score_coverage_pct"] == pytest.approx(75.0, abs=0.01)
    assert report["no_unsupported_fairness_claim"] is True
    assert "selection" in report["non_causal_and_selection_bias_notice"].lower()
    assert "non-causal" in report["non_causal_and_selection_bias_notice"].lower()

    groups = report["proxy_groups"]
    for key in REQUIRED_PROXY_GROUPS:
        assert key in groups, f"Thiếu nhóm proxy SEC 05: {key}"
        group_data = groups[key]
        assert len(group_data["segments"]) >= 2
        total_count = sum(seg["count"] for seg in group_data["segments"])
        assert total_count == 4
        for seg in group_data["segments"]:
            for field in REQUIRED_SEGMENT_FIELDS:
                assert field in seg

    # Kiểm chứng phân tách tài khoản mới (0) vs cũ (>0)
    nvr_map = {s["segment"]: s for s in groups["new_vs_returning"]["segments"]}
    assert nvr_map["NEW_ACCOUNT"]["count"] == 2
    assert nvr_map["NEW_ACCOUNT"]["known_outcome_count"] == 1
    assert nvr_map["NEW_ACCOUNT"]["positive_yield_pct"] == 100.0
    assert nvr_map["RETURNING_ACCOUNT"]["count"] == 2
    assert nvr_map["RETURNING_ACCOUNT"]["known_outcome_count"] == 2
    assert nvr_map["RETURNING_ACCOUNT"]["positive_yield_pct"] == 50.0

    # Phân khúc Central chỉ có outcome IMMATURE -> positive_yield_pct phải là None
    region_map = {s["segment"]: s for s in groups["region"]["segments"]}
    assert region_map["Central"]["known_outcome_count"] == 0
    assert region_map["Central"]["positive_yield_pct"] is None
    assert region_map["North"]["score_coverage_pct"] == 50.0


def test_sec05_proxy_review_csv_fallback_and_prior_enquiries_col_without_outcomes(tmp_path: Path):
    csv_path = tmp_path / "enquiries_fallback.csv"
    df = pd.DataFrame(
        [
            make_cf_row(
                enquiry_id="CSV-1",
                region_at_t0="North",
                estimated_value_band_at_t0="Under_50M",
                source="Direct Sales",
                product_family="Motor_DongCo",
                prior_enquiries_count_at_t0=0,
            ),
            make_cf_row(
                enquiry_id="CSV-2",
                region_at_t0="South",
                estimated_value_band_at_t0="Over_500M",
                source="Website",
                product_family="Drive_BienTan",
                prior_enquiries_count_at_t0=5,
            ),
        ]
    ).drop(columns=["enquiry_channel_at_t0", "prior_purchase_count_at_t0"])
    df.to_csv(csv_path, index=False)

    missing_db = tmp_path / "nonexistent.db"
    report = compute_sec05_proxy_review(missing_db, raw_csv_path=csv_path, data_origin="SYNTHETIC")

    assert report["source_type"] == "csv"
    assert report["total_records"] == 2
    assert report["overall_known_outcome_count"] == 0
    assert report["overall_positive_yield_pct"] is None
    assert report["no_unsupported_fairness_claim"] is True
    assert report["proxy_groups"]["channel"]["source_column"] == "source"
    assert report["proxy_groups"]["new_vs_returning"]["source_column"] == "prior_enquiries_count_at_t0"
    for key in REQUIRED_PROXY_GROUPS:
        for seg in report["proxy_groups"][key]["segments"]:
            assert seg["positive_yield_pct"] is None


def test_annex_c_retention_policy_includes_24_month_decision_snapshots():
    assert "enquiry_decision_snapshots" in ANNEX_C_RETENTION_POLICY
    assert ANNEX_C_RETENTION_POLICY["enquiry_decision_snapshots"] == "24 tháng"
    assert ANNEX_C_RETENTION_POLICY["raw_exports_retention_days"] == 30
    assert ANNEX_C_RETENTION_POLICY["audit_and_queue_logs_retention_months"] == 12
    assert ANNEX_C_RETENTION_POLICY["backup_rotation_days"] == 35


def test_seed_pilot_accounts_idempotent_20_users_and_no_prod_hardcode(tmp_path: Path, monkeypatch):
    temp_db = tmp_path / "pilot_seed.db"
    monkeypatch.setenv("ENV_MODE", "development")
    monkeypatch.delenv(ENV_SEED_PASSWORD_VAR, raising=False)

    # Lần 1: tạo mới 20 tài khoản trên temp DB bằng mật khẩu tạm sinh động (không hardcode)
    first = seed_pilot_accounts(temp_db, directory_path=DEFAULT_DIRECTORY_PATH)
    assert first["status"] == "SEEDED"
    assert first["total_accounts_in_directory"] == 20
    assert first["created_count"] == 20
    assert first["updated_count"] == 0
    assert first["active_accounts_total"] == 20
    assert first["must_change_password_on_activation"] is True
    assert "dev_ephemeral_generated" in first["password_sources"]

    accounts = list_internal_accounts(temp_db)
    assert len(accounts) == 20
    role_counts: dict[str, int] = {}
    for acct in accounts:
        role_counts[acct["role"]] = role_counts.get(acct["role"], 0) + 1
    assert role_counts == {
        "SALES_READER": 12,
        "SUPERVISOR": 3,
        "DATA_STEWARD": 2,
        "MODEL_REVIEWER": 2,
        "ADMINISTRATOR": 1,
    }

    # Lần 2: idempotent — không tạo trùng, không vượt trần 20 tài khoản, giữ nguyên password hash cũ
    second = seed_pilot_accounts(temp_db, directory_path=DEFAULT_DIRECTORY_PATH)
    assert second["created_count"] == 0
    assert second["updated_count"] == 20
    assert second["active_accounts_total"] == 20
    assert second["password_sources"] == ["preserved_existing_hash"]

    # Kiểm tra ENV_MODE=production chặn nếu thiếu biến môi trường mật khẩu
    prod_db = tmp_path / "prod_seed.db"
    monkeypatch.setenv("ENV_MODE", "production")
    with pytest.raises(RuntimeError, match=ENV_SEED_PASSWORD_VAR):
        seed_pilot_accounts(prod_db, directory_path=DEFAULT_DIRECTORY_PATH)

    # Cung cấp biến môi trường hợp lệ >= 12 ký tự -> nạp thành công ở production
    monkeypatch.setenv(ENV_SEED_PASSWORD_VAR, "SongNhat-Pilot-Init-2026!")
    prod_res = seed_pilot_accounts(prod_db, directory_path=DEFAULT_DIRECTORY_PATH)
    assert prod_res["active_accounts_total"] == 20
    assert f"env:{ENV_SEED_PASSWORD_VAR}" in prod_res["password_sources"]
    has_pw, valid_pw = verify_internal_account_password(prod_db, "admin_01", "SongNhat-Pilot-Init-2026!")
    assert has_pw is True and valid_pw is True


def test_sec05_industry_group_and_feature_justification_table(tmp_path: Path):
    db_path = tmp_path / "sec05_just.db"
    _seed_sample_db_with_outcomes(db_path)

    report = compute_sec05_proxy_review(db_path, data_origin="SYNTHETIC")
    groups = report["proxy_groups"]

    # Giữ tương thích ngược 5 nhóm cũ + bổ sung nhóm industry
    for key in (*REQUIRED_PROXY_GROUPS, "industry"):
        assert key in groups, f"Thiếu nhóm proxy SEC 05: {key}"
        assert sum(seg["count"] for seg in groups[key]["segments"]) == 4

    ind_segments = {s["segment"] for s in groups["industry"]["segments"]}
    assert "MISSING" in ind_segments
    assert len(ind_segments) >= 2

    # Kiểm chứng feature_justification_table ("chỉ dùng các đặc trưng có lý giải")
    fjt = report["feature_justification_table"]
    assert "pre-t0" in fjt["policy"].lower()
    assert fjt["retained_count"] == len(RETAINED_PRE_T0_FEATURE_JUSTIFICATIONS) == 13
    assert fjt["excluded_count"] == len(EXCLUDED_SENSITIVE_AND_LEAKAGE_FEATURES) >= 6

    retained_names = {entry["feature"] for entry in fjt["retained_pre_t0_features"]}
    assert {
        "product_family",
        "spec_completeness",
        "is_urgent_replacement",
        "industry_at_t0",
        "enquiry_channel_at_t0",
        "region_at_t0",
        "estimated_value_band_at_t0",
        "prior_purchase_count_at_t0",
    }.issubset(retained_names)
    for entry in fjt["retained_pre_t0_features"]:
        assert entry["status"] == "RETAINED"
        assert entry["business_justification"].strip() != ""
        assert entry["safeguard"].strip() != ""
        assert isinstance(entry["present_in_dataset"], bool)

    excluded_cats = {entry["category"] for entry in fjt["excluded_sensitive_and_leakage_features"]}
    assert {
        "PII_DIRECT_IDENTIFIER",
        "ENTITY_IDENTIFIER",
        "UNSTRUCTURED_FREE_TEXT",
        "POST_T0_LEAKAGE",
        "OUTCOME_LABEL_LEAKAGE",
        "PROTECTED_DEMOGRAPHIC_ATTRIBUTE",
    }.issubset(excluded_cats)


def test_ops07_availability_target_pct_99_5_in_module_and_recovery_drill(tmp_path: Path):
    assert AVAILABILITY_TARGET_PCT == 99.5
    assert RTO_HOURS == 4
    assert RPO_HOURS == 24
    assert BACKUP_RETENTION_DAYS == 35
    assert OPS07_SLA_TARGETS == {
        "availability_target_pct": 99.5,
        "rto_hours": 4,
        "rpo_hours": 24,
        "backup_retention_days": 35,
    }

    db_path = tmp_path / "sla.db"
    create_clean_db(db_path, [make_cf_row(enquiry_id="SLA-1", account_key="ACCT-SLA-1")])
    bdir = tmp_path / "backups"

    bmeta = create_sqlite_backup(db_path, bdir)
    assert bmeta["availability_target_pct"] == 99.5
    assert bmeta["sla_targets"]["availability_target_pct"] == 99.5

    drill = run_recovery_drill(db_path, bdir, triggered_by="admin_sla")
    assert drill["status"] == "PASSED"
    assert drill["availability_target_pct"] == 99.5
    assert drill["sla_targets"]["availability_target_pct"] == 99.5
    assert drill["rto_target_hours"] == 4
    assert drill["rpo_target_hours"] == 24
