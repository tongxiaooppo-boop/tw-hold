"""H4 自建收集閘門：整類漏接、中間缺日、舊資料遺失（T-009／T-013／T-099）。"""
from __future__ import annotations

import sys

import pandas as pd

sys.path.insert(0, "scripts")
import selfhost_gate as sg  # noqa: E402

TW = ["0050", "0056", "00878", "00919", "00929", "00940", "2330", "2317", "2454", "2412"]   # 6 檔 ETF + 4 股票
TWO = ["6488", "3105", "5347", "6147", "8069", "3293", "4966", "6121", "3529", "5483"]
DAYS = list(pd.bdate_range("2026-09-01", periods=70))


def _df(days=DAYS, drop=None):
    rows = [{"ticker": t, "market": m, "date": d, "close": 1.0}
            for d in days for m, ts in (("TW", TW), ("TWO", TWO)) for t in ts]
    df = pd.DataFrame(rows)
    return df if drop is None else df[~drop(df)].reset_index(drop=True)


def _only(fs, check):
    return [f for f in fs if f.check == check]


def test_continuity_clean():
    live = _df()
    base = _df(DAYS[:-1])
    assert sg.continuity_findings("raw_prices", live, base) == []


def test_latest_day_market_missing_blocks():
    last = DAYS[-1]
    live = _df(drop=lambda x: (x["date"] == last) & (x["market"] == "TWO"))
    fs = sg.continuity_findings("raw_prices", live, _df())
    hit = [f for f in fs if "缺市場 TWO" in f.detail]
    assert len(hit) == 1 and hit[0].level == "block"


def test_latest_day_etf_class_missing_blocks():
    last = DAYS[-1]
    live = _df(drop=lambda x: (x["date"] == last) & (x["market"] == "TW") & x["ticker"].str.startswith("00"))
    fs = sg.continuity_findings("raw_prices", live, _df())
    g = _only(fs, "group_drop")
    assert len(g) == 1 and g[0].level == "block" and "TW／ETF" in g[0].detail


def test_mid_window_day_missing_blocks():
    mid = DAYS[40]
    live = _df(drop=lambda x: (x["date"] == mid) & (x["market"] == "TWO"))
    fs = sg.continuity_findings("raw_prices", live, None)
    g = _only(fs, "date_gap")
    assert len(g) == 1 and f"{mid:%Y-%m-%d}" in g[0].detail and g[0].level == "block"


def test_mid_window_day_half_blocks():
    mid = DAYS[40]
    live = _df(drop=lambda x: (x["date"] == mid) & (x["market"] == "TWO") & ~x["ticker"].isin(TWO[:3]))
    fs = sg.continuity_findings("raw_prices", live, None)
    assert len(fs) == 1 and fs[0].level == "block" and "只有 3 檔" in fs[0].detail


def _scatter(n):
    """刪 n 筆：不同 ticker、不同日期，每天每市場最多 1 筆（n ≤ 60）。"""
    picks = {(DAYS[10 + i], "TW", TW[i % 10]) for i in range(n)}
    return lambda x: pd.Series([(d, m, t) in picks for d, m, t in zip(x["date"], x["market"], x["ticker"])], index=x.index)


def test_lost_keys_warn_then_block():
    base = _df()
    f5 = [f for f in sg.continuity_findings("raw_prices", _df(drop=_scatter(5)), base) if "不見的" in f.detail]
    assert len(f5) == 1 and f5[0].level == "warn" and "5 筆" in f5[0].detail
    f25 = [f for f in sg.continuity_findings("raw_prices", _df(drop=_scatter(25)), base) if "不見的" in f.detail]
    assert len(f25) == 1 and f25[0].level == "block" and "25 筆" in f25[0].detail
