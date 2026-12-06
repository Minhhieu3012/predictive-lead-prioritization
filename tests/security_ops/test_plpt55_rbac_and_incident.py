"""Tests cho PLPT-55 / SEC-01 / SEC-08: Ma trận RBAC 5 vai trò, giới hạn 5 phiên & khóa sự cố 4 giờ."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import HTTPException
import pytest

from src.security.auth import (
    DEFAULT_PLACEHOLDER_SECRET,
    MAX_CONCURRENT_SESSIONS,
    SessionStore,
    get_env_mode,
    get_session_secret_key,
    get_session_ttl_minutes,
    resolve_auth_context,
)
from src.security.incident_hold import (
    HOLD_STALE_DATA,
    activate_emergency_hold,
    commit_local_emergency_block,
    get_active_incident_hold,
    record_purchaser_notification,
    release_emergency_hold,
)
from src.security.rbac import ROLE_PERMISSIONS, VALID_ROLES, has_permission

VN_TZ = timezone(timedelta(hours=7))


def test_plpt55_five_role_rbac_matrix_and_session_limits():
    assert VALID_ROLES == {
        "SALES_READER",
        "SUPERVISOR",
        "DATA_STEWARD",
        "MODEL_REVIEWER",
        "ADMINISTRATOR",
    }
    assert set(ROLE_PERMISSIONS.keys()) == VALID_ROLES

    # Kiểm tra ranh giới quyền hạn chính giữa 5 vai trò
    assert has_permission("SALES_READER", "workspace:override") is True
    assert has_permission("SALES_READER", "workspace:block") is False
    assert has_permission("SUPERVISOR", "workspace:block") is True
    assert has_permission("DATA_STEWARD", "quarantine:resolve") is True
    assert has_permission("DATA_STEWARD", "workspace:override") is False
    assert has_permission("DATA_STEWARD", "explanations:read") is False
    assert has_permission("DATA_STEWARD", "training_data:read") is True
    assert has_permission("MODEL_REVIEWER", "model:fallback") is True
    assert has_permission("MODEL_REVIEWER", "training_data:read") is True
    assert has_permission("ADMINISTRATOR", "ops:backup") is True
    assert has_permission("ADMINISTRATOR", "training_data:read") is True
    assert has_permission("SALES_READER", "training_data:read") is False
    assert has_permission("SUPERVISOR", "training_data:read") is False

    # Giới hạn tối đa 5 phiên đăng nhập đồng thời (RFP Part 2)
    store = SessionStore(max_concurrent_sessions=MAX_CONCURRENT_SESSIONS)
    base_now = datetime(2026, 11, 22, 9, 0, tzinfo=VN_TZ)
    sessions = [store.create_session(f"sales_{i}", "SALES_READER", now=base_now) for i in range(5)]
    assert store.active_session_count(now=base_now) == 5

    with pytest.raises(HTTPException) as exc_429:
        store.create_session("sales_6", "SALES_READER", now=base_now)
    assert exc_429.value.status_code == 429

    # Phiên hợp lệ -> OK; quá hạn TTL -> 401; thu hồi -> 401
    ctx = resolve_auth_context(
        authorization=f"Bearer {sessions[0].session_id}",
        session_store=store,
        now=base_now + timedelta(hours=1),
    )
    assert ctx is not None and ctx.user_id == "sales_0" and ctx.role == "SALES_READER"

    with pytest.raises(HTTPException) as exc_expired:
        resolve_auth_context(
            authorization=f"Bearer {sessions[0].session_id}",
            session_store=store,
            now=base_now + timedelta(hours=9),
        )
    assert exc_expired.value.status_code == 401

    assert store.revoke_session(sessions[0].session_id) is True
    with pytest.raises(HTTPException) as exc_revoked:
        store.validate_session(sessions[0].session_id, now=base_now)
    assert exc_revoked.value.status_code == 401


def test_sec08_four_hour_incident_hold_and_local_block(tmp_path: Path):
    db_path = tmp_path / "incident.db"
    t0 = datetime(2026, 11, 22, 10, 0, tzinfo=VN_TZ)

    hold = activate_emergency_hold(
        db_path,
        reason="Nghi ngo ro ri PII trong file CSV",
        triggered_by="admin_01",
        severity="CRITICAL",
        now=t0,
    )
    assert hold["hold_code"] == HOLD_STALE_DATA
    assert get_active_incident_hold(db_path) is not None

    notif = record_purchaser_notification(
        db_path,
        hold["incident_id"],
        notified_by="admin_01",
        now=t0 + timedelta(hours=3, minutes=30),
    )
    assert notif["within_4h_sla"] is True

    released = release_emergency_hold(
        db_path,
        hold["incident_id"],
        released_by="admin_01",
        resolution_note="Da va loi va chay lai 40 control fixtures",
        now=t0 + timedelta(hours=5),
    )
    assert released["status"] == "RESOLVED"
    assert get_active_incident_hold(db_path) is None

    blk = commit_local_emergency_block(
        db_path,
        enquiry_id="SN-BLK-1",
        reason="Khach yeu cau ngung lien he",
        created_by="sup_01",
    )
    assert blk["blocked"] is True


def test_plpt55_env_separation_and_secret_management(monkeypatch):
    monkeypatch.setenv("ENV_MODE", "evaluation")
    monkeypatch.setenv("SESSION_TTL_MINUTES", "120")
    monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)
    assert get_env_mode() == "evaluation"
    assert get_session_ttl_minutes() == 120
    assert get_session_secret_key() == DEFAULT_PLACEHOLDER_SECRET

    # Ở production, bắt buộc có SESSION_SECRET_KEY thật >= 32 ký tự và không được dùng placeholder
    monkeypatch.setenv("ENV_MODE", "production")
    monkeypatch.setenv("SESSION_SECRET_KEY", DEFAULT_PLACEHOLDER_SECRET)
    with pytest.raises(RuntimeError):
        get_session_secret_key()

    monkeypatch.setenv("SESSION_SECRET_KEY", "x" * 40)
    assert len(get_session_secret_key()) == 40



def test_plpt62_http_auth_rbac_directory_and_incident_hold(tmp_path: Path, monkeypatch):
    from datetime import datetime
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE
    from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

    db_path = tmp_path / "plpt62.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    rows = [
        make_cf_row(enquiry_id="E-A1", account_key="ACCT-A", t0_time=now_iso, extraction_time=now_iso, feature_event_time=now_iso, feature_available_at=now_iso),
        make_cf_row(enquiry_id="E-B1", account_key="ACCT-B", t0_time=now_iso, extraction_time=now_iso, feature_event_time=now_iso, feature_available_at=now_iso),
    ]
    create_clean_db(db_path, rows)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)

    # Chặn Direct URL / X-User-Role thô -> 401
    assert client.get("/api/v1/workspace/queue").status_code == 401
    assert client.get("/api/v1/workspace/queue", headers={"X-User-Role": "ADMINISTRATOR"}).status_code == 401

    # Login ADMIN & cấp tài khoản theo team/account
    admin_tok = client.post("/auth/login", json={"user_id": "admin_01", "role": "ADMINISTRATOR"}).json()["token"]
    r_acc = client.post(
        "/admin/accounts",
        json={"user_id": "sales_a", "role": "SALES_READER", "team_id": "TEAM-A", "assigned_accounts": ["ACCT-A"]},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert r_acc.status_code == 200
    sales_tok = client.post("/auth/login", json={"user_id": "sales_a"}).json()["token"]

    # Lọc đúng ACCT-A và chặn IDOR sang E-B1 (403)
    q_sales = client.get("/api/v1/workspace/queue", headers={"Authorization": f"Bearer {sales_tok}"}).json()
    assert q_sales["total"] == 1 and q_sales["items"][0]["account_key"] == "ACCT-A"
    assert client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "E-B1", "decision_type": "ACCEPT_PRIORITY", "contact_permission_verified": True},
        headers={"Authorization": f"Bearer {sales_tok}"},
    ).status_code == 403

    # Phân quyền 403 cho SALES_READER gọi /admin/security-readiness
    assert client.get("/admin/security-readiness", headers={"Authorization": f"Bearer {sales_tok}"}).status_code == 403
    assert client.get("/admin/security-readiness", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200

    # Incident hold khóa hàng đợi & notify 4h SLA
    hold = client.post(
        "/admin/incident-hold",
        json={"action": "activate", "reason": "PLPT-62 test", "severity": "CRITICAL"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()
    assert client.get("/api/v1/workspace/queue", headers={"Authorization": f"Bearer {sales_tok}"}).json()["locked"] is True
    assert client.post(
        "/admin/incident-hold",
        json={"action": "notify", "incident_id": hold["incident_id"]},
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()["within_4h_sla"] is True
    assert client.post(
        "/admin/incident-hold",
        json={"action": "release", "incident_id": hold["incident_id"], "resolution_note": "OK"},
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).json()["status"] == "RESOLVED"

    # Logout ghi revoked_sessions -> dùng lại bị 401
    assert client.post("/auth/logout", headers={"Authorization": f"Bearer {sales_tok}"}).status_code == 200
    assert client.get("/api/v1/workspace/queue", headers={"Authorization": f"Bearer {sales_tok}"}).status_code == 401


def test_sprint4_po_v1_aliases_legal_readiness_and_drift_deferred(tmp_path: Path, monkeypatch):
    import contextlib
    import sqlite3
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE
    from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

    db_path = tmp_path / "po_sync.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    rows = [
        make_cf_row(
            enquiry_id=f"SYNC-{i}",
            account_key=f"ACCT-{i}",
            spec_completeness="" if i < 2 else "Full",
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
    login = client.post("/api/v1/auth/login", json={"user_id": "admin_sync", "role": "ADMINISTRATOR"})
    assert login.status_code == 200
    hdr = {"Authorization": f"Bearer {login.json()['token']}"}

    # 1) /api/v1/admin/security-readiness có đủ metadata pháp lý VN & đào tạo Sales
    sec = client.get("/api/v1/admin/security-readiness", headers=hdr)
    assert sec.status_code == 200
    sec_body = sec.json()
    legal = sec_body["vn_legal_compliance"]
    codes = {item["code"] for item in legal["instruments"]}
    assert {"Luật 91/2025/QH15", "Luật 134/2025/QH15", "Quyết định 33/2026/QĐ-TTg", "Luật 116/2025/QH15"}.issubset(codes)
    assert legal["reviewed_date"]
    assert sec_body["sales_training_status"]["status"] == "PENDING_TRAINING_SIGNOFF"
    assert sec_body["sales_training_status"]["completed_date"] is None
    assert sec_body["sales_training_status"]["signoff_artifact"] == "artifacts/gate_g2/gate_g2_user_training_signoff.md"

    # 2) Alias /api/v1/admin/incident-hold, /api/v1/shadow/*, /api/v1/pilot/*
    assert client.get("/api/v1/admin/incident-hold", headers=hdr).status_code == 200
    assert client.get("/api/v1/shadow/summary", headers=hdr).status_code == 200
    assert client.post("/api/v1/shadow/fallback", headers=hdr, json={"drift_fallback_triggered": True}).status_code == 200
    assert client.get("/api/v1/pilot/telemetry", headers=hdr).status_code == 200

    # 3) /api/v1/monitoring/drift có DEFERRED_UNTIL_60D_MATURITY & ghi drift_investigation_alerts
    drift = client.get("/api/v1/monitoring/drift", headers=hdr)
    assert drift.status_code == 200
    drift_body = drift.json()
    assert drift_body["ranking_drift_status"] == "DEFERRED_UNTIL_60D_MATURITY"
    assert drift_body["auto_retrain_enabled"] is False
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        alert_count = conn.execute("SELECT COUNT(*) FROM drift_investigation_alerts").fetchone()[0]
        assert alert_count >= 1

    # 4) Alias /api/v1/auth/logout hoạt động và thu hồi phiên
    assert client.post("/api/v1/auth/logout", headers=hdr).status_code == 200
    assert client.get("/api/v1/admin/security-readiness", headers=hdr).status_code == 401


def test_idor_quarantine_and_team_id_fail_closed(tmp_path: Path, monkeypatch):
    import csv
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE
    from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

    db_path = tmp_path / "idor_team.db"
    q_dir = tmp_path / "quarantine"
    q_dir.mkdir(parents=True, exist_ok=True)
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()

    # 1) Bảng clean_enquiries CÓ cột team_id (gồm TEAM-A, TEAM-B và rỗng "")
    rows = [
        make_cf_row(
            enquiry_id="E-TEAM-A",
            account_key="ACCT-A1",
            team_id="TEAM-A",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        ),
        make_cf_row(
            enquiry_id="E-TEAM-B",
            account_key="ACCT-B1",
            team_id="TEAM-B",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        ),
        make_cf_row(
            enquiry_id="E-TEAM-EMPTY",
            account_key="ACCT-EMPTY",
            team_id="",
            t0_time=now_iso,
            extraction_time=now_iso,
            feature_event_time=now_iso,
            feature_available_at=now_iso,
        ),
    ]
    create_clean_db(db_path, rows)

    # Tạo quarantine_rows.csv chứa cả TEAM-A, TEAM-B và thiếu team_id
    with (q_dir / "quarantine_rows.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["enquiry_id", "account_key", "team_id", "product_family", "quarantine_reason"],
        )
        writer.writeheader()
        writer.writerow({"enquiry_id": "Q-A1", "account_key": "ACCT-A1", "team_id": "TEAM-A", "product_family": "Bad", "quarantine_reason": "bad"})
        writer.writerow({"enquiry_id": "Q-B1", "account_key": "ACCT-B1", "team_id": "TEAM-B", "product_family": "Bad", "quarantine_reason": "bad"})
        writer.writerow({"enquiry_id": "Q-EMPTY", "account_key": "ACCT-EMPTY", "team_id": "", "product_family": "Bad", "quarantine_reason": "bad"})

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(q_dir))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    admin_tok = client.post("/auth/login", json={"user_id": "admin_idor", "role": "ADMINISTRATOR"}).json()["token"]
    assert client.post(
        "/admin/accounts",
        json={"user_id": "sales_team_a", "role": "SALES_READER", "team_id": "TEAM-A", "assigned_accounts": []},
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).status_code == 200
    sales_tok = client.post("/auth/login", json={"user_id": "sales_team_a"}).json()["token"]
    sales_hdr = {"Authorization": f"Bearer {sales_tok}"}

    # Fail-closed trên active view: chỉ thấy TEAM-A, KHÔNG rò TEAM-B hay team_id rỗng
    q_active = client.get("/api/v1/workspace/queue?view=active", headers=sales_hdr).json()
    assert [x["enquiry_id"] for x in q_active["items"]] == ["E-TEAM-A"]

    # Chặn IDOR trên quarantine view: chỉ thấy Q-A1, KHÔNG rò Q-B1 hay Q-EMPTY
    q_quar = client.get("/api/v1/workspace/queue?view=quarantine", headers=sales_hdr).json()
    assert [x["enquiry_id"] for x in q_quar["items"]] == ["Q-A1"]
    assert q_quar["total"] == 1

    # Fail-closed trên thao tác ghi (review): chặn 403 với E-TEAM-B và E-TEAM-EMPTY
    assert client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "E-TEAM-B", "decision_type": "ACCEPT_PRIORITY", "contact_permission_verified": True},
        headers=sales_hdr,
    ).status_code == 403
    assert client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "E-TEAM-EMPTY", "decision_type": "ACCEPT_PRIORITY", "contact_permission_verified": True},
        headers=sales_hdr,
    ).status_code == 403

    # 2) Nếu bảng clean_enquiries KHÔNG có cột team_id và user chỉ có team_id (không có assigned_accounts) -> fail-closed
    db_no_col = tmp_path / "idor_no_team_col.db"
    create_clean_db(
        db_no_col,
        [
            make_cf_row(
                enquiry_id="E-NOCOL-1",
                account_key="ACCT-X",
                t0_time=now_iso,
                extraction_time=now_iso,
                feature_event_time=now_iso,
                feature_available_at=now_iso,
            )
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_no_col))
    q_nocol = client.get("/api/v1/workspace/queue?view=active", headers=sales_hdr).json()
    assert q_nocol["total"] == 0 and q_nocol["items"] == []
    assert client.post(
        "/api/v1/workspace/review",
        json={"enquiry_id": "E-NOCOL-1", "decision_type": "ACCEPT_PRIORITY", "contact_permission_verified": True},
        headers=sales_hdr,
    ).status_code == 403


def test_4a_audit_log_redaction_and_training_dataset_rbac(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.main import app
    from src.security.auth import DEFAULT_SESSION_STORE, record_security_audit_log
    from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

    db_path = tmp_path / "rbac_4a.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="E-4A-1",
                account_key="ACCT-4A",
                t0_time=now_iso,
                extraction_time=now_iso,
                feature_event_time=now_iso,
                feature_available_at=now_iso,
            )
        ],
    )
    record_security_audit_log(
        db_path,
        event_type="TEST_PII_EVENT",
        user_id="tester",
        role="ADMINISTRATOR",
        endpoint="/test",
        status_code=200,
        detail="email=secret.user@songnhat.vn phone=0901234567 Bearer sn1.abc.def",
    )

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ENV_MODE", "development")
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)

    def _hdr(role: str) -> dict[str, str]:
        DEFAULT_SESSION_STORE._sessions.clear()
        r = client.post("/api/v1/auth/login", json={"user_id": f"u_{role.lower()}", "role": role})
        assert r.status_code == 200
        return {"Authorization": f"Bearer {r.json()['token']}"}

    # 1) Direct URL không token -> 401 cho cả audit-logs và training/dataset/metadata
    assert client.get("/api/v1/training/dataset/metadata").status_code == 401
    assert client.get("/api/v1/admin/audit-logs/export").status_code == 401

    # 2) training/dataset/metadata: 403 cho SALES_READER & SUPERVISOR; 200 cho DATA_STEWARD, MODEL_REVIEWER, ADMINISTRATOR
    assert client.get("/api/v1/training/dataset/metadata", headers=_hdr("SALES_READER")).status_code == 403
    assert client.get("/api/v1/training/dataset/metadata", headers=_hdr("SUPERVISOR")).status_code == 403
    for ok_role in ("DATA_STEWARD", "MODEL_REVIEWER", "ADMINISTRATOR"):
        res_td = client.get("/api/v1/training/dataset/metadata", headers=_hdr(ok_role))
        assert res_td.status_code == 200
        assert res_td.json()["access_permission"] == "training_data:read"

    # 3) audit-logs/export: 403 cho SALES_READER, SUPERVISOR, DATA_STEWARD; 200 cho MODEL_REVIEWER & ADMINISTRATOR
    for bad_role in ("SALES_READER", "SUPERVISOR", "DATA_STEWARD"):
        assert client.get("/api/v1/admin/audit-logs/export", headers=_hdr(bad_role)).status_code == 403
    for ok_role in ("MODEL_REVIEWER", "ADMINISTRATOR"):
        assert client.get("/api/v1/admin/audit-logs/export", headers=_hdr(ok_role)).status_code == 200

    # 4) /api/v1/pipeline/us03-audit & /api/v1/dev-sandbox/run-shadow-batch: chặn 403 cho SUPERVISOR & SALES_READER
    for bad_role in ("SALES_READER", "SUPERVISOR"):
        h = _hdr(bad_role)
        assert client.get("/api/v1/pipeline/us03-audit", headers=h).status_code == 403
        assert client.post("/api/v1/dev-sandbox/run-shadow-batch", headers=h, json={}).status_code == 403

    # 5) /api/v1/sprint4/overview: chỉ ADMINISTRATOR & MODEL_REVIEWER thấy audit_logs_preview (đã redact PII);
    #    DATA_STEWARD & SUPERVISOR nhận [] + audit_logs_redacted_for_role=True
    for restricted_role in ("DATA_STEWARD", "SUPERVISOR"):
        ov_r = client.get("/api/v1/sprint4/overview", headers=_hdr(restricted_role))
        assert ov_r.status_code == 200
        ov_body = ov_r.json()
        assert ov_body["audit_logs_redacted_for_role"] is True
        assert ov_body["security"]["audit_logs_redacted_for_role"] is True
        assert ov_body["security"]["security_audit_logs_preview"] == []

    for allowed_role in ("ADMINISTRATOR", "MODEL_REVIEWER"):
        ov_a = client.get("/api/v1/sprint4/overview", headers=_hdr(allowed_role))
        assert ov_a.status_code == 200
        ov_body = ov_a.json()
        assert ov_body["audit_logs_redacted_for_role"] is False
        assert ov_body["security"]["audit_logs_redacted_for_role"] is False
        preview = ov_body["security"]["security_audit_logs_preview"]
        assert len(preview) >= 1
        joined_details = " ".join(str(x.get("detail") or "") for x in preview)
        assert "secret.user@songnhat.vn" not in joined_details
        assert "0901234567" not in joined_details
        assert "sn1.abc.def" not in joined_details

