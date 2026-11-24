"""SQLite データベース操作"""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("HEALTH_DB_PATH", BASE_DIR / "data" / "health.db"))

SCHEMA = """
-- ログインするユーザー
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,  -- ログインID（大文字小文字は区別しない）
    password_hash TEXT    NOT NULL,                        -- パスワードそのものではなくハッシュ値
    created_at    TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- ログイン中の状態（ブラウザの Cookie と対応する）
CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT    PRIMARY KEY,                       -- Cookie に入れた合言葉のハッシュ値
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at  TEXT    NOT NULL,                          -- 有効期限 (YYYY-MM-DD HH:MM:SS)
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 毎日の記録（ユーザーごとに1日1件）
CREATE TABLE IF NOT EXISTS records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    date        TEXT    NOT NULL,                          -- YYYY-MM-DD
    temperature REAL    CHECK (temperature IS NULL OR temperature BETWEEN 30 AND 45),
    weight      REAL    CHECK (weight IS NULL OR weight BETWEEN 1 AND 500),
    height      REAL    CHECK (height IS NULL OR height BETWEEN 30 AND 300),
    mood        INTEGER CHECK (mood IS NULL OR mood BETWEEN 1 AND 5),
    note        TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    UNIQUE (user_id, date)
);
CREATE INDEX IF NOT EXISTS idx_records_user_date ON records(user_id, date);
"""


def _migrate_records(conn: sqlite3.Connection) -> None:
    """ログイン機能を入れる前の records テーブル（user_id なし）を新しい形に作り直す。

    既存の記録は user_id を空(NULL)のまま引き継ぎ、最初に新規登録した人の記録になる。
    """
    cols = [r[1] for r in conn.execute("PRAGMA table_info(records)")]
    if not cols or "user_id" in cols:
        return
    conn.executescript(
        """
        ALTER TABLE records RENAME TO records_old;
        DROP INDEX IF EXISTS idx_records_date;
        """
    )
    conn.executescript(SCHEMA)
    conn.execute(
        """
        INSERT INTO records (id, user_id, date, temperature, weight, height, mood, note, created_at, updated_at)
        SELECT id, NULL, date, temperature, weight, height, mood, note, created_at, updated_at
        FROM records_old
        """
    )
    conn.execute("DROP TABLE records_old")


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        _migrate_records(conn)
        conn.executescript(SCHEMA)
        conn.execute("DELETE FROM sessions WHERE expires_at < datetime('now', 'localtime')")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
