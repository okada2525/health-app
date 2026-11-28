"""統計とCSV書き出しのテスト"""
import csv
import io

import pytest


def test_平均と不偏分散を正しく計算する(user):
    for day, t in [("2026-11-01", 36.0), ("2026-11-02", 36.5), ("2026-11-03", 37.0)]:
        user.put(f"/api/records/{day}", {"temperature": t})
    s = user.get("/api/stats").json()
    temp = s["metrics"]["temperature"]
    assert s["days"] == 3
    assert temp["n"] == 3
    assert temp["mean"] == pytest.approx(36.5)
    assert temp["variance"] == pytest.approx(0.25)  # ((-0.5)² + 0² + 0.5²) / (3 - 1)
    assert temp["stdev"] == pytest.approx(0.5)
    assert temp["min"] == 36.0
    assert temp["max"] == 37.0


def test_1件だけなら分散は計算しない(user):
    user.put("/api/records/2026-11-01", {"weight": 60.0})
    w = user.get("/api/stats").json()["metrics"]["weight"]
    assert w["n"] == 1
    assert w["mean"] == 60.0
    assert w["variance"] is None
    assert w["stdev"] is None


def test_空欄の項目は統計に含めない(user):
    user.put("/api/records/2026-11-01", {"mood": 4})
    user.put("/api/records/2026-11-02", {"temperature": 36.5})
    m = user.get("/api/stats").json()["metrics"]
    assert m["mood"]["n"] == 1
    assert m["temperature"]["n"] == 1
    assert m["bmi"]["n"] == 0
    assert m["bmi"]["mean"] is None


def test_統計は期間で絞り込める(user):
    user.put("/api/records/2026-10-01", {"mood": 1})
    user.put("/api/records/2026-11-01", {"mood": 5})
    s = user.get("/api/stats?start=2026-11-01").json()
    assert s["days"] == 1
    assert s["metrics"]["mood"]["mean"] == 5


def test_CSVはExcel向けにBOM付きで自分の記録だけを出す(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    alice.put("/api/records/2026-11-01", {"temperature": 36.5, "weight": 72.25, "height": 170.0,
                                          "mood": 4, "note": "メモ, カンマ入り"})
    bob.put("/api/records/2026-11-02", {"mood": 1})

    res = alice.get("/api/export.csv")
    assert res.status == 200
    assert res.headers["content-type"].startswith("text/csv")
    assert "attachment" in res.headers["content-disposition"]
    assert res.body.startswith("﻿".encode("utf-8"))

    rows = list(csv.reader(io.StringIO(res.text.lstrip("﻿"))))
    assert rows[0] == ["日付", "体温(℃)", "体重(kg)", "身長(cm)", "BMI", "気分(1-5)", "メモ"]
    assert rows[1:] == [["2026-11-01", "36.5", "72.25", "170.0", "25.0", "4", "メモ, カンマ入り"]]
