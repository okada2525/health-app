"""ログイン（ID・パスワード）とセッション管理"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import Cookie, HTTPException

from .db import connect, now_text

SESSION_COOKIE = "session"
SESSION_DAYS = 7  # ログイン状態を保つ日数

# scrypt: パスワードをわざと時間をかけてハッシュ化する方式（総当たりされにくい）
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


# ---------- パスワード ----------
def hash_password(password: str) -> str:
    """パスワードを「scrypt$ソルト$ハッシュ値」の形の文字列にする。元のパスワードには戻せない。"""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P)
    return hmac.compare_digest(digest.hex(), digest_hex)  # 比較時間から推測されないように


# ログインIDが存在しないときも同じだけ時間をかけるためのダミー
_DUMMY_HASH = hash_password(secrets.token_hex(8))


# ---------- 招待コード ----------
def signup_code_required() -> bool:
    return bool(os.environ.get("SIGNUP_CODE"))


def check_signup_code(code: Optional[str]) -> bool:
    """環境変数 SIGNUP_CODE が設定されていれば、それと一致するときだけ新規登録を許す"""
    expected = os.environ.get("SIGNUP_CODE", "")
    if not expected:
        return True  # 未設定なら誰でも登録できる（ローカル用）
    return hmac.compare_digest((code or "").encode(), expected.encode())


# ---------- ログイン失敗の回数制限 ----------
MAX_LOGIN_FAILURES = 5          # この回数失敗すると
LOGIN_LOCK_SECONDS = 15 * 60    # この時間、ログインを受け付けない

_failures: dict[tuple[str, str], list[float]] = {}
_failures_lock = threading.Lock()  # 複数のリクエストが同時に来ても数を壊さないため


def _failure_key(ip: str, username: str) -> tuple[str, str]:
    return (ip, username.lower())


def _recent(times: list[float], now: float) -> list[float]:
    return [t for t in times if now - t < LOGIN_LOCK_SECONDS]


def is_login_locked(ip: str, username: str) -> bool:
    now = time.monotonic()
    with _failures_lock:
        key = _failure_key(ip, username)
        recent = _recent(_failures.get(key, []), now)
        _failures[key] = recent
        return len(recent) >= MAX_LOGIN_FAILURES


def record_login_failure(ip: str, username: str) -> None:
    with _failures_lock:
        _failures.setdefault(_failure_key(ip, username), []).append(time.monotonic())


def clear_login_failures(ip: str, username: str) -> None:
    with _failures_lock:
        _failures.pop(_failure_key(ip, username), None)


# ---------- セッション ----------
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now().replace(microsecond=0)


def create_session(user_id: int) -> str:
    """ランダムな合言葉(token)を作って DB に登録し、Cookie に入れる値を返す。"""
    token = secrets.token_urlsafe(32)
    expires = _now() + timedelta(days=SESSION_DAYS)
    with connect() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (_token_hash(token), user_id, expires.isoformat(sep=" "), now_text()),
        )
    return token


def delete_session(token: Optional[str]) -> None:
    if not token:
        return
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def user_from_token(token: Optional[str]) -> Optional[dict]:
    if not token:
        return None
    with connect() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at > ?
            """,
            (_token_hash(token), _now().isoformat(sep=" ")),
        ).fetchone()
    return dict(row) if row else None


def current_user(session: Optional[str] = Cookie(None)) -> dict:
    """ログインが必要な API に付ける依存関係。ログインしていなければ 401 を返す。"""
    user = user_from_token(session)
    if user is None:
        raise HTTPException(401, "ログインしてください")
    return user


# ---------- ユーザー ----------
def create_user(username: str, password: str) -> dict:
    with connect() as conn:
        # 大文字小文字を区別しないため lower() で比べる（SQLite・PostgreSQL 共通の書き方）
        exists = conn.execute("SELECT 1 FROM users WHERE lower(username) = lower(?)", (username,)).fetchone()
        if exists:
            raise HTTPException(409, "このIDはすでに使われています")
        row = conn.execute(
            "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?) RETURNING id",
            (username, hash_password(password), now_text()),
        ).fetchone()
        user_id = row["id"]
        # ログイン機能を入れる前の記録（持ち主なし）は、最初に登録した人のものにする
        conn.execute("UPDATE records SET user_id = ? WHERE user_id IS NULL", (user_id,))
    return {"id": user_id, "username": username}


def authenticate(username: str, password: str) -> Optional[dict]:
    with connect() as conn:
        row = conn.execute(
            "SELECT id, username, password_hash FROM users WHERE lower(username) = lower(?)", (username,)
        ).fetchone()
    if row is None:
        verify_password(password, _DUMMY_HASH)  # IDの有無が応答時間でばれないように
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    return {"id": row["id"], "username": row["username"]}
