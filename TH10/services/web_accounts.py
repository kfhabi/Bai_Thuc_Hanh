"""Persistent web accounts and short-lived, server-side browser sessions."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Lock
import time


SESSION_SECONDS = 8 * 60 * 60
COOKIE_NAME = "th10_session"
PASSWORD_ROUNDS = 600_000
USERNAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{2,31}")
LOGIN_WINDOW_SECONDS = 60
LOGIN_ATTEMPTS = 10


class AccountError(ValueError):
    def __init__(self, status, error, detail):
        super().__init__(detail)
        self.status = status
        self.error = error


def validate_username(username):
    if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
        raise AccountError(400, "invalid_input", "Tên tài khoản cần 3–32 ký tự, gồm chữ, số, dấu chấm, gạch dưới hoặc gạch nối.")
    return username


def validate_password(password):
    if not isinstance(password, str) or not 10 <= len(password) <= 128 or not password.strip():
        raise AccountError(400, "invalid_input", "Mật khẩu cần 10–128 ký tự và không được để trống.")
    return password


def password_digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ROUNDS)


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def account_public(row):
    return {
        "id": row["id"],
        "username": row["username"],
        "role": row["role"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def accounts_initialized(path):
    path = Path(path)
    if not path.is_file():
        return False
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        table = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'accounts'").fetchone()
        return bool(table and conn.execute("SELECT 1 FROM accounts WHERE role = 'admin'").fetchone())


class AccountStore:
    def __init__(self, path, admin_username, admin_password, operator_username, operator_password):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn, conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                role TEXT NOT NULL CHECK (role IN ('admin', 'operator')),
                enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                credential_version INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )""")
            conn.execute("BEGIN IMMEDIATE")
            if conn.execute("SELECT 1 FROM accounts WHERE role = 'admin'").fetchone() is None:
                self.insert(conn, admin_username, admin_password, "admin")
                self.insert(conn, operator_username, operator_password, "operator")
        self.dummy_salt = secrets.token_bytes(16)

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        return conn

    def insert(self, conn, username, password, role):
        username = validate_username(username)
        password = validate_password(password)
        salt = secrets.token_bytes(16)
        now = timestamp()
        try:
            cur = conn.execute("""INSERT INTO accounts
                (username, role, enabled, salt, password_hash, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?, ?, ?)""", (username, role, salt, password_digest(password, salt), now, now))
        except sqlite3.IntegrityError as exc:
            raise AccountError(409, "username_taken", "Tên tài khoản đã tồn tại.") from exc
        return account_public(conn.execute("SELECT * FROM accounts WHERE id = ?", (cur.lastrowid,)).fetchone())

    def authenticate(self, username, password):
        if not isinstance(username, str) or not isinstance(password, str) or len(password) > 128:
            return None
        with closing(self.connect()) as conn:
            row = conn.execute("SELECT * FROM accounts WHERE username = ?", (username,)).fetchone()
        digest = password_digest(password, row["salt"] if row else self.dummy_salt)
        if row is None or not hmac.compare_digest(digest, row["password_hash"]) or not row["enabled"]:
            return None
        return row

    def session_account(self, account_id, credential_version):
        with closing(self.connect()) as conn:
            row = conn.execute("""SELECT id, username, role, enabled, created_at, updated_at FROM accounts
                WHERE id = ? AND credential_version = ? AND enabled = 1""", (account_id, credential_version)).fetchone()
        return account_public(row) if row else None

    def list(self):
        with closing(self.connect()) as conn:
            return [account_public(row) for row in conn.execute("SELECT * FROM accounts ORDER BY role, username COLLATE NOCASE")]

    def create(self, body):
        if body.get("role", "operator") != "operator":
            raise AccountError(403, "protected_account", "Chỉ được tạo tài khoản vận hành.")
        with closing(self.connect()) as conn, conn:
            return self.insert(conn, body.get("username"), body.get("password"), "operator")

    def editable(self, conn, account_id):
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if row is None:
            raise AccountError(404, "account_not_found", "Tài khoản không tồn tại.")
        if row["role"] != "operator":
            raise AccountError(403, "protected_account", "Không thể thay đổi tài khoản quản trị gốc.")
        return row

    def update(self, account_id, body):
        if set(body) - {"username", "password", "enabled"} or not body:
            raise AccountError(400, "invalid_input", "Chỉ được đổi tên, mật khẩu hoặc trạng thái tài khoản.")
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            current = self.editable(conn, account_id)
            username = validate_username(body.get("username", current["username"]))
            enabled = body.get("enabled", bool(current["enabled"]))
            if not isinstance(enabled, bool):
                raise AccountError(400, "invalid_input", "Trạng thái tài khoản phải có giá trị đúng hoặc sai.")
            salt, digest = current["salt"], current["password_hash"]
            if "password" in body:
                salt = secrets.token_bytes(16)
                digest = password_digest(validate_password(body["password"]), salt)
            changed = username != current["username"] or enabled != bool(current["enabled"]) or "password" in body
            try:
                conn.execute("""UPDATE accounts SET username = ?, enabled = ?, salt = ?, password_hash = ?,
                    credential_version = credential_version + ?, updated_at = ? WHERE id = ?""",
                    (username, int(enabled), salt, digest, int(changed), timestamp(), account_id))
            except sqlite3.IntegrityError as exc:
                raise AccountError(409, "username_taken", "Tên tài khoản đã tồn tại.") from exc
            return account_public(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())

    def delete(self, account_id):
        with closing(self.connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            self.editable(conn, account_id)
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))


@dataclass(frozen=True)
class Session:
    account_id: int
    credential_version: int
    expires_at: float


class BrowserAuth:
    def __init__(self, accounts):
        self.accounts = accounts
        self.sessions = {}
        self.login_attempts = {}
        self.lock = Lock()

    def login(self, username, password, peer):
        now = time.monotonic()
        with self.lock:
            self.login_attempts = {key: item for key, item in self.login_attempts.items() if item[0] > now}
            deadline, attempts = self.login_attempts.get(peer, (now + LOGIN_WINDOW_SECONDS, 0))
            if attempts >= LOGIN_ATTEMPTS:
                raise AccountError(429, "too_many_attempts", "Bạn đã thử đăng nhập quá nhiều lần. Vui lòng thử lại sau một phút.")
            self.login_attempts[peer] = (deadline, attempts + 1)
        row = self.accounts.authenticate(username, password)
        if row is None:
            return None
        token = secrets.token_urlsafe(32)
        now = time.monotonic()
        with self.lock:
            current = self.login_attempts.get(peer)
            if current and current[0] == deadline:
                self.login_attempts[peer] = (deadline, max(0, current[1] - 1))
            self.sessions = {key: session for key, session in self.sessions.items() if session.expires_at > now}
            self.sessions[token] = Session(row["id"], row["credential_version"], now + SESSION_SECONDS)
        return token, account_public(row)

    def principal(self, token):
        if not token:
            return None
        with self.lock:
            session = self.sessions.get(token)
        if session is None:
            return None
        if session.expires_at > time.monotonic():
            account = self.accounts.session_account(session.account_id, session.credential_version)
            if account is not None:
                return account
        self.logout(token)
        return None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(token, None)


def load_browser_auth(path, *, demo=False):
    """Seed an account database on first run; existing users are never overwritten by environment variables."""
    path = Path(path)
    admin_password = os.environ.get("TH10_ADMIN_PASSWORD", "AdminDemo2026!" if demo else "")
    operator_password = os.environ.get("TH10_OPERATOR_PASSWORD", "OperatorDemo2026!" if demo else "")
    admin_username = os.environ.get("TH10_ADMIN_USERNAME", "admin")
    operator_username = os.environ.get("TH10_OPERATOR_USERNAME", "operator")
    if not accounts_initialized(path):
        if not admin_password and not operator_password:
            return None
        validate_password(admin_password)
        validate_password(operator_password)
        validate_username(admin_username)
        validate_username(operator_username)
        if admin_username.casefold() == operator_username.casefold():
            raise ValueError("Tên tài khoản quản trị và vận hành phải khác nhau.")
        if admin_password == operator_password:
            raise ValueError("Mật khẩu quản trị và vận hành phải khác nhau.")
    return BrowserAuth(AccountStore(
        path, admin_username, admin_password, operator_username, operator_password,
    ))
