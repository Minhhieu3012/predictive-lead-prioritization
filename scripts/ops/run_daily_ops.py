"""OPS-06 / OPS-07 / OPS-08: Daily SQLite backup, drift snapshot, and 60-day mature cohort check CLI."""

from __future__ import annotations

import argparse
import contextlib
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.monitoring.drift_monitor import (
    VN_TZ,
    assess_mature_ranking_drift,
    compute_daily_monitoring_snapshot,
    list_seasonality_channel_notes,
    persist_daily_drift_snapshot,
)
from src.ops.backup_restore import create_sqlite_backup

DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "songnhat.db"
DEFAULT_BACKUP_DIR = PROJECT_ROOT / "data" / "backups"
DEFAULT_REFERENCE_PATH = PROJECT_ROOT / "artifacts" / "reference" / "drift_reference_baseline.json"


def _normalize_timestamp(now: datetime | None) -> datetime:
    ts = now if now is not None else datetime.now(VN_TZ)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=VN_TZ)
    return ts.astimezone(VN_TZ).replace(microsecond=0)


def _load_reference_baseline(reference_path: str | Path | None) -> tuple[dict[str, float], dict[str, float]]:
    ref_file = Path(reference_path) if reference_path is not None else DEFAULT_REFERENCE_PATH
    if not ref_file.exists():
        return {}, {}
    data = json.loads(ref_file.read_text(encoding="utf-8"))
    ref_missing = {str(k): float(v) for k, v in (data.get("reference_missingness_pct") or {}).items()}
    ref_channel = {str(k): float(v) for k, v in (data.get("reference_channel_mix") or {}).items()}
    return ref_missing, ref_channel


def _read_tables(db_path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    enq_df = pd.DataFrame()
    out_df = pd.DataFrame()
    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "clean_enquiries" in tables:
            enq_df = pd.read_sql_query("SELECT * FROM clean_enquiries", conn)
        if "outcome_events" in tables:
            out_df = pd.read_sql_query("SELECT * FROM outcome_events", conn)
        elif "raw_outcomes" in tables:
            out_df = pd.read_sql_query("SELECT * FROM raw_outcomes", conn)
    return enq_df, out_df


def run_daily_ops(
    db_path: str | Path,
    backup_dir: str | Path,
    reference_path: str | Path | None = None,
    output_json: str | Path | None = None,
    now: datetime | None = None,
    skip_backup: bool = False,
) -> dict[str, Any]:
    """Run daily WAL-safe backup (OPS-07), drift snapshot (OPS-06), and 60d mature cohort check."""
    src_db = Path(db_path)
    if not src_db.exists():
        raise FileNotFoundError(f"Database not found: {src_db}")

    ts = _normalize_timestamp(now)

    # Step 1 (OPS-07): WAL-safe backup + prune backups older than 35 days
    backup_meta = (
        None
        if skip_backup
        else create_sqlite_backup(src_db, backup_dir, now=ts, prune_expired=True)
    )

    # Step 2 (OPS-06): Daily volume, missingness, coverage & channel/seasonality drift snapshot
    enq_df, out_df = _read_tables(src_db)
    ref_missing, ref_channel = _load_reference_baseline(reference_path)
    context_notes = list_seasonality_channel_notes(src_db, limit=20)
    drift_snapshot = compute_daily_monitoring_snapshot(
        enq_df,
        reference_missingness_pct=ref_missing,
        reference_channel_mix=ref_channel or None,
        as_of_date=ts.date().isoformat(),
        context_notes=context_notes,
    )
    if drift_snapshot.get("auto_retrain_enabled") is not False:
        raise RuntimeError("OPS-06 invariant violated: auto_retrain_enabled must remain False.")
    drift_snapshot["snapshot_id"] = persist_daily_drift_snapshot(str(src_db), drift_snapshot)

    # Step 3 (OPS-06 / OPS-08): 60-day mature cohort ranking drift readiness check
    mature_assessment = assess_mature_ranking_drift(enq_df, out_df, as_of_dt=ts)
    if mature_assessment.get("auto_retrain_allowed") is not False:
        raise RuntimeError("OPS-06 invariant violated: auto_retrain_allowed must remain False.")

    summary: dict[str, Any] = {
        "executed_at": ts.isoformat(),
        "db_path": str(src_db),
        "backup": backup_meta,
        "drift_snapshot": drift_snapshot,
        "mature_cohort_assessment": mature_assessment,
        "auto_retrain_enabled": False,
        "auto_retrain_allowed": False,
    }

    if output_json is not None:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="OPS-06/07/08: Sao luu SQLite WAL-safe (xoay vong 35 ngay) va chup snapshot giam sat drift hang ngay."
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=str(DEFAULT_DB_PATH),
        help="Duong dan SQLite DB van hanh (mac dinh: data/songnhat.db).",
    )
    parser.add_argument(
        "--backup-dir",
        type=str,
        default=str(DEFAULT_BACKUP_DIR),
        help="Thu muc luu ban sao luu xoay vong 35 ngay (mac dinh: data/backups).",
    )
    parser.add_argument(
        "--reference-path",
        type=str,
        default=None,
        help="Duong dan JSON moc tham chieu drift (mac dinh: artifacts/reference/drift_reference_baseline.json).",
    )
    parser.add_argument(
        "--output-json",
        type=str,
        default=None,
        help="Duong dan tep JSON ghi ket qua tong hop (tuy chon).",
    )
    parser.add_argument(
        "--skip-backup",
        action="store_true",
        help="Bo qua buoc sao luu SQLite, chi chay giam sat drift va kiem tra cohort chin 60 ngay.",
    )
    args = parser.parse_args(argv)

    try:
        summary = run_daily_ops(
            db_path=args.db_path,
            backup_dir=args.backup_dir,
            reference_path=args.reference_path,
            output_json=args.output_json,
            skip_backup=args.skip_backup,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
