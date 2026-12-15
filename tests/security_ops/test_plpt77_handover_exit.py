"""Tests cho PLPT-77 (PLPT-91..94): Portable exit bundle, checksum SHA-256, neutral reader & kiểm tra S5-F08."""

import csv
from pathlib import Path
import sqlite3

from src.ops.portable_exit import export_portable_exit_bundle, verify_bundle_with_neutral_reader
from src.security.incident_hold import commit_local_emergency_block
from tests.control_fixtures.fixtures_data import create_clean_db, make_cf_row


def test_plpt77_portable_exit_manifest_and_neutral_reader(tmp_path: Path):
    db_path = tmp_path / "exit77.db"
    create_clean_db(
        db_path,
        [
            make_cf_row(
                enquiry_id="EX-001",
                account_key="ACCT-EX-1",
                product_family="Động cơ điện 3 pha tiếng Việt",
            )
        ],
    )
    export_dir = tmp_path / "bundle"
    manifest = export_portable_exit_bundle(db_path, export_dir)

    assert (export_dir / "export_manifest.json").exists()
    assert (export_dir / "exit_manifest.json").exists()
    assert (export_dir / "schema.sql").exists()
    assert (export_dir / "rules_and_model_manifest.json").exists()
    assert manifest["tables"]["clean_enquiries"]["sha256"]

    ver = verify_bundle_with_neutral_reader(export_dir)
    assert ver["verified"] is True
    assert ver["neutral_reader"] == "python_stdlib_only"
    assert ver["checksum_mismatches"] == []
    assert ver["row_count_mismatches"] == []
    assert ver["verified_files_count"] >= 4


def test_plpt94_handover_repo_hygiene_and_governance_links():
    project_root = Path(__file__).resolve().parents[2]
    assert not (project_root / ".vscode").exists()
    assert not (project_root / "structure.txt").exists()
    gitignore_text = (project_root / ".gitignore").read_text(encoding="utf-8")
    assert ".vscode/" in gitignore_text

    gov_readme = (project_root / "docs" / "governance" / "README.md").read_text(encoding="utf-8")
    assert "pilot_evidence_and_gate_g3_g4_dossier.md" in gov_readme
    assert "60_day_outcome_followup_plan.md" in gov_readme
    assert "vietnam_compliance_and_subprocessor_dossier.md" in gov_readme


def test_exit_omits_acknowledged_account_blocks_and_linked_outcomes(tmp_path: Path):
    db_path = tmp_path / "restricted.db"
    create_clean_db(db_path, [
        make_cf_row(enquiry_id="BLOCKED-01", account_key="ACCT-BLOCKED"),
        make_cf_row(enquiry_id="VISIBLE-01", account_key="ACCT-VISIBLE"),
    ])
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE raw_outcomes (enquiry_id TEXT, label TEXT)")
        conn.executemany("INSERT INTO raw_outcomes VALUES (?, ?)", [
            ("BLOCKED-01", "POSITIVE"), ("VISIBLE-01", "NEGATIVE"),
        ])
    commit_local_emergency_block(db_path, account_key="ACCT-BLOCKED", block_account=True)

    out_dir = tmp_path / "bundle"
    export_portable_exit_bundle(db_path, out_dir)

    for table in ("clean_enquiries", "raw_outcomes"):
        with (out_dir / f"{table}.csv").open(encoding="utf-8", newline="") as exported:
            assert [row["enquiry_id"] for row in csv.DictReader(exported)] == ["VISIBLE-01"]
    assert verify_bundle_with_neutral_reader(out_dir)["verified"]
