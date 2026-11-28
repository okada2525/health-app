"""テストの共通部品（fixture）

本物のサーバー(uvicorn)をテスト用のDBで起動し、HTTPでAPIを呼んで確かめる。
本番のデータ(data/health.db)には一切触れない。
"""
import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    """空いているポート番号を1つ選ぶ"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


INVITE_CODE = "test-invite-code"


@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    """テスト全体で1回だけ、テスト用DBでサーバーを起動する（招待コードなし）

    環境変数 TEST_DATABASE_URL があれば PostgreSQL、なければ一時的な SQLite ファイルを使う。
    """
    yield from _run_server(tmp_path_factory, {})


@pytest.fixture(scope="session")
def invite_base_url(tmp_path_factory):
    """招待コードが設定されたサーバー（公開時と同じ設定）"""
    yield from _run_server(tmp_path_factory, {"SIGNUP_CODE": INVITE_CODE, "COOKIE_SECURE": "1"})


def _run_server(tmp_path_factory, extra_env: dict):
    db = tmp_path_factory.mktemp("db") / "test.db"
    port = _free_port()
    env = {**os.environ, "HEALTH_DB_PATH": str(db)}
    for key in ("DATABASE_URL", "SIGNUP_CODE", "COOKIE_SECURE"):
        env.pop(key, None)
    if os.environ.get("TEST_DATABASE_URL"):
        env["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
    env.update(extra_env)
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while True:  # 起動するまで待つ
        try:
            urllib.request.urlopen(url + "/login", timeout=1)
            break
        except (urllib.error.URLError, ConnectionError):
            if proc.poll() is not None or time.time() > deadline:
                proc.kill()
                raise RuntimeError("サーバーが起動しませんでした:\n" + proc.stderr.read().decode())
            time.sleep(0.2)
    yield url
    proc.terminate()
    proc.wait(timeout=10)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """リダイレクトを自動で追わず、303 などをそのまま返す"""
    def redirect_request(self, *args, **kwargs):
        return None


class Response:
    def __init__(self, status: int, headers, body: bytes):
        self.status = status
        self.headers = headers
        self.body = body

    def json(self):
        return json.loads(self.body)

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")


class Client:
    """ブラウザの代わり。Cookie を覚えるので、ログイン状態が続く"""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), _NoRedirect()
        )

    def request(self, method: str, path: str, json_body=None) -> Response:
        data = json.dumps(json_body).encode() if json_body is not None else None
        req = urllib.request.Request(
            self.base_url + path, method=method, data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            res = self.opener.open(req)
            return Response(res.status, res.headers, res.read())
        except urllib.error.HTTPError as e:
            return Response(e.code, e.headers, e.read())

    def get(self, path):
        return self.request("GET", path)

    def post(self, path, json_body=None):
        return self.request("POST", path, json_body)

    def put(self, path, json_body=None):
        return self.request("PUT", path, json_body)

    def delete(self, path):
        return self.request("DELETE", path)


PASSWORD = "password123"


def unique_name(prefix: str = "user") -> str:
    """テストごとに重ならないIDを作る（同じDBを使い回すため）"""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


@pytest.fixture
def client(base_url):
    """まだログインしていないブラウザ"""
    return Client(base_url)


@pytest.fixture
def make_user(base_url):
    """新規登録してログイン済みのブラウザを作る"""
    def _make(prefix: str = "user") -> Client:
        c = Client(base_url)
        c.username = unique_name(prefix)
        res = c.post("/api/auth/signup", {"username": c.username, "password": PASSWORD})
        assert res.status == 200, res.text
        return c
    return _make


@pytest.fixture
def user(make_user):
    """ログイン済みのブラウザ（1人分）"""
    return make_user()
