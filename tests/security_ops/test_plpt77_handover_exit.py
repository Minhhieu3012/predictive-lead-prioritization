"""CLI exit behavior for the portable handover bundle."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from src.security.incident_hold import activate_emergency_hold

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CLI_CODE = "from src.ops.portable_exit import main; main()"


def _run_cli(*args: str | Path) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-c", CLI_CODE, *(str(arg) for arg in args)],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def _create_database(path: Path) -> None:
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE clean_enquiries (enquiry_id TEXT PRIMARY KEY, note TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO clean_enquiries (enquiry_id, note) VALUES (?, ?)",
            ("ENQ-HANDOVER-001", "synthetic handover row"),
        )


def _create_bundle(tmp_path: Path) -> Path:
    database = tmp_path / "source.db"
    bundle = tmp_path / "bundle"
    _create_database(database)

    result = _run_cli("--db", database, "--out", bundle)
    assert result.returncode == 0, result.stderr
    return bundle


def test_plpt77_handover_exit_cli_exports_and_reports_verified_bundle(tmp_path: Path):
    """CLI success exits 0 and prints JSON confirming a valid exported bundle."""
    database = tmp_path / "source.db"
    bundle = tmp_path / "bundle"
    _create_database(database)

    result = _run_cli("--db", database, "--out", bundle, "--tag", "test-handover")

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    verification = output["verification"]
    assert verification["valid"] is True
    assert verification["checksum_match_rate"] == 1.0
    assert verification["verified_artifacts"] > 0
    assert (bundle / "export_manifest.json").is_file()


def test_plpt77_handover_exit_cli_verify_only_reports_success(tmp_path: Path):
    """CLI verify-only exits 0 and reports successful neutral-reader verification."""
    bundle = _create_bundle(tmp_path)

    result = _run_cli("--verify-only", bundle)

    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["valid"] is True
    assert output["checksum_match_rate"] == 1.0
    assert output["verified_artifacts"] > 0


def test_plpt77_handover_exit_cli_requires_database_or_verify_only():
    """Missing both CLI modes is an argparse usage error with exit code 2."""
    result = _run_cli()

    assert result.returncode == 2
    assert "--db is required unless --verify-only is used" in result.stderr


def test_plpt77_handover_exit_cli_reports_missing_manifest(tmp_path: Path):
    """Verifying a bundle without either manifest fails with exit code 1."""
    result = _run_cli("--verify-only", tmp_path / "missing-bundle")

    assert result.returncode == 1
    assert "FileNotFoundError" in result.stderr
    assert "Missing export_manifest.json" in result.stderr


def test_plpt77_handover_exit_cli_rejects_checksum_mismatch(tmp_path: Path):
    """A changed export artifact fails verification with exit code 1."""
    bundle = _create_bundle(tmp_path)
    artifact = bundle / "clean_enquiries.csv"
    artifact.write_text(artifact.read_text(encoding="utf-8") + "tampered\n", encoding="utf-8")

    result = _run_cli("--verify-only", bundle)

    assert result.returncode == 1
    assert "SHA-256 mismatch on clean_enquiries.csv" in result.stderr


def test_plpt77_handover_exit_cli_blocks_export_during_active_incident_hold(
    tmp_path: Path,
):
    """An active incident hold blocks export and exits with an explicit error."""
    database = tmp_path / "held.db"
    _create_database(database)
    activate_emergency_hold(
        database,
        reason="Synthetic test incident",
        triggered_by="test_operator",
    )

    result = _run_cli("--db", database, "--out", tmp_path / "blocked-export")

    assert result.returncode == 1
    assert "thao tác xuất dữ liệu" in result.stderr
