"""線上資料 → 引擎輸入（框架：Opus 2026-11-29；實作：Sonnet）。

回測（bt/data.py）讀 selfhost 全歷史＋TSD；線上只有 bundle（2023-08 起）＋ tw-hold-data 的 Release `selfhost-data`。
跑「今年 1/1 到今天」與「去年全年」只需要 2023-08 以後，暖機足夠（MA200、126 日動能、60 日上市天數）。

## 輸入檔（路徑由參數給，預設值見常數）
- `bundle_dir/prices_adj.parquet`：date, ticker, open, high, low, close（含息還原）, volume
- `selfhost_dir/raw_prices.parquet`：ticker, market('TW'|'TWO'), date, open, high, low, close, volume, value（元）, chg
- `selfhost_dir/shares.parquet`：ticker, market, date, issued_shares, src（**停在 2026-11-06**，D04 已退排程 → 一律往後 ffill）
- `universe_path`（bundle `fundamentals/universe.parquet`）：ticker, stock_name, industry, listed_shares …
- `bundle_dir/revenue.parquet`：ticker, month('YYYY-MM' 字串), revenue, announced
- `etf_dir/prices.parquet`＋`events.parquet`：0050 含息還原（同 bt/data.py load_0050）

CI 取得 raw_prices／shares：`gh release download selfhost-data -R tongxiaooppo-boop/tw-hold-data -p raw_prices.parquet -p shares.parquet -D data/selfhost --clobber`
（rebuild.yml 接線是下一輪，這輪不動 workflow）。
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BUNDLE_DIR = ROOT / "data" / "upstream"
SELFHOST_DIR = ROOT / "data" / "selfhost"
UNIVERSE_PATH = BUNDLE_DIR / "fundamentals" / "universe.parquet"
ETF_DIR = ROOT / "data" / "etf"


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
    info：{"adj_last": "YYYY-MM-DD", "raw_last": ..., "etf_last": ..., "asof": ..., "data_from": ..., "shares_last": ..., "n_tickers": int}

    已知與回測的差異（不修，記在這裡）：shares 停在 11/06 往後 ffill；尾端停牌的持股會被引擎當下市結算（bt 原行為）；
    ADX 的 ewm 從 2023-08 起算（bt 從 2013 起），靠 parity B 量化；
    營收可見照回測固定「每月 10 日」（features.revenue_visible_month）——今天重跑今年時，10 日的掃描可能用到 10 日之後才公布的營收
    （只影響參考策略 L1；bundle 的 announced 是整批抓取日、不是公布日，無法逐日還原，sol 審查 08，Opus 2026-11-29 決定不修、app 註明）。
    檔案不存在或缺欄 → raise MissingInput（訊息寫哪個檔、缺什麼）。
    """
    raise NotImplementedError


def load_revenue_live(bundle_dir: Path = BUNDLE_DIR, universe_path: Path = UNIVERSE_PATH) -> pd.DataFrame:
    """bt load_revenue() 同格式：ticker, month(pd.Period 'M'), revenue(float), industry(str), market。
    industry 取 universe 的 industry（目前值；L1 只用營收比率，industry 只是 _table 的附欄）；market 填 'twse'/'tpex' 或 None 皆可。
    同 (ticker, month) 重複取最後一筆；排序 (ticker, month)。"""
    raise NotImplementedError


def load_0050_live(etf_dir: Path = ETF_DIR) -> pd.DataFrame:
    """照抄 bt/data.py load_0050() 的算法（不快取）：date, open, close（0050 含息還原）。"""
    raise NotImplementedError


def names(universe_path: Path = UNIVERSE_PATH) -> dict[str, str]:
    """{ticker: stock_name}；檔案不在回 {}。"""
    raise NotImplementedError
