"""長波段 v2 測試（框架：Opus 2026-11-29 定測試名稱與預期；實作：Sonnet 填內容）。

全部用 tmp_path 小型假資料（3～6 檔、300～400 個交易日），不讀 data/ 真檔、不連網。
每個測試的預期寫在 docstring，實作不准改預期；做不到就停下回報。
"""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from screener.swing_v2 import engine, features as F, strategies as S


def make_long(n_days=400, tickers=("1101", "1102", "1103", "1104", "1105", "1106"), seed=0,
              drift=0.0, start="2024-01-02", drop_days=None):
    """假長表：欄位同 live.load_prices_long。drop_days＝{ticker: 日期位置集合} 該日整列移除（停牌）。"""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n_days)
    rows = []
    for k, t in enumerate(tickers):
        prev = 50.0 + 5 * k
        for i, d in enumerate(dates):
            r = drift + rng.normal(0, 0.01)
            c = prev * (1 + r)
            o = prev * (1 + rng.normal(0, 0.003))
            h = max(o, c) * 1.004
            lo = min(o, c) * 0.996
            vol = 2_000_000 + 1000 * k
            if not (drop_days and i in drop_days.get(t, ())):
                rows.append(dict(date=d, ticker=t, market="TW", open=o, high=h, low=lo, close=c,
                                 raw_open=o, raw_high=h, raw_low=lo, raw_close=c, ref=prev,
                                 value=c * vol, shares=1e8 * (k + 1), volume=vol))
            prev = c
    return pd.DataFrame(rows)


def make_idx(dates, fall_last=0):
    """0050：緩升；最後 fall_last 天急跌（讓收盤 < MA60）。"""
    close = 100 + np.arange(len(dates)) * 0.1
    if fall_last:
        close[-fall_last:] = close[-fall_last - 1] * np.linspace(0.9, 0.5, fall_last)
    return pd.DataFrame({"date": dates, "open": close, "close": close})


class Toy:
    """測試用策略：buy_on {date: [tickers]}、sell_on {(date, ticker): reason}；每天都是掃描日。"""
    hold_limit = None
    renew_mode = "none"
    cooldown_days = 0
    name = "toy"

    def __init__(self, buy_on=None, sell_on=None, N=3, hold=None):
        self.buy_on, self.sell_on, self.N, self.hold = buy_on or {}, sell_on or {}, N, hold

    def prepare(self, panel, univ, rev, fin, idx0050):
        return None

    def scan_days(self, cal):
        return set(cal)

    def rank(self, ctx):
        return list(self.buy_on.get(ctx.date, []))

    def daily_exit(self, pos, ctx):
        if self.hold and pos.held_days >= self.hold:
            return "max_hold"
        return self.sell_on.get((ctx.date, pos.ticker))

    def scan_exit(self, pos, ctx):
        return None

    def renew(self, pos, ctx):
        return False


def setup(n_days=400, fall_last=0, **kw):
    px = make_long(n_days=n_days, **kw)
    panel = F.Panel(px)
    univ = F.build_universe(panel, None)
    idx = make_idx(panel.cal, fall_last)
    return panel, univ, idx


def every_day_buys(panel, tickers, start):
    return {d: list(tickers) for d in panel.cal if d >= pd.Timestamp(start)}


def write_inputs(root, long_df, shares_days=None, drop_raw_last=0, etf_drop_last=0, with_shares=True,
                 extra_ticker=None):
    """把假長表拆成 bundle／selfhost／universe／etf 檔，回傳各路徑 dict。"""
    bundle, sh, etf = root / "bundle", root / "selfhost", root / "etf"
    (bundle / "fundamentals").mkdir(parents=True)
    sh.mkdir()
    etf.mkdir()
    adj = long_df[["date", "ticker", "open", "high", "low", "close", "volume"]].copy()
    raw = long_df[["ticker", "market", "date", "raw_open", "raw_high", "raw_low", "raw_close", "value", "ref"]].copy()
    raw = raw.rename(columns={"raw_open": "open", "raw_high": "high", "raw_low": "low", "raw_close": "close"})
    raw["chg"] = raw["close"] - raw["ref"]
    raw = raw.drop(columns=["ref"])
    if extra_ticker:
        adj = pd.concat([adj, adj[adj.ticker.eq("1101")].assign(ticker=extra_ticker)])
        raw = pd.concat([raw, raw[raw.ticker.eq("1101")].assign(ticker=extra_ticker)])
    if drop_raw_last:
        raw = raw[raw.date <= raw.date.max() - pd.tseries.offsets.BDay(drop_raw_last)]
    adj = adj.assign(ticker=adj["ticker"] + ".TW")  # 線上 prices_adj 的代號帶 .TW／.TWO
    adj.to_parquet(bundle / "prices_adj.parquet")
    raw.to_parquet(sh / "raw_prices.parquet")
    dates = sorted(long_df.date.unique())
    if with_shares:
        n = shares_days or len(dates)
        keep = dates[:n]
        rows = [dict(ticker=t, market="TW", date=d, issued_shares=g.shares.iloc[0], src="x")
                for t, g in long_df.groupby("ticker") if t != "1106" for d in keep]
        pd.DataFrame(rows).to_parquet(sh / "shares.parquet")
    else:
        pd.DataFrame(columns=["ticker", "market", "date", "issued_shares", "src"]).to_parquet(sh / "shares.parquet")
    tick = sorted(long_df.ticker.unique())
    pd.DataFrame({"ticker": tick, "stock_name": [f"名{t}" for t in tick], "industry": ["半導體業"] * len(tick),
                  "market_type": ["TW"] * len(tick), "listed_shares": [7e7] * len(tick)}
                 ).to_parquet(bundle / "fundamentals" / "universe.parquet")
    months = pd.period_range("2022-01", "2026-12", freq="M")
    pd.DataFrame([dict(ticker=t, month=str(m), revenue=1e6 * (1 + 0.01 * i), announced=pd.Timestamp("2026-01-01"))
                  for t in tick for i, m in enumerate(months)]).to_parquet(bundle / "revenue.parquet")
    idx = make_idx(pd.DatetimeIndex(dates))
    if etf_drop_last:
        idx = idx.iloc[:-etf_drop_last]
    e = idx.assign(ticker="0050", high=idx.close, low=idx.close, volume=1, source="t")
    e.to_parquet(etf / "etf_prices.parquet")
    pd.DataFrame(columns=["ticker", "date", "type", "cash", "prev_close", "ref_price", "factor", "source"]
                 ).to_parquet(etf / "etf_events.parquet")
    return dict(bundle_dir=bundle, selfhost_dir=sh, universe_path=bundle / "fundamentals" / "universe.parquet",
                etf_dir=etf)


def test_keep_open_same_nav_and_trades():
    """同一份資料、同一策略：keep_open=True 與 False 的 nav 逐值相同；
    False 的 trades ＝ True 的 trades ＋ reason='end' 的那幾筆；True 的 open_positions 代號＝False 的 'end' 代號。"""
    panel, univ, idx = setup()
    start, end = "2024-08-01", str(panel.cal[-1].date())
    buys = every_day_buys(panel, ["1101", "1102", "1103"], start)
    kw = dict(start=start, end=end, capital=1_000_000)
    r_f = engine.run(Toy(buys, hold=15), panel, univ, None, None, idx, keep_open=False, **kw)
    r_t = engine.run(Toy(buys, hold=15), panel, univ, None, None, idx, keep_open=True, **kw)
    pd.testing.assert_series_equal(r_f.nav, r_t.nav)
    end_trades = [t for t in r_f.trades if t.reason == "end"]
    rest = [t for t in r_f.trades if t.reason != "end"]
    assert end_trades, "測試資料應該有期末持股"
    assert rest == r_t.trades
    assert not any(t.reason == "end" for t in r_t.trades)
    assert sorted(p.ticker for p in r_t.open_positions) == sorted(t.ticker for t in end_trades)


def test_keep_open_pending_orders():
    """最後一天出現買訊號且有空位 → keep_open=True 的 pending_buys 有該檔 (ticker, amount, signal_date＝最後一天)；
    最後一天觸發出場 → pending_sells 有 {ticker: reason}。"""
    panel, univ, idx = setup()
    cal = panel.cal
    last, early = cal[-1], cal[300]
    buys = {early: ["1101"], last: ["1102"]}
    sells = {(last, "1101"): "ma20"}
    r = engine.run(Toy(buys, sells, N=3), panel, univ, None, None, idx, start=str(cal[290].date()),
                   end=str(last.date()), keep_open=True)
    assert [p.ticker for p in r.open_positions] == ["1101"]
    assert r.pending_sells == {"1101": "ma20"}
    assert len(r.pending_buys) == 1
    tk, amount, sig = r.pending_buys[0]
    assert tk == "1102" and amount > 0 and sig == last


def test_last_rank_ignores_market_filter():
    """0050 收盤 < MA60 的最後一天：last_allowed 為 False、pending_buys 為空，但 last_rank 仍列出訊號股。"""
    panel, univ, idx = setup(fall_last=8)
    last = panel.cal[-1]
    r = engine.run(Toy({last: ["1101", "1102"]}), panel, univ, None, None, idx, start=str(panel.cal[300].date()),
                   end=str(last.date()), market_filter=True, market_ma=60, keep_open=True)
    assert r.last_allowed is False
    assert r.pending_buys == []
    assert r.last_rank == ["1101", "1102"]


def test_fixed_slot_amount_cap():
    """fixed_slot=True、capital=1e6、N=5：任何一筆買進 amount ≤ 200000（淨值漲過 1e6 也一樣）。"""
    panel, univ, idx = setup(drift=0.01)
    start, end = "2024-08-01", str(panel.cal[-1].date())
    buys = every_day_buys(panel, ["1101", "1102", "1103", "1104", "1105"], start)
    r = engine.run(Toy(buys, N=5, hold=10), panel, univ, None, None, idx, start=start, end=end,
                   capital=1_000_000, fixed_slot=True)
    assert r.nav.max() > 1_000_000
    assert len(r.trades) > 5
    assert max(t.amount for t in r.trades) <= 200_000 + 1e-6


def test_panel_has_volume_and_mcap():
    """features.Panel 由含 volume 的長表建立：volume 寬表存在；mcap＝raw_close×shares。長表少 volume 欄 → KeyError。"""
    px = make_long(n_days=30)
    p = F.Panel(px)
    assert p.volume.shape == p.close.shape
    pd.testing.assert_frame_equal(p.mcap, p.raw_close * p.shares)
    with pytest.raises(KeyError):
        F.Panel(px.drop(columns=["volume"]))


def test_load_prices_long_columns_and_ref(tmp_path):
    """live.load_prices_long 吃假的 prices_adj／raw_prices／shares／universe：
    欄位＝date, ticker, market, open, high, low, close, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume；
    ref＝raw close − chg；5 碼代號（例 00631L）被濾掉。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, extra_ticker="00631L")
    df, info = live.load_prices_long(**paths)
    assert list(df.columns) == ["date", "ticker", "market", "open", "high", "low", "close", "raw_open", "raw_high",
                                "raw_low", "raw_close", "ref", "value", "shares", "volume"]
    assert "00631L" not in set(df.ticker)
    m = df.merge(px[["date", "ticker", "ref"]], on=["date", "ticker"], suffixes=("", "_x"))
    assert len(m) == len(df) and np.allclose(m.ref, m.ref_x)
    assert info["n_tickers"] == 6


def test_load_prices_long_common_cutoff(tmp_path):
    """raw_prices 比 prices_adj 少最後 1 天 → 長表最大日＝raw 最大日；info['adj_last'] 比 info['asof'] 晚一天。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, drop_raw_last=1)
    df, info = live.load_prices_long(**paths)
    assert df.date.max() == pd.Timestamp(info["raw_last"]) == pd.Timestamp(info["asof"])
    assert pd.Timestamp(info["adj_last"]) > pd.Timestamp(info["asof"])


def _write_merged(paths, px, drop_last=0, drop_cols=()):
    """在 selfhost_dir 寫 raw_prices_merged.parquet（欄位同週收集；drop_last＝少幾個營業日）。"""
    raw = px[["ticker", "market", "date", "raw_open", "raw_high", "raw_low", "raw_close", "value", "ref"]].copy()
    raw = raw.rename(columns={"raw_open": "open", "raw_high": "high", "raw_low": "low", "raw_close": "close"})
    raw["chg"] = raw["close"] - raw["ref"]
    raw = raw.drop(columns=["ref", *drop_cols])
    if drop_last:
        raw = raw[raw.date <= raw.date.max() - pd.tseries.offsets.BDay(drop_last)]
    raw.to_parquet(paths["selfhost_dir"] / "raw_prices_merged.parquet")
    return raw


def test_raw_merged_preferred(tmp_path):
    """merged 最大日 > weekly → raw_source=merged、raw_last＝merged 最大日。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, drop_raw_last=2)
    mg = _write_merged(paths, px)
    df, info = live.load_prices_long(**paths)
    assert info["raw_source"] == "merged"
    assert info["raw_last"] == pd.Timestamp(mg["date"].max()).strftime("%Y-%m-%d")


def test_raw_merged_older_falls_back(tmp_path):
    """merged 最大日 < weekly → 退回週收集。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px)
    _write_merged(paths, px, drop_last=2)
    df, info = live.load_prices_long(**paths)
    assert info["raw_source"] == "weekly"


def test_raw_merged_missing_cols_falls_back(tmp_path):
    """merged 缺 chg → 退回週收集，不 raise。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, drop_raw_last=2)
    _write_merged(paths, px, drop_cols=("chg",))
    df, info = live.load_prices_long(**paths)
    assert info["raw_source"] == "weekly"


def test_raw_merged_absent_falls_back(tmp_path):
    """沒有 merged 檔 → 週收集。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px)
    df, info = live.load_prices_long(**paths)
    assert info["raw_source"] == "weekly"


def test_load_prices_long_shares_ffill_and_fallback(tmp_path):
    """shares 只到第 10 天 → 之後各天沿用第 10 天的股數；完全沒有 shares 紀錄的代號用 universe.listed_shares。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, shares_days=10)
    df, _ = live.load_prices_long(**paths)
    dates = sorted(px.date.unique())
    a = df[df.ticker.eq("1101")].set_index("date").shares
    assert a.loc[dates[10:]].nunique() == 1 and a.loc[dates[9]] == 1e8 and a.loc[dates[-1]] == 1e8
    assert (df[df.ticker.eq("1106")].shares == 7e7).all()


def test_load_prices_long_missing_file(tmp_path):
    """raw_prices.parquet 不存在 → raise live.MissingInput，訊息含檔名。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px)
    (paths["selfhost_dir"] / "raw_prices.parquet").unlink()
    with pytest.raises(live.MissingInput, match="raw_prices.parquet"):
        live.load_prices_long(**paths)


def test_revenue_live_period_month(tmp_path):
    """load_revenue_live：month 轉成 Period('M')；同 (ticker, month) 兩筆取最後一筆；industry 來自 universe。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px)
    f = paths["bundle_dir"] / "revenue.parquet"
    r = pd.read_parquet(f)
    dup = r[(r.ticker == "1101") & (r.month == "2024-01")].assign(revenue=999.0)
    pd.concat([r, dup]).to_parquet(f)
    out = live.load_revenue_live(paths["bundle_dir"], paths["universe_path"])
    assert out.month.dtype == "period[M]"
    row = out[(out.ticker == "1101") & (out.month == pd.Period("2024-01", "M"))]
    assert len(row) == 1 and row.revenue.iloc[0] == 999.0
    assert set(out.industry) == {"半導體業"}


def test_watch_text_ext():
    """ExtStrategy.watch：收盤在 20MA 之上 → '站上 20 日線'；連 2 天在下 → 文字含 '第 2 天'。"""
    cal = pd.bdate_range("2025-01-01", periods=5)
    streak = pd.DataFrame({"1101": [0, 0, 0, 1, 2]}, index=cal, dtype=float)
    st = S.make("X3", ({"X3": None}, None, streak))
    pos = SimpleNamespace(ticker="1101")

    def ctx(d):
        return SimpleNamespace(date=d, data=SimpleNamespace(streak=streak))

    assert st.watch(pos, ctx(cal[2])) == "站上 20 日線"
    assert "第 2 天" in st.watch(pos, ctx(cal[4]))


def test_watch_text_l1():
    """L1GrowthMomentum.watch：文字含 high_close×0.75 的值（2 位小數）與 '100 日線'。"""
    cal = pd.bdate_range("2025-01-01", periods=2)
    exit_ma = pd.DataFrame({"1101": [10.0, 9.5]}, index=cal)
    st = S.L1GrowthMomentum()
    pos = SimpleNamespace(ticker="1101", high_close=12.3456)
    text = st.watch(pos, SimpleNamespace(date=cal[1], data=SimpleNamespace(exit_ma=exit_ma)))
    assert f"{12.3456 * 0.75:.2f}" in text and "100 日線" in text


def test_keep_open_rejects_entry_delay():
    """keep_open=True 且 entry_delay=1 → ValueError。"""
    panel, univ, idx = setup(n_days=120)
    with pytest.raises(ValueError):
        engine.run(Toy(), panel, univ, None, None, idx, start="2024-03-01", end=str(panel.cal[-1].date()),
                   keep_open=True, entry_delay=1)


def test_ext_streak_uses_traded_days(tmp_path):
    """某股中間停牌 2 天（該日無收盤）：streak 只算有成交的日子——停牌前連 1 天、復牌後再 1 天 → streak＝2，不是 4；停牌日 streak 為 NaN。"""
    panel, univ, idx = setup(n_days=300, drop_days={"1101": {203, 204}})
    sig, below3, streak = S.build_signals(panel, univ, idx)
    col = streak["1101"]
    assert col.loc[panel.cal[[203, 204]]].isna().all()
    c = panel.close["1101"].dropna()
    b = (c < c.rolling(20).mean()).astype(int)
    expect = b.groupby((b == 0).cumsum()).cumsum().astype(float)
    assert np.array_equal(col.loc[c.index].to_numpy(), expect.to_numpy())
    assert expect.max() >= 2, "測試資料應有連續跌破"


def test_live_cutoff_includes_0050(tmp_path):
    """0050 最後日比 adj／raw 早 1 天 → info['asof']＝0050 最後日，長表沒有更晚的列。"""
    from screener.swing_v2 import live
    px = make_long(n_days=40)
    paths = write_inputs(tmp_path, px, etf_drop_last=1)
    df, info = live.load_prices_long(**paths)
    assert info["asof"] == info["etf_last"] and pd.Timestamp(info["asof"]) < pd.Timestamp(info["adj_last"])
    assert df.date.max() == pd.Timestamp(info["asof"])


def test_build_payload_schema(tmp_path):
    """build_swing_v2.build() 吃 tmp_path 假資料：strategies 依 REGISTRY 順序 X3、X2、L1；
    每個策略有 ytd/prev_year/nav_now/cash/holdings/next_open/signals/trades/scan_note；_meta.filter 有 ma/close_0050/ma_0050/bear。"""
    import build_swing_v2
    px = make_long(n_days=800, start="2023-09-01")
    paths = write_inputs(tmp_path, px)
    out = build_swing_v2.build(**paths)
    assert [x["key"] for x in out["strategies"]] == ["X3", "X2", "L1"]
    need = {"ytd", "prev_year", "nav_now", "cash", "holdings", "next_open", "signals", "trades", "scan_note"}
    year = int(out["_meta"]["asof"][:4])
    for st in out["strategies"]:
        assert need <= set(st)
        assert {"buy", "sell"} == set(st["next_open"])
        assert st["prev_year"] is not None and st["prev_year"]["year"] == year - 1
    assert {"ma", "close_0050", "ma_0050", "bear"} <= set(out["_meta"]["filter"])
    json.dumps(out, ensure_ascii=False)


def test_main_missing_input_keeps_old_json(tmp_path, monkeypatch):
    """OUT 先寫一份舊 JSON；輸入缺檔 → main() 回 0，OUT 內容不變。"""
    import build_swing_v2
    out = tmp_path / "swing_v2.json"
    out.write_text('{"old": 1}', encoding="utf-8")
    monkeypatch.setattr(build_swing_v2, "OUT", out)
    assert build_swing_v2.main(["--selfhost-dir", str(tmp_path / "missing")]) == 0
    assert out.read_text(encoding="utf-8") == '{"old": 1}'


def test_idx_ret_open_uses_first_trading_day_open():
    """2026-11-29：0050 今年報酬改用當年第一個交易日開盤（同 ETF 頁），不是去年最後收盤。"""
    import build_swing_v2 as b
    idx = pd.DataFrame({"date": pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05"]),
                        "open": [90.0, 100.0, 101.0], "close": [95.0, 102.0, 110.0]})
    assert b._idx_ret_open(idx, 2026, "2026-01-05") == pytest.approx(0.10)
    assert b._idx_ret_open(idx, 2027, "2027-01-05") is None
