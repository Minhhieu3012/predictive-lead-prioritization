"""Tests cho các điểm hardening Sprint 5 v03 & v04: SQLite SessionStore scope, restore.lock 503, WAL/day cache key, CORS, XSS escape."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from src.api.main import app, get_cors_allowed_origins
from src.ops.backup_restore import create_sqlite_backup, restore_backup_with_restriction_replay
from src.security.auth import DEFAULT_SESSION_STORE, SessionStore
from src.services.queue_service import _SNAPSHOT_RANK_CACHE, build_workspace_queue_payload
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

VN_TZ = timezone(timedelta(hours=7))


def test_v03_multi_instance_session_store_enforces_5_concurrent_limit_429(tmp_path: Path):
    db_path = tmp_path / "sessions.db"
    store1 = SessionStore(max_concurrent_sessions=5, db_path=db_path)
    store2 = SessionStore(max_concurrent_sessions=5, db_path=db_path)

    sids = []
    for i in range(5):
        rec = store1.create_session(f"user_{i}", "SALES_READER")
        sids.append(rec.session_id)

    assert store2.active_session_count() == 5
    with pytest.raises(HTTPException) as exc:
        store2.create_session("user_6", "SALES_READER")
    assert exc.value.status_code == 429

    # Thu hồi 1 phiên từ store2 -> store1 thấy còn 4 phiên và cấp tiếp được
    assert store2.revoke_session(sids[0]) is True
    assert store1.active_session_count() == 4
    rec6 = store1.create_session("user_6", "SALES_READER")
    assert rec6.user_id == "user_6"
    assert store2.active_session_count() == 5


def test_v04_session_store_restores_team_id_and_assigned_accounts_from_sqlite(tmp_path: Path):
    db_path = tmp_path / "sessions_scope.db"
    store1 = SessionStore(max_concurrent_sessions=5, db_path=db_path)
    store2 = SessionStore(max_concurrent_sessions=5, db_path=db_path)

    rec = store1.create_session(
        "sales_scope_01",
        "SALES_READER",
        team_id="TEAM_NORTH",
        assigned_accounts=["ACCT-101", "ACCT-202"],
    )
    # store2 có RAM trống, buộc đọc fallback từ bảng active_sessions trong SQLite
    assert rec.session_id not in store2._sessions
    ctx = store2.validate_session(rec.session_id)
    assert ctx.user_id == "sales_scope_01"
    assert ctx.role == "SALES_READER"
    assert ctx.team_id == "TEAM_NORTH"
    assert ctx.assigned_accounts == ("ACCT-101", "ACCT-202")


def test_v03_atomic_restore_lockfile_returns_503_and_cleans_up(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "lock_test.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="LK-1",
                account_key="ACCT-LK-1",
                t0_time=now_iso,
                extraction_time=now_iso,
                feature_event_time=now_iso,
                feature_available_at=now_iso,
            )
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    tok = client.post("/auth/login", json={"user_id": "admin_lk", "role": "ADMINISTRATOR"}).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    lock_file = Path(f"{db_path}.restore.lock")
    lock_file.write_text("LOCKED", encoding="utf-8")
    try:
        r_legacy = client.get("/api/queue", headers=headers)
        r_v1 = client.get("/api/v1/workspace/queue", headers=headers)
        assert r_legacy.status_code == 503
        assert "HOLD_RESTORE_IN_PROGRESS" in r_legacy.json()["detail"]
        assert r_v1.status_code == 503
        assert "HOLD_RESTORE_IN_PROGRESS" in r_v1.json()["detail"]
    finally:
        if lock_file.exists():
            lock_file.unlink()

    # Sau khi mở khóa -> 200 OK
    assert client.get("/api/v1/workspace/queue", headers=headers).status_code == 200

    # Kiểm tra restore_backup_with_restriction_replay dọn sạch <db_path>.restore.lock
    bmeta = create_sqlite_backup(db_path, tmp_path / "backups")
    target_db = tmp_path / "restored_lk.db"
    restore_backup_with_restriction_replay(bmeta["backup_file"], target_db, expected_sha256=bmeta["sha256"])
    assert not Path(f"{target_db}.restore.lock").exists()


def test_v04_restore_lockfile_blocks_write_and_audit_export_with_503(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "lock_writes.db"
    now_iso = datetime.now(VN_TZ).replace(microsecond=0).isoformat()
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="LKW-1",
                account_key="ACCT-LKW-1",
                t0_time=now_iso,
                extraction_time=now_iso,
                feature_event_time=now_iso,
                feature_available_at=now_iso,
            )
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    monkeypatch.setenv("ALLOW_LEGACY_ROLE_HEADER", "false")
    DEFAULT_SESSION_STORE._sessions.clear()

    client = TestClient(app)
    tok = client.post("/auth/login", json={"user_id": "admin_lkw", "role": "ADMINISTRATOR"}).json()["token"]
    headers = {"Authorization": f"Bearer {tok}"}

    lock_file = Path(f"{db_path}.restore.lock")
    lock_file.write_text("LOCKED", encoding="utf-8")
    try:
        r_blk_legacy = client.post("/api/block", headers=headers, json={"enquiry_id": "LKW-1"})
        r_blk_v1 = client.post("/api/v1/workspace/block", headers=headers, json={"enquiry_id": "LKW-1"})
        r_rev = client.post(
            "/api/v1/workspace/review",
            headers=headers,
            json={"enquiry_id": "LKW-1", "contact_permission_verified": True},
        )
        r_ovr = client.post(
            "/api/v1/workspace/override",
            headers=headers,
            json={"enquiry_id": "LKW-1", "override_reason_code": "URGENT", "justification": "Test"},
        )
        r_exp = client.get("/api/v1/admin/audit-logs/export", headers=headers)

        for resp in (r_blk_legacy, r_blk_v1, r_rev, r_ovr, r_exp):
            assert resp.status_code == 503
            assert "HOLD_RESTORE_IN_PROGRESS" in resp.json()["detail"]
    finally:
        if lock_file.exists():
            lock_file.unlink()


def test_v03_snapshot_cache_key_changes_on_new_day_and_wal_update(tmp_path: Path, monkeypatch):
    db_path = tmp_path / "cache_test.db"
    day1 = datetime(2026, 12, 3, 9, 0, tzinfo=VN_TZ)
    day2 = datetime(2026, 12, 4, 9, 0, tzinfo=VN_TZ)
    now_iso = day1.isoformat()
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="CK-1",
                account_key="ACCT-CK-1",
                t0_time=now_iso,
                extraction_time=now_iso,
                feature_event_time=now_iso,
                feature_available_at=now_iso,
            )
        ],
    )
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("QUARANTINE_DIR", str(tmp_path / "q"))
    _SNAPSHOT_RANK_CACHE.clear()

    build_workspace_queue_payload(now=day1)
    keys_day1 = list(_SNAPSHOT_RANK_CACHE.keys())
    assert len(keys_day1) == 1
    assert "2026-12-03" in keys_day1[0]

    # Qua ngày mới -> tạo cache_key mới với ngày 2026-12-04
    build_workspace_queue_payload(now=day2)
    keys_day2 = list(_SNAPSHOT_RANK_CACHE.keys())
    assert len(keys_day2) == 2
    assert any("2026-12-04" in k for k in keys_day2)

    # Cập nhật file -wal -> cache_key đổi do wal_mtime_ns đổi
    wal_file = Path(f"{db_path}-wal")
    wal_file.write_bytes(b"wal-touch-1")
    time.sleep(0.01)
    build_workspace_queue_payload(now=day2)
    assert len(_SNAPSHOT_RANK_CACHE.keys()) == 3


def test_v03_cors_allowed_origins_by_env_mode(monkeypatch):
    monkeypatch.setenv("ENV_MODE", "production")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://lead.songnhat.vn, *, https://ops.songnhat.vn")
    prod_origins = get_cors_allowed_origins()
    assert "*" not in prod_origins
    assert prod_origins == ["https://lead.songnhat.vn", "https://ops.songnhat.vn"]

    monkeypatch.setenv("ENV_MODE", "production")
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    assert get_cors_allowed_origins() == []

    monkeypatch.setenv("ENV_MODE", "development")
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    assert get_cors_allowed_origins() == ["*"]


def test_v04_frontend_app_js_escapes_monitoring_html():
    project_root = Path(__file__).resolve().parents[2]
    app_js = (project_root / "frontend" / "app.js").read_text(encoding="utf-8")
    assert "escapeHtml" in app_js
    assert "escapeHtml(rankingStatus)" in app_js
    assert "escapeHtml(col)" in app_js
