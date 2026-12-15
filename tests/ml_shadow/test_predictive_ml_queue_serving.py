"""TDD tests for version/checksum binding in serving_router and PREDICTIVE_ML queue ordering."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest

from src.models.serving_router import (
    DEFAULT_SERVING_MODE,
    FALLBACK_SERVING_MODE,
    PREDICTIVE_SERVING_MODE,
    ServingRouteDecision,
    resolve_serving_route,
    route_queue_scoring,
)
from src.models.shadow_runner import persist_shadow_scores
from src.rules.rules_engine import build_queue
from src.services.queue_service import _SNAPSHOT_RANK_CACHE, build_workspace_queue_payload
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

VN_TZ = timezone(timedelta(hours=7))


def _write_approved_artifacts(
    base_dir: Path,
    *,
    model_version: str = "plpt-logreg-v2.0.0",
    report_model_version: str | None = None,
    report_sha_override: str | None = None,
    manifest_sha_override: str | None = None,
    artifact_bytes: bytes = b'{"model_version": "plpt-logreg-v2.0.0", "weights": [0.42]}',
) -> tuple[Path, Path, Path, str]:
    artifact_path = base_dir / "model_artifact.json"
    artifact_path.write_bytes(artifact_bytes)
    actual_sha = f"sha256:{hashlib.sha256(artifact_bytes).hexdigest()}"

    manifest_path = base_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "model_version": model_version,
                "approval_status": "APPROVED",
                "serving_mode_locked": "UNLOCKED",
                "model_artifact_file": "model_artifact.json",
                "model_artifact_sha256": manifest_sha_override or actual_sha,
            }
        ),
        encoding="utf-8",
    )

    report_path = base_dir / "gate_g1_benchmark_report.json"
    report_path.write_text(
        json.dumps(
            {
                "gate_g1_decision": "APPROVED_PREDICTIVE_ML",
                "data_origin": "REAL",
                "model_version": report_model_version or model_version,
                "model_artifact_sha256": report_sha_override or actual_sha,
            }
        ),
        encoding="utf-8",
    )
    return report_path, manifest_path, artifact_path, actual_sha


def _make_sample_rows(now_vn: datetime) -> list[dict]:
    ext_iso = (now_vn - timedelta(hours=1)).replace(microsecond=0).isoformat()
    due_far = (now_vn + timedelta(days=20)).date().isoformat()
    return [
        make_cf_row(
            enquiry_id="E-TIER0",
            account_key="ACCT-T0",
            t0_time=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            extraction_time=ext_iso,
            feature_event_time=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            feature_available_at=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            product_family="Motor_DongCo",
            spec_completeness="Partial",
            is_urgent_replacement="Urgent",
            contract_due_date=due_far,
        ),
        make_cf_row(
            enquiry_id="E-HIGH-RULE",
            account_key="ACCT-HR",
            t0_time=(now_vn - timedelta(hours=30)).replace(microsecond=0).isoformat(),
            extraction_time=ext_iso,
            feature_event_time=(now_vn - timedelta(hours=30)).replace(microsecond=0).isoformat(),
            feature_available_at=(now_vn - timedelta(hours=30)).replace(microsecond=0).isoformat(),
            product_family="Motor_DongCo",
            spec_completeness="Full",
            is_urgent_replacement="Normal",
            contract_due_date=due_far,
        ),
        make_cf_row(
            enquiry_id="E-MID-RULE",
            account_key="ACCT-MR",
            t0_time=(now_vn - timedelta(hours=6)).replace(microsecond=0).isoformat(),
            extraction_time=ext_iso,
            feature_event_time=(now_vn - timedelta(hours=6)).replace(microsecond=0).isoformat(),
            feature_available_at=(now_vn - timedelta(hours=6)).replace(microsecond=0).isoformat(),
            product_family="Drive_BienTan",
            spec_completeness="Full",
            is_urgent_replacement="Normal",
            contract_due_date=due_far,
        ),
        make_cf_row(
            enquiry_id="E-LOW-RULE",
            account_key="ACCT-LR",
            t0_time=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            extraction_time=ext_iso,
            feature_event_time=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            feature_available_at=(now_vn - timedelta(hours=4)).replace(microsecond=0).isoformat(),
            product_family="Transmission_HopSo",
            spec_completeness="Partial",
            is_urgent_replacement="Normal",
            contract_due_date=due_far,
        ),
    ]


def test_resolve_serving_route_version_mismatch_triggers_fallback(tmp_path: Path):
    report_path, manifest_path, _, _ = _write_approved_artifacts(
        tmp_path,
        model_version="plpt-logreg-v2.0.0",
        report_model_version="plpt-logreg-v1.0.0",
    )
    decision = resolve_serving_route(
        requested_mode=PREDICTIVE_SERVING_MODE,
        gate_g1_report=report_path,
        manifest=manifest_path,
    )
    assert decision.active_mode == FALLBACK_SERVING_MODE
    assert decision.rules_only_enforced is True
    assert decision.fallback_triggered is True
    assert decision.fallback_reason == "MODEL_VERSION_MISMATCH"


def test_resolve_serving_route_artifact_checksum_mismatch_and_tampering(tmp_path: Path):
    # 1) Checksum mismatch between Gate G1 report and manifest
    dir_mismatch = tmp_path / "mismatch"
    dir_mismatch.mkdir()
    report_m, manifest_m, _, _ = _write_approved_artifacts(
        dir_mismatch,
        report_sha_override="sha256:" + "a" * 64,
    )
    fb_mismatch = resolve_serving_route(
        requested_mode=PREDICTIVE_SERVING_MODE,
        gate_g1_report=report_m,
        manifest=manifest_m,
    )
    assert fb_mismatch.active_mode == FALLBACK_SERVING_MODE
    assert fb_mismatch.fallback_triggered is True
    assert fb_mismatch.fallback_reason == "MODEL_ARTIFACT_CHECKSUM_MISMATCH"

    # 2) Valid matching report + manifest + untouched artifact -> PREDICTIVE_ML
    dir_tamper = tmp_path / "tamper"
    dir_tamper.mkdir()
    report_ok, manifest_ok, artifact_file, _ = _write_approved_artifacts(dir_tamper)
    approved = resolve_serving_route(
        requested_mode=PREDICTIVE_SERVING_MODE,
        gate_g1_report=report_ok,
        manifest=manifest_ok,
    )
    assert approved.active_mode == PREDICTIVE_SERVING_MODE
    assert approved.fallback_triggered is False
    assert approved.fallback_reason is None

    # 3) Modify 1 byte in model_artifact.json -> MODEL_ARTIFACT_TAMPERED_OR_MISSING
    raw = bytearray(artifact_file.read_bytes())
    raw[-1] = ord(" ") if raw[-1] != ord(" ") else ord("}")
    artifact_file.write_bytes(bytes(raw))
    fb_tampered = resolve_serving_route(
        requested_mode=PREDICTIVE_SERVING_MODE,
        gate_g1_report=report_ok,
        manifest=manifest_ok,
    )
    assert fb_tampered.active_mode == FALLBACK_SERVING_MODE
    assert fb_tampered.fallback_triggered is True
    assert fb_tampered.fallback_reason == "MODEL_ARTIFACT_TAMPERED_OR_MISSING"

    # 4) Missing artifact file -> MODEL_ARTIFACT_TAMPERED_OR_MISSING
    artifact_file.unlink()
    fb_missing = resolve_serving_route(
        requested_mode=PREDICTIVE_SERVING_MODE,
        gate_g1_report=report_ok,
        manifest=manifest_ok,
    )
    assert fb_missing.active_mode == FALLBACK_SERVING_MODE
    assert fb_missing.fallback_triggered is True
    assert fb_missing.fallback_reason == "MODEL_ARTIFACT_TAMPERED_OR_MISSING"


def test_route_queue_scoring_predictive_ml_ordering_tier0_protection_and_unscored():
    now_vn = datetime(2026, 12, 10, 10, 0, 0, tzinfo=VN_TZ)
    rows = _make_sample_rows(now_vn)
    rows.append(
        make_cf_row(
            enquiry_id="E-NO-SCORE",
            account_key="ACCT-NS",
            t0_time=(now_vn - timedelta(days=9)).replace(microsecond=0).isoformat(),
            extraction_time=(now_vn - timedelta(hours=1)).replace(microsecond=0).isoformat(),
            product_family="Motor_DongCo",
            spec_completeness="Full",
            is_urgent_replacement="Normal",
            contract_due_date=(now_vn + timedelta(days=20)).date().isoformat(),
        )
    )

    approved = ServingRouteDecision(
        active_mode=PREDICTIVE_SERVING_MODE,
        rules_only_enforced=False,
        fallback_triggered=False,
        fallback_reason=None,
        model_version="plpt-logreg-v2.0.0",
        shadow_enabled=True,
    )

    routed = route_queue_scoring(
        rows,
        now=now_vn,
        exclude_closed=True,
        route_decision=approved,
        model_scores_by_id={
            "E-TIER0": 0.02,
            "E-HIGH-RULE": 0.15,
            "E-MID-RULE": 0.62,
            "E-LOW-RULE": 0.94,
            "E-NO-SCORE": float("nan"),
        },
    )

    assert routed["route"]["active_mode"] == PREDICTIVE_SERVING_MODE
    assert routed["route"]["fallback_triggered"] is False
    ordered_ids = [item["enquiry_id"] for item in routed["items"]]
    assert ordered_ids == ["E-TIER0", "E-LOW-RULE", "E-MID-RULE", "E-HIGH-RULE", "E-NO-SCORE"]
    assert [item["final_rank"] for item in routed["items"]] == [1, 2, 3, 4, 5]
    assert [item["queue_rank"] for item in routed["items"]] == [1, 2, 3, 4, 5]
    assert routed["items"][0]["tier0_bypass"] is True
    assert routed["items"][1]["model_score"] == pytest.approx(0.94)
    assert routed["items"][-1]["model_score"] is None
    assert all(item["score_mode"] == PREDICTIVE_SERVING_MODE for item in routed["items"])
    assert all(item["serving_mode"] == PREDICTIVE_SERVING_MODE for item in routed["items"])

    # Empty / non-finite scores for non-TIER_0 -> automatic fallback MODEL_SCORES_UNAVAILABLE
    rules_order = [item["enquiry_id"] for item in build_queue(rows, now=now_vn, exclude_closed=True)]
    fb = route_queue_scoring(
        rows,
        now=now_vn,
        exclude_closed=True,
        route_decision=approved,
        model_scores_by_id={"E-TIER0": 0.99, "E-HIGH-RULE": float("nan")},
    )
    assert fb["route"]["active_mode"] == FALLBACK_SERVING_MODE
    assert fb["route"]["fallback_triggered"] is True
    assert fb["route"]["fallback_reason"] == "MODEL_SCORES_UNAVAILABLE"
    assert [item["enquiry_id"] for item in fb["items"]] == rules_order
    assert all(item.get("model_score") is None for item in fb["items"])


def test_workspace_queue_predictive_ml_end_to_end_reorders_and_protects_tier0(tmp_path: Path, monkeypatch):
    now_vn = datetime(2026, 12, 10, 10, 0, 0, tzinfo=VN_TZ)
    db_path = tmp_path / "ws_ml.db"
    rows = _make_sample_rows(now_vn)
    create_clean_db(db_path, rows)

    report_path, manifest_path, _, _ = _write_approved_artifacts(tmp_path, model_version="plpt-logreg-v2.0.0")

    # Persist an older batch + a newer batch + another model_version to confirm latest-per-version selection
    older_df = pd.DataFrame(
        [
            {"enquiry_id": "E-HIGH-RULE", "shadow_score": 0.99, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-09T08:00:00+07:00"},
            {"enquiry_id": "E-LOW-RULE", "shadow_score": 0.10, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-09T08:00:00+07:00"},
        ]
    )
    latest_df = pd.DataFrame(
        [
            {"enquiry_id": "E-TIER0", "shadow_score": 0.05, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
            {"enquiry_id": "E-HIGH-RULE", "shadow_score": 0.18, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
            {"enquiry_id": "E-MID-RULE", "shadow_score": 0.55, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
            {"enquiry_id": "E-LOW-RULE", "shadow_score": 0.92, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
            {"enquiry_id": "E-HIGH-RULE", "shadow_score": 0.999, "model_version": "plpt-logreg-v1.0.0", "scored_at": "2026-12-10T09:00:00+07:00"},
        ]
    )
    persist_shadow_scores(db_path, older_df, batch_run_id="SHADOW-OLD")
    persist_shadow_scores(db_path, latest_df, batch_run_id="SHADOW-NEW")

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ACTIVE_SCORING_MODE", PREDICTIVE_SERVING_MODE)
    monkeypatch.setenv("GATE_G1_REPORT_PATH", str(report_path))
    monkeypatch.setenv("MODEL_MANIFEST_PATH", str(manifest_path))
    _SNAPSHOT_RANK_CACHE.clear()

    payload = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert payload["scoring_mode"] == PREDICTIVE_SERVING_MODE
    assert payload["model_version"] == "plpt-logreg-v2.0.0"

    items = payload["items"]
    assert [it["enquiry_id"] for it in items] == ["E-TIER0", "E-LOW-RULE", "E-MID-RULE", "E-HIGH-RULE"]
    assert items[0]["is_urgent"] is True
    assert isinstance(items[1]["model_score"], float)
    assert items[1]["model_score"] == pytest.approx(0.92)
    assert items[2]["model_score"] == pytest.approx(0.55)
    assert items[3]["model_score"] == pytest.approx(0.18)


def test_workspace_queue_predictive_ml_empty_scores_falls_back_to_rules(tmp_path: Path, monkeypatch):
    now_vn = datetime(2026, 12, 10, 10, 0, 0, tzinfo=VN_TZ)
    db_path = tmp_path / "ws_empty_scores.db"
    rows = _make_sample_rows(now_vn)
    create_clean_db(db_path, rows)

    report_path, manifest_path, _, _ = _write_approved_artifacts(tmp_path, model_version="plpt-logreg-v2.0.0")
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ACTIVE_SCORING_MODE", PREDICTIVE_SERVING_MODE)
    monkeypatch.setenv("GATE_G1_REPORT_PATH", str(report_path))
    monkeypatch.setenv("MODEL_MANIFEST_PATH", str(manifest_path))
    _SNAPSHOT_RANK_CACHE.clear()

    first = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert first["scoring_mode"] == FALLBACK_SERVING_MODE
    assert first["model_version"] == "plpt-logreg-v2.0.0"
    assert [it["enquiry_id"] for it in first["items"]] == ["E-TIER0", "E-HIGH-RULE", "E-MID-RULE", "E-LOW-RULE"]
    assert all(it["model_score"] is None for it in first["items"])

    # Second call hitting cache must still report FALLBACK_RULES_BASELINE
    second = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert second["scoring_mode"] == FALLBACK_SERVING_MODE
    assert [it["enquiry_id"] for it in second["items"]] == ["E-TIER0", "E-HIGH-RULE", "E-MID-RULE", "E-LOW-RULE"]


def test_workspace_queue_mode_switch_avoids_stale_rank_cache(tmp_path: Path, monkeypatch):
    now_vn = datetime(2026, 12, 10, 10, 0, 0, tzinfo=VN_TZ)
    db_path = tmp_path / "ws_mode_switch.db"
    rows = _make_sample_rows(now_vn)
    create_clean_db(db_path, rows)

    report_path, manifest_path, _, _ = _write_approved_artifacts(tmp_path, model_version="plpt-logreg-v2.0.0")
    persist_shadow_scores(
        db_path,
        pd.DataFrame(
            [
                {"enquiry_id": "E-HIGH-RULE", "shadow_score": 0.12, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
                {"enquiry_id": "E-MID-RULE", "shadow_score": 0.48, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
                {"enquiry_id": "E-LOW-RULE", "shadow_score": 0.89, "model_version": "plpt-logreg-v2.0.0", "scored_at": "2026-12-10T08:00:00+07:00"},
            ]
        ),
        batch_run_id="SHADOW-SW",
    )

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("GATE_G1_REPORT_PATH", str(report_path))
    monkeypatch.setenv("MODEL_MANIFEST_PATH", str(manifest_path))
    _SNAPSHOT_RANK_CACHE.clear()

    # 1) Start in RULES_BASELINE
    monkeypatch.setenv("ACTIVE_SCORING_MODE", DEFAULT_SERVING_MODE)
    rules_payload = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert rules_payload["scoring_mode"] == DEFAULT_SERVING_MODE
    assert [it["enquiry_id"] for it in rules_payload["items"]] == [
        "E-TIER0",
        "E-HIGH-RULE",
        "E-MID-RULE",
        "E-LOW-RULE",
    ]
    assert all(it["model_score"] is None for it in rules_payload["items"])

    # 2) Switch to PREDICTIVE_ML on the same DB/day -> must not hit stale RULES cache
    monkeypatch.setenv("ACTIVE_SCORING_MODE", PREDICTIVE_SERVING_MODE)
    ml_payload = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert ml_payload["scoring_mode"] == PREDICTIVE_SERVING_MODE
    assert [it["enquiry_id"] for it in ml_payload["items"]] == [
        "E-TIER0",
        "E-LOW-RULE",
        "E-MID-RULE",
        "E-HIGH-RULE",
    ]
    assert ml_payload["items"][1]["model_score"] == pytest.approx(0.89)
    assert len(_SNAPSHOT_RANK_CACHE) == 2

    # 3) Switch back to RULES_BASELINE -> order returns cleanly to Rules
    monkeypatch.setenv("ACTIVE_SCORING_MODE", DEFAULT_SERVING_MODE)
    rules_again = build_workspace_queue_payload(view="active", capacity_k=10, now=now_vn)
    assert rules_again["scoring_mode"] == DEFAULT_SERVING_MODE
    assert [it["enquiry_id"] for it in rules_again["items"]] == [
        "E-TIER0",
        "E-HIGH-RULE",
        "E-MID-RULE",
        "E-LOW-RULE",
    ]
    assert all(it["model_score"] is None for it in rules_again["items"])
