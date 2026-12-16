"""PLPT-16, PLPT-17, PLPT-24 & PLPT-25: FastAPI Queue, Block, Workspace & RBAC API."""

from datetime import datetime
import contextlib
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import Body, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from src.rules.rules_engine import RULE_VERSION, RULES_LABEL, build_queue
from src.services.queue_service import (
    STALE_HOLD_HOURS,
    STALE_STATUS,
    VN_TZ,
    WorkspaceActionError,
    build_workspace_queue_payload,
    count_quarantine_rows,
    ensure_operational_tables,
    get_db_path,
    load_enquiries_and_meta,
    record_workspace_override,
    record_workspace_review,
    resolve_workspace_serving_route,
)
import json
import pandas as pd
from src.models.serving_router import resolve_serving_route
from src.monitoring.drift_monitor import (
    assess_mature_ranking_drift,
    compute_daily_monitoring_snapshot,
    list_seasonality_channel_notes,
    persist_daily_drift_snapshot,
    record_seasonality_channel_note,
)
from src.pilot.pilot_tracker import (
    assign_or_get_pilot_treatment,
    compute_due_on_time_counts,
    log_pilot_effort_session,
    record_exposure_log,
    record_exposure_logs_batch,
    summarize_pilot_20bd,
)
from src.models.shadow_runner import ensure_batch_run_table, ensure_shadow_score_table
from src.security.auth import (
    DEFAULT_SESSION_STORE,
    ensure_auth_tables,
    get_env_mode,
    get_session_secret_key,
    get_session_ttl_minutes,
    is_legacy_role_header_allowed,
    filter_records_by_auth_scope,
    get_internal_account,
    list_internal_accounts,
    record_security_audit_log,
    upsert_internal_account,
    verify_internal_account_password,
)
import tempfile
import csv
import hashlib
import io
import re

from src.ops.backup_restore import (
    is_restore_in_progress,
    run_recovery_drill,
)
from src.ops.portable_exit import (
    ExportHoldError,
    export_portable_exit_bundle,
    verify_bundle_with_neutral_reader,
)
from src.security.incident_hold import (
    activate_emergency_hold,
    commit_local_emergency_block,
    get_active_incident_hold,
    record_purchaser_notification,
    release_emergency_hold,
    run_4h_incident_drill,
)
from src.security.contact_restrictions import get_current_contact_restrictions, remove_contact_restricted
from src.security.rbac import (
    VALID_ROLES,
    AuthContext,
    has_permission,
    is_rbac_enforced_on_legacy,
    is_rbac_enforced_on_v1,
    require_roles,
)

app = FastAPI(
    title="SongNhat AI-02 Predictive Lead Prioritization API",
    version="1.2.0",
)

def get_cors_allowed_origins() -> list[str]:
    """Siết CORS theo môi trường: production chỉ dùng ALLOWED_ORIGINS tường minh (không dùng '*')."""
    import os as _os

    raw = _os.getenv("ALLOWED_ORIGINS", "")
    origins = [o.strip() for o in raw.split(",") if o.strip()]
    if get_env_mode() == "production":
        return [o for o in origins if o != "*"]
    return origins if origins else ["*"]


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def ensure_utf8_json_charset(request: Request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.lower() == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


def _get_db_path():
    return get_db_path()


def _assert_not_restoring() -> None:
    if is_restore_in_progress(get_db_path()):
        raise HTTPException(
            status_code=503,
            detail="HOLD_RESTORE_IN_PROGRESS: Hệ thống đang khóa API để khôi phục sao lưu và tái áp dụng lệnh chặn (OPS 07).",
        )




def _assert_scope_for_action(
    *,
    enquiry_id: str = "",
    account_key: str = "",
    auth: AuthContext | None,
) -> None:
    """Quyết định PO #2 (SEC 01): Chặn IDOR khi SALES_READER/SUPERVISOR thao tác ngoài team_id/assigned_accounts."""
    if auth is None or auth.role not in {"SALES_READER", "SUPERVISOR"}:
        return
    if not auth.assigned_accounts and not auth.team_id:
        return

    target_acct = str(account_key or "").strip()
    target_team = ""
    has_team_col = False
    enq = str(enquiry_id or "").strip()
    db_path = get_db_path()
    if enq and db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(clean_enquiries)").fetchall()}
            team_col_name = "team_id" if "team_id" in cols else ("assigned_team" if "assigned_team" in cols else None)
            has_team_col = team_col_name is not None
            sel_cols = ["account_key"] + ([team_col_name] if team_col_name else [])
            row = conn.execute(
                f"SELECT {', '.join(sel_cols)} FROM clean_enquiries WHERE enquiry_id = ? LIMIT 1",
                (enq,),
            ).fetchone()
            if row is not None:
                if not target_acct:
                    target_acct = str(row[0] or "").strip()
                if len(row) > 1:
                    target_team = str(row[1] or "").strip()

    if auth.assigned_accounts:
        allowed_accts = {a.strip().upper() for a in auth.assigned_accounts if a.strip()}
        if not target_acct or target_acct.upper() not in allowed_accts:
            raise HTTPException(
                status_code=403,
                detail="Không có quyền thao tác trên hồ sơ thuộc account ngoài phạm vi được gán.",
            )
    if auth.team_id:
        norm_auth_team = auth.team_id.strip().upper()
        norm_target_team = target_team.strip().upper()
        if has_team_col:
            # Fail-closed: bản ghi có cột team_id nhưng rỗng hoặc thuộc team khác -> 403
            if norm_target_team != norm_auth_team:
                raise HTTPException(
                    status_code=403,
                    detail="Không có quyền thao tác trên hồ sơ thuộc team ngoài phạm vi được gán.",
                )
        elif not auth.assigned_accounts:
            # Fail-closed: user bị giới hạn theo team_id nhưng không có assigned_accounts khớp rõ ràng và bản ghi thiếu cột team_id
            raise HTTPException(
                status_code=403,
                detail="Không xác minh được team_id của hồ sơ; từ chối thao tác (fail-closed).",
            )

def _count_quarantine_rows() -> int:
    return count_quarantine_rows()


FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
FRONTEND_INDEX_PATH = FRONTEND_DIR / "index.html"


@app.get("/", include_in_schema=False)
def serve_workspace_index() -> FileResponse:
    if not FRONTEND_INDEX_PATH.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy giao diện frontend/index.html.")
    return FileResponse(FRONTEND_INDEX_PATH, media_type="text/html; charset=utf-8")


@app.get("/styles.css", include_in_schema=False)
def serve_workspace_css() -> FileResponse:
    css_path = FRONTEND_DIR / "styles.css"
    if not css_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/styles.css.")
    return FileResponse(css_path, media_type="text/css; charset=utf-8")


@app.get("/app.js", include_in_schema=False)
def serve_workspace_js() -> FileResponse:
    js_path = FRONTEND_DIR / "app.js"
    if not js_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/app.js.")
    return FileResponse(js_path, media_type="application/javascript; charset=utf-8")


@app.get("/pipeline.js", include_in_schema=False)
def serve_workspace_pipeline_js() -> FileResponse:
    js_path = FRONTEND_DIR / "pipeline.js"
    if not js_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/pipeline.js.")
    return FileResponse(js_path, media_type="application/javascript; charset=utf-8")


@app.get("/gate_g1.js", include_in_schema=False)
def serve_workspace_gate_g1_js() -> FileResponse:
    js_path = FRONTEND_DIR / "gate_g1.js"
    if not js_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/gate_g1.js.")
    return FileResponse(js_path, media_type="application/javascript; charset=utf-8")


@app.get("/sprint4.js", include_in_schema=False)
def serve_workspace_sprint4_js() -> FileResponse:
    js_path = FRONTEND_DIR / "sprint4.js"
    if not js_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/sprint4.js.")
    return FileResponse(js_path, media_type="application/javascript; charset=utf-8")


@app.get("/sprint5.js", include_in_schema=False)
def serve_workspace_sprint5_js() -> FileResponse:
    js_path = FRONTEND_DIR / "sprint5.js"
    if not js_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/sprint5.js.")
    return FileResponse(js_path, media_type="application/javascript; charset=utf-8")


@app.get("/songnhat-logo.png", include_in_schema=False)
def serve_workspace_logo() -> FileResponse:
    logo_path = FRONTEND_DIR / "songnhat-logo.png"
    if not logo_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy frontend/songnhat-logo.png.")
    return FileResponse(logo_path, media_type="image/png")


from src.api.gate_g1_routes import router as gate_g1_router
from src.api.pipeline_routes import router as pipeline_router
from src.api.sprint4_routes import router as sprint4_router
from src.api.sprint5_routes import router as sprint5_router

app.include_router(pipeline_router)
app.include_router(gate_g1_router)
app.include_router(sprint4_router)
app.include_router(sprint5_router)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/workspace/block")
def block_lead_or_account_v1(
    payload: dict[str, Any] = Body(...),
    _auth: AuthContext | None = Depends(
        require_roles({"SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    return block_lead_or_account(payload=payload, _auth=_auth)


@app.post("/api/block")
def block_lead_or_account(
    payload: dict[str, Any] = Body(...),
    _auth: AuthContext | None = Depends(
        require_roles({"SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_legacy)
    ),
) -> dict[str, Any]:
    """
    PLPT-17: Kích hoạt chặn khẩn cấp theo enquiry_id và/hoặc account_key.
    Hồ sơ bị chặn sẽ biến mất ngay lập tức khỏi GET /api/queue và /api/v1/workspace/queue.
    """
    _assert_not_restoring()
    enquiry_id = str(
        payload.get("enquiry_id")
        or payload.get("enquiry")
        or payload.get("lead_id")
        or payload.get("id")
        or ""
    ).strip()
    account_key = str(
        payload.get("account_key")
        or payload.get("account")
        or payload.get("customer_id")
        or ""
    ).strip()
    block_scope = str(payload.get("block_scope") or "").strip().lower()
    block_account = bool(payload.get("block_account")) or block_scope == "account"
    reason = str(
        payload.get("reason")
        or payload.get("block_reason")
        or "Emergency block by operator"
    ).strip()
    created_by = str(
        payload.get("created_by")
        or (_auth.user_id if _auth is not None else "PO_OPERATOR")
    ).strip()

    _assert_scope_for_action(enquiry_id=enquiry_id, account_key=account_key, auth=_auth)

    if not enquiry_id and not account_key:
        raise HTTPException(
            status_code=400,
            detail="Cần cung cấp ít nhất một trong hai trường: enquiry_id hoặc account_key.",
        )

    if enquiry_id and not block_account:
        target_enq: str | None = enquiry_id
        target_acct: str | None = None
    else:
        if not account_key:
            raise HTTPException(
                status_code=400,
                detail="Cần cung cấp account_key khi chọn chế độ chặn toàn tài khoản.",
            )
        target_enq = None
        target_acct = account_key

    db_path = get_db_path()
    if not db_path.exists():
        raise HTTPException(status_code=503, detail=f"Database not found: {db_path}")

    try:
        result = commit_local_emergency_block(
            db_path, enquiry_id=target_enq, account_key=target_acct,
            block_account=target_acct is not None, reason=reason, created_by=created_by,
        )
        enquiry_id = result["enquiry_id"]
        account_key = result["account_key"]
        reason = result["reason"]

        record_security_audit_log(
            db_path,
            event_type="WORKSPACE_BLOCK",
            user_id=_auth.user_id if _auth else created_by,
            role=_auth.role if _auth else None,
            endpoint="/api/block",
            status_code=200,
            detail=f"enquiry_id={enquiry_id or '-'} account_key={account_key or '-'} reason={reason}",
        )
        return {
            **result,
            "limitation_notice": (
                "Lưu ý giới hạn (USR 07 / OPS 05): Thay đổi quyền liên hệ trên CRM nguồn chưa được hệ thống biết "
                "trước khi nạp CSV hằng ngày hoặc có thông báo cục bộ; dữ liệu đang mở trên màn hình (active view) "
                "hoặc đã được xem/sao chép trước thời điểm chặn không thể thu hồi chắc chắn."
            ),
        }
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")


@app.get("/api/queue")
def get_queue(
    limit: int = Query(default=25, ge=1, le=1000),
    _auth: AuthContext | None = Depends(
        require_roles(VALID_ROLES, enforce_flag_fn=is_rbac_enforced_on_legacy)
    ),
) -> dict[str, Any]:
    """
    Giữ nguyên schema GET /api/queue hiện tại để đảm bảo tương thích 100% với MVP & 35 unit test cũ,
    đồng thời dùng chung tầng service đọc DB, check HOLD_STALE_DATA (>24h) và lọc blocked_accounts.
    """
    try:
        _assert_not_restoring()
        (
            enquiries,
            blocked_enquiries,
            blocked_accounts,
            source_age_hours,
            _reviewed,
            _overridden,
            _steward_count,
            source_cutoff,
        ) = load_enquiries_and_meta(include_cutoff=True)
        now_vn = datetime.now(VN_TZ)
        scoped_enquiries = filter_records_by_auth_scope(
            enquiries,
            role=_auth.role if _auth else None,
            team_id=_auth.team_id if _auth else None,
            assigned_accounts=_auth.assigned_accounts if _auth else (),
        )
        queue = build_queue(scoped_enquiries, now=now_vn, exclude_closed=True)

        db_path = get_db_path()
        active_hold = get_active_incident_hold(db_path)
        route_decision = resolve_workspace_serving_route(
            db_path,
            incident_hold_active=active_hold is not None,
        )
        is_stale = (active_hold is not None) or (source_age_hours is None) or (source_age_hours > STALE_HOLD_HOURS)
        status = STALE_STATUS if is_stale else "OK"
        if active_hold is not None:
            warning = f"Hàng đợi đang bị khóa khẩn cấp (SEC 08 incident_id={active_hold['incident_id']}): {active_hold['reason']}"
        elif source_age_hours is None:
            warning = (
                "Không xác minh được độ tươi dữ liệu nguồn (tập dữ liệu rỗng hoặc thiếu/sai định dạng extraction_time). "
                "Hàng đợi tạm khóa (HOLD_STALE_DATA) để đảm bảo an toàn vận hành."
            )
        elif is_stale:
            warning = (
                f"Dữ liệu nguồn đã cũ {source_age_hours} giờ (vượt ngưỡng 24 giờ). "
                "Hàng đợi tạm khóa (HOLD_STALE_DATA) để đảm bảo an toàn vận hành."
            )
        else:
            warning = None

        can_read_explanations = (_auth is None) or has_permission(_auth.role, "explanations:read")
        quarantine_count = count_quarantine_rows()
        latest_enquiries, latest_accounts = get_current_contact_restrictions(db_path)
        active_queue = remove_contact_restricted(
            queue, (blocked_enquiries | latest_enquiries, blocked_accounts | latest_accounts),
        )
        items: list[dict[str, Any]] = []
        if not is_stale:
            for idx, entry in enumerate(active_queue[:limit], start=1):
                items.append(
                    {
                        "enquiry_id": str(entry.get("enquiry_id") or ""),
                        "account_key": str(entry.get("account_key") or ""),
                        "final_rank": idx,
                        "rule_score": float(entry["rules_score"]),
                        "score_mode": RULES_LABEL,
                        "rule_version": RULE_VERSION,
                        "model_version": route_decision.model_version,
                        "source_cutoff": source_cutoff,
                        "is_urgent": bool(entry["tier0_bypass"]),
                        "is_blocked": False,
                        "reasons": list(entry.get("reasons") or []) if can_read_explanations else [],
                        "explanations_redacted": not can_read_explanations,
                        "t0_time": str(entry.get("t0_time") or ""),
                    }
                )

        _assert_not_restoring()
        return {
            "status": status,
            "locked": is_stale,
            "warning": warning,
            "source_age_hours": source_age_hours,
            "source_cutoff": source_cutoff,
            "rule_version": RULE_VERSION,
            "model_version": route_decision.model_version,
            "scoring_mode": route_decision.active_mode,
            "explanations_redacted_for_role": not can_read_explanations,
            "quarantine_count": quarantine_count,
            "total": len(active_queue) if not is_stale else 0,
            "items": items,
            "data": items,
        }

    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error))
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")


@app.get("/api/v1/workspace/queue")
def get_workspace_queue(
    view: str = Query(default="active", pattern="^(active|unscored|quarantine)$"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=1000),
    q: str | None = Query(default=None),
    include_overflow: bool = Query(default=False),
    _auth: AuthContext | None = Depends(
        require_roles(VALID_ROLES, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-24: Endpoint Workspace mới hỗ trợ phân bổ K slot, overflow ngoài Top-K, 10% exploration, overdue 2BD & tìm kiếm tiếng Việt."""
    try:
        _assert_not_restoring()
        result = build_workspace_queue_payload(
            view=view,
            page=page,
            limit=limit,
            query_text=q,
            include_overflow=include_overflow,
            auth_role=_auth.role if _auth else None,
            auth_team_id=_auth.team_id if _auth else None,
            auth_assigned_accounts=_auth.assigned_accounts if _auth else (),
        )
        _assert_not_restoring()
        return result
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error))
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")


@app.get("/api/v1/workspace/export")
def export_workspace_queue(
    format: str = Query(default="csv", pattern="^(csv|json)$"),
    view: str = Query(default="active", pattern="^(active|unscored)$"),
    include_overflow: bool = Query(default=False),
    q: str | None = Query(default=None),
    auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
):
    """USR 05/07 & SEC 01: Xuất hàng đợi tác nghiệp CSV/JSON theo scope, chặn stale/restore, kiểm tra chặn lần cuối & ghi audit."""
    _assert_not_restoring()
    if auth is not None and not has_permission(auth.role, "workspace:export"):
        raise HTTPException(
            status_code=403,
            detail=f"Vai trò {auth.role} không có quyền workspace:export.",
        )

    try:
        payload = build_workspace_queue_payload(
            view=view,
            page=1,
            limit=100_000,
            query_text=q,
            include_overflow=include_overflow,
            auth_role=auth.role if auth else None,
            auth_team_id=auth.team_id if auth else None,
            auth_assigned_accounts=auth.assigned_accounts if auth else (),
        )
    except FileNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error))
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")

    if payload.get("locked") or payload.get("status") == STALE_STATUS:
        raise HTTPException(
            status_code=503,
            detail=payload.get("warning") or f"{STALE_STATUS}: Không thể xuất hàng đợi khi dữ liệu cũ hoặc đang khóa sự cố.",
        )

    db_path = get_db_path()
    # Kiểm tra cuối lệnh chặn ngay trước khi kết xuất file
    latest_restrictions = get_current_contact_restrictions(db_path)
    export_items = remove_contact_restricted(list(payload.get("items") or []), latest_restrictions)
    _assert_not_restoring()

    actor = auth.user_id if auth else "PO_OPERATOR"
    record_security_audit_log(
        db_path,
        event_type="WORKSPACE_QUEUE_EXPORT",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/api/v1/workspace/export",
        status_code=200,
        detail=f"format={format} view={view} include_overflow={include_overflow} count={len(export_items)}",
    )

    cohort_id = str(payload.get("cohort_id") or datetime.now(VN_TZ).date().isoformat())
    if format == "csv":
        fieldnames = [
            "final_work_order",
            "model_rank",
            "enquiry_id",
            "account_key",
            "owner",
            "product_family",
            "spec_completeness",
            "rule_score",
            "allocation_type",
            "is_urgent",
            "is_overdue_2bd",
            "rules_override",
            "contract_due_date",
            "sla_due_timestamp",
            "t0_time",
            "scoring_mode",
            "rule_version",
            "model_version",
            "source_cutoff",
            "cohort_id",
        ]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in export_items:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
        csv_text = buf.getvalue()
        digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "X-Content-SHA256": digest,
                "Content-Disposition": f'attachment; filename="workspace_queue_{view}_{cohort_id}.csv"',
            },
        )

    exported_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    body_text = json.dumps(
        {
            "exported_at": exported_at,
            "format": "json",
            "view": view,
            "cohort_id": cohort_id,
            "scoring_mode": payload.get("scoring_mode"),
            "rule_version": payload.get("rule_version"),
            "model_version": payload.get("model_version"),
            "source_cutoff": payload.get("source_cutoff"),
            "total": len(export_items),
            "items": export_items,
        },
        indent=2,
        ensure_ascii=False,
    )
    digest = hashlib.sha256(body_text.encode("utf-8")).hexdigest()
    return Response(
        content=body_text,
        media_type="application/json; charset=utf-8",
        headers={
            "X-Content-SHA256": digest,
            "Content-Disposition": f'attachment; filename="workspace_queue_{view}_{cohort_id}.json"',
        },
    )


@app.post("/api/v1/workspace/review")
def post_workspace_review(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-25: Ghi nhận ACCEPT_PRIORITY và xác minh quyền liên hệ khách hàng."""
    try:
        _assert_not_restoring()
        _assert_scope_for_action(
            enquiry_id=str(payload.get("enquiry_id") or ""),
            account_key=str(payload.get("account_key") or ""),
            auth=auth,
        )
        user_id = auth.user_id if auth is not None else "PO_OPERATOR"
        return record_workspace_review(payload, user_id=user_id)
    except WorkspaceActionError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")


@app.post("/api/v1/workspace/override")
def post_workspace_override(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-25 / CF-29: Ghi nhận OVERRIDE_PRIORITY vào staff_override_logs, cô lập hoàn toàn khỏi outcome_events."""
    try:
        _assert_not_restoring()
        _assert_scope_for_action(
            enquiry_id=str(payload.get("enquiry_id") or ""),
            account_key=str(payload.get("account_key") or ""),
            auth=auth,
        )
        user_id = auth.user_id if auth is not None else "PO_OPERATOR"
        return record_workspace_override(payload, user_id=user_id)
    except WorkspaceActionError as error:
        raise HTTPException(status_code=error.status_code, detail=error.detail)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except sqlite3.Error as error:
        raise HTTPException(status_code=500, detail=f"Database error: {error}")



# ============================================================================
# PLPT-60: Auth, Incident Hold (4h SLA) & Security Readiness Endpoints
# ============================================================================

@app.post("/auth/login")
@app.post("/api/v1/auth/login")
def auth_login(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    """PLPT-59 / PLPT-60 / Quyết định PO #1 & #2: Xác thực qua danh bạ nội bộ và cấp token HMAC-SHA256."""
    import os as _os
    db_path = get_db_path()
    user_id = str(payload.get("user_id") or "").strip()
    if not user_id:
        raise HTTPException(
            status_code=400,
            detail="Vui lòng nhập Mã người dùng (user_id) trước khi đăng nhập.",
        )
    role = str(payload.get("role") or "").strip().upper()
    team_id = str(payload.get("team_id") or "").strip() or None
    assigned_accounts = [str(a).strip() for a in (payload.get("assigned_accounts") or []) if str(a).strip()]

    password = payload.get("password")
    env_mode = get_env_mode()
    acct = get_internal_account(db_path, user_id) if user_id else None
    if acct is not None:
        if acct["status"] != "ACTIVE":
            raise HTTPException(status_code=403, detail="Tài khoản nội bộ đã bị thu hồi hoặc khóa.")
        if role and role != acct["role"]:
            raise HTTPException(status_code=403, detail="Vai trò yêu cầu không khớp danh bạ nội bộ.")
        has_pw, pw_ok = verify_internal_account_password(db_path, user_id, password)
        if env_mode == "production":
            if not has_pw or not pw_ok:
                record_security_audit_log(
                    db_path,
                    event_type="AUTH_401",
                    user_id=user_id,
                    role=acct["role"],
                    endpoint="/auth/login",
                    status_code=401,
                    detail="Invalid or missing password in production mode",
                )
                raise HTTPException(status_code=401, detail="Sai mật khẩu hoặc tài khoản chưa thiết lập mật khẩu.")
        elif has_pw and not pw_ok:
            record_security_audit_log(
                db_path,
                event_type="AUTH_401",
                user_id=user_id,
                role=acct["role"],
                endpoint="/auth/login",
                status_code=401,
                detail="Invalid or missing password",
            )
            raise HTTPException(status_code=401, detail="Sai mật khẩu hoặc thiếu mật khẩu.")
        role = acct["role"]
        team_id = acct["team_id"]
        assigned_accounts = acct["assigned_accounts"]
    elif _os.getenv("REQUIRE_ACCOUNT_DIRECTORY", "false").strip().lower() in {"1", "true", "yes"} or env_mode == "production":
        record_security_audit_log(
            db_path,
            event_type="AUTH_401",
            user_id=user_id,
            role=role,
            endpoint="/auth/login",
            status_code=401,
            detail="Account not found in internal directory",
        )
        raise HTTPException(status_code=401, detail="Tài khoản chưa được ADMINISTRATOR cấp trong danh bạ nội bộ.")

    ttl_raw = payload.get("ttl_minutes")
    ttl_minutes = int(ttl_raw) if ttl_raw is not None else None

    record, token = DEFAULT_SESSION_STORE.issue_signed_session(
        user_id=user_id,
        role=role,
        ttl_minutes=ttl_minutes,
        team_id=team_id,
        assigned_accounts=assigned_accounts,
        db_path=db_path,
    )
    record_security_audit_log(
        get_db_path(),
        event_type="AUTH_LOGIN",
        user_id=record.user_id,
        role=record.role,
        endpoint="/auth/login",
        status_code=200,
        detail=f"session_id={record.session_id}",
    )
    return {
        "token": token,
        "token_type": "Bearer",
        "session_id": record.session_id,
        "user_id": record.user_id,
        "role": record.role,
        "issued_at": record.issued_at.isoformat(),
        "expires_at": record.expires_at.isoformat(),
    }


@app.post("/auth/logout")
@app.post("/api/v1/auth/logout")
def auth_logout(
    auth: AuthContext | None = Depends(
        require_roles(VALID_ROLES, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-59 / PLPT-60: Thu hồi phiên vào bảng revoked_sessions và ghi security_audit_logs."""
    db_path = get_db_path()
    sid = auth.session_id if auth and auth.session_id else ""
    uid = auth.user_id if auth else None
    role = auth.role if auth else None
    if sid:
        DEFAULT_SESSION_STORE.revoke_session(sid, db_path=db_path, user_id=uid, reason="USER_LOGOUT")
    record_security_audit_log(
        db_path,
        event_type="AUTH_LOGOUT",
        user_id=uid,
        role=role,
        endpoint="/auth/logout",
        status_code=200,
        detail=f"revoked session_id={sid}",
    )
    return {"revoked": True, "session_id": sid}


@app.get("/admin/incident-hold")
@app.get("/api/v1/admin/incident-hold")
def get_admin_incident_hold(
    _auth: AuthContext | None = Depends(
        require_roles({"SUPERVISOR", "ADMINISTRATOR", "MODEL_REVIEWER"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-60 / SEC-08: Kiểm tra trạng thái khóa sự cố và mẫu báo cáo 4 giờ cho Purchaser."""
    active = get_active_incident_hold(get_db_path())
    return {
        "active": active is not None,
        "incident": active,
        "sla_hours": 4.0,
        "notification_template": {
            "recipient": "SongNhat Purchaser Security & Business Owner",
            "required_within_hours": 4,
            "fields": ["incident_id", "severity", "affected_scope", "triggered_at", "containment_action"],
        },
    }


@app.post("/admin/incident-hold")
@app.post("/api/v1/admin/incident-hold")
def post_admin_incident_hold(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-60 / SEC-08: Kích hoạt, ghi nhận thông báo 4h, hoặc mở khóa sự cố."""
    action = str(payload.get("action") or "activate").strip().lower()
    actor = auth.user_id if auth else "ADMINISTRATOR"
    db_path = get_db_path()

    try:
        if action == "activate":
            res = activate_emergency_hold(
                db_path,
                reason=str(payload.get("reason") or ""),
                triggered_by=actor,
                severity=str(payload.get("severity") or "CRITICAL"),
                affected_scope=str(payload.get("affected_scope") or "ALL_QUEUES"),
                is_drill=bool(payload.get("is_drill", False)),
                drill_id=payload.get("drill_id"),
            )
        elif action == "notify":
            res = record_purchaser_notification(
                db_path,
                int(payload["incident_id"]),
                notified_by=actor,
                channel=str(payload.get("channel") or "OFFICIAL_EMAIL"),
            )
        elif action == "release":
            res = release_emergency_hold(
                db_path,
                int(payload["incident_id"]),
                released_by=actor,
                resolution_note=str(payload.get("resolution_note") or ""),
            )
        else:
            raise HTTPException(status_code=400, detail=f"action không hợp lệ: {action}")
    except (ValueError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_security_audit_log(
        db_path,
        event_type=f"INCIDENT_HOLD_{action.upper()}",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/admin/incident-hold",
        status_code=200,
        detail=str(res),
    )
    return res


def _read_sales_training_status() -> dict[str, Any]:
    """Đọc trạng thái đào tạo Sales trung thực từ artifacts/gate_g2/gate_g2_user_training_signoff.md (không hardcode)."""
    rel_artifact = "artifacts/gate_g2/gate_g2_user_training_signoff.md"
    signoff_path = Path(__file__).resolve().parents[2] / rel_artifact
    training_status = "PENDING_TRAINING_SIGNOFF"
    completed_date: str | None = None

    if signoff_path.exists():
        content = signoff_path.read_text(encoding="utf-8", errors="replace")
        has_pending_markers = (
            "CHỜ XÁC NHẬN HOÀN TẤT ĐÀO TẠO" in content
            or "[Họ tên]" in content
            or "[DD/MM/YYYY]" in content
            or "[ ] Chấp thuận mở cổng đào tạo G2" in content
        )
        if not has_pending_markers:
            training_status = "COMPLETED_TRAINING_SIGNOFF"
            m_iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", content)
            m_vn = re.search(r"\b(\d{2}/\d{2}/20\d{2})\b", content)
            if m_iso:
                completed_date = m_iso.group(1)
            elif m_vn:
                completed_date = m_vn.group(1)

    return {
        "status": training_status,
        "completed_date": completed_date,
        "signoff_artifact": rel_artifact,
        "target_users": 20,
        "max_concurrent_sessions": 5,
        "topics_covered": [
            "Ordinal rank vs conversion probability (non-causal)",
            "Contact permission verification before ACCEPT/OVERRIDE",
            "Emergency block & 2-business-day overdue handling",
        ],
    }


@app.get("/admin/security-readiness")
@app.get("/api/v1/admin/security-readiness")
def get_admin_security_readiness(
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR", "MODEL_REVIEWER", "SUPERVISOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-60 / SEC-06 / Gate G2: Kiểm tra cấu hình bảo mật, pháp lý Việt Nam, đào tạo Sales và nhật ký."""
    db_path = get_db_path()
    secret_ok = True
    try:
        secret = get_session_secret_key()
        secret_is_placeholder = secret == "CHANGE_ME_LOCAL_DEV_PLACEHOLDER_ONLY"
    except RuntimeError:
        secret_ok = False
        secret_is_placeholder = True

    revoked_count = 0
    audit_count = 0
    if db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            with conn:
                ensure_auth_tables(conn)
                revoked_count = int(conn.execute("SELECT COUNT(*) FROM revoked_sessions").fetchone()[0])
                audit_count = int(conn.execute("SELECT COUNT(*) FROM security_audit_logs").fetchone()[0])

    record_security_audit_log(
        db_path,
        event_type="SECURITY_READINESS_CHECK",
        user_id=auth.user_id if auth else None,
        role=auth.role if auth else None,
        endpoint="/api/v1/admin/security-readiness",
        status_code=200,
    )
    return {
        "env_mode": get_env_mode(),
        "rbac_enforced_v1": is_rbac_enforced_on_v1(),
        "rbac_enforced_legacy": is_rbac_enforced_on_legacy(),
        "allow_legacy_role_header": is_legacy_role_header_allowed(),
        "session_ttl_minutes": get_session_ttl_minutes(),
        "secret_configured": secret_ok and not secret_is_placeholder,
        "active_sessions": DEFAULT_SESSION_STORE.active_session_count(db_path=db_path),
        "revoked_sessions_count": revoked_count,
        "security_audit_logs_count": audit_count,
        "active_incident_hold": get_active_incident_hold(db_path),
        "vn_legal_compliance": {
            "reviewed_date": "2026-11-09",
            "dossier_ref": "docs/discovery/us_04_bao_mat_va_phap_ly_vietnam.md",
            "signoff_status": "REVIEWED_PENDING_REAL_DATA_SIGNOFF",
            "instruments": [
                {
                    "code": "Luật 91/2025/QH15",
                    "name": "Luật Bảo vệ Dữ liệu Cá nhân",
                    "effective_date": "2026-01-01",
                    "status": "REVIEWED",
                },
                {
                    "code": "NĐ 356/2025/ND-CP",
                    "name": "Nghị định hướng dẫn Luật Bảo vệ Dữ liệu Cá nhân",
                    "effective_date": "2026-01-01",
                    "status": "REVIEWED",
                },
                {
                    "code": "Luật 134/2025/QH15",
                    "name": "Luật Trí tuệ nhân tạo",
                    "effective_date": "2026-03-01",
                    "status": "REVIEWED",
                },
                {
                    "code": "NĐ 142/2026/ND-CP",
                    "name": "Nghị định hướng dẫn Luật Trí tuệ nhân tạo",
                    "effective_date": "2026-05-01",
                    "status": "REVIEWED",
                },
                {
                    "code": "Quyết định 33/2026/QĐ-TTg",
                    "name": "Danh mục hệ thống AI có rủi ro cao",
                    "effective_date": "2026-07-02",
                    "status": "NON_HIGH_RISK_B2B_INTERNAL",
                },
                {
                    "code": "Luật 116/2025/QH15",
                    "name": "Luật An ninh mạng",
                    "effective_date": "2026-07-01",
                    "status": "REVIEWED",
                },
            ],
        },
        "sales_training_status": _read_sales_training_status(),
    }


# ============================================================================
# PLPT-65: Shadow Scoring Summary & Manual/Auto Rules Fallback Endpoints
# ============================================================================

@app.get("/shadow/summary")
@app.get("/api/v1/shadow/summary")
def get_shadow_summary(
    _auth: AuthContext | None = Depends(
        require_roles({"MODEL_REVIEWER", "ADMINISTRATOR", "SUPERVISOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-65: Tổng hợp trạng thái định tuyến phục vụ, shadow_score_logs và batch_run_logs."""
    db_path = get_db_path()
    active_hold = get_active_incident_hold(db_path)
    decision = resolve_workspace_serving_route(
        db_path,
        incident_hold_active=active_hold is not None,
    )

    shadow_count = 0
    latest_batch = None
    if db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            with conn:
                ensure_shadow_score_table(conn)
                ensure_batch_run_table(conn)
                shadow_count = int(conn.execute("SELECT COUNT(*) FROM shadow_score_logs").fetchone()[0])
                conn.row_factory = sqlite3.Row
                row = conn.execute("SELECT * FROM batch_run_logs ORDER BY id DESC LIMIT 1").fetchone()
                latest_batch = dict(row) if row is not None else None

    return {
        "serving_route": decision.to_dict(),
        "shadow_score_logs_count": shadow_count,
        "latest_batch_run": latest_batch,
    }


@app.post("/shadow/fallback")
@app.post("/api/v1/shadow/fallback")
def post_shadow_fallback(
    payload: dict[str, Any] = Body(default={}),
    auth: AuthContext | None = Depends(
        require_roles({"MODEL_REVIEWER", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-65: Ép hoặc kiểm tra cơ chế quay về RULES_BASELINE khi có sự cố/drift/chưa duyệt Gate G1."""
    drift_triggered = bool(payload.get("drift_fallback_triggered", True))
    control_ok = bool(payload.get("control_health_ok", True))
    decision = resolve_serving_route(
        requested_mode="PREDICTIVE_ML",
        drift_fallback_triggered=drift_triggered,
        control_health_ok=control_ok,
        incident_hold_active=get_active_incident_hold(get_db_path()) is not None,
    )
    record_security_audit_log(
        get_db_path(),
        event_type="SHADOW_FALLBACK_TRIGGERED",
        user_id=auth.user_id if auth else None,
        role=auth.role if auth else None,
        endpoint="/shadow/fallback",
        status_code=200,
        detail=str(decision.to_dict()),
    )
    return decision.to_dict()


@app.get("/admin/accounts")
@app.get("/api/v1/admin/accounts")
def get_admin_accounts(
    _auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-59 / Quyết định PO #1: Danh bạ tài khoản nội bộ (tối đa 20 user)."""
    accounts = list_internal_accounts(get_db_path())
    return {"total": len(accounts), "max_users": 20, "accounts": accounts}


@app.post("/admin/accounts")
@app.post("/api/v1/admin/accounts")
def post_admin_accounts(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-59 / Quyết định PO #1 & #2: Cấp/cập nhật/thu hồi tài khoản nội bộ gắn role, team_id, assigned_accounts."""
    db_path = get_db_path()
    res = upsert_internal_account(
        db_path,
        user_id=str(payload.get("user_id") or ""),
        role=str(payload.get("role") or ""),
        team_id=payload.get("team_id"),
        assigned_accounts=payload.get("assigned_accounts") or [],
        status=str(payload.get("status") or "ACTIVE"),
        password=payload.get("password"),
        created_by=auth.user_id if auth else "ADMINISTRATOR",
    )
    record_security_audit_log(
        db_path,
        event_type="ADMIN_ACCOUNT_UPSERT",
        user_id=auth.user_id if auth else "ADMINISTRATOR",
        role=auth.role if auth else "ADMINISTRATOR",
        endpoint="/admin/accounts",
        status_code=200,
        detail=f"target={res['user_id']} role={res['role']} status={res['status']}",
    )
    return res


# ============================================================================
# PLPT-68: Pilot Effort & Telemetry Endpoints (20 Business Days)
# ============================================================================

def _lookup_enquiry_due_date_raw(db_path: Path, enquiry_id: str) -> str | None:
    if not enquiry_id or not db_path.exists():
        return None
    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        for table in ("clean_enquiries", "raw_enquiries"):
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table,),
            ).fetchone()
            if not has_tbl:
                continue
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
            due_cols = [c for c in ("current_due_date", "contract_due_date") if c in cols]
            if not due_cols:
                continue
            row = conn.execute(
                f"SELECT {', '.join(due_cols)} FROM {table} WHERE enquiry_id = ? LIMIT 1",
                (enquiry_id,),
            ).fetchone()
            if row is not None:
                for val in row:
                    if val is not None and str(val).strip() != "":
                        return str(val).strip()
                return None
    return None


@app.post("/pilot/effort")
@app.post("/api/v1/pilot/effort")
def post_pilot_effort(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-68: Ghi nhận công sức phân loại, tự tính due_on_time từ hạn hợp đồng nếu không truyền due_total, phân bổ pilot_assignments và exposure_logs."""
    db_path = get_db_path()
    staff_id = str(payload.get("staff_id") or (auth.user_id if auth else "sales_staff")).strip()
    business_date = str(payload.get("business_date") or datetime.now(VN_TZ).date().isoformat()).strip()
    account_key = str(payload.get("account_key") or "").strip()
    project_ref_code = str(payload.get("project_ref_code") or "").strip()
    treatment_arm = str(payload.get("treatment_arm") or "").strip().upper()
    enquiry_id = str(payload.get("enquiry_id") or "").strip()

    if (account_key or project_ref_code) and not treatment_arm:
        assign_res = assign_or_get_pilot_treatment(
            db_path,
            account_key=account_key or None,
            project_ref_code=project_ref_code or None,
        )
        treatment_arm = assign_res["treatment_arm"]
    elif not treatment_arm:
        treatment_arm = "RULES_CONTROL"

    try:
        if payload.get("due_total") is not None:
            due_total = int(payload.get("due_total", 0))
            due_on_time = int(payload.get("due_on_time", 0))
        elif enquiry_id:
            due_raw = _lookup_enquiry_due_date_raw(db_path, enquiry_id)
            due_total, due_on_time = compute_due_on_time_counts(due_raw, business_date)
        else:
            due_total = 0
            due_on_time = int(payload.get("due_on_time", 0))

        res = log_pilot_effort_session(
            db_path,
            business_date=business_date,
            staff_id=staff_id,
            enquiries_reviewed=int(payload.get("enquiries_reviewed", 1)),
            queue_prep_minutes=float(payload.get("queue_prep_minutes", 0.0)),
            triage_minutes=float(payload["triage_minutes"]) if payload.get("triage_minutes") is not None else None,
            triage_duration_seconds=float(payload["triage_duration_seconds"]) if payload.get("triage_duration_seconds") is not None else None,
            due_total=due_total,
            due_on_time=due_on_time,
            override_count=int(payload.get("override_count", 0)),
            treatment_arm=treatment_arm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if enquiry_id:
        exp = record_exposure_log(
            db_path,
            enquiry_id=enquiry_id,
            account_key=account_key,
            staff_id=staff_id,
            treatment_arm=treatment_arm,
            scoring_mode=str(payload.get("scoring_mode") or RULES_LABEL),
            model_rank=payload.get("model_rank"),
        )
        res["exposure_log_id"] = exp["id"]

    res["due_total"] = due_total
    res["due_on_time"] = due_on_time
    res["treatment_arm"] = treatment_arm
    return res


@app.post("/pilot/exposure")
@app.post("/api/v1/pilot/exposure")
def post_pilot_exposure(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """WP 05 / USR 06: Ghi nhận batch hoặc single exposure_logs kèm chống trùng lặp trong ngày và phân bổ treatment_arm."""
    _assert_not_restoring()
    db_path = get_db_path()
    now_vn = datetime.now(VN_TZ).replace(microsecond=0)
    default_staff_id = str(payload.get("staff_id") or (auth.user_id if auth else "sales_staff")).strip()

    raw_items = payload.get("items")
    if isinstance(raw_items, list):
        items_to_log = [it for it in raw_items if isinstance(it, dict)]
    elif payload.get("enquiry_id"):
        items_to_log = [payload]
    else:
        items_to_log = []

    if not items_to_log:
        return record_exposure_logs_batch(
            db_path,
            items=[],
            staff_id=default_staff_id,
            scoring_mode=str(payload.get("scoring_mode") or RULES_LABEL).strip(),
            now=now_vn,
        )

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in items_to_log:
        item_staff = str(item.get("staff_id") or default_staff_id).strip()
        scoring_mode = str(item.get("scoring_mode") or payload.get("scoring_mode") or RULES_LABEL).strip()
        grouped.setdefault((item_staff, scoring_mode), []).append(item)

    recorded = 0
    skipped_duplicates = 0
    total_count = 0
    for (item_staff, scoring_mode), group_items in grouped.items():
        res = record_exposure_logs_batch(
            db_path,
            items=group_items,
            staff_id=item_staff,
            scoring_mode=scoring_mode,
            now=now_vn,
        )
        recorded += int(res["recorded"])
        skipped_duplicates += int(res["skipped_duplicates"])
        total_count = int(res["exposure_logs_count"])

    return {
        "recorded": recorded,
        "skipped_duplicates": skipped_duplicates,
        "exposure_logs_count": total_count,
    }


@app.get("/pilot/telemetry")
@app.get("/api/v1/pilot/telemetry")
def get_pilot_telemetry(
    baseline_minutes_per_lead: float = Query(default=6.0, gt=0.0),
    baseline_on_time_rate: float | None = Query(default=None),
    _auth: AuthContext | None = Depends(
        require_roles({"SALES_READER", "SUPERVISOR", "MODEL_REVIEWER", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-68: Tổng hợp telemetry pilot 20 ngày làm việc, pilot_assignments và exposure_logs."""
    return summarize_pilot_20bd(
        get_db_path(),
        baseline_minutes_per_lead=baseline_minutes_per_lead,
        baseline_on_time_rate=baseline_on_time_rate,
    )


# ============================================================================
# PLPT-72: Daily Drift, Missingness & Coverage Monitoring Endpoint (OPS-06)
# ============================================================================

@app.get("/api/v1/monitoring/drift")
def get_monitoring_drift(
    _auth: AuthContext | None = Depends(
        require_roles({"MODEL_REVIEWER", "ADMINISTRATOR", "SUPERVISOR", "DATA_STEWARD"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-72 / OPS-06: Giám sát biến động khối lượng, tỷ lệ thiếu (>= 10pp), bao phủ (< 90%), cơ cấu kênh/mùa vụ và khóa cứng auto_retrain_enabled = false."""
    db_path = get_db_path()
    ref_path = Path(__file__).resolve().parents[2] / "artifacts" / "reference" / "drift_reference_baseline.json"
    ref_missing: dict[str, float] = {}
    ref_channel_mix: dict[str, float] = {}
    if ref_path.exists():
        ref_data = json.loads(ref_path.read_text(encoding="utf-8"))
        ref_missing = {str(k): float(v) for k, v in (ref_data.get("reference_missingness_pct") or {}).items()}
        ref_channel_mix = {str(k): float(v) for k, v in (ref_data.get("reference_channel_mix") or {}).items()}

    enq_df = pd.DataFrame()
    out_df = pd.DataFrame()
    if db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            has_enq = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='clean_enquiries'").fetchone()
            if has_enq:
                enq_df = pd.read_sql_query("SELECT * FROM clean_enquiries", conn)
            has_out = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='outcome_events'").fetchone()
            if has_out:
                out_df = pd.read_sql_query("SELECT * FROM outcome_events", conn)
            else:
                has_raw_out = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='raw_outcomes'").fetchone()
                if has_raw_out:
                    out_df = pd.read_sql_query("SELECT * FROM raw_outcomes", conn)

    context_notes = list_seasonality_channel_notes(db_path, limit=20) if db_path.exists() else []
    snap = compute_daily_monitoring_snapshot(
        enq_df,
        reference_missingness_pct=ref_missing,
        reference_channel_mix=ref_channel_mix or None,
        context_notes=context_notes,
    )
    if db_path.exists():
        snap["snapshot_id"] = persist_daily_drift_snapshot(str(db_path), snap)

    mature_status = assess_mature_ranking_drift(enq_df, out_df) if not enq_df.empty else {
        "mature_eligible_count": 0,
        "immature_excluded_count": 0,
        "known_mature_count": 0,
        "unknown_mature_count": 0,
        "mature_label_coverage_pct": 0.0,
        "ranking_drift_assessable": False,
        "ranking_drift_status": "DEFERRED_UNTIL_60D_MATURITY",
        "reason": "EMPTY_COHORT",
        "auto_retrain_allowed": False,
    }

    return {
        **snap,
        "channel_mix_distribution": snap.get("channel_mix_distribution", {}),
        "channel_shift_alerts": snap.get("channel_shift_alerts", []),
        "seasonality_and_channel_notes": context_notes,
        "ranking_drift_status": mature_status.get("ranking_drift_status", "DEFERRED_UNTIL_60D_MATURITY"),
        "mature_60d_status": mature_status,
        "auto_retrain_enabled": False,
        "auto_retrain_allowed": False,
    }


@app.post("/api/v1/monitoring/context-notes")
def post_monitoring_context_note(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles({"DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """OPS-06: Ghi nhận chính thức biến động mùa vụ, lễ Tết VN hoặc thay đổi kênh tiếp nhận (khóa auto_retrain_enabled = false)."""
    _assert_not_restoring()
    db_path = get_db_path()
    actor_role = auth.role if auth is not None else "ADMINISTRATOR"
    actor_user = auth.user_id if auth is not None else "ADMINISTRATOR"

    try:
        note = record_seasonality_channel_note(
            db_path,
            note_type=str(payload.get("note_type") or ""),
            summary=str(payload.get("summary") or ""),
            actor_role=actor_role,
            effective_date=payload.get("effective_date"),
            channel=payload.get("channel"),
            seasonality_tag=payload.get("seasonality_tag"),
            actor_user_id=actor_user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_security_audit_log(
        db_path,
        event_type="MONITORING_CONTEXT_NOTE_CREATED",
        user_id=actor_user,
        role=actor_role,
        endpoint="/api/v1/monitoring/context-notes",
        status_code=200,
        detail=f"note_id={note['id']} type={note['note_type']} channel={note['channel'] or '-'} tag={note['seasonality_tag'] or '-'}",
    )
    return note


# ============================================================================
# SPRINT 5: PLPT-85 (Recovery Drill), PLPT-87 (4h Incident Drill), PLPT-88 (Audit Log Export)
# ============================================================================

_PII_REDACT_PATTERNS = (
    (re.compile(r"Bearer\s+[A-Za-z0-9._-]+", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"sn1\.[A-Za-z0-9_-]+\.[0-9a-fA-F]+"), "[REDACTED_SESSION_TOKEN]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?:\+?84|0)[0-9\s.-]{8,13}"), "[REDACTED_PHONE]"),
)
_SENSITIVE_KEY_TOKENS = ("secret", "password", "token", "phone", "email", "_do_not_use")


def _sanitize_audit_text(value: Any) -> str:
    text = str(value or "")
    for pat, repl in _PII_REDACT_PATTERNS:
        text = pat.sub(repl, text)
    secret_val = get_session_secret_key()
    if secret_val and secret_val in text:
        text = text.replace(secret_val, "[REDACTED_SECRET]")
    return text


def _sanitize_audit_event(evt: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in evt.items():
        kl = str(k).lower()
        if any(tok in kl for tok in _SENSITIVE_KEY_TOKENS):
            cleaned[k] = "[REDACTED]"
        else:
            cleaned[k] = _sanitize_audit_text(v) if isinstance(v, str) else v
    return cleaned


def _resolve_safe_dir(raw_path: Any, default_dir: Path, project_root: Path) -> Path:
    """Defense-in-Depth: Chặn path traversal ra ngoài phạm vi cho phép."""
    if raw_path is None or str(raw_path).strip() == "":
        return default_dir.resolve()
    p_raw = Path(str(raw_path).strip()).expanduser()
    proj_resolved = project_root.resolve()
    candidate = p_raw.resolve() if p_raw.is_absolute() else (proj_resolved / p_raw).resolve()
    if get_env_mode() == "production":
        allowed_roots = [proj_resolved]
    else:
        allowed_roots = [
            proj_resolved,
            get_db_path().resolve().parent,
            Path(tempfile.gettempdir()).resolve(),
        ]
    if not any(candidate.is_relative_to(root) for root in allowed_roots):
        raise HTTPException(
            status_code=400,
            detail="Đường dẫn thư mục không hợp lệ (ngoài phạm vi dự án).",
        )
    return candidate


@app.post("/api/v1/ops/recovery-drill")
def post_ops_recovery_drill(
    payload: dict[str, Any] = Body(default={}),
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-85 (OPS-07 / SEC-07): Diễn tập khôi phục sao lưu, replay chặn/xóa và ghi recovery_audit_logs."""
    db_path = get_db_path()
    if not db_path.exists():
        raise HTTPException(status_code=503, detail=f"Database not found: {db_path}")

    project_root = Path(__file__).resolve().parents[2]
    backup_dir = _resolve_safe_dir(payload.get("backup_dir"), project_root / "data" / "backups", project_root)
    restriction_events = payload.get("restriction_events") or []
    actor = auth.user_id if auth else "ADMINISTRATOR"

    res = run_recovery_drill(
        db_path,
        backup_dir,
        triggered_by=actor,
        restriction_events=restriction_events,
    )
    record_security_audit_log(
        db_path,
        event_type="OPS_RECOVERY_DRILL",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/api/v1/ops/recovery-drill",
        status_code=200,
        detail=f"drill_id={res['drill_id']} status={res['status']} rto_s={res['rto_elapsed_seconds']}",
    )
    return res


@app.post("/api/v1/admin/incident-drill")
def post_admin_incident_drill(
    payload: dict[str, Any] = Body(default={}),
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR", "SUPERVISOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """PLPT-87 (SEC-08): Chạy diễn tập sự cố 4 giờ (is_drill=True) và xuất incident_drill_report.json/.md."""
    db_path = get_db_path()
    project_root = Path(__file__).resolve().parents[2]
    out_dir = _resolve_safe_dir(payload.get("output_dir"), project_root / "artifacts" / "gate_g3", project_root)
    actor = auth.user_id if auth else "ADMINISTRATOR"
    res = run_4h_incident_drill(
        db_path,
        out_dir,
        triggered_by=actor,
        scenario=str(payload.get("scenario") or "Diễn tập sự cố 4h theo SEC 08"),
        account_key=str(payload.get("account_key") or "ACCT-DRILL-SEC08"),
        severity=str(payload.get("severity") or "HIGH"),
        auto_release=bool(payload.get("auto_release", True)),
    )
    record_security_audit_log(
        db_path,
        event_type="INCIDENT_DRILL_4H",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/api/v1/admin/incident-drill",
        status_code=200,
        detail=f"drill_id={res['drill_id']} within_4h_sla={res['within_4h_sla']}",
    )
    return res


@app.get("/api/v1/training/dataset/metadata")
def get_training_dataset_metadata(
    auth: AuthContext | None = Depends(
        require_roles({"DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """SEC-01: Chỉ DATA_STEWARD, MODEL_REVIEWER, ADMINISTRATOR có quyền training_data:read; chặn 403 SALES_READER/SUPERVISOR & 401 Direct URL."""
    _assert_not_restoring()
    if auth is not None and not has_permission(auth.role, "training_data:read"):
        raise HTTPException(
            status_code=403,
            detail=f"Vai trò {auth.role} không có quyền training_data:read.",
        )

    db_path = get_db_path()
    project_root = Path(__file__).resolve().parents[2]
    manifest_path = project_root / "artifacts" / "models" / "plpt-logreg-v1.0.0" / "manifest.json"
    manifest_version: str | None = None
    training_cutoff_t0: str | None = None
    data_origin = "SYNTHETIC"
    if manifest_path.exists():
        try:
            mf = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_version = mf.get("model_version")
            training_cutoff_t0 = mf.get("training_cutoff_t0")
            data_origin = str(mf.get("data_origin") or "SYNTHETIC")
        except (OSError, json.JSONDecodeError):
            pass

    raw_enq_count = 0
    clean_enq_count = 0
    raw_out_count = 0
    pii_columns_present: list[str] = []
    if db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            for tbl in ("raw_enquiries", "clean_enquiries", "raw_outcomes"):
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (tbl,),
                ).fetchone()
                if not has_tbl:
                    continue
                cnt = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
                if tbl == "raw_enquiries":
                    raw_enq_count = cnt
                    cols = [r[1] for r in conn.execute("PRAGMA table_info(raw_enquiries)").fetchall()]
                    pii_columns_present = [c for c in cols if "DO_NOT_USE" in c]
                elif tbl == "clean_enquiries":
                    clean_enq_count = cnt
                elif tbl == "raw_outcomes":
                    raw_out_count = cnt

    record_security_audit_log(
        db_path,
        event_type="TRAINING_DATASET_METADATA_READ",
        user_id=auth.user_id if auth else None,
        role=auth.role if auth else None,
        endpoint="/api/v1/training/dataset/metadata",
        status_code=200,
        detail=f"clean={clean_enq_count} outcomes={raw_out_count}",
    )
    return {
        "access_permission": "training_data:read",
        "accessed_by_role": auth.role if auth else None,
        "db_exists": db_path.exists(),
        "raw_enquiries_count": raw_enq_count,
        "clean_enquiries_count": clean_enq_count,
        "raw_outcomes_count": raw_out_count,
        "pii_columns_stripped": len(pii_columns_present) == 0,
        "data_origin": data_origin,
        "manifest_model_version": manifest_version,
        "training_cutoff_t0": training_cutoff_t0,
    }


@app.post("/api/v1/ops/portable-exit")
def post_ops_portable_exit_export(
    payload: dict[str, Any] = Body(default={}),
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
) -> dict[str, Any]:
    """OPS-08 / SEC-01: Xuất gói bàn giao/rời hệ thống trung lập (UTF-8 CSV + JSON + SHA-256), chỉ ADMINISTRATOR có quyền ops:exit_export."""
    _assert_not_restoring()
    if auth is not None and not has_permission(auth.role, "ops:exit_export"):
        raise HTTPException(
            status_code=403,
            detail=f"Vai trò {auth.role} không có quyền ops:exit_export.",
        )

    db_path = get_db_path()
    if not db_path.exists():
        raise HTTPException(status_code=503, detail=f"Database not found: {db_path}")

    project_root = Path(__file__).resolve().parents[2]
    export_dir = _resolve_safe_dir(
        payload.get("export_dir"),
        project_root / "artifacts" / "handover" / "portable_exit_bundle",
        project_root,
    )
    actor = auth.user_id if auth else "ADMINISTRATOR"

    try:
        manifest = export_portable_exit_bundle(db_path, export_dir, require_fresh_source=True)
    except ExportHoldError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    verification = verify_bundle_with_neutral_reader(export_dir)
    record_security_audit_log(
        db_path,
        event_type="OPS_PORTABLE_EXIT_EXPORT",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/api/v1/ops/portable-exit",
        status_code=200,
        detail=f"tables={len(manifest.get('tables', {}))} verified={verification.get('verified')}",
    )
    return {
        "status": "EXPORTED_AND_VERIFIED" if verification.get("verified") else "EXPORTED_WITH_WARNINGS",
        "access_permission": "ops:exit_export",
        "export_dir": str(export_dir),
        "manifest_file": manifest["manifest_file"],
        "tables_exported": sorted(manifest.get("tables", {}).keys()),
        "files_count": len(manifest.get("files", [])),
        "neutral_reader_verification": verification,
    }


@app.get("/api/v1/admin/audit-logs/export")
def export_admin_audit_logs(
    format: str = Query(default="json", pattern="^(json|csv)$"),
    auth: AuthContext | None = Depends(
        require_roles({"ADMINISTRATOR", "MODEL_REVIEWER"}, enforce_flag_fn=is_rbac_enforced_on_v1)
    ),
):
    """
    PLPT-88 (SEC-01 / SEC-08): Xuất UTF-8 CSV/JSON nhật ký kiểm toán bảo mật kèm SHA-256 digest
    (đầy đủ sự kiện 401/403, block, override, fallback, batch failure; lọc sạch PII cấm & secret).
    """
    _assert_not_restoring()
    if auth is not None and not has_permission(auth.role, "audit:export"):
        raise HTTPException(
            status_code=403,
            detail=f"Vai trò {auth.role} không có quyền audit:export.",
        )
    db_path = get_db_path()
    actor = auth.user_id if auth else "ADMINISTRATOR"
    events: list[dict[str, Any]] = []

    if db_path.exists():
        with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
            conn.row_factory = sqlite3.Row
            with conn:
                ensure_auth_tables(conn)
                ensure_operational_tables(conn)
                ensure_batch_run_table(conn)

            # 1. security_audit_logs (401/403, login/logout, incident hold, fallback, recovery drill...)
            for r in conn.execute(
                "SELECT id, event_type, user_id, role, endpoint, status_code, detail, created_at FROM security_audit_logs ORDER BY id ASC"
            ).fetchall():
                events.append(
                    _sanitize_audit_event(
                        {
                            "source_table": "security_audit_logs",
                            "source_id": r["id"],
                            "event_type": r["event_type"],
                            "user_id": r["user_id"] or "",
                            "role": r["role"] or "",
                            "endpoint": r["endpoint"] or "",
                            "status_code": r["status_code"] or "",
                            "detail": r["detail"] or "",
                            "created_at": r["created_at"],
                        }
                    )
                )

            # 2. blocked_accounts
            for r in conn.execute(
                "SELECT id, enquiry_id, account_key, reason, blocked_at, created_by FROM blocked_accounts ORDER BY id ASC"
            ).fetchall():
                events.append(
                    _sanitize_audit_event(
                        {
                            "source_table": "blocked_accounts",
                            "source_id": r["id"],
                            "event_type": "EMERGENCY_BLOCK",
                            "user_id": r["created_by"] or "",
                            "role": "",
                            "endpoint": "/api/block",
                            "status_code": 200,
                            "detail": f"enquiry_id={r['enquiry_id'] or '-'} account_key={r['account_key'] or '-'} reason={r['reason'] or ''}",
                            "created_at": r["blocked_at"],
                        }
                    )
                )

            # 3. staff_override_logs
            for r in conn.execute(
                "SELECT id, enquiry_id, override_reason_code, justification, overridden_by, overridden_at FROM staff_override_logs ORDER BY id ASC"
            ).fetchall():
                events.append(
                    _sanitize_audit_event(
                        {
                            "source_table": "staff_override_logs",
                            "source_id": r["id"],
                            "event_type": "WORKSPACE_OVERRIDE",
                            "user_id": r["overridden_by"] or "",
                            "role": "",
                            "endpoint": "/api/v1/workspace/override",
                            "status_code": 200,
                            "detail": f"enquiry_id={r['enquiry_id']} code={r['override_reason_code']} justification={r['justification']}",
                            "created_at": r["overridden_at"],
                        }
                    )
                )

            # 4. batch_run_logs (batch failures)
            for r in conn.execute(
                "SELECT id, batch_type, status, failed_records, error_detail, started_at FROM batch_run_logs WHERE UPPER(COALESCE(status, '')) != 'SUCCESS' OR COALESCE(failed_records, 0) > 0 OR COALESCE(error_detail, '') != '' ORDER BY id ASC"
            ).fetchall():
                events.append(
                    _sanitize_audit_event(
                        {
                            "source_table": "batch_run_logs",
                            "source_id": r["id"],
                            "event_type": "BATCH_FAILURE",
                            "user_id": "SYSTEM",
                            "role": "",
                            "endpoint": "/api/v1/dev-sandbox/run-shadow-batch",
                            "status_code": 500,
                            "detail": f"batch_type={r['batch_type']} status={r['status']} failed={r['failed_records']} error={r['error_detail'] or ''}",
                            "created_at": r["started_at"] or "",
                        }
                    )
                )

    record_security_audit_log(
        db_path,
        event_type="AUDIT_LOG_EXPORT",
        user_id=actor,
        role=auth.role if auth else None,
        endpoint="/api/v1/admin/audit-logs/export",
        status_code=200,
        detail=f"format={format} count={len(events)}",
    )

    exported_at = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    if format == "csv":
        fieldnames = [
            "source_table",
            "source_id",
            "event_type",
            "user_id",
            "role",
            "endpoint",
            "status_code",
            "detail",
            "created_at",
        ]
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for row in events:
            writer.writerow({k: row.get(k, "") for k in fieldnames})
        csv_text = buf.getvalue()
        digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={
                "X-Content-SHA256": digest,
                "Content-Disposition": 'attachment; filename="security_audit_logs.csv"',
            },
        )

    canonical_bytes = json.dumps(events, sort_keys=True, ensure_ascii=False).encode("utf-8")
    digest = hashlib.sha256(canonical_bytes).hexdigest()
    return Response(
        content=json.dumps(
            {
                "exported_at": exported_at,
                "format": "json",
                "total_events": len(events),
                "sha256_digest": digest,
                "events": events,
            },
            indent=2,
            ensure_ascii=False,
        ),
        media_type="application/json; charset=utf-8",
        headers={"X-Content-SHA256": digest},
    )
