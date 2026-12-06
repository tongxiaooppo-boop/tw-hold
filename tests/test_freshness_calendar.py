"""新鮮度認官方休市日曆（K30）。"""
from __future__ import annotations

from datetime import date

from reference import freshness as fr

SPRING = {date(2026, 2, d) for d in (12, 13, 16, 17, 18, 19, 20)}


def test_預期交易日_跳過休市():
    assert fr.expected_trading_date(date(2026, 2, 20), SPRING) == date(2026, 2, 11)


def test_春節期間不誤報():
    c = fr.check_one("x", date(2026, 2, 11), date(2026, 2, 19), SPRING)
    assert c["ok"] is True and c["lag_trading_days"] == 0


def test_沒有日曆退回只避六日():
    assert fr.check_one("x", date(2026, 2, 11), date(2026, 2, 19))["ok"] is False


def test_平常週落後2交易日仍ok_3日不ok():
    today = date(2026, 12, 10)
    assert fr.expected_trading_date(today) == date(2026, 12, 9)
    a = fr.check_one("x", date(2026, 12, 7), today)
    assert a["lag_trading_days"] == 2 and a["ok"]
    b = fr.check_one("x", date(2026, 12, 4), today)
    assert b["lag_trading_days"] == 3 and not b["ok"]


def test_交易日數_跨週末與休市():
    assert fr.trading_days_between(date(2026, 10, 8), date(2026, 10, 12), {date(2026, 10, 9)}) == 1


def test_run_吃累積檔(monkeypatch):
    monkeypatch.setattr(fr, "load_closed", lambda: SPRING)
    r = fr.run(today=date(2026, 2, 19))
    assert [c["expected"] for c in r["checks"]] == ["2026-02-11"] * 3
