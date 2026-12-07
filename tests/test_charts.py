"""M4：個股查詢的圖 + F-Score 表（合成資料，不打網路）。"""

from __future__ import annotations

import numpy as np
import pandas as pd

import app.stockcharts as ch


def _px(n: int = 300):
    d = pd.date_range("2024-01-01", periods=n, freq="B")
    close = 100 + np.cumsum(np.random.default_rng(0).normal(0.1, 1, n))
    return pd.DataFrame({"date": d, "open": close, "high": close + 1,
                         "low": close - 1, "close": close, "volume": 1e6})


def _qf(n: int = 20):
    pe = pd.date_range("2021-03-31", periods=n, freq="QE")
    return pd.DataFrame({
        "period_end": pe, "eps": np.linspace(1, 3, n), "ttm_eps": np.linspace(4, 10, n),
        "revenue": 1000.0, "op_income": 200.0, "net_income": 150.0,
        "gross_profit": 350.0,       # 單季毛利，margins() 2026-09-24 起改吃這欄算單季毛利率
        "gross_margin": np.linspace(0.3, 0.4, n), "ocf": 250.0, "ocf_net": 250.0,
        "capex": 80.0,
        **{k: 1 for k in ch.F_LABELS}, "f_turnover": 0,
    })


def test_kline_有均線():
    fig = ch.kline(_px(), "測試")
    names = {t.name for t in fig.data}
    assert "還原K線" in names and "季線" in names and "年線" in names


def test_kline_有區間_用短均線且設x軸範圍():
    import pandas as pd
    px = _px(400)
    start = pd.Timestamp(px["date"].max()) - pd.Timedelta(days=92)
    fig = ch.kline(px, "測試", start=start, ma=ch._MA_SHORT)
    names = {t.name for t in fig.data}
    assert "MA5" in names and "MA20" in names and "年線" not in names
    assert fig.layout.xaxis.range is not None       # 有裁顯示窗


def _river_frame(frame, mults=(10, 15, 20)):
    return {"frame": frame, "metric": "pe", "mults": mults,
            "legend": "已公布 4 季 EPS × 歷史 20%／50%／80% 本益比",
            "reason": None if mults else "沒有估值倍數", "note": None}


def test_pe_river_有區間():
    px = _px(400).rename(columns={"close": "price"})
    for column in ("p20", "p50", "p80"):
        px[column] = 20.0
    start = pd.Timestamp(px["date"].max()) - pd.Timedelta(days=180)
    fig = ch.pe_river(_river_frame(px), "測試", start=start)
    assert fig.layout.xaxis.range is not None
    assert [t.name for t in fig.data] == ["20%", "50%", "80%", "收盤"]


def test_pe_river_空_per_不爆():
    px = _px().rename(columns={"close": "price"})
    fig = ch.pe_river(_river_frame(px, None), "測試")
    assert "沒有估值倍數" in fig.layout.title.text
    assert len(fig.data) == 1 and fig.data[0].name == "收盤"


def test_pe_river_有河道():
    frame = pd.DataFrame(columns=["date", "price", "base", "p20", "p50", "p80"])
    fig = ch.pe_river(_river_frame(frame), "測試")
    assert len(fig.data) == 0


def test_fscore_table_9項_不加總():
    t = ch.fscore_table(_qf())
    assert len(t) == 9
    assert set(t["狀態"]) <= {"✅ 成立", "⬜ 未達"}
    assert "總分" not in t["項目"].values and "分數" not in "".join(t["項目"])


def test_margins_三率():
    fig = ch.margins(_qf(), "測試")
    assert {t.name for t in fig.data} == {"毛利率", "營益率", "稅後淨利率"}


def test_margins_毛利率跟其他兩率同口徑():
    """2026-09-24 Opus 審核抓到的既有 bug：原本毛利率吃 TTM 欄位、營益率/淨利率
    吃單季，三條線同張圖口徑不一致。改成三條都用單季，這裡用會製造出明顯落差
    的資料驗證不會再混用。"""
    qf = _qf()
    qf["gross_profit"] = qf["revenue"] * 0.9          # 單季毛利率應該 ≈ 90%
    fig = ch.margins(qf, "測試")
    gm = next(t for t in fig.data if t.name == "毛利率")
    assert all(abs(y - 90) < 1e-6 for y in gm.y)       # 不是 _qf() 裡那組 30~40% 的 TTM 值


def test_kline_新股區間夾到實際資料起點():
    """2026-09-24 修的 bug：選的顯示區間比股票實際歷史還長時，x 軸不該留白。"""
    px = _px(n=60)                                     # 只有 60 個交易日的「新股」
    end = pd.to_datetime(px["date"]).max()
    start = end - pd.Timedelta(days=365)                # 選「1年」但資料沒那麼長
    fig = ch.kline(px, "新股", start, ch._MA_SHORT)
    assert fig.layout.xaxis.range[0] == pd.to_datetime(px["date"]).min()


def test_kline_右側留白不切掉最後一根():
    """2026-09-26 使用者發現最右邊那根柱子/K棒常被切一半——range 右界剛好卡在
    最後一筆日期上，畫布只畫得出它的左半邊。修法是右界留半個資料間距的緩衝。"""
    px = _px(n=60)
    end = pd.to_datetime(px["date"]).max()
    start = end - pd.Timedelta(days=10)
    fig = ch.kline(px, "測試", start, ch._MA_SHORT)
    assert fig.layout.xaxis.range[1] > end


def test_dividends_chart_涵蓋定存判準需要的年數():
    """2026-09-24 修的 bug：股利圖窗口一度改成 5 年，畫不出定存軌「連續配息
    ≥7年」判準需要的資料。回歸測試釘住至少 7 年。"""
    assert ch.DIVIDEND_YEARS_LOOKBACK >= 7


def test_institutional_net_三法人柱加累計線():
    dates = pd.date_range("2026-01-01", periods=40, freq="B")
    c = pd.DataFrame({"date": dates, "foreign": np.arange(40) - 20.0,
                      "trust": 1.0, "dealer": -0.5})
    fig = ch.institutional_net(c, "測試")
    names = {t.name for t in fig.data}
    assert {"外資", "投信", "自營", "三大合計20日累計"} <= names
    assert fig.layout.barmode == "relative"


def test_monthly_revenue_柱加YoY線():
    m = pd.period_range("2022-01", periods=30, freq="M").astype(str)
    rev = pd.DataFrame({"month": pd.to_datetime(m),
                        "revenue": np.linspace(1e8, 3e8, 30)})
    fig = ch.monthly_revenue(rev, "測試")
    names = {t.name for t in fig.data}
    assert "月營收（億）" in names and "月營收年增 %" in names
    fig2 = ch.monthly_revenue(rev, "測試", pd.Timestamp("2023-06-01"))
    assert list(fig2.layout.xaxis.range)[0] == pd.Timestamp("2023-06-01")


# ── 2026-10-20 短區間最少筆數（與 Opus 討論）──────────────────────────────
def _rev30():
    m = pd.period_range("2022-01", periods=30, freq="M").astype(str)
    return pd.DataFrame({"month": pd.to_datetime(m), "revenue": np.linspace(1e8, 3e8, 30)})


def test_min_start_None不處理():
    assert ch._min_start(pd.Series(pd.date_range("2024-01-01", periods=5)), None, 13) == (None, False)


def test_min_start_足夠不放寬():
    months = _rev30()["month"]                      # 2022-01 ~ 2024-06
    eff, widened = ch._min_start(months, pd.Timestamp("2023-06-01"), 13)   # 2023-06 ~ 2024-06 剛好 13 根
    assert eff == pd.Timestamp("2023-06-01") and widened is False


def test_monthly_revenue_3月放寬到13根():
    rev = _rev30()
    start = pd.Timestamp("2024-06-01") - pd.Timedelta(days=92)      # 只剩約 3 根
    fig = ch.monthly_revenue(rev, "測試", start)
    assert list(fig.layout.xaxis.range)[0] == pd.Timestamp("2023-06-01")   # 倒數第 13 根
    assert "近 13 個月" in fig.layout.title.text


def test_monthly_revenue_一月今年至今不空():
    m = pd.period_range("2023-01", periods=24, freq="M").astype(str)      # 到 2024-12，2025 還沒公布
    rev = pd.DataFrame({"month": pd.to_datetime(m), "revenue": np.linspace(1e8, 2e8, 24)})
    fig = ch.monthly_revenue(rev, "測試", pd.Timestamp("2025-01-01"))
    assert list(fig.layout.xaxis.range)[0] == pd.Timestamp("2023-12-01")


def test_monthly_revenue_資料不足13筆夾到最早():
    rev = _rev30().head(13)
    fig = ch.monthly_revenue(rev, "測試", pd.Timestamp("2030-01-01"))
    assert list(fig.layout.xaxis.range)[0] == pd.Timestamp("2022-01-01")


def test_monthly_revenue_缺月按實際筆數算():
    rev = _rev30().drop(index=[20, 21])                            # 缺 2 個月
    eff, widened = ch._min_start(rev["month"], pd.Timestamp("2024-05-01"), 13)
    assert widened is True and int((rev["month"] >= eff).sum()) == 13


def test_kline_年初日線至少20根():
    px = _px(n=250)
    dates = pd.to_datetime(px["date"]).sort_values().reset_index(drop=True)
    start = dates.iloc[-3]                                          # 只剩 3 根
    fig = ch.kline(px, "測試", start, ch._MA_SHORT)
    assert list(fig.layout.xaxis.range)[0] == dates.iloc[-20]


def test_kline_3月不放寬():
    px = _px(n=250)
    end = pd.to_datetime(px["date"]).max()
    start = end - pd.Timedelta(days=92)
    fig = ch.kline(px, "測試", start, ch._MA_SHORT)
    assert list(fig.layout.xaxis.range)[0] == start


def _x_days(fig) -> int:
    lo, hi = fig.layout.xaxis.range
    return (pd.Timestamp(hi) - pd.Timestamp(lo)).days


def test_長期圖選3月仍至少顯示約一年():
    px = _px(600).rename(columns={"close": "price"})
    for column in ("p20", "p50", "p80"):
        px[column] = 20.0
    end = pd.Timestamp(px["date"].max())
    start = end - pd.Timedelta(days=92)
    assert _x_days(ch.pe_river(_river_frame(px), "測試", start=start)) >= 240
    per = pd.DataFrame({"date": px["date"], "dividend_yield": 3.0})
    assert _x_days(ch.yield_trend(per, "測試", start=start)) >= 240


def test_長期圖資料不足一年就顯示全部():
    per = pd.DataFrame({"date": pd.bdate_range("2026-01-01", periods=100), "dividend_yield": 3.0})
    start = per["date"].max() - pd.Timedelta(days=30)
    fig = ch.yield_trend(per, "測試", start=start)
    assert pd.Timestamp(fig.layout.xaxis.range[0]) == per["date"].min()


def test_K線選3月不受長期圖門檻影響():
    px = _px(600)
    start = pd.Timestamp(px["date"].max()) - pd.Timedelta(days=92)
    assert _x_days(ch.kline(px, "測試", start)) < 120


def test_長期圖最低點數統一250():
    # T43：河流圖／殖利率圖短區間放寬的最低點數＝250 交易日（全站一年口徑）
    assert ch.MIN_POINTS_YEAR == 250


def test_波段法人圖跟隨所選區間():
    # K47／T44：波段分頁法人圖不再寫死 120 天，跟 K 線同一個區間
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    assert "_chart(ch.institutional_net, chp, nm, _ago(120))" not in src
    assert "_chart(ch.institutional_net, chp, nm, _ago(_swing_days))" in src


def test_cashflow_金融不畫自由現金流():
    qf = _qf()
    fin = ch.cashflow(qf, "X", financial=True)
    assert [t.name for t in fin.data] == ["營運現金流", "資本支出"]
    assert "金融業不看自由現金流" in fin.layout.title.text
    nor = ch.cashflow(qf, "X")
    assert len(nor.data) == 3 and "自由現金流" in [t.name for t in nor.data]
