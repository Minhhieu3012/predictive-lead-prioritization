"""Unit tests cho PLPT-17 (US-09): Emergency Block & 24h Stale Data Hold Controls."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import contextlib
import sqlite3

from fastapi.testclient import TestClient
import pytest

def _auth_headers(client: TestClient, role: str, user_id: str | None = None, *, expired: bool = False) -> dict[str, str]:
    from src.security.auth import DEFAULT_SESSION_STORE
    DEFAULT_SESSION_STORE._sessions.clear()
    uid = user_id or f"test_{role.lower()}"
    res = client.post("/auth/login", json={"user_id": uid, "role": role})
    assert res.status_code == 200, res.text
    hdrs = {"Authorization": f"Bearer {res.json()['token']}"}
    if expired:
        hdrs["X-Session-Expired"] = "true"
    return hdrs


from src.api.main import app

VN_TZ = timezone(timedelta(hours=7))


def _create_test_db(db_path: Path, extraction_time: str) -> None:
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute(
                """
                CREATE TABLE clean_enquiries (
                    enquiry_id TEXT PRIMARY KEY,
                    account_key TEXT NOT NULL,
                    t0_time TEXT NOT NULL,
                    extraction_time TEXT,
                    product_family TEXT NOT NULL,
                    spec_completeness TEXT,
                    is_urgent_replacement TEXT,
                    contract_due_date TEXT,
                    workflow_state TEXT,
                    enquiry_channel_at_t0 TEXT,
                    account_age_days_at_t0 INTEGER,
                    prior_purchase_count_at_t0 INTEGER,
                    estimated_value_band_at_t0 TEXT
                )
                """
            )
            rows = [
                (
                    "SN-0001",
                    "ACCT-0001",
                    "2026-11-10T08:00:00+07:00",
                    extraction_time,
                    "Motor_DongCo",
                    "Full",
                    "Urgent",
                    "2026-11-15",
                    "New",
                    "Direct_Sales",
                    400,
                    5,
                    "High",
                ),
                (
                    "SN-0002",
                    "ACCT-0002",
                    "2026-11-10T09:00:00+07:00",
                    extraction_time,
                    "Drive_BienTan",
                    "Full",
                    "Normal",
                    "2026-12-20",
                    "New",
                    "Email",
                    120,
                    2,
                    "Medium",
                ),
                (
                    "SN-0003",
                    "ACCT-0003",
                    "2026-11-10T10:00:00+07:00",
                    extraction_time,
                    "Transmission_HopSo",
                    "Partial",
                    "Normal",
                    "2026-12-25",
                    "New",
                    "Website",
                    30,
                    0,
                    "Low",
                ),
            ]
            conn.executemany(
                """
                INSERT INTO clean_enquiries (
                    enquiry_id, account_key, t0_time, extraction_time, product_family,
                    spec_completeness, is_urgent_replacement, contract_due_date,
                    workflow_state, enquiry_channel_at_t0, account_age_days_at_t0,
                    prior_purchase_count_at_t0, estimated_value_band_at_t0
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            conn.commit()


def test_emergency_block_removes_record_and_reindexes_rank(tmp_path, monkeypatch):
    db_path = tmp_path / "test_plpt17.db"
    fresh_ext = (datetime.now(VN_TZ) - timedelta(hours=2)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, fresh_ext)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)

    before = client.get("/api/queue?limit=10", headers=_auth_headers(client, "SALES_READER")).json()
    assert before["status"] == "OK"
    assert before["total"] == 3
    assert before["items"][0]["enquiry_id"] == "SN-0001"
    assert before["items"][0]["final_rank"] == 1

    block_res = client.post(
        "/api/block",
        json={
            "enquiry_id": "SN-0001",
            "account_key": "ACCT-0001",
            "reason": "PO emergency block test",
        },
        headers=_auth_headers(client, "SUPERVISOR"),
    )
    assert block_res.status_code == 200
    assert block_res.json()["blocked"] is True

    after = client.get("/api/queue?limit=10", headers=_auth_headers(client, "SALES_READER")).json()
    assert after["status"] == "OK"
    assert after["total"] == 2
    assert all(item["enquiry_id"] != "SN-0001" for item in after["items"])
    assert after["items"][0]["enquiry_id"] == "SN-0002"
    assert after["items"][0]["final_rank"] == 1


def test_stale_data_locks_queue_after_24_hours(tmp_path, monkeypatch):
    db_path = tmp_path / "test_stale.db"
    stale_ext = (datetime.now(VN_TZ) - timedelta(hours=30)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, stale_ext)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)
    res = client.get("/api/queue?limit=10", headers=_auth_headers(client, "SALES_READER"))
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "HOLD_STALE_DATA"
    assert data["locked"] is True
    assert data["source_age_hours"] > 24.0
    assert data["total"] == 0
    assert data["items"] == []
    assert data["data"] == []


@pytest.mark.parametrize("url", ["/api/queue?limit=1", "/api/v1/workspace/queue?limit=1"])
def test_acknowledged_contact_block_is_rechecked_before_paginating(tmp_path, monkeypatch, url):
    from src.api import main
    from src.security.incident_hold import commit_local_emergency_block
    from src.services import queue_service

    db_path = tmp_path / "in_progress_queue.db"
    _create_test_db(db_path, datetime.now(VN_TZ).isoformat())
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    module = queue_service if "workspace" in url else main
    rank_queue = module.build_queue

    def rank_after_block(*args, **kwargs):
        ranked = rank_queue(*args, **kwargs)
        commit_local_emergency_block(db_path, enquiry_id="SN-0001", reason="New contact restriction")
        return ranked

    monkeypatch.setattr(module, "build_queue", rank_after_block)
    client = TestClient(app)
    response = client.get(url, headers=_auth_headers(client, "SALES_READER"))

    assert response.status_code == 200
    result = response.json()
    assert result["total"] == 2
    assert [item["enquiry_id"] for item in result["items"]] == ["SN-0002"]


@pytest.mark.parametrize("has_partial_ledger", [False, True])
def test_fresh_import_from_one_source_does_not_clear_stale_hold_for_another(tmp_path, monkeypatch, has_partial_ledger):
    db_path = tmp_path / "source_age.db"
    now = datetime.now(VN_TZ)
    _create_test_db(db_path, (now - timedelta(hours=1)).isoformat())
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            "UPDATE clean_enquiries SET extraction_time = ? WHERE enquiry_id = 'SN-0002'",
            ((now - timedelta(hours=30)).isoformat(),),
        )
        if has_partial_ledger:
            conn.execute("CREATE TABLE source_import_watermarks (source_key TEXT PRIMARY KEY, extraction_time TEXT)")
            conn.execute("INSERT INTO source_import_watermarks VALUES ('Website', ?)", (now.isoformat(),))
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    client = TestClient(app)
    result = client.get("/api/v1/workspace/queue", headers=_auth_headers(client, "SALES_READER")).json()

    assert result["status"] == "HOLD_STALE_DATA"
    assert result["items"] == []


def test_imported_restricted_contact_state_is_excluded_from_display(tmp_path, monkeypatch):
    db_path = tmp_path / "imported_restriction.db"
    _create_test_db(db_path, datetime.now(VN_TZ).isoformat())
    with contextlib.closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("UPDATE clean_enquiries SET workflow_state = 'restricted_contact' WHERE enquiry_id = 'SN-0001'")
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    client = TestClient(app)
    result = client.get("/api/v1/workspace/queue", headers=_auth_headers(client, "SALES_READER")).json()

    assert result["total"] == 2
    assert {item["enquiry_id"] for item in result["items"]} == {"SN-0002", "SN-0003"}


def test_fresh_data_preserves_total_and_backward_compatible_keys(tmp_path, monkeypatch):
    db_path = tmp_path / "test_fresh.db"
    fresh_ext = (datetime.now(VN_TZ) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, fresh_ext)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)
    res = client.get("/api/queue?limit=1", headers=_auth_headers(client, "SALES_READER"))
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "OK"
    assert data["locked"] is False
    assert data["total"] == 3
    assert len(data["items"]) == 1
    assert data["items"] == data["data"]


def test_empty_non_closed_queue_holds_stale_data(tmp_path, monkeypatch):
    db_path = tmp_path / "test_empty.db"
    fresh_ext = (datetime.now(VN_TZ) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, fresh_ext)
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute("UPDATE clean_enquiries SET workflow_state = 'Closed'")
            conn.commit()
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)
    res = client.get("/api/queue?limit=10", headers=_auth_headers(client, "SALES_READER"))
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "HOLD_STALE_DATA"
    assert data["locked"] is True
    assert data["source_age_hours"] is None
    assert data["total"] == 0
    assert data["items"] == []
    assert data["data"] == []


def test_missing_or_invalid_extraction_time_holds_stale_data(tmp_path, monkeypatch):
    db_path = tmp_path / "test_invalid_ext.db"
    fresh_ext = (datetime.now(VN_TZ) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, fresh_ext)
    with contextlib.closing(sqlite3.connect(str(db_path))) as conn:
        with conn:
            conn.execute("UPDATE clean_enquiries SET extraction_time = NULL WHERE enquiry_id = 'SN-0001'")
            conn.execute("UPDATE clean_enquiries SET extraction_time = 'invalid-date' WHERE enquiry_id = 'SN-0002'")
            conn.commit()
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)
    res = client.get("/api/queue?limit=10", headers=_auth_headers(client, "SALES_READER"))
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "HOLD_STALE_DATA"
    assert data["locked"] is True
    assert data["source_age_hours"] is None
    assert data["total"] == 0
    assert data["items"] == []
    assert data["data"] == []


def test_emergency_block_limitation_notice_api_and_ui(tmp_path, monkeypatch):
    """USR 07 / OPS 05: Xác nhận API block trả limitation_notice và UI #block-panel hiển thị đủ 2 giới hạn."""
    db_path = tmp_path / "test_usr07_notice.db"
    fresh_ext = (datetime.now(VN_TZ) - timedelta(hours=1)).replace(microsecond=0).isoformat()
    _create_test_db(db_path, fresh_ext)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    client = TestClient(app)

    for endpoint, enq_id in (
        ("/api/v1/workspace/block", "SN-0001"),
        ("/api/block", "SN-0002"),
    ):
        res = client.post(
            endpoint,
            json={"enquiry_id": enq_id, "reason": "USR 07 limitation notice check"},
            headers=_auth_headers(client, "SUPERVISOR"),
        )
        assert res.status_code == 200, res.text
        body = res.json()
        for key in ("blocked", "status", "enquiry_id", "account_key", "reason", "blocked_at", "limitation_notice"):
            assert key in body
        assert body["blocked"] is True
        notice = body["limitation_notice"]
        assert "USR 07" in notice and "OPS 05" in notice
        assert "CRM nguồn" in notice and "CSV" in notice and "thông báo cục bộ" in notice
        assert "active view" in notice and "xem/sao chép" in notice and "không thể thu hồi chắc chắn" in notice

    ui_res = client.get("/")
    assert ui_res.status_code == 200
    html = ui_res.text
    panel_start = html.index('id="block-panel"')
    form_end = html.index('id="btn-submit-block"', panel_start)
    action_msg_pos = html.index('id="action-msg"', panel_start)
    block_notice_section = html[form_end:action_msg_pos]
    assert 'class="factor-ts"' in block_notice_section
    assert "USR 07" in block_notice_section and "OPS 05" in block_notice_section
    assert "CRM nguồn" in block_notice_section and "CSV" in block_notice_section and "thông báo cục bộ" in block_notice_section
    assert "active view" in block_notice_section and "xem/sao chép" in block_notice_section and "không thể thu hồi chắc chắn" in block_notice_section



