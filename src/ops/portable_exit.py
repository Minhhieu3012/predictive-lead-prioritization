"""Sprint 5 / OPS-08 / DEL-04: Portable Exit Export & Standard-Library Neutral Reader Verification."""

import contextlib
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

import pandas as pd

from src.rules.rules_engine import RULES_LABEL

VN_TZ = timezone(timedelta(hours=7))

EXPORTABLE_TABLES = (
    "clean_enquiries",
    "raw_outcomes",
    "merge_audit_log",
    "blocked_accounts",
    "deletion_withdrawal_logs",
    "staff_review_logs",
    "staff_override_logs",
    "shadow_score_logs",
    "recovery_audit_logs",
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_MANIFEST = PROJECT_ROOT / "artifacts" / "models" / "plpt-logreg-v1.0.0" / "manifest.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def export_portable_exit_bundle(
    db_path: str | Path,
    export_dir: str | Path,
    *,
    tables: tuple[str, ...] = EXPORTABLE_TABLES,
    model_manifest_path: str | Path | None = DEFAULT_MODEL_MANIFEST,
) -> dict[str, Any]:
    """
    OPS-08 & DEL-04 (PLPT-91): Xuất toàn bộ dữ liệu được phép, cấu trúc bảng (SQL + JSON),
    rules/model manifest và biên bản bàn giao ra định dạng trung lập (UTF-8 CSV + JSON)
    kèm SHA-256 từng file vào `export_manifest.json` (và giữ `exit_manifest.json` tương thích ngược).
    Tự động lọc bỏ mọi cột kết thúc bằng `_DO_NOT_USE`.
    """
    src_db = Path(db_path)
    if not src_db.exists():
        raise FileNotFoundError(f"Database not found: {src_db}")

    out_dir = Path(export_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    exported_files: dict[str, dict[str, Any]] = {}
    ddl_map: dict[str, str] = {}
    file_checksums: list[dict[str, Any]] = []

    with contextlib.closing(sqlite3.connect(str(src_db))) as conn:
        with conn:
            existing_tables = {
                row[0]: row[1]
                for row in conn.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type='table' AND sql IS NOT NULL"
                ).fetchall()
            }

            for table in tables:
                if table not in existing_tables:
                    continue
                ddl_map[table] = existing_tables[table]
                df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
                safe_cols = [c for c in df.columns if not str(c).endswith("_DO_NOT_USE")]
                safe_df = df[safe_cols]
                csv_path = out_dir / f"{table}.csv"
                safe_df.to_csv(csv_path, index=False, encoding="utf-8")
                sha = _sha256_file(csv_path)
                row_count = int(len(safe_df))
                exported_files[table] = {
                    "file": csv_path.name,
                    "row_count": row_count,
                    "columns": list(safe_cols),
                    "sha256": sha,
                }
                file_checksums.append(
                    {"file": csv_path.name, "kind": "table_csv", "row_count": row_count, "sha256": sha}
                )

    schema_json_path = out_dir / "schema_ddl.json"
    schema_json_path.write_text(json.dumps(ddl_map, indent=2, ensure_ascii=False), encoding="utf-8")
    file_checksums.append(
        {"file": schema_json_path.name, "kind": "schema_json", "row_count": len(ddl_map), "sha256": _sha256_file(schema_json_path)}
    )

    schema_sql_path = out_dir / "schema.sql"
    schema_sql_content = "\n\n".join(f"{sql.rstrip(';')};" for sql in ddl_map.values()) + ("\n" if ddl_map else "")
    schema_sql_path.write_text(schema_sql_content, encoding="utf-8")
    file_checksums.append(
        {"file": schema_sql_path.name, "kind": "schema_sql", "row_count": len(ddl_map), "sha256": _sha256_file(schema_sql_path)}
    )

    # Xuất rules & model manifest
    model_manifest_data: dict[str, Any] | None = None
    if model_manifest_path is not None and Path(model_manifest_path).exists():
        model_manifest_data = json.loads(Path(model_manifest_path).read_text(encoding="utf-8"))

    rules_and_model = {
        "active_rules_baseline": RULES_LABEL,
        "tier0_urgent_days_window": [0, 7],
        "stale_data_hold_hours": 24,
        "model_manifest": model_manifest_data,
    }
    rm_path = out_dir / "rules_and_model_manifest.json"
    rm_path.write_text(json.dumps(rules_and_model, indent=2, ensure_ascii=False), encoding="utf-8")
    file_checksums.append(
        {"file": rm_path.name, "kind": "rules_and_model_manifest", "row_count": 1, "sha256": _sha256_file(rm_path)}
    )

    manifest = {
        "exported_at": datetime.now(VN_TZ).replace(microsecond=0).isoformat(),
        "source_db": str(src_db),
        "format": "UTF-8 CSV + JSON (Neutral Portable Exit)",
        "tables": exported_files,
        "schema_file": schema_json_path.name,
        "schema_sql_file": schema_sql_path.name,
        "rules_and_model_file": rm_path.name,
        "files": file_checksums,
    }

    export_manifest_path = out_dir / "export_manifest.json"
    export_manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    # Giữ tương thích ngược với tên exit_manifest.json cũ
    exit_manifest_path = out_dir / "exit_manifest.json"
    exit_manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    manifest["manifest_file"] = str(export_manifest_path)
    manifest["export_manifest_file"] = str(export_manifest_path)
    manifest["exit_manifest_file"] = str(exit_manifest_path)
    return manifest


def verify_bundle_with_neutral_reader(export_dir: str | Path) -> dict[str, Any]:
    """
    OPS-08 (PLPT-92): Trình đọc kiểm chứng độc lập CHỈ DÙNG THƯ VIỆN CHUẨN PYTHON
    (không phụ thuộc pandas/FastAPI/SQLite) để xác minh UTF-8 tiếng Việt, số dòng và 100% SHA-256.
    """
    bundle_dir = Path(export_dir)
    manifest_path = bundle_dir / "export_manifest.json"
    if not manifest_path.exists():
        manifest_path = bundle_dir / "exit_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy export_manifest.json trong {bundle_dir}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    verified_files = 0
    checksum_mismatches: list[str] = []
    row_count_mismatches: list[str] = []

    for entry in manifest.get("files", []):
        fname = str(entry["file"])
        fpath = bundle_dir / fname
        if not fpath.exists():
            checksum_mismatches.append(f"MISSING:{fname}")
            continue
        actual_sha = _sha256_file(fpath)
        if actual_sha != entry.get("sha256"):
            checksum_mismatches.append(f"SHA_MISMATCH:{fname}")
            continue

        # Kiểm tra đọc sạch UTF-8 (tiếng Việt)
        if fpath.suffix.lower() == ".csv":
            with fpath.open("r", encoding="utf-8", newline="") as f:
                reader = csv.reader(f)
                _header = next(reader, None)
                actual_rows = sum(1 for _ in reader)
            if actual_rows != int(entry.get("row_count", -1)):
                row_count_mismatches.append(f"ROW_MISMATCH:{fname}:{actual_rows}!={entry.get('row_count')}")
        elif fpath.suffix.lower() == ".json":
            json.loads(fpath.read_text(encoding="utf-8"))
        else:
            fpath.read_text(encoding="utf-8")

        verified_files += 1

    ok = (verified_files > 0) and (len(checksum_mismatches) == 0) and (len(row_count_mismatches) == 0)
    return {
        "verified": ok,
        "neutral_reader": "python_stdlib_only",
        "manifest_used": manifest_path.name,
        "verified_files_count": verified_files,
        "checksum_mismatches": checksum_mismatches,
        "row_count_mismatches": row_count_mismatches,
    }
