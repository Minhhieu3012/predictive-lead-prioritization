"""TDD tests for daily ops runner CLI (OPS-06/07/08) and portable exit bundle hygiene."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

import pytest

from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row

VN_TZ = timezone(timedelta(hours=7))
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _seed_ops_db(db_path: Path) -> None:
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="OPS-MATURE-01",
                account_key="ACCT-OPS-1",
                t0_time="2026-01-10T09:00:00+07:00",
                enquiry_channel_at_t0="Email",
            ),
            make_cf_row(
                enquiry_id="OPS-IMMATURE-02",
                account_key="ACCT-OPS-2",
                t0_time="2026-05-01T09:00:00+07:00",
                enquiry_channel_at_t0="Website",
            ),
        ],
    )
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE raw_outcomes (enquiry_id TEXT, label TEXT)")
        conn.execute(
            "INSERT INTO raw_outcomes (enquiry_id, label) VALUES (?, ?)",
            ("OPS-MATURE-01", "POSITIVE"),
        )
        conn.commit()


def test_run_daily_ops_missing_db_raises_and_cli_exits_nonzero(tmp_path: Path):
    from scripts.ops.run_daily_ops import main, run_daily_ops

    missing_db = tmp_path / "missing.db"
    backup_dir = tmp_path / "backups"

    with pytest.raises(FileNotFoundError):
        run_daily_ops(missing_db, backup_dir)

    rc = main(["--db-path", str(missing_db), "--backup-dir", str(backup_dir)])
    assert rc != 0


def test_run_daily_ops_creates_backup_prunes_expired_persists_drift_and_writes_json(tmp_path: Path):
    from scripts.ops.run_daily_ops import run_daily_ops

    db_path = tmp_path / "ops_daily.db"
    _seed_ops_db(db_path)

    backup_dir = tmp_path / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    now_dt = datetime(2026, 5, 15, 17, 30, 0, tzinfo=VN_TZ)
    expired_dt = now_dt - timedelta(days=40)
    expired_stem = f"songnhat_backup_{expired_dt.strftime('%Y%m%dT%H%M%S')}"
    expired_db = backup_dir / f"{expired_stem}.db"
    expired_manifest = backup_dir / f"{expired_stem}.manifest.json"
    expired_db.write_bytes(b"stale-backup")
    expired_manifest.write_text(
        json.dumps({"created_at": expired_dt.isoformat()}),
        encoding="utf-8",
    )

    output_json = tmp_path / "out" / "daily_ops_summary.json"
    summary = run_daily_ops(
        db_path,
        backup_dir,
        output_json=output_json,
        now=now_dt,
    )

    assert summary["executed_at"] == now_dt.isoformat()
    assert summary["auto_retrain_enabled"] is False
    assert summary["backup"] is not None
    assert Path(summary["backup"]["backup_file"]).exists()
    assert Path(summary["backup"]["manifest_file"]).exists()
    assert not expired_db.exists()
    assert not expired_manifest.exists()
    assert expired_db.name in summary["backup"]["pruned_expired_files"]

    snap = summary["drift_snapshot"]
    assert snap["daily_volume"] == 2
    assert snap["auto_retrain_enabled"] is False
    assert snap["snapshot_id"] >= 1

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT daily_volume, auto_retrain_allowed FROM daily_drift_snapshots WHERE id = ?",
            (snap["snapshot_id"],),
        ).fetchone()
    assert row == (2, 0)

    mature = summary["mature_cohort_assessment"]
    assert mature["mature_eligible_count"] == 1
    assert mature["immature_excluded_count"] == 1
    assert mature["known_mature_count"] == 1
    assert mature["auto_retrain_allowed"] is False
    assert mature["auto_retrain_enabled"] is False

    assert output_json.exists()
    written = json.loads(output_json.read_text(encoding="utf-8"))
    assert written["executed_at"] == summary["executed_at"]
    assert written["auto_retrain_enabled"] is False
    assert written["drift_snapshot"]["snapshot_id"] == snap["snapshot_id"]


def test_run_daily_ops_skip_backup_still_persists_drift(tmp_path: Path):
    from scripts.ops.run_daily_ops import run_daily_ops

    db_path = tmp_path / "ops_skip_backup.db"
    _seed_ops_db(db_path)
    backup_dir = tmp_path / "backups"

    summary = run_daily_ops(
        db_path,
        backup_dir,
        now=datetime(2026, 5, 15, 17, 30, 0, tzinfo=VN_TZ),
        skip_backup=True,
    )

    assert summary["backup"] is None
    assert not backup_dir.exists()
    assert summary["drift_snapshot"]["snapshot_id"] >= 1
    assert summary["auto_retrain_enabled"] is False


def test_run_daily_ops_cli_returns_zero_and_writes_output_json(tmp_path: Path):
    from scripts.ops.run_daily_ops import main

    db_path = tmp_path / "ops_cli.db"
    _seed_ops_db(db_path)
    backup_dir = tmp_path / "backups"
    output_json = tmp_path / "cli_report.json"

    rc = main(
        [
            "--db-path",
            str(db_path),
            "--backup-dir",
            str(backup_dir),
            "--output-json",
            str(output_json),
        ]
    )

    assert rc == 0
    assert output_json.exists()
    payload = json.loads(output_json.read_text(encoding="utf-8"))
    assert payload["auto_retrain_enabled"] is False
    assert Path(payload["backup"]["backup_file"]).exists()


def test_portable_exit_bundle_dir_cleaned_and_documented():
    bundle_dir = PROJECT_ROOT / "artifacts" / "handover" / "portable_exit_bundle"
    readme = bundle_dir / "README.md"
    assert readme.exists(), "artifacts/handover/portable_exit_bundle/README.md must exist"

    readme_text = readme.read_text(encoding="utf-8")
    assert "export_portable_exit_bundle" in readme_text
    assert "verify_bundle_with_neutral_reader" in readme_text
    assert "/api/v1/ops/portable-exit" in readme_text

    for orphaned in (
        "export_manifest.json",
        "exit_manifest.json",
        "rules_and_model_manifest.json",
        "schema_ddl.json",
        "schema.sql",
    ):
        assert not (bundle_dir / orphaned).exists(), f"Orphaned partial bundle file must be removed: {orphaned}"

    gitignore_text = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "artifacts/handover/portable_exit_bundle/*" in gitignore_text
    assert "!artifacts/handover/portable_exit_bundle/README.md" in gitignore_text
