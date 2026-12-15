"""PLPT-56: Rules-First Serving Router with Mandatory Automatic Fallback."""

from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Optional

from src.rules.rules_engine import RULES_LABEL, _parse_datetime, build_queue

DEFAULT_SERVING_MODE = RULES_LABEL
FALLBACK_SERVING_MODE = "FALLBACK_RULES_BASELINE"
PREDICTIVE_SERVING_MODE = "PREDICTIVE_ML"


@dataclass(frozen=True)
class ServingRouteDecision:
    active_mode: str
    rules_only_enforced: bool
    fallback_triggered: bool
    fallback_reason: str | None
    model_version: str | None
    shadow_enabled: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_json_if_path(source: dict[str, Any] | str | Path | None) -> dict[str, Any] | None:
    if source is None:
        return None
    if isinstance(source, dict):
        return source
    path = Path(source)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _normalize_sha256(value: Any) -> str:
    raw = str(value or "").strip().lower()
    return raw[7:] if raw.startswith("sha256:") else raw


def _extract_finite_scores(scores_by_id: dict[str, float] | None) -> dict[str, float]:
    finite: dict[str, float] = {}
    if not scores_by_id:
        return finite
    for raw_id, raw_score in scores_by_id.items():
        if raw_score is None or isinstance(raw_score, bool):
            continue
        try:
            val = float(raw_score)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val):
            finite[str(raw_id).strip()] = val
    return finite


def get_active_scoring_mode() -> str:
    """
    Khóa cứng chế độ phục vụ mặc định là RULES_BASELINE / FALLBACK_RULES_BASELINE
    cho tới khi dữ liệu thật đạt Gate G0 và có cờ phê duyệt Gate G1.
    """
    g1_approved = os.getenv("GATE_G1_APPROVED", "false").strip().lower() in {"1", "true", "yes"}
    requested = os.getenv("ACTIVE_SCORING_MODE", DEFAULT_SERVING_MODE).strip().upper()
    if g1_approved and requested == PREDICTIVE_SERVING_MODE:
        return PREDICTIVE_SERVING_MODE
    if requested == PREDICTIVE_SERVING_MODE and not g1_approved:
        return FALLBACK_SERVING_MODE
    return DEFAULT_SERVING_MODE


def resolve_serving_route(
    *,
    requested_mode: str | None = None,
    gate_g1_report: dict[str, Any] | str | Path | None = None,
    manifest: dict[str, Any] | str | Path | None = None,
    control_health_ok: bool = True,
    drift_fallback_triggered: bool = False,
    incident_hold_active: bool = False,
    shadow_enabled: bool = True,
    latest_batch_status: Optional[str] = None,
    db_path: Optional[str | Path] = None,
) -> ServingRouteDecision:
    """
    Bộ định tuyến phục vụ theo chiến lược Rules-First (RFP Mục 9 & PLPT-56 / OPS-02):
    - Mặc định luôn trả về `RULES_BASELINE`.
    - Chỉ mở nhánh `PREDICTIVE_ML` khi được yêu cầu tường minh VÀ thỏa đồng thời:
      (1) Không có sự cố (`incident_hold_active=False`), kiểm soát ổn (`control_health_ok=True`),
          không kích hoạt drift fallback (`drift_fallback_triggered=False`),
          lô chạy gần nhất không phải `FAILED_PARTIAL`;
      (2) Báo cáo Gate G1 phê duyệt `APPROVED_PREDICTIVE_ML` trên `data_origin == "REAL"`;
      (3) Manifest mô hình có `approval_status == "APPROVED"` và không bị khóa `RULES_BASELINE`.
    - Mọi điều kiện không thỏa đều tự động fallback về `FALLBACK_RULES_BASELINE` kèm lý do rõ ràng.
    """
    report_data = _load_json_if_path(gate_g1_report)
    manifest_data = _load_json_if_path(manifest)
    manifest_path = Path(manifest) if isinstance(manifest, (str, Path)) else None
    model_version = (
        str(manifest_data.get("model_version"))
        if manifest_data and manifest_data.get("model_version")
        else (str(report_data.get("model_version")) if report_data and report_data.get("model_version") else None)
    )

    req = (requested_mode or os.getenv("ACTIVE_SCORING_MODE", DEFAULT_SERVING_MODE)).strip().upper()

    if incident_hold_active:
        return ServingRouteDecision(
            active_mode=FALLBACK_SERVING_MODE,
            rules_only_enforced=True,
            fallback_triggered=True,
            fallback_reason="INCIDENT_HOLD_ACTIVE",
            model_version=model_version,
            shadow_enabled=False,
        )

    if not control_health_ok:
        return ServingRouteDecision(
            active_mode=FALLBACK_SERVING_MODE,
            rules_only_enforced=True,
            fallback_triggered=True,
            fallback_reason="CONTROL_CHECK_FAILED",
            model_version=model_version,
            shadow_enabled=False,
        )

    if drift_fallback_triggered:
        return ServingRouteDecision(
            active_mode=FALLBACK_SERVING_MODE,
            rules_only_enforced=True,
            fallback_triggered=True,
            fallback_reason="DRIFT_THRESHOLD_BREACHED",
            model_version=model_version,
            shadow_enabled=shadow_enabled,
        )

    effective_batch_status: str | None = None
    if latest_batch_status is not None and str(latest_batch_status).strip():
        effective_batch_status = str(latest_batch_status).strip().upper()
    elif db_path is not None:
        from src.models.shadow_runner import get_latest_batch_run_status

        batch_info = get_latest_batch_run_status(db_path)
        if batch_info.get("status"):
            effective_batch_status = str(batch_info["status"]).strip().upper()

    if effective_batch_status == "FAILED_PARTIAL":
        return ServingRouteDecision(
            active_mode=FALLBACK_SERVING_MODE,
            rules_only_enforced=True,
            fallback_triggered=True,
            fallback_reason="LATEST_BATCH_FAILED_PARTIAL",
            model_version=model_version,
            shadow_enabled=shadow_enabled,
        )

    if req != PREDICTIVE_SERVING_MODE:
        return ServingRouteDecision(
            active_mode=DEFAULT_SERVING_MODE,
            rules_only_enforced=True,
            fallback_triggered=False,
            fallback_reason=None,
            model_version=model_version,
            shadow_enabled=shadow_enabled,
        )

    if report_data is None:
        g1_env_ok = os.getenv("GATE_G1_APPROVED", "false").strip().lower() in {"1", "true", "yes"}
        if not g1_env_ok:
            return ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason="GATE_G1_NOT_APPROVED",
                model_version=model_version,
                shadow_enabled=shadow_enabled,
            )
    else:
        g1_decision = str(report_data.get("gate_g1_decision", "")).strip().upper()
        data_origin = str(report_data.get("data_origin", "SYNTHETIC")).strip().upper()
        if g1_decision != "APPROVED_PREDICTIVE_ML" or data_origin != "REAL":
            return ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason=f"GATE_G1_{g1_decision or 'UNVERIFIED'}_{data_origin}",
                model_version=model_version,
                shadow_enabled=shadow_enabled,
            )

    if manifest_data is not None:
        locked = str(manifest_data.get("serving_mode_locked", DEFAULT_SERVING_MODE)).strip().upper()
        approval = str(manifest_data.get("approval_status", "")).strip().upper()
        if locked == DEFAULT_SERVING_MODE or approval != "APPROVED":
            return ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason=f"MANIFEST_LOCKED_{locked}_{approval or 'UNAPPROVED'}",
                model_version=model_version,
                shadow_enabled=shadow_enabled,
            )

    if report_data is not None and manifest_data is not None:
        report_ver = str(report_data.get("model_version") or "").strip()
        manifest_ver = str(manifest_data.get("model_version") or "").strip()
        if report_ver and report_ver != manifest_ver:
            return ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason="MODEL_VERSION_MISMATCH",
                model_version=model_version,
                shadow_enabled=shadow_enabled,
            )

        report_sha = _normalize_sha256(report_data.get("model_artifact_sha256"))
        manifest_sha = _normalize_sha256(manifest_data.get("model_artifact_sha256"))
        if report_sha and manifest_sha and report_sha != manifest_sha:
            return ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason="MODEL_ARTIFACT_CHECKSUM_MISMATCH",
                model_version=model_version,
                shadow_enabled=shadow_enabled,
            )

    if manifest_data is not None and manifest_path is not None and manifest_path.exists():
        manifest_sha = _normalize_sha256(manifest_data.get("model_artifact_sha256"))
        artifact_file = str(manifest_data.get("model_artifact_file") or "").strip()
        if manifest_sha and artifact_file:
            manifest_dir = manifest_path.parent.resolve()
            artifact_path = (manifest_dir / artifact_file).resolve()
            if not artifact_path.is_relative_to(manifest_dir) or not artifact_path.is_file():
                return ServingRouteDecision(
                    active_mode=FALLBACK_SERVING_MODE,
                    rules_only_enforced=True,
                    fallback_triggered=True,
                    fallback_reason="MODEL_ARTIFACT_TAMPERED_OR_MISSING",
                    model_version=model_version,
                    shadow_enabled=shadow_enabled,
                )
            actual_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest().lower()
            if actual_sha != manifest_sha:
                return ServingRouteDecision(
                    active_mode=FALLBACK_SERVING_MODE,
                    rules_only_enforced=True,
                    fallback_triggered=True,
                    fallback_reason="MODEL_ARTIFACT_TAMPERED_OR_MISSING",
                    model_version=model_version,
                    shadow_enabled=shadow_enabled,
                )

    return ServingRouteDecision(
        active_mode=PREDICTIVE_SERVING_MODE,
        rules_only_enforced=False,
        fallback_triggered=False,
        fallback_reason=None,
        model_version=model_version,
        shadow_enabled=shadow_enabled,
    )


def route_queue_scoring(
    enquiries: list[dict[str, Any]],
    *,
    now=None,
    exclude_closed: bool = True,
    route_decision: ServingRouteDecision | None = None,
    shadow_scores_by_id: dict[str, float] | None = None,
    model_scores_by_id: dict[str, float] | None = None,
    queue_builder=None,
) -> dict[str, Any]:
    """
    Định tuyến chấm điểm hàng đợi: luôn dùng `rules_engine.build_queue` làm trục chính Rules-First
    khi ở `RULES_BASELINE` hoặc `FALLBACK_RULES_BASELINE`; khi `PREDICTIVE_ML` được duyệt sẽ bảo vệ
    `TIER_0` ở đầu hàng đợi và sắp xếp hồ sơ non-TIER_0 theo điểm mô hình giảm dần.
    """
    decision = route_decision or resolve_serving_route()
    ranked = (queue_builder or build_queue)(enquiries, now=now, exclude_closed=exclude_closed)

    if decision.active_mode == PREDICTIVE_SERVING_MODE:
        effective_scores = (
            model_scores_by_id if model_scores_by_id is not None else shadow_scores_by_id
        )
        finite_scores = _extract_finite_scores(effective_scores)
        has_non_tier0_score = any(
            (not item.get("tier0_bypass"))
            and (str(item.get("enquiry_id") or "").strip() in finite_scores)
            for item in ranked
        )
        if ranked and not has_non_tier0_score:
            decision = ServingRouteDecision(
                active_mode=FALLBACK_SERVING_MODE,
                rules_only_enforced=True,
                fallback_triggered=True,
                fallback_reason="MODEL_SCORES_UNAVAILABLE",
                model_version=decision.model_version,
                shadow_enabled=decision.shadow_enabled,
            )
        else:
            tier0_items = [item for item in ranked if item.get("tier0_bypass")]
            standard_items = [item for item in ranked if not item.get("tier0_bypass")]

            def _predictive_sort_key(item: dict[str, Any]) -> tuple[int, float, float, float, str]:
                enq_id = str(item.get("enquiry_id") or "").strip()
                has_score = enq_id in finite_scores
                parsed_t0 = _parse_datetime(item.get("t0_time"))
                t0_ts = parsed_t0.timestamp() if parsed_t0 is not None else float("inf")
                return (
                    0 if has_score else 1,
                    -finite_scores[enq_id] if has_score else 0.0,
                    -float(item.get("rules_score", 0.0)),
                    t0_ts,
                    enq_id,
                )

            standard_items.sort(key=_predictive_sort_key)
            ranked = tier0_items + standard_items
            for idx, item in enumerate(ranked, start=1):
                enq_id = str(item.get("enquiry_id") or "").strip()
                item["queue_rank"] = idx
                item["final_rank"] = idx
                item["model_score"] = finite_scores.get(enq_id)
                item["score_mode"] = PREDICTIVE_SERVING_MODE
                item["serving_mode"] = PREDICTIVE_SERVING_MODE
                item["fallback_triggered"] = False
                item["fallback_reason"] = None
                if shadow_scores_by_id and decision.shadow_enabled and enq_id in shadow_scores_by_id:
                    item["shadow_score_logged"] = float(shadow_scores_by_id[enq_id])
            return {
                "route": decision.to_dict(),
                "items": ranked,
            }

    for item in ranked:
        item["serving_mode"] = decision.active_mode
        item["fallback_triggered"] = decision.fallback_triggered
        item["fallback_reason"] = decision.fallback_reason
        if shadow_scores_by_id and decision.shadow_enabled:
            enq_id = str(item.get("enquiry_id") or "")
            if enq_id in shadow_scores_by_id:
                item["shadow_score_logged"] = float(shadow_scores_by_id[enq_id])

    return {
        "route": decision.to_dict(),
        "items": ranked,
    }


