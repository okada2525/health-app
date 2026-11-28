"""PostgreSQL のときだけ確かめること（TEST_DATABASE_URL がなければスキップ）"""
import os
import uuid

import pytest
from fastapi import HTTPException

from app import auth, db

PG_URL = os.environ.get("TEST_DATABASE_URL", "")
pytestmark = pytest.mark.skipif(not PG_URL, reason="TEST_DATABASE_URL が設定されていない")


@pytest.fixture
def pg(monkeypatch):
    """このテストの間だけ、アプリの接続先を PostgreSQL にする"""
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    assert db.is_postgres()
    db.init_db()


def test_PostgreSQLに接続できる(pg):
    with db.connect() as conn:
        assert conn.execute("SELECT 1 AS x").fetchone()["x"] == 1


def test_何度初期化してもエラーにならない(pg):
    db.init_db()
    db.init_db()


def test_IDの重複チェックは大文字小文字を区別しない(pg):
    name = f"pg_{uuid.uuid4().hex[:8]}"
    auth.create_user(name, "password123")
    with pytest.raises(HTTPException) as e:
        auth.create_user(name.upper(), "password123")
    assert e.value.status_code == 409


def test_DBの一意制約でも大文字小文字の重複を防ぐ(pg):
    """アプリのチェックをすり抜けても、DB側の lower(username) の一意インデックスで止まる"""
    import psycopg

    name = f"pg_{uuid.uuid4().hex[:8]}"
    auth.create_user(name, "password123")
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO users (username, password_hash, created_at) VALUES (?, 'x', ?)",
                (name.upper(), db.now_text()),
            )


def test_小数は誤差なく保存される(pg):
    """REAL（単精度）だと 36.6 が 36.599998 になるため、DOUBLE PRECISION にしている"""
    user = auth.create_user(f"pg_{uuid.uuid4().hex[:8]}", "password123")
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO records (user_id, date, temperature, created_at, updated_at) VALUES (?, '2026-11-01', 36.6, ?, ?)",
            (user["id"], db.now_text(), db.now_text()),
        )
        row = conn.execute("SELECT temperature FROM records WHERE user_id = ?", (user["id"],)).fetchone()
    assert row["temperature"] == 36.6
