import sqlite3
from pathlib import Path
from fastapi.testclient import TestClient

from tests.security_ops.test_plpt62_security_rbac import (
    security_client,
    _login,
    _headers,
)


ENDPOINT = "/api/v1/ops/recovery-drill"

VALID_PAYLOAD = {
    "backup_file": "test_backup.db",
    "expected_sha256": "a" * 64,
}


def test_plpt85_recovery_drill_requires_authentication(security_client):
    client, _ = security_client

    response = client.post(ENDPOINT, json=VALID_PAYLOAD)

    assert response.status_code == 401


def test_plpt85_recovery_drill_denies_sales_reader(security_client):
    client, _ = security_client
    token = _login(client, "sales_plpt85", "SALES_READER")

    response = client.post(
        ENDPOINT,
        json=VALID_PAYLOAD,
        headers=_headers(token),
    )

    assert response.status_code == 403


def test_plpt85_recovery_drill_admin_passes_rbac(security_client):
    client, _ = security_client
    token = _login(client, "admin_plpt85", "ADMINISTRATOR")

    response = client.post(
        ENDPOINT,
        json=VALID_PAYLOAD,
        headers=_headers(token),
    )

    # ADMINISTRATOR qua được RBAC; 404 là do fixture không có backup.
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "BACKUP_NOT_FOUND"
def test_plpt85_recovery_drill_rejects_missing_ledgers(security_client, monkeypatch, tmp_path):
    from src.api import ops_routes

    client, _ = security_client
    token = _login(client, "admin_plpt85", "ADMINISTRATOR")

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "test_backup.db").write_bytes(b"test backup")

    monkeypatch.setattr(ops_routes, "BACKUP_DIR", backup_dir)

    response = client.post(
        ENDPOINT,
        json=VALID_PAYLOAD,
        headers=_headers(token),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LEDGER_NOT_READY"
    assert "blocked_accounts" in response.json()["detail"]["missing_tables"]
    assert "deletion_withdrawal_logs" in response.json()["detail"]["missing_tables"]
def test_plpt85_recovery_drill_rejects_missing_deletion_ledger(
    security_client, monkeypatch, tmp_path
):
    import sqlite3

    from src.api import ops_routes

    client, db_path = security_client
    token = _login(client, "admin_plpt85", "ADMINISTRATOR")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE blocked_accounts (
                enquiry_id TEXT,
                account_key TEXT,
                reason TEXT,
                blocked_at TEXT,
                created_by TEXT
            )
        """)

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "test_backup.db").write_bytes(b"test backup")
    monkeypatch.setattr(ops_routes, "BACKUP_DIR", backup_dir)

    response = client.post(
        ENDPOINT,
        json=VALID_PAYLOAD,
        headers=_headers(token),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LEDGER_NOT_READY"
    assert response.json()["detail"]["missing_tables"] == [
        "deletion_withdrawal_logs"
    ]
def test_plpt85_recovery_drill_rejects_missing_blocked_ledger(
    security_client, monkeypatch, tmp_path
):
    import sqlite3

    from src.api import ops_routes

    client, db_path = security_client
    token = _login(client, "admin_plpt85", "ADMINISTRATOR")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE deletion_withdrawal_logs (
                enquiry_id TEXT,
                account_key TEXT,
                request_type TEXT,
                reason TEXT,
                requested_at TEXT,
                requested_by TEXT
            )
        """)

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "test_backup.db").write_bytes(b"test backup")
    monkeypatch.setattr(ops_routes, "BACKUP_DIR", backup_dir)

    response = client.post(
        ENDPOINT,
        json=VALID_PAYLOAD,
        headers=_headers(token),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "LEDGER_NOT_READY"
    assert response.json()["detail"]["missing_tables"] == ["blocked_accounts"]
def test_plpt85_admin_runs_successful_recovery_drill(
    security_client, monkeypatch, tmp_path
):
    import sqlite3
    from datetime import datetime, timedelta

    from src.api import ops_routes
    from src.ops.backup_restore import create_backup, ensure_recovery_tables

    client, db_path = security_client
    token = _login(client, "admin_plpt85", "ADMINISTRATOR")

    # Chuẩn bị dữ liệu nguồn trong database pytest.
    from tests.control_fixtures.fixtures_data import make_cf_row

    with sqlite3.connect(db_path) as conn:
        for enquiry_id, account_key in (
            ("E-BLOCK", "ACCT-BLOCK"),
            ("E-DELETE", "ACCT-DELETE"),
        ):
            row = make_cf_row(
                enquiry_id=enquiry_id,
                account_key=account_key,
            )
            columns = list(row.keys())
            placeholders = ", ".join("?" for _ in columns)
            conn.execute(
                f"INSERT INTO clean_enquiries ({', '.join(columns)}) "
                f"VALUES ({placeholders})",
                [row[column] for column in columns],
            )

        ensure_recovery_tables(conn)

    backup_dir = tmp_path / "backups"
    drill_dir = tmp_path / "recovery_drills"

    # Backup được tạo trước các sự kiện BLOCK và DELETE.
    backup_meta = create_backup(db_path, backup_dir)

    event_time = (
        datetime.fromisoformat(backup_meta["created_at"])
        + timedelta(seconds=1)
    ).isoformat()

    # Ghi hai sự kiện vào source ledger sau thời điểm backup.
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO blocked_accounts (
                enquiry_id, account_key, reason, blocked_at, created_by
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "E-BLOCK",
                "ACCT-BLOCK",
                "Test recovery block",
                event_time,
                "ADMINISTRATOR",
            ),
        )
        conn.execute(
            """
            INSERT INTO deletion_withdrawal_logs (
                enquiry_id, account_key, request_type,
                reason, requested_at, requested_by
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "E-DELETE",
                "ACCT-DELETE",
                "EXPLICIT_DELETION",
                "Test recovery deletion",
                event_time,
                "ADMINISTRATOR",
            ),
        )

    monkeypatch.setattr(ops_routes, "BACKUP_DIR", backup_dir)
    monkeypatch.setattr(ops_routes, "DRILL_DIR", drill_dir)

    response = client.post(
        ENDPOINT,
        json={
            "backup_file": Path(backup_meta["backup_file"]).name,
            "expected_sha256": backup_meta["sha256"],
        },
        headers=_headers(token),
    )

    assert response.status_code == 200
    result = response.json()

    assert result["status"] == "RESTORED_AND_VERIFIED"
    assert result["within_rto_sla"] is True
    assert result["within_rpo_sla"] is True
    assert result["replayed_blocks_count"] == 1
    assert result["replayed_deletions_count"] == 1
    assert result["resurfacing_records_count"] == 0
    assert result["serving_endpoints_unlocked"] is True
    assert result["production_database_modified"] is False
    assert result["perfect_machine_unlearning_claimed"] is False

    target_db = Path(result["target_db"])
    assert target_db.is_file()

    with sqlite3.connect(target_db) as conn:
        blocked = conn.execute(
            "SELECT COUNT(*) FROM blocked_accounts WHERE enquiry_id = 'E-BLOCK'"
        ).fetchone()[0]

        deleted = conn.execute(
            "SELECT COUNT(*) FROM clean_enquiries WHERE enquiry_id = 'E-DELETE'"
        ).fetchone()[0]

        audit = conn.execute(
            "SELECT status, resurfacing_records_count FROM recovery_audit_logs"
        ).fetchone()

    assert blocked == 1
    assert deleted == 0
    assert audit == ("RESTORED_AND_VERIFIED", 0)

    # Source database vẫn giữ nguyên hồ sơ; drill chỉ tác động target DB.
    with sqlite3.connect(db_path) as conn:
        source_record = conn.execute(
            "SELECT COUNT(*) FROM clean_enquiries WHERE enquiry_id = 'E-DELETE'"
        ).fetchone()[0]

    assert source_record == 1
