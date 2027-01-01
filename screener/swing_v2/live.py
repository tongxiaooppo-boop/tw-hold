"""線上資料 → 引擎輸入（框架：Opus 2026-11-29；實作：Sonnet）。

回測（bt/data.py）讀 selfhost 全歷史＋TSD；線上只有 bundle（2023-08 起）＋ tw-hold-data 的 Release `selfhost-data`。
跑「今年 1/1 到今天」與「去年全年」只需要 2023-08 以後，暖機足夠（MA200、126 日動能、60 日上市天數）。

## 輸入檔（路徑由參數給，預設值見常數）
- `bundle_dir/prices_adj.parquet`：date, ticker, open, high, low, close（含息還原）, volume
- `selfhost_dir/raw_prices.parquet`：週收集原始價（必要檔）：ticker, market('TW'|'TWO'), date, open, high, low, close, volume, value（元）, chg
- `selfhost_dir/raw_prices_merged.parquet`（選用，發佈層）：週收集＋每日 OpenAPI 合併後的原始價，欄位同上。
  存在、欄位齊全、且最大日 ≥ 週收集最大日 → 讀它（info["raw_source"]="merged"）；否則退回週收集（"weekly"）並印 [WARN]。
- `selfhost_dir/shares.parquet`：ticker, market, date, issued_shares, src（**停在 2026-11-06**，D04 已退排程 → 一律往後 ffill）
- `universe_path`（bundle `fundamentals/universe.parquet`）：ticker, stock_name, industry, listed_shares …
- `bundle_dir/revenue.parquet`：ticker, month('YYYY-MM' 字串), revenue, announced
- `etf_dir/etf_prices.parquet`＋`etf_events.parquet`：0050 含息還原（同 bt/data.py load_0050）

CI 取得 raw_prices／shares：`gh release download selfhost-data -p raw_prices.parquet -p shares.parquet -D data/selfhost --clobber`；
合併後原始價：`gh release download datapack-selfhost -p raw_prices_merged.parquet -D data/selfhost --clobber`（rebuild.yml 已接線）。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BUNDLE_DIR = ROOT / "data" / "upstream"
SELFHOST_DIR = ROOT / "data" / "selfhost"
UNIVERSE_PATH = BUNDLE_DIR / "fundamentals" / "universe.parquet"
ETF_DIR = ROOT / "data" / "reference"


class MissingInput(RuntimeError):
    """必要輸入檔不存在或缺欄位。build 端接住後保留舊 JSON、不讓 rebuild 變紅。"""


def load_prices_long(bundle_dir: Path = BUNDLE_DIR, selfhost_dir: Path = SELFHOST_DIR,
                     universe_path: Path = UNIVERSE_PATH, etf_dir: Path = ETF_DIR) -> tuple[pd.DataFrame, dict]:
    """回傳 (長表, info)。長表欄位與 bt/data.py load_prices() 相同，外加 volume：
    date, ticker, market, open, high, low, close, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume
    步驟（照 bt load_prices 2015 後那段）：
    1. adj：bundle prices_adj，只留 4 碼數字代號。volume 取 adj 的 volume。
    2. raw：raw_prices，ref＝close−chg；改名 raw_open…raw_close；與 adj 以 (ticker, date) inner merge（validate='one_to_one'）。
    3. 共同截止日＝min(adj 最大日, raw 最大日, 0050 最大日〔load_0050_live(etf_dir)〕)；之後的列丟掉（info 記三個最大日與截止日）。
       （0050 落後時引擎的 MA60 濾網會因 NaN 放行，所以 0050 一定要涵蓋截止日。）
    4. shares：每檔以 merge_asof(backward) 取 ≤ 當日最近一筆 issued_shares；完全沒有 shares 紀錄的代號，用 universe.listed_shares 填（常數）。
       兩者都沒有 → NaN（mcap NaN → 不進母體，正常）。
    5. 排序 (ticker, date)，reset_index。
    info：{"raw_source": "merged"|"weekly", "adj_last": "YYYY-MM-DD", "raw_last": ..., "etf_last": ..., "asof": ..., "data_from": ..., "shares_last": ..., "n_tickers": int}

    已知與回測的差異（不修，記在這裡）：shares 停在 11/06 往後 ffill；尾端停牌的持股會被引擎當下市結算（bt 原行為）；
    ADX 的 ewm 從 2023-08 起算（bt 從 2013 起），靠 parity B 量化；
    營收可見照回測固定「每月 10 日」（features.revenue_visible_month）——今天重跑今年時，10 日的掃描可能用到 10 日之後才公布的營收
    （只影響參考策略 L1；bundle 的 announced 是整批抓取日、不是公布日，無法逐日還原，sol 審查 08，Opus 2026-11-29 決定不修、app 註明）。
    檔案不存在或缺欄 → raise MissingInput（訊息寫哪個檔、缺什麼）。
    """
    adj_p = Path(bundle_dir) / "prices_adj.parquet"
    raw_p = Path(selfhost_dir) / "raw_prices.parquet"
    sh_p = Path(selfhost_dir) / "shares.parquet"
    uni_p = Path(universe_path)
    for f in (adj_p, raw_p, sh_p, uni_p):
        if not f.exists():
            raise MissingInput(f"找不到輸入檔：{f.name}（{f}）")
    etf = load_0050_live(etf_dir)

    def _read(path, cols):
        df = pd.read_parquet(path)
        miss = [c for c in cols if c not in df.columns]
        if miss:
            raise MissingInput(f"{path.name} 缺欄位：{miss}")
        return df

    adj = _read(adj_p, ["date", "ticker", "open", "high", "low", "close", "volume"])
    adj = adj[["date", "ticker", "open", "high", "low", "close", "volume"]].copy()
    adj["ticker"] = adj["ticker"].astype(str).str.replace(r"\.(TW|TWO)$", "", regex=True)  # 線上檔代號帶 .TW／.TWO
    adj = adj[adj["ticker"].str.fullmatch(r"\d{4}")]
    adj["date"] = pd.to_datetime(adj["date"]).astype("datetime64[ns]")

    raw_cols = ["ticker", "market", "date", "open", "high", "low", "close", "value", "chg"]
    raw = _read(raw_p, raw_cols).copy()
    raw_source = "weekly"
    mg_p = Path(selfhost_dir) / "raw_prices_merged.parquet"
    mg = None
    if mg_p.exists():
        try:
            mg = _read(mg_p, raw_cols).copy()
        except MissingInput:
            mg = None  # 缺必要欄位視同缺
    if mg is not None and len(mg) and pd.to_datetime(mg["date"]).max() >= pd.to_datetime(raw["date"]).max():
        raw, raw_source = mg, "merged"
    else:
        print("[WARN] 合併原始價缺或較舊，改用週收集")
    raw["ticker"] = raw["ticker"].astype(str)
    raw = raw[raw["ticker"].str.fullmatch(r"\d{4}")]
    raw["date"] = pd.to_datetime(raw["date"]).astype("datetime64[ns]")
    raw["ref"] = raw["close"] - raw["chg"]
    raw = raw.rename(columns={"open": "raw_open", "high": "raw_high", "low": "raw_low", "close": "raw_close"})
    raw = raw[["ticker", "market", "date", "raw_open", "raw_high", "raw_low", "raw_close", "ref", "value"]]

    px = adj.merge(raw, on=["ticker", "date"], how="inner", validate="one_to_one")

    adj_last, raw_last = adj["date"].max(), raw["date"].max()
    etf_last = pd.Timestamp(etf["date"].max())
    asof = min(adj_last, raw_last, etf_last)
    px = px[px["date"] <= asof]

    sh = _read(sh_p, ["ticker", "date", "issued_shares"])[["ticker", "date", "issued_shares"]].copy()
    sh["ticker"] = sh["ticker"].astype(str)
    sh["date"] = pd.to_datetime(sh["date"]).astype("datetime64[ns]")
    sh = sh.dropna(subset=["issued_shares"]).sort_values("date")
    px = px.sort_values("date")
    px = pd.merge_asof(px, sh.rename(columns={"date": "_sh_date", "issued_shares": "shares"}),
                       left_on="date", right_on="_sh_date", by="ticker", direction="backward")
    px = px.drop(columns=["_sh_date"])
    uni = _read(uni_p, ["ticker", "listed_shares"])
    listed = uni.assign(ticker=uni["ticker"].astype(str)).drop_duplicates("ticker", keep="last").set_index("ticker")["listed_shares"]
    no_rec = ~px["ticker"].isin(set(sh["ticker"]))
    px.loc[no_rec, "shares"] = px.loc[no_rec, "ticker"].map(listed).astype(float)
    px["shares"] = px["shares"].astype(float)

    cols = ["date", "ticker", "market", "open", "high", "low", "close", "raw_open", "raw_high", "raw_low",
            "raw_close", "ref", "value", "shares", "volume"]
    px = px[cols].sort_values(["ticker", "date"]).reset_index(drop=True)
    fmt = lambda t: pd.Timestamp(t).strftime("%Y-%m-%d")
    info = {"adj_last": fmt(adj_last), "raw_last": fmt(raw_last), "etf_last": fmt(etf_last),
            "asof": fmt(asof), "data_from": fmt(px["date"].min()), "shares_last": fmt(sh["date"].max()),
            "n_tickers": int(px["ticker"].nunique()), "raw_source": raw_source}
    return px, info


def load_revenue_live(bundle_dir: Path = BUNDLE_DIR, universe_path: Path = UNIVERSE_PATH) -> pd.DataFrame:
    """bt load_revenue() 同格式：ticker, month(pd.Period 'M'), revenue(float), industry(str), market。
    industry 取 universe 的 industry（目前值；L1 只用營收比率，industry 只是 _table 的附欄）；market 填 'twse'/'tpex' 或 None 皆可。
    同 (ticker, month) 重複取最後一筆；排序 (ticker, month)。"""
    rev_p = Path(bundle_dir) / "revenue.parquet"
    uni_p = Path(universe_path)
    for f in (rev_p, uni_p):
        if not f.exists():
            raise MissingInput(f"找不到輸入檔：{f.name}（{f}）")
    r = pd.read_parquet(rev_p)
    miss = [c for c in ("ticker", "month", "revenue") if c not in r.columns]
    if miss:
        raise MissingInput(f"{rev_p.name} 缺欄位：{miss}")
    r = r[["ticker", "month", "revenue"]].copy()
    r["ticker"] = r["ticker"].astype(str)
    r["month"] = pd.PeriodIndex(r["month"].astype(str), freq="M")
    r["revenue"] = r["revenue"].astype(float)
    r = r.drop_duplicates(["ticker", "month"], keep="last")
    u = pd.read_parquet(uni_p)
    u = u.assign(ticker=u["ticker"].astype(str)).drop_duplicates("ticker", keep="last").set_index("ticker")
    r["industry"] = r["ticker"].map(u["industry"]) if "industry" in u.columns else None
    r["market"] = r["ticker"].map(u["market_type"]) if "market_type" in u.columns else None
    return r.sort_values(["ticker", "month"]).reset_index(drop=True)


def load_0050_live(etf_dir: Path = ETF_DIR) -> pd.DataFrame:
    """照抄 bt/data.py load_0050() 的算法（不快取）：date, open, close（0050 含息還原）。"""
    ep, vp = Path(etf_dir) / "etf_prices.parquet", Path(etf_dir) / "etf_events.parquet"
    for f in (ep, vp):
        if not f.exists():
            raise MissingInput(f"找不到輸入檔：{f.name}（{f}）")
    p = pd.read_parquet(ep)
    p = p[p.ticker.eq('0050')].sort_values('date').set_index('date')
    e = pd.read_parquet(vp)
    factor = pd.Series(1.0, index=p.index)
    for event in e[e.ticker.eq('0050')].itertuples():
        factor.loc[factor.index < event.date] *= event.factor
    d = p[['open', 'close']].mul(factor, axis=0).reset_index()
    d["date"] = pd.to_datetime(d["date"]).astype("datetime64[ns]")
    return d


def names(universe_path: Path = UNIVERSE_PATH) -> dict[str, str]:
    """{ticker: stock_name}；檔案不在回 {}。"""
    p = Path(universe_path)
    if not p.exists():
        return {}
    u = pd.read_parquet(p, columns=["ticker", "stock_name"])
    return dict(zip(u["ticker"].astype(str), u["stock_name"].astype(str)))
