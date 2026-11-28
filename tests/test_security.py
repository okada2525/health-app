"""公開に向けた安全対策のテスト（招待コード、ログイン失敗の回数制限、セキュリティヘッダー、死活監視）"""
from conftest import INVITE_CODE, PASSWORD, Client, unique_name


# ---------- 招待コード ----------
def test_招待コードが未設定なら設定APIはfalseを返す(client):
    assert client.get("/api/auth/config").json() == {"signup_code_required": False}


def test_招待コードが設定されていれば設定APIはtrueを返す(invite_base_url):
    assert Client(invite_base_url).get("/api/auth/config").json() == {"signup_code_required": True}


def test_正しい招待コードなら登録できる(invite_base_url):
    c = Client(invite_base_url)
    res = c.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD, "invite_code": INVITE_CODE})
    assert res.status == 200


def test_招待コードが違うと登録できない(invite_base_url):
    c = Client(invite_base_url)
    res = c.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD, "invite_code": "wrong"})
    assert res.status == 403
    assert res.json()["detail"] == "招待コードが違います"


def test_招待コードがないと登録できない(invite_base_url):
    c = Client(invite_base_url)
    assert c.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD}).status == 403


def test_公開時の設定ではCookieにSecureが付く(invite_base_url):
    c = Client(invite_base_url)
    res = c.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD, "invite_code": INVITE_CODE})
    assert "secure" in res.headers["set-cookie"].lower()


def test_ローカルの設定ではCookieにSecureが付かない(client):
    res = client.post("/api/auth/signup", {"username": unique_name(), "password": PASSWORD})
    assert "secure" not in res.headers["set-cookie"].lower()


# ---------- ログイン失敗の回数制限 ----------
def test_5回失敗すると正しいパスワードでもしばらくログインできない(client, user):
    for _ in range(5):
        assert client.post("/api/auth/login", {"username": user.username, "password": "wrong-pass"}).status == 401
    res = client.post("/api/auth/login", {"username": user.username, "password": PASSWORD})
    assert res.status == 429


def test_4回までの失敗なら正しいパスワードでログインできる(client, user):
    for _ in range(4):
        client.post("/api/auth/login", {"username": user.username, "password": "wrong-pass"})
    assert client.post("/api/auth/login", {"username": user.username, "password": PASSWORD}).status == 200


def test_ログインに成功すると失敗回数がリセットされる(client, user):
    for _ in range(4):
        client.post("/api/auth/login", {"username": user.username, "password": "wrong-pass"})
    client.post("/api/auth/login", {"username": user.username, "password": PASSWORD})
    for _ in range(4):
        client.post("/api/auth/login", {"username": user.username, "password": "wrong-pass"})
    assert client.post("/api/auth/login", {"username": user.username, "password": PASSWORD}).status == 200


def test_ほかのIDのロックには影響されない(client, make_user):
    locked, other = make_user("locked"), make_user("other")
    for _ in range(5):
        client.post("/api/auth/login", {"username": locked.username, "password": "wrong-pass"})
    assert client.post("/api/auth/login", {"username": other.username, "password": PASSWORD}).status == 200


# ---------- セキュリティヘッダー ----------
def test_応答にセキュリティヘッダーが付く(client):
    h = client.get("/login").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "same-origin"
    assert "strict-transport-security" not in h  # ローカル（HTTP）では付けない


def test_公開時の設定ではHSTSが付く(invite_base_url):
    assert "max-age" in Client(invite_base_url).get("/login").headers["strict-transport-security"]


# ---------- 死活監視 ----------
def test_healthzはDBに接続できればokを返す(client):
    res = client.get("/healthz")
    assert res.status == 200
    assert res.json() == {"ok": True}
