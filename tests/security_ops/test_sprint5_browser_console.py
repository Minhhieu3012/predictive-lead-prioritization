"""Tests cho Sprint 5 Browser Console (PLPT-75..PLPT-78): UI assets, Overview RBAC & DEV Sandbox guards."""

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import app
from src.security.auth import DEFAULT_SESSION_STORE


def _login_headers(client: TestClient, role: str, user_id: str | None = None) -> dict[str, str]:
    DEFAULT_SESSION_STORE._sessions.clear()
    res = client.post(
        "/api/v1/auth/login",
        json={"user_id": user_id or f"u_{role.lower()}", "role": role},
    )
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['token']}"}


def test_sprint5_console_static_assets_and_html():
    client = TestClient(app)
    html = client.get("/").text
    assert 'id="tab-btn-sprint5"' in html
    assert 'id="sprint5-panel"' in html
    assert './sprint5.js' in html
    assert 'id="btn-s5-run-recovery-drill"' in html
    assert 'id="btn-s5-run-incident-drill"' in html
    assert 'id="btn-s5-run-portable-exit"' in html
    assert 'id="s5-sec05-table-body"' in html

    js_res = client.get("/sprint5.js")
    assert js_res.status_code == 200
    assert "loadSprint5Console" in js_res.text
    assert "/api/v1/sprint5/overview" in js_res.text

    # Xác nhận form đăng nhập không tự fallback user_id rỗng -> chặn HTTP 400
    app_js = client.get("/app.js").text
    assert 'value.trim() || "sales_01"' not in app_js
    assert "Vui lòng nhập Mã người dùng trước khi đăng nhập." in app_js
    assert client.post("/api/v1/auth/login", json={"user_id": "   ", "role": "ADMINISTRATOR"}).status_code == 400


def test_sprint5_overview_rbac_and_payload_completeness():
    client = TestClient(app)
    assert client.get("/api/v1/sprint5/overview").status_code == 401
    assert client.get("/api/v1/sprint5/overview", headers=_login_headers(client, "SALES_READER")).status_code == 403

    res_admin = client.get("/api/v1/sprint5/overview", headers=_login_headers(client, "ADMINISTRATOR"))
    assert res_admin.status_code == 200, res_admin.text
    body = res_admin.json()

    assert body["plpt75_recovery"]["sla_targets"]["availability_target_pct"] == 99.5
    assert body["plpt76_incident_audit"]["can_export_audit_logs"] is True
    assert body["plpt76_incident_audit"]["incident_drill_report"].get("is_drill") is True
    assert len(body["plpt77_handover_exit"]["handover_files"]) >= 5
    assert body["plpt77_handover_exit"]["portable_exit_verified"] is True
    assert body["plpt77_handover_exit"]["proprietary_dependencies"]["proprietary_core_dependencies_count"] == 0
    assert body["plpt78_dossier_sec05"]["control_fixtures_passed"] == 40
    assert body["plpt78_dossier_sec05"]["active_serving_mode"] == "RULES_BASELINE"
    assert body["plpt78_dossier_sec05"]["auto_retrain_enabled"] is False
    assert body["plpt78_dossier_sec05"]["sec_05_summary"]["proxy_group_count"] == 6
    assert len(body["plpt78_dossier_sec05"]["sec_05_segments_table"]) >= 10

    # DATA_STEWARD không được lộ cờ export audit log
    res_steward = client.get("/api/v1/sprint5/overview", headers=_login_headers(client, "DATA_STEWARD"))
    assert res_steward.status_code == 200
    assert res_steward.json()["plpt76_incident_audit"]["audit_logs_redacted_for_role"] is True


def test_sprint5_dev_sandbox_guards(monkeypatch):
    client = TestClient(app)

    # Không token -> 401
    assert client.post("/api/v1/dev-sandbox/run-sprint5-check", json={"check_id": "plpt75_backup_replay"}).status_code == 401

    # SALES_READER / SUPERVISOR / DATA_STEWARD -> 403
    for blocked_role in ("SALES_READER", "SUPERVISOR", "DATA_STEWARD"):
        r = client.post(
            "/api/v1/dev-sandbox/run-sprint5-check",
            json={"check_id": "plpt75_backup_replay"},
            headers=_login_headers(client, blocked_role),
        )
        assert r.status_code == 403

    # check_id không hợp lệ -> 400 trong development
    monkeypatch.setenv("ENV_MODE", "development")
    monkeypatch.setenv("SESSION_SECRET_KEY", "a-very-strong-production-secret-key-for-test-1234567890")
    admin_hdr = _login_headers(client, "ADMINISTRATOR")
    r_bad = client.post(
        "/api/v1/dev-sandbox/run-sprint5-check",
        json={"check_id": "rm_rf_invalid"},
        headers=admin_hdr,
    )
    assert r_bad.status_code == 400

    # Khóa cứng khi ENV_MODE=production -> 403
    monkeypatch.setenv("ENV_MODE", "production")
    r_prod = client.post(
        "/api/v1/dev-sandbox/run-sprint5-check",
        json={"check_id": "plpt75_backup_replay"},
        headers=admin_hdr,
    )
    assert r_prod.status_code == 403
