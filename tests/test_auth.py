"""ログイン機能のテスト"""
import pytest

from conftest import PASSWORD, unique_name


# ---------- ログインしていないとき ----------
def test_未ログインでトップを開くとログイン画面へ移動する(client):
    res = client.get("/")
    assert res.status == 303
    assert res.headers["location"] == "/login"


def test_ログイン画面は誰でも開ける(client):
    assert client.get("/login").status == 200


@pytest.mark.parametrize("method, path", [
    ("GET", "/api/auth/me"),
    ("GET", "/api/records"),
    ("GET", "/api/records/2026-01-01"),
    ("PUT", "/api/records/2026-01-01"),
    ("DELETE", "/api/records/2026-01-01"),
    ("GET", "/api/stats"),
    ("GET", "/api/export.csv"),
])
def test_未ログインではAPIを使えない(client, method, path):
    body = {"mood": 3} if method == "PUT" else None
    res = client.request(method, path, body)
    assert res.status == 401
    assert res.json()["detail"] == "ログインしてください"


# ---------- 新規登録 ----------
def test_新規登録するとそのままログイン状態になる(client):
    name = unique_name()
    res = client.post("/api/auth/signup", {"username": name, "password": PASSWORD})
    assert res.status == 200
    assert res.json()["username"] == name
    assert client.get("/api/auth/me").json()["username"] == name


def test_Cookieは安全な設定になっている(client):
    res = client.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD})
    cookie = res.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


@pytest.mark.parametrize("username, password", [
    ("ab", PASSWORD),               # IDが短すぎる
    ("x" * 33, PASSWORD),           # IDが長すぎる
    ("日本語のID", PASSWORD),         # 使えない文字
    ("has space", PASSWORD),        # 空白は使えない
    (unique_name(), "short"),       # パスワードが短すぎる
])
def test_ルールに合わないIDやパスワードは登録できない(client, username, password):
    res = client.post("/api/auth/signup", {"username": username, "password": password})
    assert res.status == 422


def test_同じIDは大文字小文字が違っても登録できない(client, user):
    res = client.post("/api/auth/signup", {"username": user.username.upper(), "password": PASSWORD})
    assert res.status == 409


# ---------- ログイン・ログアウト ----------
def test_正しいIDとパスワードでログインできる(client, user):
    res = client.post("/api/auth/login", {"username": user.username, "password": PASSWORD})
    assert res.status == 200
    assert client.get("/api/auth/me").json()["username"] == user.username


def test_IDの大文字小文字は区別しない(client, user):
    res = client.post("/api/auth/login", {"username": user.username.upper(), "password": PASSWORD})
    assert res.status == 200


def test_パスワード違いと存在しないIDは同じエラーになる(client, user):
    wrong_pw = client.post("/api/auth/login", {"username": user.username, "password": "wrong-password"})
    no_user = client.post("/api/auth/login", {"username": unique_name("nobody"), "password": PASSWORD})
    assert wrong_pw.status == no_user.status == 401
    assert wrong_pw.json() == no_user.json() == {"detail": "IDまたはパスワードが違います"}


def test_ログアウトするとAPIを使えなくなる(user):
    assert user.post("/api/auth/logout").status == 200
    assert user.get("/api/records").status == 401


def test_ログイン中にログイン画面を開くとトップへ移動する(user):
    res = user.get("/login")
    assert res.status == 303
    assert res.headers["location"] == "/"


def test_ログイン中はトップ画面を開ける(user):
    assert user.get("/").status == 200
