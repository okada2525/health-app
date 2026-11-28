"""パスワード処理とDBマイグレーションのテスト（サーバーを使わず関数を直接呼ぶ）"""
import sqlite3

import pytest

from app import auth, db


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    """このテストの間だけ、DBの保存先を一時ファイルに差し替える"""
    path = tmp_path / "health.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    return path


# ---------- パスワード ----------
def test_パスワードはそのまま保存されない():
    stored = auth.hash_password("password123")
    assert "password123" not in stored
    assert stored.startswith("scrypt$")


def test_同じパスワードでもソルトで毎回違う値になる():
    assert auth.hash_password("password123") != auth.hash_password("password123")


def test_正しいパスワードだけ照合に通る():
    stored = auth.hash_password("password123")
    assert auth.verify_password("password123", stored) is True
    assert auth.verify_password("password124", stored) is False


def test_壊れた保存値は照合に通らない():
    assert auth.verify_password("password123", "壊れたデータ") is False
    assert auth.verify_password("password123", "md5$aa$bb") is False


# ---------- マイグレーション ----------
OLD_SCHEMA = """
CREATE TABLE records (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT    NOT NULL UNIQUE,
    temperature REAL, weight REAL, height REAL, mood INTEGER, note TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_records_date ON records(date);
"""


def test_ログイン機能より前のDBを新しい形に作り直す(temp_db):
    # ログイン機能を入れる前の形のDBを作る
    conn = sqlite3.connect(temp_db)
    conn.executescript(OLD_SCHEMA)
    conn.execute("INSERT INTO records (date, temperature, mood) VALUES ('2026-11-01', 36.5, 4)")
    conn.commit()
    conn.close()

    db.init_db()

    with db.connect() as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(records)")]
        rows = [dict(r) for r in conn.execute("SELECT user_id, date, temperature, mood FROM records")]
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "user_id" in cols
    assert {"users", "sessions", "records"} <= tables
    assert "records_old" not in tables
    assert rows == [{"user_id": None, "date": "2026-11-01", "temperature": 36.5, "mood": 4}]


def test_持ち主のない古い記録は最初に登録した人のものになる(temp_db):
    conn = sqlite3.connect(temp_db)
    conn.executescript(OLD_SCHEMA)
    conn.execute("INSERT INTO records (date, mood) VALUES ('2026-11-01', 4)")
    conn.commit()
    conn.close()
    db.init_db()

    first = auth.create_user("first_user", "password123")
    auth.create_user("second_user", "password123")

    with db.connect() as conn:
        owners = [r[0] for r in conn.execute("SELECT user_id FROM records")]
    assert owners == [first["id"]]


def test_新しい形のDBでは何度起動しても壊れない(temp_db):
    db.init_db()
    user = auth.create_user("someone", "password123")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO records (user_id, date, mood, created_at, updated_at) VALUES (?, '2026-11-01', 3, ?, ?)",
            (user["id"], db.now_text(), db.now_text()),
        )
    db.init_db()
    db.init_db()
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 1
