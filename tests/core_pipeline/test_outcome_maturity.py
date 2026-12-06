"""Unit tests cho DAT 05: Early Closure, Reopened Enquiries & Versioned Label Corrections."""

import sqlite3
import contextlib
import pytest

from src.ingest.outcome_maturity import (
    apply_versioned_label_correction,
    evaluate_60d_outcome_label,
    resolve_reopened_enquiry_identity,
)


def test_dat05_early_closure_withdrawn_and_invalid_rules():
    t0 = "2026-08-01T09:00:00+07:00"

    # Đóng sớm (withdrawn) ở ngày thứ 20 (< 60 ngày) -> giữ t0 gốc, chưa đủ 60d -> Unknown
    early_immature = evaluate_60d_outcome_label(
        t0_time=t0,
        observation_time="2026-08-21T09:00:00+07:00",
        business_need_confirmed=False,
        product_fit_confirmed=False,
        agreed_next_step_confirmed=False,
        evidence_checklist_passed=False,
        observer_coverage="FULL",
        workflow_state="withdrawn",
    )
    assert early_immature["label"] == "Unknown"
    assert early_immature["maturity_state"] == "IMMATURE_EARLY_CLOSURE"
    assert early_immature["t0_time_preserved"] == t0

    # Đóng sớm (withdrawn) nhưng đã hết 60 ngày dương lịch với quan sát đầy đủ -> NEGATIVE
    early_mature_neg = evaluate_60d_outcome_label(
        t0_time=t0,
        observation_time="2026-10-05T09:00:00+07:00",
        business_need_confirmed=False,
        product_fit_confirmed=False,
        agreed_next_step_confirmed=False,
        evidence_checklist_passed=False,
        observer_coverage="FULL",
        workflow_state="withdrawn",
    )
    assert early_mature_neg["label"] == "NEGATIVE"
    assert early_mature_neg["maturity_state"] == "MATURE"
    assert early_mature_neg["t0_time_preserved"] == t0
    assert "Early closure" in early_mature_neg["reason"]

    # Đóng sớm (withdrawn) đủ 60 ngày nhưng thiếu điều kiện quan sát -> Unknown
    early_partial_obs = evaluate_60d_outcome_label(
        t0_time=t0,
        observation_time="2026-10-05T09:00:00+07:00",
        business_need_confirmed=False,
        product_fit_confirmed=False,
        agreed_next_step_confirmed=False,
        evidence_checklist_passed=False,
        observer_coverage="PARTIAL",
        workflow_state="withdrawn",
    )
    assert early_partial_obs["label"] == "Unknown"
    assert early_partial_obs["maturity_state"] == "IMMATURE_EARLY_CLOSURE"

    # Hồ sơ invalid luôn loại khỏi POSITIVE/NEGATIVE ngay cả khi có đánh dấu
    invalid_res = evaluate_60d_outcome_label(
        t0_time=t0,
        observation_time="2026-08-10T09:00:00+07:00",
        business_need_confirmed=True,
        product_fit_confirmed=True,
        agreed_next_step_confirmed=True,
        evidence_checklist_passed=True,
        observer_coverage="FULL",
        workflow_state="invalid",
    )
    assert invalid_res["label"] == "Unknown"
    assert invalid_res["maturity_state"] == "INVALID_EXCLUDED"


def test_dat05_reopened_enquiry_identity_preserves_original_unless_steward_approves():
    orig_id = "SN-REOPEN-01"
    orig_t0 = "2026-08-01T08:30:00+07:00"

    # Mở lại cùng một nhu cầu -> bắt buộc giữ nguyên enquiry_id và t0_time gốc
    same_need = resolve_reopened_enquiry_identity(
        original_enquiry_id=orig_id,
        original_t0_time=orig_t0,
        same_underlying_need=True,
        steward_confirmed_new_need=True,
        new_enquiry_id="SN-NEW-99",
        new_t0_time="2026-09-15T10:00:00+07:00",
    )
    assert same_need["action"] == "KEEP_ORIGINAL_IDENTITY"
    assert same_need["enquiry_id"] == orig_id
    assert same_need["t0_time"] == orig_t0

    # Nhu cầu mới nhưng CHƯA có xác nhận Data Steward -> vẫn giữ danh tính gốc (fail-closed)
    unapproved_new = resolve_reopened_enquiry_identity(
        original_enquiry_id=orig_id,
        original_t0_time=orig_t0,
        same_underlying_need=False,
        steward_confirmed_new_need=False,
        new_enquiry_id="SN-NEW-99",
        new_t0_time="2026-09-15T10:00:00+07:00",
    )
    assert unapproved_new["action"] == "KEEP_ORIGINAL_IDENTITY"
    assert unapproved_new["enquiry_id"] == orig_id
    assert unapproved_new["t0_time"] == orig_t0

    # Nhu cầu tách biệt hoàn toàn VÀ có xác nhận Data Steward -> tạo Enquiry mới với t0 mới
    approved_new = resolve_reopened_enquiry_identity(
        original_enquiry_id=orig_id,
        original_t0_time=orig_t0,
        same_underlying_need=False,
        steward_confirmed_new_need=True,
        new_enquiry_id="SN-NEW-99",
        new_t0_time="2026-09-15T10:00:00+07:00",
    )
    assert approved_new["action"] == "CREATE_NEW_ENQUIRY_WITH_STEWARD_APPROVAL"
    assert approved_new["enquiry_id"] == "SN-NEW-99"
    assert approved_new["t0_time"] == "2026-09-15T10:00:00+07:00"
    assert approved_new["original_enquiry_id_ref"] == orig_id

    with pytest.raises(ValueError):
        resolve_reopened_enquiry_identity(
            original_enquiry_id=orig_id,
            original_t0_time=orig_t0,
            same_underlying_need=False,
            steward_confirmed_new_need=True,
        )


def test_dat05_versioned_label_correction_preserves_frozen_score(tmp_path):
    db_file = tmp_path / "maturity.db"
    rev1 = apply_versioned_label_correction(
        str(db_file),
        enquiry_id="SN-REV-01",
        new_label="Unknown",
        recorded_at="2026-08-20T10:00:00+07:00",
        correction_reason="Initial snapshot before 60d maturity",
        prior_frozen_score=78.5,
    )
    rev2 = apply_versioned_label_correction(
        str(db_file),
        enquiry_id="SN-REV-01",
        new_label="POSITIVE",
        recorded_at="2026-09-10T11:00:00+07:00",
        correction_reason="Verified 3/3 rubric evidence within 60d",
        prior_frozen_score=78.5,
    )
    assert rev1["revision_number"] == 1
    assert rev2["revision_number"] == 2
    assert rev2["preserved_historical_score"] == 78.5

    with contextlib.closing(sqlite3.connect(db_file)) as conn:
        rows = conn.execute(
            "SELECT revision_number, label, preserved_historical_score FROM outcome_label_revisions WHERE enquiry_id = ? ORDER BY revision_number",
            ("SN-REV-01",),
        ).fetchall()
    assert rows == [(1, "Unknown", 78.5), (2, "POSITIVE", 78.5)]
