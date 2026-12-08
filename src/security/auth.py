"""SEC-01 / PLPT-59 / PLPT-60: 5-Role HMAC-SHA256 Session Authentication, Revocation & Concurrency Control."""

import base64
import contextlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
from typing import Any

from fastapi import HTTPException

VN_TZ = timezone(timedelta(hours=7))
VALID_ENV_MODES = {"development", "evaluation", "production"}
DEFAULT_PLACEHOLDER_SECRET = "CHANGE_ME_LOCAL_DEV_PLACEHOLDER_ONLY"
MAX_CONCURRENT_SESSIONS = 5
MAX_INTERNAL_USERS = 20
GLOBAL_SCOPE_ROLES = {"ADMINISTRATOR", "DATA_STEWARD", "MODEL_REVIEWER"}
DEFAULT_SESSION_TTL_MINUTES = 480

VALID_ROLES = {
    "SALES_READER",
    "SUPERVISOR",
    "DATA_STEWARD",
    "MODEL_REVIEWER",
    "ADMINISTRATOR",
}


def get_env_mode() -> str:
    """SEC-06 / PLPT-55: Xác định môi trường vận hành (development | evaluation | production)."""
    mode = os.getenv("ENV_MODE", "development").strip().lower()
    if mode not in VALID_ENV_MODES:
        raise ValueError(f"ENV_MODE không hợp lệ: {mode}. Chỉ chấp nhận {sorted(VALID_ENV_MODES)}.")
    return mode


def get_session_ttl_minutes() -> int:
    raw = os.getenv("SESSION_TTL_MINUTES", str(DEFAULT_SESSION_TTL_MINUTES)).strip()
    try:
        val = int(raw)
        return val if val > 0 else DEFAULT_SESSION_TTL_MINUTES
    except ValueError:
        return DEFAULT_SESSION_TTL_MINUTES


def get_session_secret_key() -> str:
    """
    SEC-06 / PLPT-55: Đọc khóa bí mật phiên từ biến môi trường (tách khỏi tệp dữ liệu).
    Ở ENV_MODE=production bắt buộc cung cấp khóa thật >= 32 ký tự và khác placeholder.
    """
    mode = get_env_mode()
    secret = os.getenv("SESSION_SECRET_KEY", "").strip()
    if mode == "production":
        if not secret or secret == DEFAULT_PLACEHOLDER_SECRET or len(secret) < 32:
            raise RuntimeError(
                "ENV_MODE=production yêu cầu SESSION_SECRET_KEY thật (>= 32 ký tự, không dùng placeholder)."
            )
    return secret or DEFAULT_PLACEHOLDER_SECRET


def is_legacy_role_header_allowed() -> bool:
    """PLPT-59: Mặc định chặn header X-User-Role thô để chống giả mạo vai trò qua Direct URL."""
    return os.getenv("ALLOW_LEGACY_ROLE_HEADER", "false").strip().lower() in {"1", "true", "yes"}


def ensure_auth_tables(conn: sqlite3.Connection) -> None:
    """PLPT-59 / PLPT-60: Khởi tạo bảng revoked_sessions và security_audit_logs."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS revoked_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT,
            revoked_at TEXT NOT NULL,
            reason TEXT DEFAULT 'LOGOUT'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS internal_accounts (
            user_id TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            team_id TEXT,
            assigned_accounts_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'ACTIVE',
            password_hash TEXT,
            created_by TEXT DEFAULT 'ADMINISTRATOR',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    ia_cols = {r[1] for r in conn.execute("PRAGMA table_info(internal_accounts)").fetchall()}
    if "password_hash" not in ia_cols:
        conn.execute("ALTER TABLE internal_accounts ADD COLUMN password_hash TEXT")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS active_sessions (
            session_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            role TEXT NOT NULL,
            team_id TEXT,
            assigned_accounts_json TEXT NOT NULL DEFAULT '[]',
            issued_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        )
        """
    )
    active_cols = {r[1] for r in conn.execute("PRAGMA table_info(active_sessions)").fetchall()}
    if "team_id" not in active_cols:
        conn.execute("ALTER TABLE active_sessions ADD COLUMN team_id TEXT")
    if "assigned_accounts_json" not in active_cols:
        conn.execute("ALTER TABLE active_sessions ADD COLUMN assigned_accounts_json TEXT NOT NULL DEFAULT '[]'")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS security_audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            user_id TEXT,
            role TEXT,
            endpoint TEXT,
            status_code INTEGER,
            detail TEXT,
            created_at TEXT NOT NULL
        )
        """
    )


def record_security_audit_log(
    db_path: str | Path,
    *,
    event_type: str,
    user_id: str | None = None,
    role: str | None = None,
    endpoint: str | None = None,
    status_code: int | None = None,
    detail: str | None = None,
    now: datetime | None = None,
) -> None:
    p = Path(db_path)
    if not p.parent.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
    ts = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        with conn:
            ensure_auth_tables(conn)
            conn.execute(
                """
                INSERT INTO security_audit_logs (
                    event_type, user_id, role, endpoint, status_code, detail, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_type, user_id, role, endpoint, status_code, detail, ts),
            )
            conn.commit()


def is_session_revoked(db_path: str | Path | None, session_id: str) -> bool:
    if db_path is None:
        return False
    p = Path(db_path)
    if not p.exists():
        return False
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='revoked_sessions'"
        ).fetchone()
        if not has_tbl:
            return False
        row = conn.execute(
            "SELECT 1 FROM revoked_sessions WHERE session_id = ? LIMIT 1",
            (session_id,),
        ).fetchone()
        return row is not None


def mark_session_revoked(
    db_path: str | Path,
    session_id: str,
    *,
    user_id: str | None = None,
    reason: str = "LOGOUT",
    now: datetime | None = None,
) -> None:
    ts = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()
    with contextlib.closing(sqlite3.connect(str(db_path), timeout=30.0)) as conn:
        with conn:
            ensure_auth_tables(conn)
            conn.execute(
                """
                INSERT OR REPLACE INTO revoked_sessions (session_id, user_id, revoked_at, reason)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, user_id, ts, reason),
            )
            conn.commit()


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def sign_session_token(
    session_id: str,
    user_id: str,
    role: str,
    issued_at: datetime,
    expires_at: datetime,
    *,
    team_id: str | None = None,
    assigned_accounts: tuple[str, ...] | list[str] = (),
) -> str:
    """PLPT-59: Tạo token phiên ký HMAC-SHA256 (định dạng sn1.<payload_b64>.<sig_hex>)."""
    payload = {
        "sid": session_id,
        "uid": user_id,
        "role": role,
        "team_id": team_id,
        "accounts": [str(a).strip() for a in assigned_accounts if str(a).strip()],
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    secret = get_session_secret_key().encode("utf-8")
    sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"sn1.{payload_b64}.{sig}"


def verify_signed_session_token(
    token: str,
    *,
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> "AuthContext":
    """PLPT-59: Xác thực chữ ký HMAC-SHA256, TTL và bảng revoked_sessions."""
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "sn1":
        raise HTTPException(status_code=401, detail="Định dạng token phiên không hợp lệ.")
    _, payload_b64, sig = parts
    secret = get_session_secret_key().encode("utf-8")
    expected_sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise HTTPException(status_code=401, detail="Chữ ký token phiên HMAC-SHA256 không hợp lệ.")

    try:
        payload: dict[str, Any] = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Payload token phiên bị lỗi.") from exc

    sid = str(payload.get("sid") or "").strip()
    uid = str(payload.get("uid") or "").strip()
    role = str(payload.get("role") or "").strip().upper()
    exp_ts = payload.get("exp")

    if not sid or not uid or exp_ts is None:
        raise HTTPException(status_code=401, detail="Token phiên thiếu trường bắt buộc.")

    current_ts = int((now or datetime.now(VN_TZ)).timestamp())
    if int(exp_ts) <= current_ts:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn (stale/expired session).")

    if is_session_revoked(db_path, sid):
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã bị thu hồi (revoked session).")

    if role not in VALID_ROLES:
        raise HTTPException(status_code=403, detail=f"Vai trò không hợp lệ: {role}")

    team_id = str(payload.get("team_id") or "").strip() or None
    accts = tuple(str(a).strip() for a in (payload.get("accounts") or []) if str(a).strip())
    return AuthContext(user_id=uid, role=role, session_id=sid, team_id=team_id, assigned_accounts=accts)


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    role: str
    session_id: str | None = None
    team_id: str | None = None
    assigned_accounts: tuple[str, ...] = ()


@dataclass
class SessionRecord:
    session_id: str
    user_id: str
    role: str
    issued_at: datetime
    expires_at: datetime
    revoked: bool = False
    team_id: str | None = None
    assigned_accounts: tuple[str, ...] = ()


class SessionStore:
    """
    Quản lý phiên đăng nhập nội bộ theo ranh giới thí điểm RFP (Part 2):
    - Hỗ trợ 5 vai trò RBAC (`VALID_ROLES`).
    - Đồng bộ qua bảng SQLite `active_sessions` (WAL mode) khi có `db_path` để hỗ trợ multi-worker / restart.
    - Giới hạn tối đa `max_concurrent_sessions` phiên hoạt động đồng thời (mặc định 5).
    - Từ chối phiên hết hạn (stale session) hoặc phiên đã thu hồi với HTTP 401.
    """

    def __init__(
        self,
        max_concurrent_sessions: int = MAX_CONCURRENT_SESSIONS,
        db_path: str | Path | None = None,
    ) -> None:
        self.max_concurrent_sessions = max_concurrent_sessions
        self.db_path = db_path
        store_ref = self

        class _SyncSessionDict(dict):
            def clear(self) -> None:
                super().clear()
                eff_db = store_ref.db_path
                if eff_db is None:
                    try:
                        from src.services.queue_service import get_db_path
                        eff_db = get_db_path()
                    except Exception:
                        eff_db = None
                if eff_db is not None and Path(eff_db).exists():
                    with contextlib.closing(store_ref._connect_db(eff_db)) as conn:
                        with conn:
                            conn.execute("DELETE FROM active_sessions")
                            conn.commit()

        self._sessions: dict[str, SessionRecord] = _SyncSessionDict()

    def _connect_db(self, db_path: str | Path) -> sqlite3.Connection:
        p = Path(db_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(p), timeout=30.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
        except sqlite3.Error:
            pass
        ensure_auth_tables(conn)
        return conn

    def _prune_db_expired(self, conn: sqlite3.Connection, now: datetime) -> None:
        rows = conn.execute("SELECT session_id, expires_at FROM active_sessions").fetchall()
        expired_sids: list[str] = []
        for sid, exp_raw in rows:
            try:
                exp_dt = datetime.fromisoformat(str(exp_raw))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=VN_TZ)
                if exp_dt <= now:
                    expired_sids.append(str(sid))
            except Exception:
                expired_sids.append(str(sid))
        if expired_sids:
            conn.executemany("DELETE FROM active_sessions WHERE session_id = ?", [(s,) for s in expired_sids])
        conn.execute("DELETE FROM active_sessions WHERE session_id IN (SELECT session_id FROM revoked_sessions)")

    def _prune_expired(self, now: datetime, *, db_path: str | Path | None = None) -> None:
        expired_ids = [
            sid
            for sid, rec in self._sessions.items()
            if rec.revoked or rec.expires_at <= now
        ]
        for sid in expired_ids:
            self._sessions.pop(sid, None)

        eff_db = db_path if db_path is not None else self.db_path
        if eff_db is not None and Path(eff_db).exists():
            with contextlib.closing(self._connect_db(eff_db)) as conn:
                with conn:
                    self._prune_db_expired(conn, now)
                    conn.commit()

    def create_session(
        self,
        user_id: str,
        role: str,
        *,
        ttl_minutes: int | None = None,
        team_id: str | None = None,
        assigned_accounts: tuple[str, ...] | list[str] = (),
        db_path: str | Path | None = None,
        now: datetime | None = None,
    ) -> SessionRecord:
        effective_ttl = ttl_minutes if ttl_minutes is not None else get_session_ttl_minutes()
        norm_role = str(role or "").strip().upper()
        if norm_role not in VALID_ROLES:
            raise HTTPException(status_code=403, detail=f"Vai trò không hợp lệ: {norm_role}")

        norm_user = str(user_id or "").strip()
        if not norm_user:
            raise HTTPException(status_code=400, detail="Thiếu mã người dùng (user_id).")

        current = now or datetime.now(VN_TZ)
        if current.tzinfo is None:
            current = current.replace(tzinfo=VN_TZ)
        eff_db = db_path if db_path is not None else self.db_path

        sid = f"sn_{secrets.token_urlsafe(16)}"
        expires_at = current + timedelta(minutes=effective_ttl)
        norm_accts = tuple(str(a).strip() for a in assigned_accounts if str(a).strip())
        norm_team = str(team_id).strip() if team_id else None

        if eff_db is not None:
            with contextlib.closing(self._connect_db(eff_db)) as conn:
                with conn:
                    self._prune_db_expired(conn, current)
                    db_active = int(conn.execute("SELECT COUNT(*) FROM active_sessions").fetchone()[0])
                    if db_active >= self.max_concurrent_sessions:
                        raise HTTPException(
                            status_code=429,
                            detail=f"Vượt quá giới hạn {self.max_concurrent_sessions} phiên đăng nhập đồng thời.",
                        )
                    conn.execute(
                        """
                        INSERT INTO active_sessions (
                            session_id, user_id, role, team_id, assigned_accounts_json, issued_at, expires_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sid,
                            norm_user,
                            norm_role,
                            norm_team,
                            json.dumps(list(norm_accts), ensure_ascii=False),
                            current.isoformat(),
                            expires_at.isoformat(),
                        ),
                    )
                    conn.commit()
        else:
            self._prune_expired(current)
            if len(self._sessions) >= self.max_concurrent_sessions:
                raise HTTPException(
                    status_code=429,
                    detail=f"Vượt quá giới hạn {self.max_concurrent_sessions} phiên đăng nhập đồng thời.",
                )

        record = SessionRecord(
            session_id=sid,
            user_id=norm_user,
            role=norm_role,
            issued_at=current,
            expires_at=expires_at,
            revoked=False,
            team_id=norm_team,
            assigned_accounts=norm_accts,
        )
        self._sessions[sid] = record
        return record

    def issue_signed_session(
        self,
        user_id: str,
        role: str,
        *,
        ttl_minutes: int | None = None,
        team_id: str | None = None,
        assigned_accounts: tuple[str, ...] | list[str] = (),
        db_path: str | Path | None = None,
        now: datetime | None = None,
    ) -> tuple[SessionRecord, str]:
        record = self.create_session(
            user_id,
            role,
            ttl_minutes=ttl_minutes,
            team_id=team_id,
            assigned_accounts=assigned_accounts,
            db_path=db_path,
            now=now,
        )
        token = sign_session_token(
            record.session_id,
            record.user_id,
            record.role,
            record.issued_at,
            record.expires_at,
            team_id=record.team_id,
            assigned_accounts=record.assigned_accounts,
        )
        return record, token

    def validate_session(
        self,
        session_id: str,
        *,
        db_path: str | Path | None = None,
        now: datetime | None = None,
    ) -> AuthContext:
        eff_db = db_path if db_path is not None else self.db_path
        if is_session_revoked(eff_db, session_id):
            raise HTTPException(
                status_code=401,
                detail="Phiên đăng nhập đã bị thu hồi (revoked session).",
            )
        current = now or datetime.now(VN_TZ)
        if current.tzinfo is None:
            current = current.replace(tzinfo=VN_TZ)

        record = self._sessions.get(session_id)
        if record is not None:
            if record.revoked or record.expires_at <= current:
                raise HTTPException(
                    status_code=401,
                    detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn (stale/expired session).",
                )
            return AuthContext(
                user_id=record.user_id,
                role=record.role,
                session_id=record.session_id,
                team_id=record.team_id,
                assigned_accounts=record.assigned_accounts,
            )

        if eff_db is not None and Path(eff_db).exists():
            with contextlib.closing(self._connect_db(eff_db)) as conn:
                row = conn.execute(
                    "SELECT user_id, role, team_id, assigned_accounts_json, expires_at FROM active_sessions WHERE session_id = ? LIMIT 1",
                    (session_id,),
                ).fetchone()
                if row is not None:
                    exp_dt = datetime.fromisoformat(str(row[4]))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=VN_TZ)
                    if exp_dt > current:
                        try:
                            raw_accts = json.loads(row[3] or "[]")
                            accts_tuple = tuple(str(a).strip() for a in raw_accts if str(a).strip())
                        except Exception:
                            accts_tuple = ()
                        return AuthContext(
                            user_id=str(row[0]),
                            role=str(row[1]),
                            session_id=session_id,
                            team_id=str(row[2]).strip() if row[2] else None,
                            assigned_accounts=accts_tuple,
                        )

        raise HTTPException(
            status_code=401,
            detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn (stale/expired session).",
        )

    def revoke_session(
        self,
        session_id: str,
        *,
        db_path: str | Path | None = None,
        user_id: str | None = None,
        reason: str = "LOGOUT",
    ) -> bool:
        eff_db = db_path if db_path is not None else self.db_path
        record = self._sessions.get(session_id)
        if eff_db is not None:
            mark_session_revoked(
                eff_db,
                session_id,
                user_id=user_id or (record.user_id if record else None),
                reason=reason,
            )
            with contextlib.closing(self._connect_db(eff_db)) as conn:
                with conn:
                    conn.execute("DELETE FROM active_sessions WHERE session_id = ?", (session_id,))
                    conn.commit()
        if record is None:
            return eff_db is not None
        record.revoked = True
        self._sessions.pop(session_id, None)
        return True

    def active_session_count(
        self,
        *,
        db_path: str | Path | None = None,
        now: datetime | None = None,
    ) -> int:
        current = now or datetime.now(VN_TZ)
        if current.tzinfo is None:
            current = current.replace(tzinfo=VN_TZ)
        eff_db = db_path if db_path is not None else self.db_path
        if eff_db is not None and Path(eff_db).exists():
            with contextlib.closing(self._connect_db(eff_db)) as conn:
                with conn:
                    self._prune_db_expired(conn, current)
                    conn.commit()
                    return int(conn.execute("SELECT COUNT(*) FROM active_sessions").fetchone()[0])
        self._prune_expired(current)
        return len(self._sessions)


DEFAULT_SESSION_STORE = SessionStore(max_concurrent_sessions=MAX_CONCURRENT_SESSIONS)


def resolve_auth_context(
    x_user_role: str | None = None,
    x_user_id: str | None = None,
    x_session_expired: str | None = None,
    authorization: str | None = None,
    require_auth: bool = True,
    session_store: SessionStore | None = None,
    db_path: str | Path | None = None,
    now: datetime | None = None,
) -> AuthContext | None:
    if x_session_expired and x_session_expired.strip().lower() in {"1", "true", "yes"}:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn (stale/expired session).")

    if authorization:
        token = authorization.strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        if token.startswith("sn1."):
            return verify_signed_session_token(token, db_path=db_path, now=now)
        if session_store is not None and token.startswith("sn_"):
            return session_store.validate_session(token, db_path=db_path, now=now)
        if token.lower() in {"expired", "invalid", "stale"}:
            raise HTTPException(status_code=401, detail="Token phiên không hợp lệ hoặc đã hết hạn.")
        if is_legacy_role_header_allowed():
            legacy_role = ""
            if token.upper().startswith("ROLE:"):
                legacy_role = token[5:].strip().upper()
            elif token.upper() in VALID_ROLES:
                legacy_role = token.upper()
            if legacy_role:
                if legacy_role not in VALID_ROLES:
                    raise HTTPException(status_code=403, detail=f"Vai trò không hợp lệ: {legacy_role}")
                return AuthContext(user_id=(x_user_id or f"user_{legacy_role.lower()}").strip(), role=legacy_role)
        raise HTTPException(status_code=401, detail="Token phiên không hợp lệ hoặc chưa ký HMAC-SHA256.")

    role = (x_user_role or "").strip().upper()
    if role:
        if not is_legacy_role_header_allowed():
            raise HTTPException(
                status_code=401,
                detail="Chặn Direct URL: không chấp nhận header X-User-Role thô, yêu cầu Authorization Bearer HMAC-SHA256.",
            )
        if role not in VALID_ROLES:
            raise HTTPException(status_code=403, detail=f"Vai trò không hợp lệ: {role}")
        user_id = (x_user_id or f"user_{role.lower()}").strip()
        return AuthContext(user_id=user_id, role=role)

    if require_auth:
        raise HTTPException(
            status_code=401,
            detail="Thiếu thông tin xác thực phiên (Authorization: Bearer <token>).",
        )
    return None


def hash_password(password: str) -> str:
    """Băm mật khẩu bằng PBKDF2-HMAC-SHA256 kèm salt ngẫu nhiên 16 byte (chỉ dùng stdlib)."""
    raw_pw = str(password or "")
    if not raw_pw:
        raise ValueError("Mật khẩu không được rỗng.")
    salt = secrets.token_hex(16)
    iterations = 120_000
    dk = hashlib.pbkdf2_hmac("sha256", raw_pw.encode("utf-8"), salt.encode("ascii"), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Kiểm tra mật khẩu theo thời gian hằng số bằng hmac.compare_digest()."""
    if not password or not stored_hash:
        return False
    try:
        scheme, iter_str, salt, expected_hex = str(stored_hash).split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt.encode("ascii"), iterations)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def upsert_internal_account(
    db_path: str | Path,
    *,
    user_id: str,
    role: str,
    team_id: str | None = None,
    assigned_accounts: list[str] | tuple[str, ...] = (),
    status: str = "ACTIVE",
    password: str | None = None,
    created_by: str = "ADMINISTRATOR",
    now: datetime | None = None,
) -> dict[str, Any]:
    """PLPT-59 / Quyết định PO #1 & #2: Quản lý danh bạ 20 tài khoản nội bộ theo role, team_id & assigned_accounts."""
    norm_user = str(user_id or "").strip()
    norm_role = str(role or "").strip().upper()
    norm_status = str(status or "ACTIVE").strip().upper()
    if not norm_user:
        raise HTTPException(status_code=400, detail="Thiếu user_id.")
    if norm_role not in VALID_ROLES:
        raise HTTPException(status_code=403, detail=f"Vai trò không hợp lệ: {norm_role}")
    if norm_status not in {"ACTIVE", "REVOKED"}:
        raise HTTPException(status_code=400, detail=f"Trạng thái tài khoản không hợp lệ: {norm_status}")

    norm_team = str(team_id).strip() if team_id else None
    norm_accts = [str(a).strip() for a in assigned_accounts if str(a).strip()]
    ts = (now or datetime.now(VN_TZ)).astimezone(VN_TZ).replace(microsecond=0).isoformat()

    p = Path(db_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        with conn:
            ensure_auth_tables(conn)
            existing = conn.execute(
                "SELECT user_id, created_at, password_hash FROM internal_accounts WHERE user_id = ?",
                (norm_user,),
            ).fetchone()
            if existing is None and norm_status == "ACTIVE":
                active_cnt = int(
                    conn.execute("SELECT COUNT(*) FROM internal_accounts WHERE status = 'ACTIVE'").fetchone()[0]
                )
                if active_cnt >= MAX_INTERNAL_USERS:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Vượt quá giới hạn {MAX_INTERNAL_USERS} tài khoản nội bộ ACTIVE (RFP Part 2).",
                    )
            created_at = existing[1] if existing is not None else ts
            existing_pw_hash = existing[2] if existing is not None else None
            pw_hash = hash_password(password) if (password is not None and str(password) != "") else existing_pw_hash
            conn.execute(
                """
                INSERT OR REPLACE INTO internal_accounts (
                    user_id, role, team_id, assigned_accounts_json, status, password_hash, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (norm_user, norm_role, norm_team, json.dumps(norm_accts, ensure_ascii=False), norm_status, pw_hash, created_by, created_at, ts),
            )
            conn.commit()
    return {
        "user_id": norm_user,
        "role": norm_role,
        "team_id": norm_team,
        "assigned_accounts": norm_accts,
        "status": norm_status,
        "updated_at": ts,
    }


def verify_internal_account_password(db_path: str | Path, user_id: str, password: str | None) -> tuple[bool, bool]:
    """Trả về (has_password_hash, is_valid) mà không lộ password_hash ra ngoài."""
    p = Path(db_path)
    if not p.exists():
        return False, False
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='internal_accounts'"
        ).fetchone()
        if not has_tbl:
            return False, False
        ensure_auth_tables(conn)
        row = conn.execute(
            "SELECT password_hash FROM internal_accounts WHERE user_id = ? LIMIT 1",
            (user_id,),
        ).fetchone()
        if row is None or not row[0]:
            return False, False
        return True, verify_password(str(password or ""), str(row[0]))


def get_internal_account(db_path: str | Path, user_id: str) -> dict[str, Any] | None:
    p = Path(db_path)
    if not p.exists():
        return None
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='internal_accounts'"
        ).fetchone()
        if not has_tbl:
            return None
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM internal_accounts WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return None
        return {
            "user_id": row["user_id"],
            "role": row["role"],
            "team_id": row["team_id"],
            "assigned_accounts": json.loads(row["assigned_accounts_json"] or "[]"),
            "status": row["status"],
            "created_by": row["created_by"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }


def list_internal_accounts(db_path: str | Path) -> list[dict[str, Any]]:
    p = Path(db_path)
    if not p.exists():
        return []
    with contextlib.closing(sqlite3.connect(str(p), timeout=30.0)) as conn:
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='internal_accounts'"
        ).fetchone()
        if not has_tbl:
            return []
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM internal_accounts ORDER BY user_id ASC").fetchall()
        return [
            {
                "user_id": r["user_id"],
                "role": r["role"],
                "team_id": r["team_id"],
                "assigned_accounts": json.loads(r["assigned_accounts_json"] or "[]"),
                "status": r["status"],
                "created_by": r["created_by"],
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]


def filter_records_by_auth_scope(
    records: list[dict[str, Any]],
    *,
    role: str | None = None,
    team_id: str | None = None,
    assigned_accounts: tuple[str, ...] | list[str] = (),
) -> list[dict[str, Any]]:
    """
    Quyết định PO #2 (SEC 01):
    - ADMINISTRATOR, DATA_STEWARD, MODEL_REVIEWER giữ phạm vi toàn cục.
    - SALES_READER và SUPERVISOR lọc theo team_id và/hoặc assigned_accounts được gán.
    """
    norm_role = str(role or "").strip().upper()
    if not norm_role or norm_role in GLOBAL_SCOPE_ROLES:
        return records
    allowed_accts = {str(a).strip().upper() for a in assigned_accounts if str(a).strip()}
    norm_team = str(team_id or "").strip().upper()
    if not allowed_accts and not norm_team:
        return records

    filtered: list[dict[str, Any]] = []
    for row in records:
        if allowed_accts:
            acct = str(row.get("account_key") or "").strip().upper()
            if acct not in allowed_accts:
                continue
        if norm_team:
            has_team_col = ("team_id" in row) or ("assigned_team" in row)
            row_team = str(row.get("team_id") or row.get("assigned_team") or "").strip().upper()
            if has_team_col:
                # Fail-closed: nếu bản ghi có cột team_id/assigned_team mà rỗng hoặc khác đội -> chặn
                if row_team != norm_team:
                    continue
            elif not allowed_accts:
                # Fail-closed: nếu chỉ phân phạm vi theo team_id (không có assigned_accounts khớp rõ ràng)
                # mà bản ghi thiếu cột team_id -> chặn thay vì fail-open
                continue
        filtered.append(row)
    return filtered

