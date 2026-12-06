"""PLPT-56: Rules-First Serving Router with Mandatory Automatic Fallback."""

from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
from typing import Any, Optional

from src.rules.rules_engine import RULES_LABEL, build_queue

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
) -> dict[str, Any]:
    """
    Định tuyến chấm điểm hàng đợi: luôn dùng `rules_engine.build_queue` làm trục chính Rules-First
    khi ở `RULES_BASELINE` hoặc `FALLBACK_RULES_BASELINE`; điểm shadow (nếu có) chỉ lưu tham chiếu ngầm.
    """
    decision = route_decision or resolve_serving_route()
    ranked = build_queue(enquiries, now=now, exclude_closed=exclude_closed)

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


