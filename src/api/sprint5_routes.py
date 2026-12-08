"""Sprint 5 Browser Console Routes: Handover, OPS-07 Recovery, SEC-08 4h Drill, OPS-08 Portable Exit & Gate G3/G4 Dossier (PLPT-75..78)."""

import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from src.ops.backup_restore import (
    ANNEX_C_RETENTION_POLICY,
    OPS07_SLA_TARGETS,
    ensure_ops_recovery_tables,
)
from src.security.auth import (
    AuthContext,
    get_env_mode,
    record_security_audit_log,
)
from src.security.rbac import is_rbac_enforced_on_v1, require_roles
from src.services.queue_service import ensure_operational_tables, get_db_path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DOSSIER_PATH = PROJECT_ROOT / "artifacts" / "gate_g3" / "gate_g3_g4_evidence_dossier.json"
INCIDENT_DRILL_PATH = PROJECT_ROOT / "artifacts" / "gate_g3" / "incident_drill_report.json"
HANDOVER_DIR = PROJECT_ROOT / "docs" / "handover"
BACKUPS_DIR = PROJECT_ROOT / "data" / "backups"

ALLOWED_SPRINT5_CHECKS: dict[str, dict[str, Any]] = {
    "plpt75_backup_replay": {
        "label": "PLPT-75 (US-19): pytest test_plpt75_backup_replay.py",
        "kind": "pytest",
        "args": ["tests/security_ops/test_plpt75_backup_replay.py", "-v", "--tb=short"],
    },
    "plpt76_incident_audit": {
        "label": "PLPT-76 (US-20): pytest test_plpt76_incident_and_audit.py (Sự cố 4h + Audit + RBAC 5 bề mặt)",
        "kind": "pytest",
        "args": ["tests/security_ops/test_plpt76_incident_and_audit.py", "-v", "--tb=short"],
    },
    "plpt77_handover_exit": {
        "label": "PLPT-77 (US-21): pytest test_plpt77_handover_exit.py (Portable Exit + Repo Hygiene)",
        "kind": "pytest",
        "args": ["tests/security_ops/test_plpt77_handover_exit.py", "-v", "--tb=short"],
    },
    "plpt78_dossier_sec05": {
        "label": "PLPT-78 (US-22): pytest test_plpt78_gate_g3_g4_dossier.py + test_sec05_proxy_review.py",
        "kind": "pytest",
        "args": [
            "tests/security_ops/test_plpt78_gate_g3_g4_dossier.py",
            "tests/security_ops/test_sec05_proxy_review.py",
            "-v",
            "--tb=short",
        ],
    },
    "regenerate_g3_dossier": {
        "label": "PLPT-78: Tái sinh artifacts/gate_g3/gate_g3_g4_evidence_dossier.json (v1.3.0)",
        "kind": "script",
        "script": "scripts/audit/generate_gate_g3_dossier.py",
    },
    "sprint5_full_regression": {
        "label": "DoD Sprint 5: Hồi quy toàn dự án (pytest -q) + 40/40 Control Fixtures",
        "kind": "full_regression",
        "script": "scripts/audit/run_control_fixtures.py",
    },
}

router = APIRouter(tags=["Sprint 5 Handover & Gate G3/G4 Console"])


def _is_dev_sandbox_enabled() -> bool:
    return get_env_mode() == "development"


def _assert_dev_sandbox() -> None:
    if not _is_dev_sandbox_enabled():
        raise HTTPException(
            status_code=403,
            detail="Thao tác DEV Sandbox Sprint 5 bị khóa khi ENV_MODE != development (SEC-06).",
        )


def _read_json_safe(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _list_handover_docs() -> list[dict[str, Any]]:
    if not HANDOVER_DIR.exists():
        return []
    docs: list[dict[str, Any]] = []
    for f in sorted(HANDOVER_DIR.glob("*.md")):
        title = f.name
        try:
            first_line = f.read_text(encoding="utf-8").splitlines()[0].strip()
            if first_line.startswith("#"):
                title = first_line.lstrip("#").strip()
        except (OSError, IndexError):
            pass
        docs.append(
            {
                "filename": f.name,
                "path": f"docs/handover/{f.name}",
                "title": title,
                "size_bytes": f.stat().st_size,
            }
        )
    return docs


def _flatten_sec05_segments(sec05_data: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    proxy_groups = sec05_data.get("proxy_groups") or {}
    for group_key, group_val in proxy_groups.items():
        if not isinstance(group_val, dict):
            continue
        dim_label = str(group_val.get("dimension") or group_key)
        for seg in group_val.get("segments") or []:
            flags: list[str] = []
            if seg.get("small_sample_flag"):
                flags.append("SMALL_SAMPLE (<40 POS)")
            if seg.get("low_coverage_flag"):
                flags.append("LOW_COVERAGE (<90%)")
            rows.append(
                {
                    "group": group_key,
                    "dimension": dim_label,
                    "segment": seg.get("segment", ""),
                    "count": seg.get("count", 0),
                    "share_pct": f"{seg.get('share_pct', 0.0)}%",
                    "feature_missingness_pct": f"{seg.get('feature_missingness_pct', 0.0)}%",
                    "score_coverage_pct": f"{seg.get('score_coverage_pct', 0.0)}%",
                    "positive_yield_pct": (
                        f"{seg['positive_yield_pct']}%"
                        if seg.get("positive_yield_pct") is not None
                        else "N/A"
                    ),
                    "review_flags": ", ".join(flags) if flags else "OK",
                }
            )
    return rows


def _query_sprint5_db_state(db_path: Path) -> dict[str, Any]:
    state: dict[str, Any] = {
        "db_exists": db_path.exists(),
        "blocked_accounts_count": 0,
        "deletion_withdrawal_logs_count": 0,
        "recovery_audit_logs_count": 0,
        "recovery_audit_logs": [],
        "backup_files_count": 0,
    }
    if BACKUPS_DIR.exists():
        state["backup_files_count"] = len(list(BACKUPS_DIR.glob("*.db")))
    if not db_path.exists():
        return state

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            ensure_operational_tables(conn)
            ensure_ops_recovery_tables(conn)
        state["blocked_accounts_count"] = int(
            conn.execute("SELECT COUNT(*) FROM blocked_accounts").fetchone()[0]
        )
        state["deletion_withdrawal_logs_count"] = int(
            conn.execute("SELECT COUNT(*) FROM deletion_withdrawal_logs").fetchone()[0]
        )
        state["recovery_audit_logs_count"] = int(
            conn.execute("SELECT COUNT(*) FROM recovery_audit_logs").fetchone()[0]
        )
        rec_rows = conn.execute(
            """
            SELECT drill_id, status, rto_elapsed_seconds, rpo_hours_estimate,
                   replayed_blocks, replayed_deletions, api_locked_during_restore,
                   triggered_by, executed_at
            FROM recovery_audit_logs
            ORDER BY id DESC LIMIT 10
            """
        ).fetchall()
        state["recovery_audit_logs"] = [dict(r) for r in rec_rows]
    return state


def _run_subprocess(cmd: list[str], timeout_sec: int = 180) -> dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            env=env,
        )
        out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        return {
            "returncode": proc.returncode,
            "passed": proc.returncode == 0,
            "output": out.strip()[-18000:],
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "returncode": 124,
            "passed": False,
            "output": f"Timeout sau {timeout_sec}s: {exc}",
        }
    except OSError as exc:
        return {
            "returncode": 127,
            "passed": False,
            "output": f"Lỗi thực thi lệnh: {exc}",
        }



@router.get("/api/v1/sprint5/overview")
def get_sprint5_overview(
    auth: AuthContext | None = Depends(
        require_roles(
            {"DATA_STEWARD", "SUPERVISOR", "MODEL_REVIEWER", "ADMINISTRATOR"},
            enforce_flag_fn=is_rbac_enforced_on_v1,
        )
    ),
) -> dict[str, Any]:
    """Tổng hợp trạng thái trực tiếp Sprint 5 (PLPT-75..78) phục vụ giao diện trình duyệt."""
    db_path = get_db_path()
    db_state = _query_sprint5_db_state(db_path)
    dossier = _read_json_safe(DOSSIER_PATH)
    inc_report = _read_json_safe(INCIDENT_DRILL_PATH)

    g3_tech = dossier.get("gate_g3_technical_evidence") or {}
    g4_ops = dossier.get("gate_g4_ops_and_exit_evidence") or {}
    sec05 = dossier.get("sec_05_exclusionary_proxy_review") or {}
    prop_deps = dossier.get("proprietary_dependencies_and_exit_alternatives") or {}
    del05_ctrl = dossier.get("del_05_workload_pricing_and_overage_controls") or {}
    annex_c = dossier.get("annex_c_retention_approval") or {}
    unresolved = dossier.get("unresolved_outcome_maturity") or {}
    pilot_cls = dossier.get("pilot_evidence_classification") or {}
    annex_f = dossier.get("annex_f_deployment_decision") or {}
    sec04 = dossier.get("sec_04_providers_and_subprocessors") or {}

    caller_role = auth.role if auth else "ADMINISTRATOR"
    can_export_audit = caller_role in {"ADMINISTRATOR", "MODEL_REVIEWER"}
    can_run_admin_ops = caller_role == "ADMINISTRATOR"

    return {
        "env_mode": get_env_mode(),
        "dev_sandbox_enabled": _is_dev_sandbox_enabled(),
        "caller_role": caller_role,
        "can_export_audit_logs": can_export_audit,
        "can_run_admin_ops": can_run_admin_ops,
        "plpt75_recovery": {
            "sla_targets": OPS07_SLA_TARGETS,
            "annex_c_retention_policy": ANNEX_C_RETENTION_POLICY,
            "annex_c_retention_approval": annex_c,
            "backup_files_count": db_state["backup_files_count"],
            "blocked_accounts_count": db_state["blocked_accounts_count"],
            "deletion_withdrawal_logs_count": db_state["deletion_withdrawal_logs_count"],
            "recovery_audit_logs_count": db_state["recovery_audit_logs_count"],
            "recovery_audit_logs": db_state["recovery_audit_logs"],
            "latest_drill_summary": g4_ops.get("latest_recovery_drill"),
        },
        "plpt76_incident_audit": {
            "incident_drill_report": inc_report,
            "sec_04_providers_and_subprocessors": sec04,
            "can_export_audit_logs": can_export_audit,
            "audit_logs_redacted_for_role": not can_export_audit,
        },
        "plpt77_handover_exit": {
            "handover_files": _list_handover_docs(),
            "portable_exit_verified": g4_ops.get("neutral_reader_verified"),
            "portable_exit_summary": g4_ops.get("portable_exit_verification") or {},
            "proprietary_dependencies": prop_deps,
            "del_05_workload_pricing": del05_ctrl,
        },
        "plpt78_dossier_sec05": {
            "dossier_version": dossier.get("dossier_version", "N/A"),
            "generated_at": dossier.get("generated_at", "N/A"),
            "data_origin": dossier.get("data_origin", "SYNTHETIC"),
            "control_fixtures_passed": g3_tech.get("control_fixtures_passed", 0),
            "control_fixtures_total": g3_tech.get("control_fixtures_total", 40),
            "control_fixtures_status": g3_tech.get("control_fixtures_status", "UNKNOWN"),
            "active_serving_mode": (g3_tech.get("batch_scoring_sla") or {}).get(
                "active_serving_mode", "RULES_BASELINE"
            ),
            "auto_retrain_enabled": (g3_tech.get("batch_scoring_sla") or {}).get(
                "auto_retrain_enabled", False
            ),
            "pilot_evidence_classification": pilot_cls,
            "unresolved_outcome_maturity": unresolved,
            "annex_f_deployment_decision": annex_f,
            "sec_05_summary": {
                "total_records": sec05.get("total_records", 0),
                "overall_score_coverage_pct": sec05.get("overall_score_coverage_pct", 0.0),
                "overall_positive_yield_pct": sec05.get("overall_positive_yield_pct", 0.0),
                "no_unsupported_fairness_claim": sec05.get("no_unsupported_fairness_claim", True),
                "proxy_group_count": len(sec05.get("proxy_groups") or {}),
                "retained_features_count": (sec05.get("feature_justification_table") or {}).get(
                    "retained_count", 0
                ),
                "excluded_features_count": (sec05.get("feature_justification_table") or {}).get(
                    "excluded_count", 0
                ),
            },
            "sec_05_segments_table": _flatten_sec05_segments(sec05),
        },
    }


@router.post("/api/v1/dev-sandbox/run-sprint5-check")
def dev_run_sprint5_check(
    payload: dict[str, Any] = Body(...),
    auth: AuthContext | None = Depends(
        require_roles(
            {"MODEL_REVIEWER", "ADMINISTRATOR"},
            enforce_flag_fn=is_rbac_enforced_on_v1,
        )
    ),
) -> dict[str, Any]:
    """DEV ONLY: Chạy kiểm thử Sprint 5 (PLPT-75..78), tái sinh Gate G3/G4 dossier hoặc full regression."""
    _assert_dev_sandbox()
    check_id = str(payload.get("check_id") or "").strip()
    if check_id not in ALLOWED_SPRINT5_CHECKS:
        raise HTTPException(
            status_code=400,
            detail=f"check_id không hợp lệ. Chỉ chấp nhận: {sorted(ALLOWED_SPRINT5_CHECKS.keys())}",
        )

    spec = ALLOWED_SPRINT5_CHECKS[check_id]
    kind = spec["kind"]
    if kind == "pytest":
        res = _run_subprocess([sys.executable, "-m", "pytest", *spec["args"]], timeout_sec=180)
    elif kind == "script":
        res = _run_subprocess([sys.executable, spec["script"]], timeout_sec=120)
    elif kind == "full_regression":
        cf_res = _run_subprocess([sys.executable, spec["script"]], timeout_sec=120)
        py_res = _run_subprocess([sys.executable, "-m", "pytest", "-q", "--tb=short"], timeout_sec=240)
        res = {
            "returncode": 0 if (cf_res["passed"] and py_res["passed"]) else (py_res["returncode"] or cf_res["returncode"]),
            "passed": bool(cf_res["passed"] and py_res["passed"]),
            "output": (
                "=== 1) 40 CONTROL FIXTURES (scripts/audit/run_control_fixtures.py) ===\n"
                + cf_res["output"]
                + "\n\n=== 2) FULL REGRESSION SUITE (pytest -q) ===\n"
                + py_res["output"]
            ),
        }
    else:
        raise HTTPException(status_code=400, detail=f"Loại check không hỗ trợ: {kind}")

    record_security_audit_log(
        get_db_path(),
        event_type="DEV_SPRINT5_CHECK",
        user_id=auth.user_id if auth else "DEV",
        role=auth.role if auth else None,
        endpoint="/api/v1/dev-sandbox/run-sprint5-check",
        status_code=200 if res["passed"] else 500,
        detail=f"check_id={check_id} passed={res['passed']}",
    )
    return {
        "check_id": check_id,
        "label": spec["label"],
        "passed": res["passed"],
        "returncode": res["returncode"],
        "output": res["output"],
    }
