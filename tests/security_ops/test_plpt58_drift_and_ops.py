"""Tests cho PLPT-58 (OPS-06) & Sprint 5 Ops (OPS-07 Backup/Restore Replay, OPS-08 Portable Exit)."""

import contextlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import pandas as pd

from src.monitoring.drift_monitor import (
    CHANNEL_SHIFT_THRESHOLD_PP,
    assess_mature_ranking_drift,
    compute_daily_monitoring_snapshot,
    list_seasonality_channel_notes,
    record_seasonality_channel_note,
)
from src.ops.backup_restore import (
    create_sqlite_backup,
    restore_backup_with_restriction_replay,
)
from src.ops.portable_exit import export_portable_exit_bundle
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

VN_TZ = timezone(timedelta(hours=7))


def test_plpt58_daily_drift_monitor_and_mature_only_assessment():
    df = pd.DataFrame(
        [
            {
                "enquiry_id": f"M-{i}",
                "product_family": "Motor_DongCo",
                "spec_completeness": "" if i < 2 else "Full",
                "source": "Website" if i % 2 == 0 else "Direct Sales",
            }
            for i in range(10)
        ]
    )
    snap = compute_daily_monitoring_snapshot(
        df,
        reference_missingness_pct={"spec_completeness": 5.0},
        as_of_date="2026-11-22",
    )
    assert snap["daily_volume"] == 10
    assert snap["score_coverage_pct"] == 80.0
    assert snap["investigation_triggered"] is True
    assert snap["recommended_fallback_to_rules"] is True
    assert snap["auto_retrain_allowed"] is False

    alert_codes = {a["code"] for a in snap["alerts"]}
    assert "MISSINGNESS_SPIKE" in alert_codes
    assert "LOW_COVERAGE" in alert_codes

    # Chỉ đánh giá ranking drift trên nhãn đã chín >= 60 ngày
    enq_df = pd.DataFrame(
        [
            {"enquiry_id": "OLD-1", "t0_time": "2026-08-01T08:00:00+07:00"},
            {"enquiry_id": "NEW-1", "t0_time": "2026-11-15T08:00:00+07:00"},
        ]
    )
    out_df = pd.DataFrame(
        [
            {"enquiry_id": "OLD-1", "label": "POSITIVE"},
            {"enquiry_id": "NEW-1", "label": "Unknown"},
        ]
    )
    drift = assess_mature_ranking_drift(
        enq_df,
        out_df,
        as_of_dt=datetime(2026, 11, 22, 10, 0, tzinfo=VN_TZ),
    )
    assert drift["mature_eligible_count"] == 1
    assert drift["immature_excluded_count"] == 1
    assert drift["ranking_drift_assessable"] is True
    assert drift["auto_retrain_allowed"] is False


def test_sprint5_ops_backup_restore_replay_and_portable_exit(tmp_path: Path):
    src_db = tmp_path / "source.db"
    create_clean_db(
        src_db,
        [
            make_cf_row(enquiry_id="OP-001", account_key="ACCT-OP-1"),
            make_cf_row(enquiry_id="OP-002", account_key="ACCT-OP-2"),
        ],
    )

    backup_meta = create_sqlite_backup(src_db, tmp_path / "backups")
    assert Path(backup_meta["backup_file"]).exists()
    assert backup_meta["retention_days"] == 35
    assert backup_meta["rto_hours"] == 4
    assert backup_meta["rpo_hours"] == 24

    restored_db = tmp_path / "restored.db"
    restore_res = restore_backup_with_restriction_replay(
        backup_meta["backup_file"],
        restored_db,
        expected_sha256=backup_meta["sha256"],
        restriction_events=[
            {"action": "BLOCK", "enquiry_id": "OP-001", "reason": "Khach rut dong y lien he"},
            {"action": "DELETE", "enquiry_id": "OP-002"},
        ],
    )
    assert restore_res["status"] == "RESTORED_AND_VERIFIED"
    assert restore_res["replayed_blocks"] == 1
    assert restore_res["replayed_deletions"] == 1

    with contextlib.closing(sqlite3.connect(str(restored_db))) as conn:
        enq_ids = [r[0] for r in conn.execute("SELECT enquiry_id FROM clean_enquiries").fetchall()]
        blk_ids = [r[0] for r in conn.execute("SELECT enquiry_id FROM blocked_accounts").fetchall()]
        assert enq_ids == ["OP-001"]
        assert blk_ids == ["OP-001"]

    exit_bundle = export_portable_exit_bundle(restored_db, tmp_path / "exit_export")
    assert Path(exit_bundle["manifest_file"]).exists()
    assert "clean_enquiries" in exit_bundle["tables"]
    assert "blocked_accounts" in exit_bundle["tables"]
    assert exit_bundle["tables"]["clean_enquiries"]["row_count"] == 0
    assert exit_bundle["tables"]["blocked_accounts"]["row_count"] == 0



def test_plpt74_daily_drift_snapshot_persistence_and_no_auto_retrain(tmp_path: Path):
    from src.monitoring.drift_monitor import persist_daily_drift_snapshot

    db_path = tmp_path / "plpt74.db"
    df = pd.DataFrame(
        [
            {"enquiry_id": f"D-{i}", "product_family": "Motor_DongCo", "spec_completeness": "" if i < 2 else "Full", "source": "Website"}
            for i in range(10)
        ]
    )
    snap = compute_daily_monitoring_snapshot(df, reference_missingness_pct={"spec_completeness": 5.0}, as_of_date="2026-11-26")
    row_id = persist_daily_drift_snapshot(str(db_path), snap)
    assert row_id == 1

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        row = conn.execute("SELECT score_coverage_pct, investigation_triggered, auto_retrain_allowed FROM daily_drift_snapshots WHERE id = 1").fetchone()
        assert row == (80.0, 1, 0)


def test_plpt74_http_monitoring_drift_rbac_and_thresholds(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE

    db_path = tmp_path / "plpt74_http.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    rows = [
        make_cf_row(
            enquiry_id=f"DR-{i}",
            account_key=f"ACCT-{i}",
            spec_completeness="Minimal" if i < 2 else "Full",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        )
        for i in range(10)
    ]
    create_clean_db(db_path, rows)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    assert client.get("/api/v1/monitoring/drift").status_code == 401
    sales_tok = client.post("/auth/login", json={"user_id": "sales_74", "role": "SALES_READER"}).json()["token"]
    rev_tok = client.post("/auth/login", json={"user_id": "rev_74", "role": "MODEL_REVIEWER"}).json()["token"]

    assert client.get("/api/v1/monitoring/drift", headers={"Authorization": f"Bearer {sales_tok}"}).status_code == 403
    r_mon = client.get("/api/v1/monitoring/drift", headers={"Authorization": f"Bearer {rev_tok}"})
    assert r_mon.status_code == 200
    data = r_mon.json()
    assert data["score_coverage_pct"] == 80.0
    assert data["investigation_triggered"] is True
    assert data["auto_retrain_enabled"] is False
    assert any(a["code"] == "LOW_COVERAGE" for a in data["alerts"])


def test_ops06_channel_mix_shift_detection_and_seasonality_context(tmp_path: Path):
    assert CHANNEL_SHIFT_THRESHOLD_PP == 10.0
    # 70% Website, 20% Email, 10% Phone vs reference Website=40%, Email=40%, Phone=20%
    channels = ["Website"] * 7 + ["Email"] * 2 + ["Phone"] * 1
    df = pd.DataFrame(
        [
            {
                "enquiry_id": f"CH-{i}",
                "product_family": "Motor_DongCo",
                "spec_completeness": "Full",
                "enquiry_channel_at_t0": ch,
                "source": ch,
            }
            for i, ch in enumerate(channels)
        ]
    )
    db_path = tmp_path / "ops06_notes.db"
    note = record_seasonality_channel_note(
        db_path,
        note_type="CHANNEL_CHANGE",
        summary="Chạy chiến dịch đẩy mạnh kênh Website dịp sau Tết Nguyên đán",
        actor_role="DATA_STEWARD",
        effective_date="2026-02-18",
        channel="Website",
        seasonality_tag="VN_TET_2026",
    )
    assert note["id"] == 1
    assert note["auto_retrain_enabled"] is False
    assert note["auto_retrain_allowed"] is False

    notes = list_seasonality_channel_notes(db_path, limit=10)
    assert len(notes) == 1
    assert notes[0]["channel"] == "Website"

    snap = compute_daily_monitoring_snapshot(
        df,
        reference_channel_mix={"Website": 40.0, "Email": 40.0, "Phone": 20.0},
        as_of_date="2026-02-18",
        context_notes=notes,
    )
    assert snap["channel_mix_distribution"] == {"Website": 70.0, "Email": 20.0, "Phone": 10.0}
    assert snap["channel_mix_delta_pp"]["Website"] == 30.0
    assert snap["channel_mix_delta_pp"]["Email"] == -20.0
    assert snap["channel_mix_delta_pp"]["Phone"] == -10.0
    assert snap["investigation_triggered"] is True
    assert snap["recommended_fallback_to_rules"] is True
    assert snap["auto_retrain_enabled"] is False
    assert snap["auto_retrain_allowed"] is False

    shift_channels = {a["channel"] for a in snap["channel_shift_alerts"]}
    assert shift_channels == {"Website", "Email", "Phone"}
    assert all(a["code"] == "CHANNEL_MIX_SHIFT" for a in snap["channel_shift_alerts"])
    assert any(a["code"] == "CHANNEL_MIX_SHIFT" for a in snap["alerts"])

    ctx = snap["seasonality_and_channel_context"]
    assert ctx["vn_month"] == 2
    assert ctx["vn_quarter"] == "Q1"
    assert ctx["seasonality_period"] == "VN_TET_AND_NEW_YEAR_SEASON"
    assert ctx["is_vn_public_holiday"] is True
    assert ctx["is_vn_holiday_or_peak_season"] is True
    assert ctx["recorded_notes_count"] == 1
    assert ctx["recorded_notes"][0]["seasonality_tag"] == "VN_TET_2026"


def test_ops06_http_context_notes_rbac_and_drift_integration(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE

    db_path = tmp_path / "ops06_http.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    rows = [
        make_cf_row(
            enquiry_id=f"CTX-{i}",
            account_key=f"ACCT-CTX-{i}",
            enquiry_channel_at_t0="Website" if i < 8 else "Email",
            spec_completeness="Full",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        )
        for i in range(10)
    ]
    create_clean_db(db_path, rows)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    note_payload = {
        "note_type": "SEASONALITY",
        "summary": "Biến động mùa vụ cuối năm và tăng lưu lượng kênh Website",
        "effective_date": "2026-11-26",
        "channel": "Website",
        "seasonality_tag": "VN_YEAR_END_PEAK",
    }

    # 401 Direct URL / header giả
    assert client.post("/api/v1/monitoring/context-notes", json=note_payload).status_code == 401
    assert (
        client.post(
            "/api/v1/monitoring/context-notes",
            headers={"X-User-Role": "ADMINISTRATOR"},
            json=note_payload,
        ).status_code
        == 401
    )

    sales_tok = client.post("/auth/login", json={"user_id": "s_ctx", "role": "SALES_READER"}).json()["token"]
    sup_tok = client.post("/auth/login", json={"user_id": "sup_ctx", "role": "SUPERVISOR"}).json()["token"]
    steward_tok = client.post("/auth/login", json={"user_id": "ds_ctx", "role": "DATA_STEWARD"}).json()["token"]
    rev_tok = client.post("/auth/login", json={"user_id": "mr_ctx", "role": "MODEL_REVIEWER"}).json()["token"]

    # 403 cho SALES_READER và SUPERVISOR
    assert (
        client.post(
            "/api/v1/monitoring/context-notes",
            headers={"Authorization": f"Bearer {sales_tok}"},
            json=note_payload,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/monitoring/context-notes",
            headers={"Authorization": f"Bearer {sup_tok}"},
            json=note_payload,
        ).status_code
        == 403
    )

    # 200 cho DATA_STEWARD
    r_create = client.post(
        "/api/v1/monitoring/context-notes",
        headers={"Authorization": f"Bearer {steward_tok}"},
        json=note_payload,
    )
    assert r_create.status_code == 200
    created = r_create.json()
    assert created["note_type"] == "SEASONALITY"
    assert created["actor_role"] == "DATA_STEWARD"
    assert created["auto_retrain_enabled"] is False

    # GET /api/v1/monitoring/drift trả về đầy đủ channel_mix_distribution, channel_shift_alerts và seasonality_and_channel_notes
    r_drift = client.get("/api/v1/monitoring/drift", headers={"Authorization": f"Bearer {rev_tok}"})
    assert r_drift.status_code == 200
    drift_data = r_drift.json()
    assert drift_data["channel_mix_distribution"] == {"Website": 80.0, "Email": 20.0}
    assert isinstance(drift_data["channel_shift_alerts"], list)
    assert len(drift_data["seasonality_and_channel_notes"]) == 1
    assert drift_data["seasonality_and_channel_notes"][0]["summary"] == note_payload["summary"]
    assert drift_data["seasonality_and_channel_context"]["recorded_notes_count"] == 1
    assert drift_data["auto_retrain_enabled"] is False
    assert drift_data["auto_retrain_allowed"] is False

