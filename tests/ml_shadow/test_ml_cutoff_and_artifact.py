"""TDD tests cho MOD 03 (cutoff observability) và MOD 08 (model_artifact.json + SHA-256)."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.features.pre_t0_store import build_pre_t0_features
from src.models.train_candidates import (
    filter_mature_training_rows,
    train_candidate_models,
)

VN_TZ = timezone(timedelta(hours=7))
CUTOFF = "2026-08-31T23:59:59+07:00"


def _make_enq_row(enquiry_id: str, t0_time: str, idx: int = 0) -> dict:
    spec = ("Full", "Partial", "Minimal")[idx % 3]
    return {
        "enquiry_id": enquiry_id,
        "account_key": f"ACCT-{idx % 40:03d}",
        "t0_time": t0_time,
        "extraction_time": t0_time,
        "product_family": ("Motor_DongCo", "Drive_BienTan", "Transmission_HopSo")[idx % 3],
        "spec_completeness": spec,
        "is_urgent_replacement": "Urgent" if idx % 10 == 0 else "Normal",
        "contract_due_date": "2026-06-25",
        "industry_at_t0": "Manufacturing",
        "enquiry_channel_at_t0": "WEB_FORM" if idx % 2 == 0 else "DIRECT_EMAIL",
        "region_at_t0": "South" if idx % 2 == 0 else "North",
        "account_age_days_at_t0": 180 + (idx % 90),
        "prior_purchase_count_at_t0": None if idx % 5 == 0 else (idx % 4),
        "estimated_value_band_at_t0": "HIGH" if spec == "Full" else "LOW",
        "feature_event_time": t0_time,
        "feature_available_at": t0_time,
    }


def _make_training_dataset(n_rows: int = 120) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(42)
    base_t0 = datetime(2026, 4, 1, 8, 0, 0, tzinfo=VN_TZ)
    enq_rows = []
    out_rows = []
    for i in range(n_rows):
        t0 = base_t0 + timedelta(days=i % 45, hours=i % 6)
        eid = f"ART-{i:04d}"
        row = _make_enq_row(eid, t0.isoformat(), idx=i)
        enq_rows.append(row)
        pos_prob = 0.7 if row["spec_completeness"] == "Full" else 0.2
        lbl = "POSITIVE" if rng.random() < pos_prob else "NEGATIVE"
        event_dt = t0 + timedelta(days=30)
        recorded_dt = event_dt + timedelta(days=2)
        out_rows.append(
            {
                "enquiry_id": eid,
                "label": lbl,
                "event_time": event_dt.isoformat(),
                "recorded_at": recorded_dt.isoformat(),
            }
        )
    return pd.DataFrame(enq_rows), pd.DataFrame(out_rows)


def test_filter_mature_rejects_recorded_at_after_cutoff_or_malformed():
    enq_df = pd.DataFrame([
        _make_enq_row("E-LATE-REC", "2026-06-01T08:00:00+07:00", 0),
        _make_enq_row("E-BAD-REC", "2026-06-01T08:00:00+07:00", 1),
        _make_enq_row("E-VALID", "2026-06-01T08:00:00+07:00", 2),
    ])
    out_df = pd.DataFrame([
        {
            "enquiry_id": "E-LATE-REC",
            "label": "POSITIVE",
            "event_time": "2026-07-15T10:00:00+07:00",
            "recorded_at": "2026-09-01T00:00:00+07:00",  # > cutoff dù t0+60d <= cutoff
        },
        {
            "enquiry_id": "E-BAD-REC",
            "label": "POSITIVE",
            "event_time": "2026-07-15T10:00:00+07:00",
            "recorded_at": "invalid-timestamp",
        },
        {
            "enquiry_id": "E-VALID",
            "label": "POSITIVE",
            "event_time": "2026-07-15T10:00:00+07:00",
            "recorded_at": "2026-08-31T23:59:59+07:00",
        },
    ])

    res = filter_mature_training_rows(enq_df, out_df, CUTOFF)
    assert list(res["enquiry_id"]) == ["E-VALID"]


def test_filter_mature_rejects_event_time_after_cutoff_even_when_recorded_at_empty():
    enq_df = pd.DataFrame([
        _make_enq_row("E-LATE-EVT", "2026-06-01T08:00:00+07:00", 0),
        _make_enq_row("E-EMPTY-EVT", "2026-06-01T08:00:00+07:00", 1),
        _make_enq_row("E-OK-FALLBACK", "2026-06-01T08:00:00+07:00", 2),
    ])
    out_df = pd.DataFrame([
        {
            "enquiry_id": "E-LATE-EVT",
            "label": "POSITIVE",
            "event_time": "2026-09-02T08:00:00+07:00",  # > cutoff
            "recorded_at": "",
        },
        {
            "enquiry_id": "E-EMPTY-EVT",
            "label": "NEGATIVE",
            "event_time": "",
            "recorded_at": "",
        },
        {
            "enquiry_id": "E-OK-FALLBACK",
            "label": "NEGATIVE",
            "event_time": "2026-08-05T08:00:00+07:00",  # <= cutoff
            "recorded_at": None,
        },
    ])

    res = filter_mature_training_rows(enq_df, out_df, CUTOFF)
    assert list(res["enquiry_id"]) == ["E-OK-FALLBACK"]


def test_filter_mature_keeps_valid_rows_and_preserves_two_column_compat():
    enq_df = pd.DataFrame([
        _make_enq_row("E-MATURE-1", "2026-06-01T08:00:00+07:00", 0),
        _make_enq_row("E-MATURE-2", "2026-06-15T08:00:00+07:00", 1),
        _make_enq_row("E-IMMATURE", "2026-08-01T08:00:00+07:00", 2),
    ])
    out_full = pd.DataFrame([
        {
            "enquiry_id": "E-MATURE-1",
            "label": "POSITIVE",
            "event_time": "2026-07-10T08:00:00+07:00",
            "recorded_at": "2026-07-12T08:00:00+07:00",
        },
        {
            "enquiry_id": "E-MATURE-2",
            "label": "NEGATIVE",
            "event_time": "2026-08-14T08:00:00+07:00",
            "recorded_at": "2026-08-15T08:00:00+07:00",
        },
        {
            "enquiry_id": "E-IMMATURE",
            "label": "POSITIVE",
            "event_time": "2026-08-20T08:00:00+07:00",
            "recorded_at": "2026-08-21T08:00:00+07:00",
        },
    ])
    res_full = filter_mature_training_rows(enq_df, out_full, CUTOFF)
    assert list(res_full["enquiry_id"]) == ["E-MATURE-1", "E-MATURE-2"]

    # Tương thích ngược 100% khi outcomes_df chỉ có ["enquiry_id", "label"]
    out_two_cols = out_full[["enquiry_id", "label"]].copy()
    res_compat = filter_mature_training_rows(enq_df, out_two_cols, CUTOFF)
    assert list(res_compat["enquiry_id"]) == ["E-MATURE-1", "E-MATURE-2"]


def test_train_and_reload_model_artifact_reproduces_scores_within_tolerance(tmp_path: Path):
    from src.models.train_candidates import load_model_artifact

    enq_df, out_df = _make_training_dataset(n_rows=120)
    trained = train_candidate_models(
        enq_df,
        out_df,
        training_cutoff_t0=CUTOFF,
        model_version="plpt-repro-v1",
        artifact_dir=tmp_path / "models",
        enforce_g0_gate=False,
        data_origin="SYNTHETIC",
    )

    out_dir = tmp_path / "models" / "plpt-repro-v1"
    manifest_path = out_dir / "manifest.json"
    artifact_path = out_dir / "model_artifact.json"
    assert manifest_path.exists()
    assert artifact_path.exists()

    manifest = trained["manifest"]
    assert manifest["model_artifact_file"] == "model_artifact.json"
    assert manifest["model_artifact_sha256"].startswith("sha256:")

    # Nạp lại bằng cả thư mục lẫn đường dẫn trực tiếp manifest.json
    loaded_from_dir = load_model_artifact(out_dir)
    loaded_from_manifest = load_model_artifact(manifest_path)

    for loaded in (loaded_from_dir, loaded_from_manifest):
        assert loaded["model_artifact_sha256"] == manifest["model_artifact_sha256"]
        assert loaded["preprocessor"].hash_state() == manifest["preprocessor_hash"]

        feat_df, _ = build_pre_t0_features(enq_df.head(30), strict_leakage=True)
        x_orig = trained["preprocessor"].transform(feat_df)
        x_reloaded = loaded["preprocessor"].transform(feat_df)

        lr_orig = trained["logreg"].predict_scores(x_orig)
        lr_reloaded = loaded["logreg"].predict_scores(x_reloaded)
        dt_orig = trained["dtree"].predict_scores(x_orig)
        dt_reloaded = loaded["dtree"].predict_scores(x_reloaded)

        assert float(np.max(np.abs(lr_orig - lr_reloaded))) <= 1e-6
        assert float(np.max(np.abs(dt_orig - dt_reloaded))) <= 1e-6


def test_load_model_artifact_raises_on_tampered_checksum_or_missing_file(tmp_path: Path):
    from src.models.train_candidates import load_model_artifact

    enq_df, out_df = _make_training_dataset(n_rows=100)
    train_candidate_models(
        enq_df,
        out_df,
        training_cutoff_t0=CUTOFF,
        model_version="plpt-tamper-v1",
        artifact_dir=tmp_path / "models",
        enforce_g0_gate=False,
        data_origin="SYNTHETIC",
    )

    out_dir = tmp_path / "models" / "plpt-tamper-v1"
    artifact_path = out_dir / "model_artifact.json"
    original_bytes = artifact_path.read_bytes()

    # Sửa đúng 1 byte trong model_artifact.json -> phải raise ValueError (checksum mismatch)
    tampered = bytearray(original_bytes)
    tampered[-1] = ord(" ") if tampered[-1] != ord(" ") else ord("\n")
    artifact_path.write_bytes(bytes(tampered))

    with pytest.raises(ValueError, match="(?i)sha-?256|checksum|mismatch"):
        load_model_artifact(out_dir)

    # Khôi phục artifact nhưng làm sai preprocessor_hash trong manifest -> phải raise ValueError
    artifact_path.write_bytes(original_bytes)
    manifest_path = out_dir / "manifest.json"
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_data["preprocessor_hash"] = "sha256:00000000000000000000000000000000"
    manifest_path.write_text(json.dumps(manifest_data, indent=2), encoding="utf-8")

    with pytest.raises(ValueError, match="(?i)preprocessor_hash|mismatch"):
        load_model_artifact(out_dir)

    # Thiếu file model_artifact.json -> phải raise ValueError
    artifact_path.unlink()
    with pytest.raises(ValueError):
        load_model_artifact(out_dir)
