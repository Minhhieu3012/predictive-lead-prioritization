"""Tests cho PLPT-76 (PLPT-87..90): Diễn tập sự cố 4h (is_drill), xuất audit log UTF-8 + SHA-256 & lọc PII/secret."""

import contextlib
import csv
import hashlib
import io
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

from src.api.main import app
from src.security.auth import DEFAULT_SESSION_STORE, record_security_audit_log
from src.security.incident_hold import get_active_incident_hold, run_4h_incident_drill
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row


def test_plpt76_4h_incident_drill_separation_and_reports(tmp_path: Path):
    db_path = tmp_path / "drill76.db"
    create_clean_db(db_path, [make_cf_row(enquiry_id="INC-1", account_key="ACCT-INC-1")])
    out_dir = tmp_path / "drill_out"

    res = run_4h_incident_drill(db_path, out_dir, triggered_by="admin_76", auto_release=True)
    assert res["is_drill"] is True
    assert res["within_4h_sla"] is True
    assert res["hold_code"] == "HOLD_STALE_DATA"
    assert Path(res["json_report_path"]).exists()
    assert Path(res["md_report_path"]).exists()

    # Sau khi auto_release=True, không còn hold ACTIVE nào
    assert get_active_incident_hold(db_path) is None

    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        row = conn.execute(
            "SELECT is_drill, within_4h_sla, status FROM incident_holds WHERE incident_id = ?",
            (res["incident_id"],),
        ).fetchone()
        assert row == (1, 1, "RESOLVED")


def test_plpt76_audit_log_export_rbac_sha256_and_pii_redaction(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "audit76.db"
    create_clean_db(db_path, [make_cf_row(enquiry_id="AUD-1", account_key="ACCT-AUD-1")])
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    # Tạo sẵn sự kiện có PII giả định để kiểm chứng bộ lọc sạch PII/secret
    record_security_audit_log(
        db_path,
        event_type="SENSITIVE_PROBE",
        user_id="tester",
        role="SALES_READER",
        endpoint="/api/v1/workspace/queue",
        status_code=403,
        detail="contact=0901234567 email=user@example.com Authorization=Bearer sn1.abc.def123",
    )

    client = TestClient(app)
    # 401 unauthenticated & bypass checks (?role= và X-User-Role thô)
    assert client.get("/api/v1/admin/audit-logs/export").status_code == 401
    assert client.get("/api/v1/admin/audit-logs/export?role=ADMINISTRATOR").status_code == 401
    assert (
        client.get(
            "/api/v1/admin/audit-logs/export",
            headers={"X-User-Role": "ADMINISTRATOR"},
        ).status_code
        == 401
    )

    sales_tok = client.post("/auth/login", json={"user_id": "sales_76", "role": "SALES_READER"}).json()["token"]
    rev_tok = client.post("/auth/login", json={"user_id": "rev_76", "role": "MODEL_REVIEWER"}).json()["token"]
    admin_tok = client.post("/auth/login", json={"user_id": "admin_76", "role": "ADMINISTRATOR"}).json()["token"]

    # 403 forbidden cho SALES_READER
    assert client.get("/api/v1/admin/audit-logs/export", headers={"Authorization": f"Bearer {sales_tok}"}).status_code == 403

    # Tạo thêm block event
    client.post(
        "/api/v1/workspace/block",
        headers={"Authorization": f"Bearer {admin_tok}"},
        json={"enquiry_id": "AUD-1", "reason": "Block audit test"},
    )

    # MODEL_REVIEWER xuất JSON
    r_json = client.get("/api/v1/admin/audit-logs/export?format=json", headers={"Authorization": f"Bearer {rev_tok}"})
    assert r_json.status_code == 200
    payload = r_json.json()
    assert payload["total_events"] >= 3
    canonical = json.dumps(payload["events"], sort_keys=True, ensure_ascii=False).encode("utf-8")
    assert payload["sha256_digest"] == hashlib.sha256(canonical).hexdigest()
    assert r_json.headers["X-Content-SHA256"] == payload["sha256_digest"]

    serialized = json.dumps(payload["events"], ensure_ascii=False)
    assert "0901234567" not in serialized
    assert "user@example.com" not in serialized
    assert "sn1.abc.def123" not in serialized
    assert "[REDACTED_PHONE]" in serialized
    assert "[REDACTED_EMAIL]" in serialized

    # ADMINISTRATOR xuất UTF-8 CSV
    r_csv = client.get("/api/v1/admin/audit-logs/export?format=csv", headers={"Authorization": f"Bearer {admin_tok}"})
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    assert r_csv.headers["X-Content-SHA256"] == hashlib.sha256(r_csv.text.encode("utf-8")).hexdigest()
    rows = list(csv.DictReader(io.StringIO(r_csv.text)))
    event_types = {row["event_type"] for row in rows}
    assert "RBAC_FORBIDDEN_403" in event_types
    assert "EMERGENCY_BLOCK" in event_types
