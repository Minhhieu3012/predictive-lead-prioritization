"""Read operational contact restrictions and source cutoffs from SQLite."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Any

from src.rules.rules_engine import _parse_datetime


STALE_HOLD_HOURS = 24.0
VN_TZ = timezone(timedelta(hours=7))
ContactRestrictions = tuple[set[str], set[str]]


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})")}


def read_contact_restrictions(conn: sqlite3.Connection) -> ContactRestrictions:
    enquiry_ids: set[str] = set()
    account_keys: set[str] = set()
    if {"enquiry_id", "account_key"} <= _columns(conn, "blocked_accounts"):
        for enquiry_id, account_key in conn.execute("SELECT enquiry_id, account_key FROM blocked_accounts"):
            enquiry_id = str(enquiry_id or "").strip()
            account_key = str(account_key or "").strip()
            if enquiry_id:
                enquiry_ids.add(enquiry_id)
            elif account_key:
                account_keys.add(account_key)

    for table in ("raw_enquiries", "clean_enquiries"):
        columns = _columns(conn, table)
        if account_keys and {"enquiry_id", "account_key"} <= columns:
            enquiry_ids.update(
                str(enquiry_id).strip()
                for enquiry_id, account_key in conn.execute(f"SELECT enquiry_id, account_key FROM {table}")
                if enquiry_id and str(account_key or "").strip() in account_keys
            )
        if {"enquiry_id", "workflow_state"} <= columns:
            enquiry_ids.update(
                str(row[0]).strip()
                for row in conn.execute(
                    f"SELECT enquiry_id FROM {table} "
                    "WHERE LOWER(TRIM(workflow_state)) IN ('restricted_contact', 'withdrawn')"
                )
                if row[0]
            )

    if enquiry_ids and {"canonical_enquiry_id", "merged_enquiry_id"} <= _columns(conn, "merge_audit_log"):
        groups: dict[str, set[str]] = {}
        for canonical_id, alias_id in conn.execute("SELECT canonical_enquiry_id, merged_enquiry_id FROM merge_audit_log"):
            groups.setdefault(canonical_id, {canonical_id}).add(alias_id)
        for related_ids in groups.values():
            if enquiry_ids.intersection(related_ids):
                enquiry_ids.update(related_ids)
    return enquiry_ids, account_keys


def get_current_contact_restrictions(db_path: str | Path) -> ContactRestrictions:
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("BEGIN")
        return read_contact_restrictions(conn)


def remove_contact_restricted(
    records: list[dict[str, Any]], restrictions: ContactRestrictions
) -> list[dict[str, Any]]:
    enquiry_ids, account_keys = restrictions
    return [
        row for row in records
        if str(row.get("enquiry_id") or "").strip() not in enquiry_ids
        and str(row.get("account_key") or "").strip() not in account_keys
    ]


def read_source_freshness(
    conn: sqlite3.Connection,
    enquiries: list[dict[str, Any]],
    now: datetime | None = None,
) -> tuple[float | None, str | None]:
    """Use the slowest known source, with row timestamps for legacy databases."""
    latest_by_source: dict[str, datetime] = {}
    if {"source_key", "extraction_time"} <= _columns(conn, "source_import_watermarks"):
        for source, extracted_at in conn.execute("SELECT source_key, extraction_time FROM source_import_watermarks"):
            timestamp = _parse_datetime(extracted_at)
            if timestamp is None:
                return None, None
            latest_by_source[str(source).strip().casefold()] = (
                timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=VN_TZ)
            )
    tracked_sources = set(latest_by_source)
    for row in enquiries:
        source_name = str(row.get("source") or "").strip() or str(row.get("enquiry_channel_at_t0") or "").strip()
        source = source_name.casefold()
        if source in tracked_sources:
            continue
        timestamp = _parse_datetime(row.get("extraction_time"))
        if timestamp is None:
            return None, None
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=VN_TZ)
        latest_by_source[source] = max(latest_by_source.get(source, timestamp), timestamp)
    if not latest_by_source:
        return None, None

    cutoff = min(latest_by_source.values())
    current_time = now or datetime.now(VN_TZ)
    age_hours = max(0.0, (current_time - cutoff).total_seconds() / 3600)
    return age_hours, cutoff.astimezone(VN_TZ).replace(microsecond=0).isoformat()
