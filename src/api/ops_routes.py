from __future__ import annotations

import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from src.security.auth import AuthContext
from src.security.rbac import is_rbac_enforced_on_v1, require_roles
from src.services.queue_service import get_db_path
from src.ops.backup_restore import restore_and_replay


PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKUP_DIR = (PROJECT_ROOT / "data" / "backups").resolve()
DRILL_DIR = PROJECT_ROOT / "data" / "recovery_drills"

router = APIRouter(prefix="/api/v1/ops", tags=["operations"])


class RecoveryDrillRequest(BaseModel):
    backup_file: str = Field(min_length=1, max_length=255)
    expected_sha256: str = Field(pattern=r"^[a-fA-F0-9]{64}$")


def _read_required_ledgers(db_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not db_path.is_file():
        raise HTTPException(
            status_code=409,
            detail={
                "code": "SOURCE_DATABASE_NOT_FOUND",
                "message": "Không tìm thấy database nguồn.",
            },
        )

    required_tables = ("blocked_accounts", "deletion_withdrawal_logs")

    try:
        with sqlite3.connect(str(db_path)) as conn:
            existing = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }

            missing = [name for name in required_tables if name not in existing]
            if missing:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "code": "LEDGER_NOT_READY",
                        "missing_tables": missing,
                        "message": (
                            "Thiếu ledger nguồn. API không tự tạo bảng rỗng "
                            "và không chạy recovery drill."
                        ),
                    },
                )

            conn.row_factory = sqlite3.Row
            restriction_rows = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM blocked_accounts"
                ).fetchall()
            ]
            deletion_rows = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM deletion_withdrawal_logs"
                ).fetchall()
            ]

            return restriction_rows, deletion_rows

    except sqlite3.Error as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Không thể đọc recovery ledger: {exc}",
        ) from exc


@router.post("/recovery-drill")
def run_recovery_drill(
    payload: RecoveryDrillRequest,
    auth: AuthContext | None = Depends(
        require_roles(
            {"ADMINISTRATOR"},
            enforce_flag_fn=is_rbac_enforced_on_v1,
        )
    ),
) -> dict[str, Any]:
    if auth is None:
        raise HTTPException(status_code=401, detail="Authentication required.")

    # Chỉ nhận tên file, tuyệt đối không nhận đường dẫn do client cung cấp.
    if Path(payload.backup_file).name != payload.backup_file:
        raise HTTPException(
            status_code=400,
            detail="backup_file chỉ được chứa tên file, không được chứa đường dẫn.",
        )

    if not re.fullmatch(r"[A-Za-z0-9_.-]+", payload.backup_file):
        raise HTTPException(
            status_code=400,
            detail="Tên file backup chứa ký tự không hợp lệ.",
        )

    backup_path = (BACKUP_DIR / payload.backup_file).resolve()

    if backup_path.parent != BACKUP_DIR:
        raise HTTPException(status_code=400, detail="Đường dẫn backup không hợp lệ.")

    if not backup_path.is_file():
        raise HTTPException(
            status_code=404,
            detail={
                "code": "BACKUP_NOT_FOUND",
                "message": "Không tìm thấy file backup trong data/backups.",
            },
        )

    source_db = Path(get_db_path()).resolve()
    restriction_rows, deletion_rows = _read_required_ledgers(source_db)

    # Mỗi drill sử dụng một database đích mới, không ghi đè DB nguồn.
    drill_id = uuid.uuid4().hex
    DRILL_DIR.mkdir(parents=True, exist_ok=True)
    target_db = DRILL_DIR / f"recovery_drill_{drill_id}.db"

    operator = auth.user_id

    try:
        result = restore_and_replay(
            backup_path,
            restriction_ledger=restriction_rows,
            deletion_ledger=deletion_rows,
            target_db_path=target_db,
            expected_sha256=payload.expected_sha256.lower(),
            operator=operator,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {
        **result,
        "drill_id": drill_id,
        "verification_scope": (
            "Chỉ xác minh các bản ghi có trong hai ledger đọc được từ database nguồn."
        ),
        "full_historical_ledger_coverage_verified": False,
        "perfect_machine_unlearning_claimed": False,
        "production_database_modified": False,
    }
