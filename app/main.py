"""体調管理アプリ バックエンド (FastAPI)

起動: ./run.sh  → http://127.0.0.1:8000
"""
import csv
import io
import os
import re
import statistics
from contextlib import asynccontextmanager
from datetime import date as Date
from typing import Optional

from fastapi import Cookie, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from .auth import (
    SESSION_COOKIE,
    SESSION_DAYS,
    authenticate,
    check_signup_code,
    clear_login_failures,
    create_session,
    create_user,
    current_user,
    delete_session,
    is_login_locked,
    record_login_failure,
    signup_code_required,
    user_from_token,
)
from .db import BASE_DIR, connect, init_db, now_text

METRICS = ["temperature", "weight", "height", "mood", "bmi"]
STATIC_DIR = BASE_DIR / "static"

# HTTPS で公開するときは COOKIE_SECURE=1 にする（Cookie を暗号化された通信でだけ送る）
COOKIE_SECURE = os.environ.get("COOKIE_SECURE") == "1"

@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="体調管理アプリ", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """すべての応答に、ブラウザ向けの安全のための指示を付ける"""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")   # ファイルの種類を勝手に推測させない
    response.headers.setdefault("X-Frame-Options", "DENY")             # 他サイトの枠の中に表示させない
    response.headers.setdefault("Referrer-Policy", "same-origin")      # 他サイトへ URL を渡さない
    if COOKIE_SECURE:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")  # 以後は HTTPS だけで接続させる
    return response


# ---------- モデル ----------
class RecordIn(BaseModel):
    temperature: Optional[float] = Field(None, ge=30, le=45, description="体温 (℃)")
    weight: Optional[float] = Field(None, ge=1, le=500, description="体重 (kg)")
    height: Optional[float] = Field(None, ge=30, le=300, description="身長 (cm)")
    mood: Optional[int] = Field(None, ge=1, le=5, description="気分 (1〜5)")
    note: Optional[str] = Field(None, max_length=1000)

    @model_validator(mode="after")
    def at_least_one(self):
        if all(getattr(self, k) is None for k in ("temperature", "weight", "height", "mood")) and not self.note:
            raise ValueError("少なくとも1つの項目を入力してください")
        return self


class Credentials(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[A-Za-z0-9_.\-]+$",
                          description="ログインID（半角英数字と _ . - で3〜32文字）")
    password: str = Field(..., min_length=8, max_length=128, description="パスワード（8文字以上）")
    invite_code: Optional[str] = Field(None, max_length=100, description="招待コード（設定されている場合だけ必要）")


class LoginIn(BaseModel):
    username: str = Field(..., max_length=32)
    password: str = Field(..., max_length=128)


def _bmi(weight, height):
    if weight is None or height is None:
        return None
    m = height / 100
    return weight / (m * m)


def _row_to_dict(row) -> dict:
    d = dict(row)
    d.pop("user_id", None)
    d["bmi"] = _bmi(d["weight"], d["height"])
    return d


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date(s: str) -> str:
    # fromisoformat は "20261101" や "2026-W44-1" も受け付けるので、先に形を確かめる
    if not _DATE_RE.match(s):
        raise HTTPException(400, f"日付の形式が不正です: {s} (YYYY-MM-DD)")
    try:
        return Date.fromisoformat(s).isoformat()
    except ValueError:
        raise HTTPException(400, f"日付の形式が不正です: {s} (YYYY-MM-DD)")


def _fetch(user_id: int, start: Optional[str], end: Optional[str]) -> list[dict]:
    sql = "SELECT * FROM records WHERE user_id = ?"
    params: list = [user_id]
    if start:
        sql += " AND date >= ?"
        params.append(_parse_date(start))
    if end:
        sql += " AND date <= ?"
        params.append(_parse_date(end))
    sql += " ORDER BY date"
    with connect() as conn:
        return [_row_to_dict(r) for r in conn.execute(sql, params)]


# ---------- ログイン API ----------
def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_session(user_id),
        max_age=SESSION_DAYS * 24 * 60 * 60,
        httponly=True,    # JavaScript から読めない（盗まれにくい）
        samesite="lax",   # 他のサイトからの送信には付かない
        secure=COOKIE_SECURE,  # HTTPS のときだけ送る（公開時）
        path="/",
    )


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@app.get("/api/auth/config")
def auth_config():
    """ログイン画面が表示を切り替えるための設定（招待コード欄を出すかどうか）"""
    return {"signup_code_required": signup_code_required()}


@app.post("/api/auth/signup")
def signup(cred: Credentials, response: Response):
    """新規登録して、そのままログイン状態にする"""
    if not check_signup_code(cred.invite_code):
        raise HTTPException(403, "招待コードが違います")
    user = create_user(cred.username, cred.password)
    _set_session_cookie(response, user["id"])
    return user


@app.post("/api/auth/login")
def login(cred: LoginIn, request: Request, response: Response):
    ip = _client_ip(request)
    if is_login_locked(ip, cred.username):
        raise HTTPException(429, "ログインの失敗が続いたため、15分ほど待ってからお試しください")
    user = authenticate(cred.username, cred.password)
    if user is None:
        record_login_failure(ip, cred.username)
        raise HTTPException(401, "IDまたはパスワードが違います")
    clear_login_failures(ip, cred.username)
    _set_session_cookie(response, user["id"])
    return user


@app.post("/api/auth/logout")
def logout(response: Response, session: Optional[str] = Cookie(None)):
    delete_session(session)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict = Depends(current_user)):
    return user


# ---------- 記録 API（ログインが必要） ----------
@app.get("/api/records")
def list_records(start: Optional[str] = Query(None), end: Optional[str] = Query(None),
                 user: dict = Depends(current_user)):
    return _fetch(user["id"], start, end)


@app.get("/api/records/{day}")
def get_record(day: str, user: dict = Depends(current_user)):
    day = _parse_date(day)
    with connect() as conn:
        row = conn.execute("SELECT * FROM records WHERE user_id = ? AND date = ?",
                           (user["id"], day)).fetchone()
    if row is None:
        raise HTTPException(404, "記録がありません")
    return _row_to_dict(row)


@app.put("/api/records/{day}")
def upsert_record(day: str, rec: RecordIn, user: dict = Depends(current_user)):
    """その日の記録を作成、または上書き保存する"""
    day = _parse_date(day)
    now = now_text()
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO records (user_id, date, temperature, weight, height, mood, note, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, date) DO UPDATE SET
                temperature = excluded.temperature,
                weight      = excluded.weight,
                height      = excluded.height,
                mood        = excluded.mood,
                note        = excluded.note,
                updated_at  = excluded.updated_at
            """,
            (user["id"], day, rec.temperature, rec.weight, rec.height, rec.mood, rec.note, now, now),
        )
        row = conn.execute("SELECT * FROM records WHERE user_id = ? AND date = ?",
                           (user["id"], day)).fetchone()
    return _row_to_dict(row)


@app.delete("/api/records/{day}")
def delete_record(day: str, user: dict = Depends(current_user)):
    day = _parse_date(day)
    with connect() as conn:
        cur = conn.execute("DELETE FROM records WHERE user_id = ? AND date = ?", (user["id"], day))
    if cur.rowcount == 0:
        raise HTTPException(404, "記録がありません")
    return {"deleted": day}


@app.get("/api/stats")
def stats(start: Optional[str] = Query(None), end: Optional[str] = Query(None),
          user: dict = Depends(current_user)):
    """各項目の件数・平均・分散(不偏分散, n-1)・標準偏差・最小・最大"""
    rows = _fetch(user["id"], start, end)
    result = {}
    for m in METRICS:
        vals = [r[m] for r in rows if r[m] is not None]
        n = len(vals)
        result[m] = {
            "n": n,
            "mean": statistics.fmean(vals) if n else None,
            "variance": statistics.variance(vals) if n >= 2 else None,
            "stdev": statistics.stdev(vals) if n >= 2 else None,
            "min": min(vals) if n else None,
            "max": max(vals) if n else None,
        }
    return {"start": start, "end": end, "days": len(rows), "metrics": result}


@app.get("/api/export.csv")
def export_csv(user: dict = Depends(current_user)):
    rows = _fetch(user["id"], None, None)
    buf = io.StringIO()
    buf.write("﻿")  # Excel で文字化けしないよう BOM 付き
    w = csv.writer(buf)
    w.writerow(["日付", "体温(℃)", "体重(kg)", "身長(cm)", "BMI", "気分(1-5)", "メモ"])
    for r in rows:
        w.writerow([r["date"], r["temperature"], r["weight"], r["height"],
                    round(r["bmi"], 1) if r["bmi"] else None, r["mood"], r["note"]])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=health_records.csv"},
    )


# ---------- 死活監視 ----------
@app.get("/healthz")
def healthz():
    """クラウドが「アプリとDBが動いているか」を確かめるための入口"""
    try:
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
    except Exception:
        return JSONResponse({"ok": False}, status_code=503)
    return {"ok": True}


# ---------- フロントエンド ----------
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index(session: Optional[str] = Cookie(None)):
    if user_from_token(session) is None:
        return RedirectResponse("/login", status_code=303)
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login")
def login_page(session: Optional[str] = Cookie(None)):
    if user_from_token(session) is not None:
        return RedirectResponse("/", status_code=303)
    return FileResponse(STATIC_DIR / "login.html")
