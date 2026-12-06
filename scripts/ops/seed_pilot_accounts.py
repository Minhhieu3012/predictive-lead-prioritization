"""OPS-01 / Gate G2: Idempotent seeding script for the 20 Pilot internal accounts."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.security.auth import (
    MAX_INTERNAL_USERS,
    get_env_mode,
    get_internal_account,
    list_internal_accounts,
    record_security_audit_log,
    upsert_internal_account,
)
from src.services.queue_service import get_db_path

DEFAULT_DIRECTORY_PATH = PROJECT_ROOT / "artifacts" / "gate_g2" / "pilot_20_accounts_directory.json"
ENV_SEED_PASSWORD_VAR = "PILOT_SEED_INITIAL_PASSWORD"
MIN_PRODUCTION_PASSWORD_LEN = 12


def _resolve_account_password(
    user_id: str,
    *,
    env_mode: str,
    ephemeral_dev_password: str | None,
) -> tuple[str, str]:
    """
    Xác định mật khẩu khởi tạo mà KHÔNG hardcode mật khẩu production trong git:
    1. Ưu tiên biến môi trường riêng `PILOT_PASSWORD_<USER_ID_UPPER>`.
    2. Sau đó biến môi trường chung `PILOT_SEED_INITIAL_PASSWORD`.
    3. Ở ENV_MODE=production: bắt buộc có biến môi trường hợp lệ (>= 12 ký tự), từ chối mật khẩu tạm dev.
    4. Ở development/evaluation: dùng mật khẩu tạm sinh ngẫu nhiên theo phiên chạy kèm cờ yêu cầu đổi khi kích hoạt.
    """
    per_user_var = f"PILOT_PASSWORD_{user_id.upper()}"
    per_user_pw = os.getenv(per_user_var, "").strip()
    if per_user_pw:
        if env_mode == "production" and len(per_user_pw) < MIN_PRODUCTION_PASSWORD_LEN:
            raise RuntimeError(
                f"ENV_MODE=production yêu cầu {per_user_var} dài >= {MIN_PRODUCTION_PASSWORD_LEN} ký tự."
            )
        return per_user_pw, f"env:{per_user_var}"

    shared_pw = os.getenv(ENV_SEED_PASSWORD_VAR, "").strip()
    if shared_pw:
        if env_mode == "production" and len(shared_pw) < MIN_PRODUCTION_PASSWORD_LEN:
            raise RuntimeError(
                f"ENV_MODE=production yêu cầu {ENV_SEED_PASSWORD_VAR} dài >= {MIN_PRODUCTION_PASSWORD_LEN} ký tự."
            )
        return shared_pw, f"env:{ENV_SEED_PASSWORD_VAR}"

    if env_mode == "production":
        raise RuntimeError(
            f"ENV_MODE=production từ chối mật khẩu tạm dev; cần cấu hình {ENV_SEED_PASSWORD_VAR} "
            f"(hoặc PILOT_PASSWORD_<USER_ID>) qua biến môi trường."
        )

    dev_pw = ephemeral_dev_password or secrets.token_urlsafe(16)
    return dev_pw, "dev_ephemeral_generated"


def seed_pilot_accounts(
    db_path: str | Path | None = None,
    *,
    directory_path: str | Path | None = None,
    created_by: str = "PILOT_SEED_SCRIPT",
    rotate_existing_passwords: bool = False,
) -> dict[str, Any]:
    """
    Nạp idempotent toàn bộ 20 tài khoản Pilot từ `pilot_20_accounts_directory.json` vào bảng
    `internal_accounts` thông qua `upsert_internal_account`.
    - Không hardcode mật khẩu production trong mã nguồn.
    - Chạy lặp lại nhiều lần giữ nguyên đúng 20 tài khoản ACTIVE (không trùng lặp, không vi phạm trần 20 user).
    """
    target_db = Path(db_path) if db_path is not None else get_db_path()
    dir_file = Path(directory_path) if directory_path is not None else DEFAULT_DIRECTORY_PATH
    if not dir_file.exists():
        raise FileNotFoundError(f"Không tìm thấy danh bạ tài khoản Pilot: {dir_file}")

    directory_data = json.loads(dir_file.read_text(encoding="utf-8"))
    accounts = directory_data.get("accounts") or []
    max_named = int(directory_data.get("max_named_users", MAX_INTERNAL_USERS))
    if len(accounts) > MAX_INTERNAL_USERS or len(accounts) > max_named:
        raise ValueError(
            f"Danh bạ chứa {len(accounts)} tài khoản, vượt trần {min(MAX_INTERNAL_USERS, max_named)} người dùng."
        )

    env_mode = get_env_mode()
    # Một mật khẩu tạm ngẫu nhiên theo phiên chạy cho dev nếu chưa đặt env var
    ephemeral_dev_pw = None if env_mode == "production" else secrets.token_urlsafe(16)

    created_count = 0
    updated_count = 0
    password_sources: set[str] = set()
    seeded_user_ids: list[str] = []

    for acct in accounts:
        user_id = str(acct["user_id"]).strip()
        role = str(acct["role"]).strip().upper()
        team_id = acct.get("team_id")
        assigned_accounts = list(acct.get("assigned_accounts") or [])
        status = str(acct.get("status", "ACTIVE")).strip().upper()

        existing = get_internal_account(target_db, user_id)
        if existing is None or rotate_existing_passwords:
            pw_to_set, pw_src = _resolve_account_password(
                user_id,
                env_mode=env_mode,
                ephemeral_dev_password=ephemeral_dev_pw,
            )
            password_sources.add(pw_src)
        else:
            pw_to_set = None
            password_sources.add("preserved_existing_hash")

        upsert_internal_account(
            target_db,
            user_id=user_id,
            role=role,
            team_id=team_id,
            assigned_accounts=assigned_accounts,
            status=status,
            password=pw_to_set,
            created_by=created_by,
        )
        seeded_user_ids.append(user_id)
        if existing is None:
            created_count += 1
        else:
            updated_count += 1

    all_accounts = list_internal_accounts(target_db)
    active_count = sum(1 for a in all_accounts if a.get("status") == "ACTIVE")
    must_change = True

    record_security_audit_log(
        target_db,
        event_type="PILOT_ACCOUNTS_SEEDED",
        user_id=created_by,
        role="ADMINISTRATOR",
        endpoint="scripts/ops/seed_pilot_accounts.py",
        status_code=200,
        detail=(
            f"seeded={len(seeded_user_ids)}, created={created_count}, updated={updated_count}, "
            f"active_total={active_count}, env_mode={env_mode}, "
            f"must_change_password_on_activation={must_change}"
        ),
    )

    return {
        "status": "SEEDED",
        "db_path": str(target_db),
        "directory_path": str(dir_file),
        "env_mode": env_mode,
        "total_accounts_in_directory": len(accounts),
        "seeded_count": len(seeded_user_ids),
        "created_count": created_count,
        "updated_count": updated_count,
        "active_accounts_total": active_count,
        "password_sources": sorted(password_sources),
        "must_change_password_on_activation": must_change,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Nạp idempotent 20 tài khoản Pilot vào bảng internal_accounts (không hardcode mật khẩu)."
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Đường dẫn tệp SQLite đích (mặc định đọc DATABASE_PATH hoặc data/songnhat.db).",
    )
    parser.add_argument(
        "--directory",
        type=str,
        default=str(DEFAULT_DIRECTORY_PATH),
        help="Đường dẫn tệp JSON danh bạ 20 tài khoản Pilot.",
    )
    parser.add_argument(
        "--rotate-existing-passwords",
        action="store_true",
        help="Đặt lại mật khẩu cho cả các tài khoản đã tồn tại (mặc định giữ nguyên hash cũ).",
    )
    args = parser.parse_args(argv)

    summary = seed_pilot_accounts(
        db_path=args.db_path,
        directory_path=args.directory,
        rotate_existing_passwords=args.rotate_existing_passwords,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
