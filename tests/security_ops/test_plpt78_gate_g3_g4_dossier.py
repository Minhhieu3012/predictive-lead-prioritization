"""Tests cho PLPT-78 (PLPT-82): Kiểm tra đủ bằng chứng Gate G3/G4 DEL-03/SEC-05 & tài liệu governance."""

import json
from pathlib import Path

from scripts.audit.generate_gate_g3_dossier import build_gate_g3_g4_evidence_dossier


def test_plpt78_gate_g3_g4_dossier_and_docs_completeness(tmp_path: Path):
    project_root = Path(__file__).resolve().parents[2]
    out_json = tmp_path / "gate_g3_g4_evidence_dossier.json"
    dossier = build_gate_g3_g4_evidence_dossier(project_root=project_root, output_path=out_json)

    assert out_json.exists()
    loaded = json.loads(out_json.read_text(encoding="utf-8"))
    tech = loaded["gate_g3_technical_evidence"]
    assert tech["control_fixtures_status"] == "PASSED"
    assert tech["control_fixtures_passed"] == 40
    assert tech["workspace_latency_sla"]["target_p95_seconds"] == 3.0
    assert tech["batch_scoring_sla"]["target_minutes"] == 15
    assert tech["batch_scoring_sla"]["auto_retrain_enabled"] is False
    assert len(loaded["sec_05_review_checklist"]) >= 4

    assert (project_root / "docs" / "governance" / "60_day_outcome_followup_plan.md").exists()
    assert (project_root / "docs" / "governance" / "pilot_evidence_and_gate_g3_g4_dossier.md").exists()
    assert (project_root / "docs" / "governance" / "vietnam_compliance_and_subprocessor_dossier.md").exists()
