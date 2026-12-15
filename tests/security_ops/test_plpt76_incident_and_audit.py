"""Tests cho PLPT-76 (PLPT-87..90): Diễn tập sự cố 4h (is_drill), xuất audit log UTF-8 + SHA-256 & lọc PII/secret."""

import contextlib
import csv
from datetime import datetime, timedelta, timezone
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

VN_TZ = timezone(timedelta(hours=7))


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


def test_sec01_ops03_full_rbac_matrix_four_resources_and_large_cohort_pagination(tmp_path: Path, monkeypatch):
    """
    SEC 01 & OPS 03: Kiểm chứng ma trận 401 (Direct URL + phiên cũ/thu hồi) và 403 trên đủ 4 nhóm tài nguyên:
      (a) Explanations (`contributing_factors` bị ẩn với vai trò không có `explanations:read` như DATA_STEWARD)
      (b) Exports (`/api/v1/admin/audit-logs/export` & `/api/v1/ops/portable-exit`)
      (c) Training dataset (`/api/v1/training/dataset/metadata`)
      (d) Audit logs (`/api/v1/sprint4/overview` preview) + `POST /api/v1/monitoring/context-notes`
          + Phân trang `page=2` trên cohort lớn (60 hồ sơ).
    """
    db_path = tmp_path / "rbac_matrix.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    cohort_rows = [
        make_cf_row(
            enquiry_id=f"PG-{i:03d}",
            account_key=f"ACCT-PG-{i:03d}",
            spec_completeness="Full",
            product_family="Motor_DongCo",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        )
        for i in range(60)
    ]
    create_clean_db(db_path, cohort_rows)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    monkeypatch.setenv("RBAC_ENFORCE_V1", "true")
    monkeypatch.setenv("RBAC_ENFORCE_LEGACY", "true")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)

    # Tạo và thu hồi ngay 1 phiên (stale/revoked session) trước khi mở 5 phiên song song (trần OPS 03 = 5)
    revoked_tok = client.post("/auth/login", json={"user_id": "u_stale", "role": "ADMINISTRATOR"}).json()["token"]
    assert client.post("/auth/logout", headers={"Authorization": f"Bearer {revoked_tok}"}).status_code == 200

    tokens = {
        role: client.post("/auth/login", json={"user_id": f"u_{role.lower()}", "role": role}).json()["token"]
        for role in ("SALES_READER", "SUPERVISOR", "DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR")
    }

    # --- 1. Ma trận 401: Direct URL, ?role= bypass, X-Session-Expired, và token đã thu hồi ---
    protected_requests = [
        ("GET", "/api/v1/workspace/queue", None),
        ("GET", "/api/v1/admin/audit-logs/export", None),
        ("POST", "/api/v1/ops/portable-exit", {"export_dir": str(tmp_path / "exit_unauth")}),
        ("GET", "/api/v1/training/dataset/metadata", None),
        ("GET", "/api/v1/sprint4/overview", None),
        ("POST", "/api/v1/monitoring/context-notes", {"note_type": "SEASONALITY", "summary": "Test"}),
    ]
    for method, path, body in protected_requests:
        if method == "GET":
            assert client.get(path).status_code == 401, f"Direct URL must be 401: {path}"
            assert client.get(f"{path}?role=ADMINISTRATOR").status_code == 401
            assert client.get(path, headers={"Authorization": f"Bearer {revoked_tok}"}).status_code == 401
            assert (
                client.get(
                    path,
                    headers={"Authorization": f"Bearer {tokens['ADMINISTRATOR']}", "X-Session-Expired": "true"},
                ).status_code
                == 401
            )
        else:
            assert client.post(path, json=body).status_code == 401, f"Direct URL must be 401: {path}"
            assert client.post(f"{path}?role=ADMINISTRATOR", json=body).status_code == 401
            assert client.post(path, headers={"Authorization": f"Bearer {revoked_tok}"}, json=body).status_code == 401
            assert (
                client.post(
                    path,
                    headers={"Authorization": f"Bearer {tokens['ADMINISTRATOR']}", "X-Session-Expired": "true"},
                    json=body,
                ).status_code
                == 401
            )

    # --- (a) Explanations: DATA_STEWARD bị ẩn contributing_factors & reasons; SALES/SUPERVISOR/MODEL_REVIEWER/ADMIN được đọc ---
    r_q_ds = client.get(
        "/api/v1/workspace/queue?limit=10",
        headers={"Authorization": f"Bearer {tokens['DATA_STEWARD']}"},
    )
    assert r_q_ds.status_code == 200
    ds_payload = r_q_ds.json()
    assert ds_payload["explanations_redacted_for_role"] is True
    assert len(ds_payload["items"]) > 0
    assert all(item["contributing_factors"] == [] and item["reasons"] == [] and item["explanations_redacted"] is True for item in ds_payload["items"])

    # Legacy /api/queue cũng phải ẩn reasons cho DATA_STEWARD
    r_leg_ds = client.get("/api/queue?limit=5", headers={"Authorization": f"Bearer {tokens['DATA_STEWARD']}"})
    assert r_leg_ds.status_code == 200
    assert r_leg_ds.json()["explanations_redacted_for_role"] is True
    assert all(item["reasons"] == [] and item["explanations_redacted"] is True for item in r_leg_ds.json()["items"])

    for role in ("SALES_READER", "SUPERVISOR", "MODEL_REVIEWER", "ADMINISTRATOR"):
        r_q = client.get("/api/v1/workspace/queue?limit=5", headers={"Authorization": f"Bearer {tokens[role]}"})
        assert r_q.status_code == 200
        q_data = r_q.json()
        assert q_data["explanations_redacted_for_role"] is False
        assert len(q_data["items"][0]["contributing_factors"]) >= 1

    # --- (b) Exports: /api/v1/admin/audit-logs/export & /api/v1/ops/portable-exit ---
    for denied in ("SALES_READER", "SUPERVISOR", "DATA_STEWARD"):
        assert (
            client.get(
                "/api/v1/admin/audit-logs/export",
                headers={"Authorization": f"Bearer {tokens[denied]}"},
            ).status_code
            == 403
        )
    for allowed in ("MODEL_REVIEWER", "ADMINISTRATOR"):
        assert (
            client.get(
                "/api/v1/admin/audit-logs/export",
                headers={"Authorization": f"Bearer {tokens[allowed]}"},
            ).status_code
            == 200
        )

    exit_dir = tmp_path / "portable_exit_ok"
    for denied in ("SALES_READER", "SUPERVISOR", "DATA_STEWARD", "MODEL_REVIEWER"):
        assert (
            client.post(
                "/api/v1/ops/portable-exit",
                headers={"Authorization": f"Bearer {tokens[denied]}"},
                json={"export_dir": str(exit_dir)},
            ).status_code
            == 403
        )
    r_exit = client.post(
        "/api/v1/ops/portable-exit",
        headers={"Authorization": f"Bearer {tokens['ADMINISTRATOR']}"},
        json={"export_dir": str(exit_dir)},
    )
    assert r_exit.status_code == 200
    exit_data = r_exit.json()
    assert exit_data["access_permission"] == "ops:exit_export"
    assert exit_data["neutral_reader_verification"]["verified"] is True
    assert "clean_enquiries" in exit_data["tables_exported"]

    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("UPDATE clean_enquiries SET extraction_time = '2020-01-01T00:00:00+07:00'")
    stale_exit_dir = tmp_path / "portable_exit_stale"
    response = client.post(
        "/api/v1/ops/portable-exit",
        headers={"Authorization": f"Bearer {tokens['ADMINISTRATOR']}"},
        json={"export_dir": str(stale_exit_dir)},
    )
    assert response.status_code == 503
    assert not stale_exit_dir.exists()
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("UPDATE clean_enquiries SET extraction_time = ?", (datetime.now(VN_TZ).isoformat(),))

    # --- (c) Training dataset: /api/v1/training/dataset/metadata ---
    for denied in ("SALES_READER", "SUPERVISOR"):
        assert (
            client.get(
                "/api/v1/training/dataset/metadata",
                headers={"Authorization": f"Bearer {tokens[denied]}"},
            ).status_code
            == 403
        )
    for allowed in ("DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR"):
        r_tr = client.get(
            "/api/v1/training/dataset/metadata",
            headers={"Authorization": f"Bearer {tokens[allowed]}"},
        )
        assert r_tr.status_code == 200
        assert r_tr.json()["access_permission"] == "training_data:read"
        assert r_tr.json()["clean_enquiries_count"] == 60

    # --- (d) Audit logs preview + POST /api/v1/monitoring/context-notes + Phân trang page=2 trên cohort lớn ---
    assert (
        client.get("/api/v1/sprint4/overview", headers={"Authorization": f"Bearer {tokens['SALES_READER']}"}).status_code
        == 403
    )
    for redacted_role in ("SUPERVISOR", "DATA_STEWARD"):
        r_ov = client.get("/api/v1/sprint4/overview", headers={"Authorization": f"Bearer {tokens[redacted_role]}"})
        assert r_ov.status_code == 200
        assert r_ov.json()["audit_logs_redacted_for_role"] is True
        assert r_ov.json()["security"]["security_audit_logs_preview"] == []
    for audit_role in ("MODEL_REVIEWER", "ADMINISTRATOR"):
        r_ov = client.get("/api/v1/sprint4/overview", headers={"Authorization": f"Bearer {tokens[audit_role]}"})
        assert r_ov.status_code == 200
        assert r_ov.json()["audit_logs_redacted_for_role"] is False
        assert len(r_ov.json()["security"]["security_audit_logs_preview"]) > 0

    note_body = {
        "note_type": "CHANNEL_CHANGE",
        "summary": "Ghi nhận điều chỉnh nguồn tiếp nhận đối tác",
        "channel": "Referral",
        "seasonality_tag": "Q4_B2B_RENEWAL",
    }
    for denied in ("SALES_READER", "SUPERVISOR"):
        assert (
            client.post(
                "/api/v1/monitoring/context-notes",
                headers={"Authorization": f"Bearer {tokens[denied]}"},
                json=note_body,
            ).status_code
            == 403
        )
    for allowed in ("DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR"):
        r_note = client.post(
            "/api/v1/monitoring/context-notes",
            headers={"Authorization": f"Bearer {tokens[allowed]}"},
            json=note_body,
        )
        assert r_note.status_code == 200
        assert r_note.json()["auto_retrain_enabled"] is False

    # Phân trang page=1 & page=2 trên cohort lớn 60 hồ sơ với include_overflow=true&limit=20
    r_p1 = client.get(
        "/api/v1/workspace/queue?view=active&include_overflow=true&page=1&limit=20",
        headers={"Authorization": f"Bearer {tokens['SALES_READER']}"},
    )
    r_p2 = client.get(
        "/api/v1/workspace/queue?view=active&include_overflow=true&page=2&limit=20",
        headers={"Authorization": f"Bearer {tokens['SALES_READER']}"},
    )
    assert r_p1.status_code == 200 and r_p2.status_code == 200
    p1, p2 = r_p1.json(), r_p2.json()
    assert p1["total"] == 60 and p2["total"] == 60
    assert p1["total_pages"] == 3 and p2["total_pages"] == 3
    assert p2["pagination"] == {"page": 2, "limit": 20, "total": 60, "total_pages": 3}
    assert len(p1["items"]) == 20 and len(p2["items"]) == 20
    ids_p1 = {item["enquiry_id"] for item in p1["items"]}
    ids_p2 = {item["enquiry_id"] for item in p2["items"]}
    assert ids_p1.isdisjoint(ids_p2)
