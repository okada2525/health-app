"""記録の保存・取得・削除のテスト"""
import pytest

DAY = "2026-11-01"


def test_保存した記録を取得できる(user):
    res = user.put(f"/api/records/{DAY}", {"temperature": 36.5, "weight": 60.0, "height": 170.0,
                                            "mood": 4, "note": "よく眠れた"})
    assert res.status == 200
    rec = user.get(f"/api/records/{DAY}").json()
    assert rec["date"] == DAY
    assert rec["temperature"] == 36.5
    assert rec["mood"] == 4
    assert rec["note"] == "よく眠れた"
    assert "user_id" not in rec  # 内部の情報は返さない


def test_BMIは体重と身長から計算される(user):
    rec = user.put(f"/api/records/{DAY}", {"weight": 72.25, "height": 170.0}).json()
    assert rec["bmi"] == pytest.approx(25.0)


def test_体重か身長がなければBMIは空(user):
    rec = user.put(f"/api/records/{DAY}", {"weight": 60.0}).json()
    assert rec["bmi"] is None


def test_同じ日に保存すると上書きされる(user):
    user.put(f"/api/records/{DAY}", {"temperature": 36.5, "mood": 2})
    user.put(f"/api/records/{DAY}", {"temperature": 37.0})
    rec = user.get(f"/api/records/{DAY}").json()
    assert rec["temperature"] == 37.0
    assert rec["mood"] is None  # 送らなかった項目は空になる
    assert len(user.get("/api/records").json()) == 1


@pytest.mark.parametrize("body", [
    {},                          # 何も入力していない
    {"note": ""},                # メモが空だけ
    {"temperature": 29.9},       # 体温が低すぎる
    {"temperature": 45.1},       # 体温が高すぎる
    {"weight": 0},
    {"height": 301},
    {"mood": 0},
    {"mood": 6},
    {"note": "あ" * 1001},       # メモが長すぎる
])
def test_範囲外や空の入力は保存できない(user, body):
    assert user.put(f"/api/records/{DAY}", body).status == 422


@pytest.mark.parametrize("bad_date", [
    "2026-13-01",   # 13月はない
    "2026-02-30",   # 2月30日はない
    "20261101",     # ハイフンなし
    "2026-W44-1",   # 週番号の書き方
    "2026-1-1",     # 0埋めなし
    "abc",
])
def test_日付の形式が不正だと400(user, bad_date):
    assert user.get(f"/api/records/{bad_date}").status == 400
    assert user.put(f"/api/records/{bad_date}", {"mood": 3}).status == 400


def test_期間指定の日付が不正でも400(user):
    assert user.get("/api/records?start=20261101").status == 400
    assert user.get("/api/stats?end=abc").status == 400


def test_記録がない日は404(user):
    assert user.get(f"/api/records/{DAY}").status == 404


def test_削除するとその日の記録がなくなる(user):
    user.put(f"/api/records/{DAY}", {"mood": 3})
    assert user.delete(f"/api/records/{DAY}").json() == {"deleted": DAY}
    assert user.get(f"/api/records/{DAY}").status == 404


def test_記録がない日は削除できない(user):
    assert user.delete(f"/api/records/{DAY}").status == 404


def test_一覧は日付順で期間で絞り込める(user):
    for day in ["2026-11-03", "2026-11-01", "2026-11-05", "2026-11-02"]:
        user.put(f"/api/records/{day}", {"mood": 3})
    all_days = [r["date"] for r in user.get("/api/records").json()]
    assert all_days == ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-05"]
    some = [r["date"] for r in user.get("/api/records?start=2026-11-02&end=2026-11-03").json()]
    assert some == ["2026-11-02", "2026-11-03"]


# ---------- ユーザーごとのデータ分離 ----------
def test_他人の記録は一覧に出ない(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    alice.put(f"/api/records/{DAY}", {"mood": 5})
    assert bob.get("/api/records").json() == []


def test_他人の記録は日付を指定しても見られない(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    alice.put(f"/api/records/{DAY}", {"mood": 5})
    assert bob.get(f"/api/records/{DAY}").status == 404


def test_他人の記録は削除できない(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    alice.put(f"/api/records/{DAY}", {"mood": 5})
    assert bob.delete(f"/api/records/{DAY}").status == 404
    assert alice.get(f"/api/records/{DAY}").status == 200


def test_別の人なら同じ日にそれぞれ記録できる(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    alice.put(f"/api/records/{DAY}", {"mood": 5})
    bob.put(f"/api/records/{DAY}", {"mood": 1})
    assert alice.get(f"/api/records/{DAY}").json()["mood"] == 5
    assert bob.get(f"/api/records/{DAY}").json()["mood"] == 1
