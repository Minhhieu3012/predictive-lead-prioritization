import json
from pathlib import Path

from src.security.incident_hold import (
    activate_emergency_hold,
    get_active_incident_hold,
    run_four_hour_incident_drill,
)
from tests.security_ops.test_plpt62_security_rbac import _headers, _login, security_client


def test_plpt87_incident_drill_writes_reports_and_releases_hold(tmp_path: Path):
    db_path = tmp_path / "plpt87-drill.db"
    report_dir = tmp_path / "reports"
    report = run_four_hour_incident_drill(
        db_path,
        triggered_by="test_admin",
        report_dir=report_dir,
    )

    json_path = report_dir / "incident_drill_report.json"
    markdown_path = report_dir / "incident_drill_report.md"
    persisted = json.loads(json_path.read_text(encoding="utf-8"))
    assert report["overall_status"] == "PASS"
    assert report["elapsed_hours"] <= 4
    assert report["phases"]["hour_0_1"]["api_export_freeze"] is True
    assert report["phases"]["hour_1_2"]["audit_log_count"] >= 2
    assert report["phases"]["hour_2_4"]["report_generated"] is True
    assert persisted["four_hour_sla_passed"] is True
    assert markdown_path.exists()
    assert "Hour 0–1" in markdown_path.read_text(encoding="utf-8")
    assert get_active_incident_hold(db_path) is None


def test_plpt87_incident_hold_freezes_serving_but_allows_audit_preservation(
    security_client,
):
    client, db_path = security_client
    admin = _login(client, "plpt87_freeze_admin", "ADMINISTRATOR")
    activate_emergency_hold(
        db_path,
        reason="PLPT-87 API freeze test",
        triggered_by="plpt87_freeze_admin",
    )

    frozen = client.get("/api/v1/workspace/queue", headers=_headers(admin))
    audit_export = client.get(
        "/api/v1/admin/audit-logs/export",
        headers=_headers(admin),
    )
    assert frozen.status_code == 200
    assert frozen.json()["locked"] is True
    assert frozen.json()["total"] == 0
    assert frozen.json()["items"] == []
    assert audit_export.status_code == 200
