import hashlib
import json
import sqlite3
from pathlib import Path

from src.models.shadow_runner import log_batch_run
from src.security.auth import record_security_audit_log
from src.security.incident_hold import export_audit_logs
from tests.security_ops.test_plpt62_security_rbac import _headers, _login, security_client


def test_plpt88_audit_export_is_role_restricted_and_digest_protected(security_client):
    client, db_path = security_client
    for event_type in ("AUTH_DENIED", "AUTH_FORBIDDEN", "LOCAL_EMERGENCY_BLOCK", "STAFF_OVERRIDE"):
        record_security_audit_log(
            db_path,
            event_type=event_type,
            endpoint="/test",
            status_code=403 if event_type == "AUTH_FORBIDDEN" else None,
        )
    record_security_audit_log(
        db_path,
        event_type="MODEL_FALLBACK_SWITCH",
        endpoint="/shadow/fallback",
    )
    log_batch_run(
        db_path,
        batch_id="plpt88-failed-batch",
        status="FAILED",
        error_message="drill test failure",
    )

    assert client.get("/api/v1/admin/audit-logs/export").status_code == 401
    sales = _login(client, "plpt88_sales", "SALES_READER")
    assert client.get(
        "/api/v1/admin/audit-logs/export",
        headers=_headers(sales),
    ).status_code == 403

    reviewer = _login(client, "plpt88_reviewer", "MODEL_REVIEWER")
    response = client.get(
        "/api/v1/admin/audit-logs/export?format=csv",
        headers=_headers(reviewer),
    )
    assert response.status_code == 200
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert response.headers["X-Export-SHA256"] == hashlib.sha256(response.content).hexdigest()
    for event_type in (
        "AUTH_DENIED",
        "AUTH_FORBIDDEN",
        "LOCAL_EMERGENCY_BLOCK",
        "STAFF_OVERRIDE",
        "MODEL_FALLBACK_SWITCH",
        "BATCH_FAILURE",
    ):
        assert event_type.encode("utf-8") in response.content

    data, manifest = export_audit_logs(db_path, "json")
    assert manifest["export_sha256"] == hashlib.sha256(data).hexdigest()
    assert manifest["chain_verification"]["verified"] is True
    with sqlite3.connect(str(db_path)) as conn:
        try:
            conn.execute("UPDATE security_audit_logs SET detail = 'tampered' WHERE id = 1")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("Audit log update unexpectedly succeeded")
    admin = _login(client, "plpt88_admin", "ADMINISTRATOR")
    json_response = client.get(
        "/api/v1/admin/audit-logs/export?format=json",
        headers=_headers(admin),
    )
    assert json_response.status_code == 200
    assert json_response.headers["X-Export-SHA256"] == hashlib.sha256(json_response.content).hexdigest()
    body = json.loads(json_response.content)
    assert body["manifest"]["row_count"] >= 4
    assert body["manifest"]["payload_sha256"] == json_response.headers["X-Audit-Payload-SHA256"]
    assert any(
        row["event_type"] == "AUTH_DENIED"
        and row["endpoint"] == "/api/v1/admin/audit-logs/export"
        and row["status_code"] == 401
        for row in body["rows"]
    )
    assert any(
        row["event_type"] == "AUTH_FORBIDDEN"
        and row["endpoint"] == "/api/v1/admin/audit-logs/export"
        and row["status_code"] == 403
        for row in body["rows"]
    )


def test_plpt88_existing_audit_rows_are_migrated_into_hash_chain(tmp_path: Path):
    db_path = tmp_path / "legacy-audit.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE security_audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                user_id TEXT,
                role TEXT,
                endpoint TEXT,
                status_code INTEGER,
                detail TEXT,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT INTO security_audit_logs (
                event_type, user_id, role, endpoint, status_code, detail, created_at
            ) VALUES ('AUTH_DENIED', NULL, NULL, '/legacy', 401, 'legacy event', '2026-12-06T10:00:00+07:00')
            """
        )

    _, manifest = export_audit_logs(db_path, "json")
    assert manifest["chain_verification"]["verified"] is True
    with sqlite3.connect(str(db_path)) as conn:
        try:
            conn.execute("DELETE FROM security_audit_logs WHERE id = 1")
        except sqlite3.IntegrityError:
            pass
        else:
            raise AssertionError("Audit log delete unexpectedly succeeded")
