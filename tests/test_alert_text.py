"""reference/alert_text.interpret＋app/feature_view.alerts_html。用 freshness.check_one 組假結果，不碰真檔。"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import feature_view as fv  # noqa: E402
from reference import alert_text as at  # noqa: E402
from reference import freshness as fr  # noqa: E402

TODAY = date(2026, 12, 8)          # 週二，預期交易日 12-07
OK = date(2026, 12, 7)


def _res(bundle=OK, a=OK, b=OK):
    checks = [fr.check_one("bundle", bundle, TODAY), fr.check_one("0050", a, TODAY),
              fr.check_one("006201", b, TODAY)]
    return {"today": TODAY.isoformat(), "checks": checks, "all_ok": all(c["ok"] for c in checks)}


def test_全部正常回空():
    assert at.interpret(_res(), "2026-12-08T05:47:45+00:00", {}) == []


def test_清單舊且重算有跑_指向上游():
    r = at.interpret(_res(bundle=date(2026, 12, 2)), "2026-12-08T05:47:45+00:00")
    assert len(r) == 1 and "資料包沒有發新版" in r[0]["meaning"]
    assert "2026-12-02" in r[0]["title"]


def test_清單舊且重算也舊_指向重算():
    r = at.interpret(_res(bundle=date(2026, 12, 2)), "2026-12-01T05:00:00+00:00")
    assert len(r) == 1 and "重算最近沒有產出新結果" in r[0]["meaning"]
    assert "2026-12-01 13:00" in r[0]["meaning"]


def test_清單檔不存在():
    r = at.interpret(_res(bundle=None), None)
    assert len(r) == 1 and r[0]["title"] == "清單資料讀不到"


def test_只有006201舊_不提清單():
    r = at.interpret(_res(b=date(2026, 12, 1)), "2026-12-08T05:47:45+00:00")
    assert len(r) == 1 and "上櫃" in r[0]["title"] and "006201" in r[0]["title"]


def test_國際指標過期列名稱且最多五個():
    stale = {f"S{i}": {"latest": "2026-12-01", "lag_days": i + 3} for i in range(7)}
    r = at.interpret(_res(), None, stale)
    assert len(r) == 1 and "7 個指標" in r[0]["title"]
    assert "S0（落後 3 天）" in r[0]["meaning"] and "S4" in r[0]["meaning"]
    assert "S5" not in r[0]["meaning"] and "等" in r[0]["meaning"]


def test_alerts_html_空與非空():
    assert "目前沒有警報" in fv.alerts_html([], "12/08 14:00")
    h = fv.alerts_html([{"title": "<script>x</script>", "meaning": "m", "action": "a"}], "12/08 14:00")
    assert "&lt;script&gt;" in h and "<script>" not in h
    assert "怎麼查：" in h and "12/08 14:00" in h
