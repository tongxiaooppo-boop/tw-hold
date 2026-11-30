"""scripts.fetch_global_macro 的純邏輯部分（過期偵測 + 重試合併），不打網路。"""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from scripts.fetch_global_macro import (
    _business_days_since, _carry_forward, _check_staleness, _fill_gaps_from_hourly,
    _retry_stale)


def _df(rows: list[tuple[str, str, float]]) -> pd.DataFrame:
    d = pd.DataFrame(rows, columns=["symbol", "date", "close"])
    d["date"] = pd.to_datetime(d["date"])
    return d


def test_全部同一天沒有過期():
    df = _df([("^DJI", "2026-09-14", 1.0), ("AAPL", "2026-09-14", 2.0)])
    assert _check_staleness(df) == []


def test_落後超過門檻才算過期():
    df = _df([
        ("^DJI", "2026-09-14", 1.0),
        ("AAPL", "2026-09-11", 2.0),  # 落後 3 天，不過門檻是 > 3 天，剛好卡邊界不算
    ])
    assert _check_staleness(df) == []

    df2 = _df([
        ("^DJI", "2026-09-14", 1.0),
        ("AAPL", "2026-09-10", 2.0),  # 落後 4 天，超過門檻
    ])
    stale = _check_staleness(df2)
    assert len(stale) == 1
    assert stale[0]["symbol"] == "AAPL"
    assert stale[0]["lag_days"] == 4


def test_亞股門檻放寬到7天_一般symbol還是3天():
    # 恆生落後 6 天——一般 symbol（3 天門檻）會算過期，恆生（7 天門檻）不算
    # （2026-09-22 Opus 審出：日經/恆生/KOSPI 遇國定連假用同一個 3 天門檻會
    # 連續好幾天誤報）。
    df = _df([
        ("^DJI", "2026-09-16", 1.0),
        ("^HSI", "2026-09-10", 2.0),   # 落後 6 天
    ])
    assert _check_staleness(df) == []

    df2 = _df([
        ("^DJI", "2026-09-16", 1.0),
        ("^HSI", "2026-09-08", 2.0),   # 落後 8 天，超過 7 天門檻
    ])
    stale = _check_staleness(df2)
    assert len(stale) == 1
    assert stale[0]["symbol"] == "^HSI"


def test_business_days_since跳過週末():
    import datetime as _dt
    # 週五到下週一，中間隔一個週末，只算 1 個營業日
    fri = _dt.date(2026, 9, 18)
    mon = _dt.date(2026, 9, 21)
    assert _business_days_since(fri, mon) == 1
    assert _business_days_since(fri, fri) == 0


def test_retry_stale用重試資料蓋掉過期尾端(monkeypatch):
    df = _df([
        ("^DJI", "2026-09-10", 1.0),
        ("^DJI", "2026-09-11", 1.1),
        ("AAPL", "2026-09-10", 2.0),
        ("AAPL", "2026-09-11", 2.1),  # 這檔過期，重試會補上 09-14
    ])

    class _FakeRetry:
        def __init__(self):
            self.index = pd.to_datetime(["2026-09-11", "2026-09-14"])
            self.index.name = "Date"
            self.columns = ["Close"]

        def __getitem__(self, cols):
            return pd.DataFrame({"Close": [2.1, 2.4]}, index=self.index)

    def fake_download(sym, **kw):
        assert sym == "AAPL"
        return _FakeRetry()

    monkeypatch.setattr("scripts.fetch_global_macro.yf.download", fake_download)
    merged = _retry_stale(df, ["AAPL"])

    aapl = merged[merged["symbol"] == "AAPL"].sort_values("date")
    assert aapl["date"].max() == pd.Timestamp("2026-09-14")
    assert len(aapl) == 3  # 09-10（舊資料留著）+ 09-11（重試覆蓋）+ 09-14（重試新增）
    # ^DJI 沒被動到
    dji = merged[merged["symbol"] == "^DJI"]
    assert len(dji) == 2


def test_台北上午不留亞洲指數今天那列_盤中價():
    """2026-10-20 Opus 審出：排程延遲在台北早上跑時，日經／KOSPI／恆生「今天」那列是盤中價。"""
    from datetime import datetime, timezone
    from scripts.fetch_global_macro import _drop_intraday_asia
    df = _df([("^N225", "2026-10-16", 1.0), ("^N225", "2026-10-17", 2.0),
              ("^KS11", "2026-10-17", 3.0), ("^IXIC", "2026-10-17", 4.0)])
    # 台北 10/17 08:42 = UTC 10/17 00:42
    out = _drop_intraday_asia(df, datetime(2026, 10, 17, 0, 42, tzinfo=timezone.utc))
    assert sorted(zip(out["symbol"], out["date"].dt.strftime("%m-%d"))) == [
        ("^IXIC", "10-17"), ("^N225", "10-16")]          # 美股不動；亞洲只留昨天
    # 台北 17:00 之後（恆生 16:00 也收了）全部保留
    out2 = _drop_intraday_asia(df, datetime(2026, 10, 17, 9, 0, tzinfo=timezone.utc))
    assert len(out2) == 4



def test_即時報價_失敗或非正值就略過(monkeypatch):
    import scripts.fetch_global_macro as mod

    class _T:
        def __init__(self, sym):
            if sym == "BAD":
                raise RuntimeError("boom")
            self.fast_info = {"lastPrice": 0.0 if sym == "ZERO" else 212.21, "previousClose": 219.26}
    monkeypatch.setattr(mod.yf, "Ticker", _T)
    assert mod.fetch_quotes(["NVDA", "BAD", "ZERO"]) == {"NVDA": {"price": 212.21, "prev_close": 219.26}}


# ---- 小時線補日線缺口（2026-11-17）----
_NOW = datetime(2026, 11, 17, 21, 17, tzinfo=timezone.utc)   # 台北 11-18 05:17，今天＝11-18


def _hourly(day: str, n: int, last: float, tz="Asia/Tokyo") -> pd.Series:
    idx = pd.date_range(f"{day} 09:00", periods=n, freq="1h", tz=tz)
    return pd.Series([last - 10.0 * (n - 1 - i) for i in range(n)], index=idx)


def test_hourly_fill_補平日缺口():
    df = _df([("^N225", "2026-11-13", 50000.0), ("^N225", "2026-11-17", 60000.0)])
    fake = lambda sym, days: _hourly("2026-11-16", 7, 59700.0) if sym == "^N225" else pd.Series(dtype="float64")
    out, est = _fill_gaps_from_hourly(df, now_utc=_NOW, fetch_hourly=fake)
    assert len(out) == 3
    row = out[out["date"] == pd.Timestamp("2026-11-16")].iloc[0]
    assert row["symbol"] == "^N225" and row["close"] == 59700.0
    assert est == [{"symbol": "^N225", "date": "2026-11-16", "close": 59700.0}]
    assert list(out.columns) == list(df.columns) and (out.dtypes == df.dtypes).all()


def test_hourly_fill_不補今天週末與已有():
    df = _df([("^N225", "2026-11-13", 50000.0)])

    def fake(sym, days):
        if sym != "^N225":
            return pd.Series(dtype="float64")
        return pd.concat([_hourly("2026-11-18", 7, 1.0),   # 台北今天
                          _hourly("2026-11-14", 7, 2.0),   # 週六
                          _hourly("2026-11-13", 7, 3.0)])  # df 已有
    out, est = _fill_gaps_from_hourly(df, now_utc=_NOW, fetch_hourly=fake)
    assert est == [] and len(out) == 1


def test_hourly_fill_根數不足不補():
    df = _df([("^N225", "2026-11-13", 50000.0)])
    fake = lambda sym, days: _hourly("2026-11-16", 2, 59700.0)
    out, est = _fill_gaps_from_hourly(df, now_utc=_NOW, fetch_hourly=fake)
    assert est == [] and len(out) == 1


def test_hourly_fill_日線整檔沒抓到不補():
    df = _df([("^HSI", "2026-11-13", 23000.0)])                 # ^N225 日線整檔缺
    fake = lambda sym, days: _hourly("2026-11-16", 7, 59700.0)
    out, est = _fill_gaps_from_hourly(df, now_utc=_NOW, fetch_hourly=fake)
    assert "^N225" not in set(out["symbol"])
    assert [e["symbol"] for e in est] == ["^HSI"]


def test_hourly_fill_小時線失敗不中斷():
    df = _df([("^N225", "2026-11-13", 50000.0)])
    fake = lambda sym, days: pd.Series(dtype="float64")
    out, est = _fill_gaps_from_hourly(df, now_utc=_NOW, fetch_hourly=fake)
    assert est == [] and out.equals(df)


# ---- 整檔漏抓沿用上一版（2026-11-18）----
def _tnx(n: int, start="2026-06-01", base=4.0) -> pd.DataFrame:
    d = pd.bdate_range(start, periods=n)
    return pd.DataFrame({"symbol": "^TNX", "date": d, "close": [base + i * 0.01 for i in range(n)]})


def test_carry_forward_整檔漏抓重抓也空_沿用舊資料():
    old = _tnx(100)
    df = _df([("^DJI", "2026-09-14", 1.0)])
    out, carried = _carry_forward(df, old, ["^TNX"])
    assert len(out[out["symbol"] == "^TNX"]) == 100
    assert carried == ["^TNX"]


def test_carry_forward_重抓有10天_併舊歷史不算沿用():
    old = _tnx(100)
    # 重抓的 10 列 = 2 列與 old 重疊（新值）+ 8 列新日期
    ov = old.tail(2).copy()
    ov["close"] = 9.99
    fresh = _tnx(8, start=str(old["date"].max().date() + pd.Timedelta(days=1)), base=5.0)
    df = pd.concat([ov, fresh], ignore_index=True)
    out, carried = _carry_forward(df, old, ["^TNX"])
    t = out[out["symbol"] == "^TNX"]
    assert len(t) == 108 and carried == []
    assert (t[t["date"].isin(ov["date"])]["close"] == 9.99).all()


def test_carry_forward_沒有舊檔_維持缺():
    df = _df([("^DJI", "2026-09-14", 1.0)])
    out, carried = _carry_forward(df, None, ["^TNX"])
    assert "^TNX" not in set(out["symbol"]) and carried == []


def test_drop_weekend_futures_only_futures():
    """CL=F 的週日列（週日晚上開盤的盤中價）要丟；平日列與非期貨的週末列不動。"""
    from scripts.fetch_global_macro import _drop_weekend_futures
    df = pd.DataFrame({
        "symbol": ["CL=F", "CL=F", "CL=F", "^VIX"],
        "date": pd.to_datetime(["2026-11-25", "2026-11-27", "2026-11-29", "2026-11-29"]),
        "close": [83.68, 83.08, 83.30, 15.0],
    })
    out = _drop_weekend_futures(df)
    assert list(zip(out["symbol"], out["date"].dt.strftime("%m-%d"))) == [
        ("CL=F", "11-25"), ("CL=F", "11-27"), ("^VIX", "11-29")]
