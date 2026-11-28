"""データベース操作（SQLite と PostgreSQL の両対応）

- 環境変数 DATABASE_URL が postgresql:// で始まれば PostgreSQL を使う（Docker・クラウド向け）
- なければ SQLite のファイル（HEALTH_DB_PATH、既定は data/health.db）を使う（run.sh 向け）

アプリのSQLはどちらでも動く書き方にそろえ、プレースホルダは「?」で書く。
PostgreSQL のときは、この層が「%s」に置き換える。
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("HEALTH_DB_PATH", BASE_DIR / "data" / "health.db"))


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "")


def is_postgres() -> bool:
    return database_url().startswith(("postgresql://", "postgres://"))


def now_text() -> str:
    """現在時刻を 'YYYY-MM-DD HH:MM:SS' の文字列で返す（両方のDBで同じ形で保存するため）"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------- テーブル定義 ----------
# 日時はアプリ側で作った文字列を入れる（DBごとの日時関数の違いを避けるため）

SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT    PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at  TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE CASCADE,
    date        TEXT    NOT NULL,
    temperature REAL    CHECK (temperature IS NULL OR temperature BETWEEN 30 AND 45),
    weight      REAL    CHECK (weight IS NULL OR weight BETWEEN 1 AND 500),
    height      REAL    CHECK (height IS NULL OR height BETWEEN 30 AND 300),
    mood        INTEGER CHECK (mood IS NULL OR mood BETWEEN 1 AND 5),
    note        TEXT,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    UNIQUE (user_id, date)
);
CREATE INDEX IF NOT EXISTS idx_records_user_date ON records(user_id, date);
"""

POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            BIGINT  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username      TEXT    NOT NULL,
    password_hash TEXT    NOT NULL,
    created_at    TEXT    NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower ON users (lower(username));
CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT    PRIMARY KEY,
    user_id     BIGINT  NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at  TEXT    NOT NULL,
    created_at  TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    id          BIGINT  GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     BIGINT  REFERENCES users(id) ON DELETE CASCADE,
    date        TEXT    NOT NULL,
    temperature DOUBLE PRECISION CHECK (temperature IS NULL OR temperature BETWEEN 30 AND 45),
    weight      DOUBLE PRECISION CHECK (weight IS NULL OR weight BETWEEN 1 AND 500),
    height      DOUBLE PRECISION CHECK (height IS NULL OR height BETWEEN 30 AND 300),
    mood        INTEGER CHECK (mood IS NULL OR mood BETWEEN 1 AND 5),
    note        TEXT,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    UNIQUE (user_id, date)
);
CREATE INDEX IF NOT EXISTS idx_records_user_date ON records(user_id, date);
"""


def _statements(script: str) -> list[str]:
    return [s.strip() for s in script.split(";") if s.strip()]


# ---------- 接続 ----------
class _PostgresConnection:
    """psycopg の接続を、sqlite3 と同じ書き方（? のプレースホルダ）で使えるようにする薄い包み"""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql: str, params=()):
        return self._conn.execute(sql.replace("?", "%s"), params)


@contextmanager
def connect():
    """DBに接続し、問題なく終われば確定(commit)、例外なら取り消す"""
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(database_url(), row_factory=dict_row) as conn:  # 正常終了で commit
            yield _PostgresConnection(conn)
        return

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# ---------- 初期化とマイグレーション ----------
def _sqlite_columns(conn, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def _migrate_sqlite(conn: sqlite3.Connection) -> None:
    """古い SQLite のDBを今の形にそろえる"""
    # 1. ログイン機能より前の records（user_id なし）を作り直す。既存の記録は持ち主なしで引き継ぐ
    cols = _sqlite_columns(conn, "records")
    if cols and "user_id" not in cols:
        conn.executescript(
            """
            ALTER TABLE records RENAME TO records_old;
            DROP INDEX IF EXISTS idx_records_date;
            """
        )
        conn.executescript(SQLITE_SCHEMA)
        conn.execute(
            """
            INSERT INTO records (id, user_id, date, temperature, weight, height, mood, note, created_at, updated_at)
            SELECT id, NULL, date, temperature, weight, height, mood, note, created_at, updated_at
            FROM records_old
            """
        )
        conn.execute("DROP TABLE records_old")
    # 2. 以前の版は created_at などに DB の既定値を使っていた。今はアプリが値を入れるので既定値の有無は問わない


def init_db() -> None:
    if is_postgres():
        with connect() as conn:
            for stmt in _statements(POSTGRES_SCHEMA):
                conn.execute(stmt)
            conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_text(),))
        return

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        _migrate_sqlite(conn)
        conn.executescript(SQLITE_SCHEMA)
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_text(),))
