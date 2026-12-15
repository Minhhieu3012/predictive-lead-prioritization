"""Persist acknowledged restrictions outside the database restored from backup."""

from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from typing import Any


def restore_lock_path(db_path: str | Path) -> Path:
    return Path(f"{Path(db_path).resolve()}.restore.lock")


def _journal_path(db_path: str | Path) -> Path:
    return Path(f"{Path(db_path).resolve()}.restrictions.db")


@contextmanager
def restriction_journal(db_path: str | Path) -> Iterator[sqlite3.Connection]:
    """Serialize restriction changes with restoring the operational database."""
    with closing(sqlite3.connect(_journal_path(db_path), timeout=30.0)) as conn:
        conn.execute("PRAGMA synchronous = FULL")
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS restrictions (
                    action TEXT NOT NULL,
                    enquiry_id TEXT NOT NULL,
                    account_key TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_by TEXT NOT NULL,
                    requested_at TEXT NOT NULL,
                    PRIMARY KEY (action, enquiry_id, account_key)
                )
                """
            )
            yield conn


def normalize_restriction(event: Mapping[str, Any], now_iso: str) -> dict[str, str]:
    action = str(event.get("action", "BLOCK")).strip().upper()
    enquiry_id = str(event.get("enquiry_id") or "").strip()
    account_key = str(event.get("account_key") or "").strip()
    if action not in {"BLOCK", "DELETE"} or not (enquiry_id or account_key):
        raise ValueError("Lệnh hạn chế phải là BLOCK hoặc DELETE và có mã hồ sơ hoặc tài khoản.")
    return {
        "action": action,
        "enquiry_id": enquiry_id,
        "account_key": account_key,
        "reason": str(event.get("reason") or "Replayed restriction after restore").strip(),
        "created_by": str(event.get("created_by") or "OPS_RESTORE").strip(),
        "requested_at": str(event.get("blocked_at") or event.get("requested_at") or now_iso),
    }


def remember_restriction(conn: sqlite3.Connection, event: Mapping[str, str]) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO restrictions (action, enquiry_id, account_key, reason, created_by, requested_at)
        VALUES (:action, :enquiry_id, :account_key, :reason, :created_by, :requested_at)
        """,
        dict(event),
    )


def journal_restrictions(conn: sqlite3.Connection) -> list[dict[str, str]]:
    cursor = conn.execute("SELECT action, enquiry_id, account_key, reason, created_by, requested_at FROM restrictions")
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row)) for row in cursor]
