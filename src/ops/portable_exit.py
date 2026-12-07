"""Sprint 5 / OPS-08 / DEL-04 / DEL-06: Portable Exit Export & Neutral Reader Verification."""

from __future__ import annotations

import argparse
import contextlib
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from src.security.incident_hold import require_no_active_incident_hold

VN_TZ = timezone(timedelta(hours=7))

EXPORTABLE_TABLES: tuple[str, ...] = (
    "clean_enquiries",
    "outcome_events",
    "merge_audit_log",
    "blocked_accounts",
    "staff_override_logs",
    "exposure_logs",
    "shadow_scoring_logs",
    "daily_drift_snapshots",
    "security_audit_logs",
    "recovery_audit_logs",
)

PERMITTED_TABLES: tuple[str, ...] = (
    "clean_enquiries",
    "outcome_events",
    "merge_audit_log",
    "blocked_accounts",
    "staff_override_logs",
    "exposure_logs",
    "shadow_scoring_logs",
    "daily_drift_snapshots",
    "security_audit_logs",
    "recovery_audit_logs",
)


def _sha256_file(file_path: Path) -> str:
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _write_json(path: Path, payload: Any) -> tuple[int, str]:
    content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    path.write_text(content, encoding="utf-8")
    row_count = len(payload) if isinstance(payload, list) else 1
    return row_count, _sha256_file(path)


def _write_csv(path: Path, columns: list[str], rows: list[dict[str, Any]]) -> tuple[int, str]:
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if v is None else v) for k, v in row.items()})
    return len(rows), _sha256_file(path)


def _load_rules_config(rules_path: str | Path | None) -> Any:
    if rules_path is not None and Path(rules_path).exists():
        return json.loads(Path(rules_path).read_text(encoding="utf-8"))
    try:
        from src.rules import rules_engine

        return {
            "rules_baseline": getattr(rules_engine, "RULES_BASELINE", "RULES_BASELINE_V1"),
            "source": "src.rules.rules_engine",
        }
    except Exception:
        return {
            "rules_baseline": "RULES_BASELINE_V1",
            "source": "default_snapshot",
        }


def _load_model_manifest(model_manifest_path: str | Path | None) -> Any:
    default_path = Path("artifacts/models/plpt-logreg-v1.0.0/manifest.json")
    target = Path(model_manifest_path) if model_manifest_path is not None else default_path
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))
    return {
        "models": [],
        "conditional_ml_enabled": False,
        "source": "default_snapshot",
    }


def export_portable_exit_bundle(
    db_path: str | Path,
    export_dir: str | Path,
    *,
    tables: tuple[str, ...] = PERMITTED_TABLES,
    rules_path: str | Path | None = None,
    model_manifest_path: str | Path | None = None,
    release_tag: str = "v1.0.0-handover",
) -> dict[str, Any]:
    """
    PLPT-91 (DEL-04 / DEL-06 / OPS-08):
    Xuất toàn bộ bảng được phép, schema SQL, rules baseline và model manifest
    ra định dạng trung lập UTF-8 CSV + JSON kèm export_manifest.json (số dòng + SHA-256).
    Tự động lọc bỏ mọi cột kết thúc bằng `_DO_NOT_USE`.
    """
    src_db = Path(db_path)
    if not src_db.exists():
        raise FileNotFoundError(f"Database not found: {src_db}")
    require_no_active_incident_hold(src_db)

    out_dir = Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    exported_files: dict[str, dict[str, Any]] = {}
    manifest_artifacts: list[dict[str, Any]] = []
    ddl_map: dict[str, str] = {}
    ddl_statements: list[str] = []

    with contextlib.closing(sqlite3.connect(str(src_db))) as conn:
        conn.row_factory = sqlite3.Row
        with conn:
            existing_tables = {
                row["name"]: row["sql"]
                for row in conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
                ).fetchall()
            }

            for row in conn.execute(
                "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND type IN ('table', 'index', 'trigger', 'view')"
            ).fetchall():
                ddl_statements.append(row["sql"].strip().rstrip(";") + ";")

            for table in tables:
                if table not in existing_tables:
                    continue
                ddl_map[table] = existing_tables[table]
                pragma_rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
                safe_cols = [
                    r["name"] for r in pragma_rows if not str(r["name"]).endswith("_DO_NOT_USE")
                ]
                raw_rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                safe_rows = [{col: row[col] for col in safe_cols} for row in raw_rows]

                csv_path = out_dir / f"{table}.csv"
                json_path = out_dir / f"{table}.json"

                csv_count, csv_sha = _write_csv(csv_path, safe_cols, safe_rows)
                json_count, json_sha = _write_json(json_path, safe_rows)

                exported_files[table] = {
                    "file": csv_path.name,
                    "json_file": json_path.name,
                    "row_count": csv_count,
                    "columns": safe_cols,
                    "csv_sha256": csv_sha,
                    "json_sha256": json_sha,
                }
                manifest_artifacts.append(
                    {
                        "artifact": csv_path.name,
                        "table": table,
                        "format": "csv",
                        "encoding": "utf-8",
                        "row_count": csv_count,
                        "sha256": csv_sha,
                    }
                )
                manifest_artifacts.append(
                    {
                        "artifact": json_path.name,
                        "table": table,
                        "format": "json",
                        "encoding": "utf-8",
                        "row_count": json_count,
                        "sha256": json_sha,
                    }
                )

    schema_sql_path = out_dir / "schema.sql"
    schema_sql_text = ("\n\n".join(ddl_statements) + "\n") if ddl_statements else "-- empty schema\n"
    schema_sql_path.write_text(schema_sql_text, encoding="utf-8")
    manifest_artifacts.append(
        {
            "artifact": schema_sql_path.name,
            "format": "sql",
            "encoding": "utf-8",
            "row_count": len(ddl_statements),
            "sha256": _sha256_file(schema_sql_path),
        }
    )

    schema_json_path = out_dir / "schema_ddl.json"
    schema_json_count, schema_json_sha = _write_json(schema_json_path, ddl_map)
    manifest_artifacts.append(
        {
            "artifact": schema_json_path.name,
            "format": "json",
            "encoding": "utf-8",
            "row_count": schema_json_count,
            "sha256": schema_json_sha,
        }
    )

    rules_path_out = out_dir / "rules_config.json"
    rules_count, rules_sha = _write_json(rules_path_out, _load_rules_config(rules_path))
    manifest_artifacts.append(
        {
            "artifact": rules_path_out.name,
            "format": "json",
            "encoding": "utf-8",
            "row_count": rules_count,
            "sha256": rules_sha,
        }
    )

    model_path_out = out_dir / "model_manifest.json"
    model_count, model_sha = _write_json(model_path_out, _load_model_manifest(model_manifest_path))
    manifest_artifacts.append(
        {
            "artifact": model_path_out.name,
            "format": "json",
            "encoding": "utf-8",
            "row_count": model_count,
            "sha256": model_sha,
        }
    )

    manifest = {
        "release_tag": release_tag,
        "exported_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
        "source_db": str(src_db),
        "encoding": "utf-8",
        "format": "UTF-8 CSV + JSON (Neutral Portable Exit)",
        "tables": exported_files,
        "schema_file": schema_json_path.name,
        "schema_sql_file": schema_sql_path.name,
        "rules_file": rules_path_out.name,
        "model_manifest_file": model_path_out.name,
        "artifacts": manifest_artifacts,
    }

    export_manifest_path = out_dir / "export_manifest.json"
    export_manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    legacy_manifest_path = out_dir / "exit_manifest.json"
    legacy_manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    manifest["manifest_file"] = str(export_manifest_path)
    return manifest


def verify_bundle_with_neutral_reader(bundle_dir: str | Path) -> dict[str, Any]:
    """
    PLPT-92 (OPS-08):
    Trình đọc kiểm chứng độc lập chỉ dùng thư viện chuẩn Python (csv, json, hashlib, pathlib).
    Xác minh mọi file đọc sạch tiếng Việt UTF-8, khớp số dòng và khớp 100% SHA-256 checksum.
    """
    base = Path(bundle_dir)
    manifest_path = base / "export_manifest.json"
    if not manifest_path.is_file():
        manifest_path = base / "exit_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing export_manifest.json in {base}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = manifest.get("artifacts", [])
    if not artifacts:
        raise ValueError("export_manifest.json contains no artifacts")

    verified_files: list[str] = []
    for entry in artifacts:
        rel_name = entry["artifact"]
        expected_sha = entry["sha256"]
        expected_rows = int(entry["row_count"])
        fmt = entry["format"]

        file_path = base / rel_name
        if not file_path.is_file():
            raise FileNotFoundError(f"Missing exported artifact: {rel_name}")

        raw_bytes = file_path.read_bytes()
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch on {rel_name}: expected {expected_sha}, got {actual_sha}"
            )

        decoded_text = raw_bytes.decode("utf-8")

        if fmt == "csv":
            with file_path.open("r", encoding="utf-8", newline="") as f:
                actual_rows = len(list(csv.DictReader(f)))
        elif fmt == "json":
            parsed = json.loads(decoded_text)
            actual_rows = len(parsed) if isinstance(parsed, list) else 1
        elif fmt == "sql":
            statements = [
                s.strip()
                for s in decoded_text.split(";")
                if s.strip() and not s.strip().startswith("--")
            ]
            actual_rows = len(statements)
        else:
            raise ValueError(f"Unsupported format '{fmt}' in {rel_name}")

        if actual_rows != expected_rows:
            raise ValueError(
                f"Row count mismatch on {rel_name}: expected {expected_rows}, got {actual_rows}"
            )

        verified_files.append(rel_name)

    return {
        "valid": True,
        "bundle_dir": str(base),
        "verified_artifacts": len(verified_files),
        "files": verified_files,
        "checksum_match_rate": 1.0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Single-command Portable Exit Export & Neutral Reader Verification (PLPT-91 / PLPT-92)"
    )
    parser.add_argument("--db", type=Path, help="Path to SQLite SQLite database")
    parser.add_argument("--out", type=Path, default=None, help="Output bundle directory")
    parser.add_argument("--rules", type=Path, default=None, help="Optional rules baseline JSON path")
    parser.add_argument("--models", type=Path, default=None, help="Optional model manifest JSON path")
    parser.add_argument("--tag", type=str, default="v1.0.0-handover", help="Handover release tag")
    parser.add_argument("--verify-only", type=Path, default=None, help="Verify an existing bundle directory")
    args = parser.parse_args()

    if args.verify_only:
        print(json.dumps(verify_bundle_with_neutral_reader(args.verify_only), indent=2, ensure_ascii=False))
        return

    if not args.db:
        parser.error("--db is required unless --verify-only is used")

    out_dir = args.out
    if out_dir is None:
        ts = datetime.now(VN_TZ).strftime("%Y%m%d_%H%M%S")
        out_dir = Path("exports") / f"portable_exit_{ts}"

    manifest = export_portable_exit_bundle(
        db_path=args.db,
        export_dir=out_dir,
        rules_path=args.rules,
        model_manifest_path=args.models,
        release_tag=args.tag,
    )
    verification = verify_bundle_with_neutral_reader(out_dir)
    print(
        json.dumps(
            {"manifest_file": manifest["manifest_file"], "verification": verification},
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()