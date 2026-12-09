"""自建上游 D02：興櫃每日行情（櫃買 OpenAPI，只有最新一天）→ `data/selfhost/esb.parquet`。

框架版本：2026-12-09（Opus 定；實作者只填函式內容，不改簽名、欄位、常數名與值、docstring 寫的行為）。

## 為什麼存在
官方端點**只給最近一個交易日、沒有日期參數** ⇒ 沒抓的日子永久失去（同 D09 集保）。TSD 也只從 2026-09-03 才開始收
（`data/universe/daily/*.csv` 的 market=="emerging" 列）。hold／swing 目前不用興櫃；這支寫好備用。

## 狀態：備用程式，**不排程**（使用者 2026-12-09 定，同 D09 `selfhost_tdcc.py`）
只在本機手動跑，產出 `data/selfhost/esb.parquet`（gitignore）。

## 資料源（2026-12-09 Opus 實測，原始回應存 `tests/fixtures/esb/esb_20261209_1400.json`）
- `https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics`：JSON list，每列一檔，鍵
  Date（民國 7 碼 1151209）、Time（HHMMSS，該份快照時間）、SecuritiesCompanyCode、CompanyName、
  PreviousAveragePrice、BuyingPrice、BuyingQuantity、SellingPrice、SellingQuantity、Highest、Lowest、
  Average（**當日加權均價**）、LatestPrice、Buy/Sell、SuspendTime、TransactionVolume（股）、ApplyingDate、ApplyingStatus。
  2026-12-09 15:05 抓到 380 檔、Time 全為 140006（**盤中快照**；興櫃交易到 15:00，收盤後最終 Time 尚未實測）。
- **坑（TSD 踩過）**：
  ① 沒成交的列價格是 "0"（38 檔）或空字串＋成交量 "-"（3117 年程，一整列空白）→ 價格一律存 NaN、volume 存 0，
     **絕對不能把 0 當價格**（TSD 曾因此算出 −100%／−31% 的假長黑）。
  ② 收盤價基準用 **Average（加權均價）**，不用 LatestPrice（可能是一筆 1 股的成交）；LatestPrice 照存在 last 欄。
     取欄位一律用完全相同的鍵名，**不要用「包含」比對**：Average 會撞上 PreviousAveragePrice。
  ③ 休市日端點照樣回**最近一個交易日**的資料 ⇒ 日期一律取回應裡的 Date，不是今天。
  ④ 盤中抓到的是半成品 ⇒ 回應 Date == 今天 且台北時間早於 `READY` → 不收（狀態 too_early）。
- 沒有成交金額欄（TSD 的 amount 是它自己推的）→ 本檔不存金額。

## 欄位（`COLS`）
date（datetime64，日）、ticker（str，4 碼）、name（str）、prev_avg、high、low、avg、last（float64，元；沒成交＝NaN）、
volume（int64，股；沒成交＝0）、snap_time（str，HHMMSS；TSD 匯入的列為 ""）、src（"official"／"tw-stock-data"）。主鍵 (date, ticker)。

## 規矩
- 代號 strip 後 fullmatch `TICKER_PATTERN`，不符整列丟。
- 整份 Date 必須只有一個值；檔數 < `MIN_TICKERS` → 視為截斷，回 None。
- 同主鍵：official 蓋 tw-stock-data；兩邊都 official → snap_time 大的勝（同時間新的勝）；
  official 蓋掉 avg／volume 不同的 TSD 列印 ::warning:: 筆數。
- 合理性（每列）：有成交（volume > 0）時 low ≤ avg ≤ high 且三者 > 0；不符的列 avg／high／low／last 設 NaN 並計數印出（不丟列）。
- TSD 匯入：`data/universe/daily/*.csv` 只取 market=="emerging"；close→avg、last_price→last、high、low、volume；
  price_basis=="無成交" 或 volume==0 → 價格 NaN；prev_avg 一律 NaN（TSD 沒存）。

用法：
    python scripts/selfhost_esb.py                     # 抓最新一份併入
    python scripts/selfhost_esb.py --import-tsd <TSD根目錄>
    python scripts/selfhost_esb.py --verify-tsd <TSD根目錄>   # 官方最新一天 vs TSD 同日 avg／volume；相符率 < VERIFY_MIN → exit 1；TSD 沒那天 → 略過不算失敗
"""
from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
import _retry  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "selfhost" / "esb.parquet"
URL = "https://www.tpex.org.tw/openapi/v1/tpex_esb_latest_statistics"
UA = {"User-Agent": "Mozilla/5.0"}
TZ = timezone(timedelta(hours=8))
FIELD_MAP = {"Date": "date", "Time": "snap_time", "SecuritiesCompanyCode": "ticker", "CompanyName": "name",
             "PreviousAveragePrice": "prev_avg", "Highest": "high", "Lowest": "low", "Average": "avg",
             "LatestPrice": "last", "TransactionVolume": "volume"}      # 鍵名完全相同才取
PRICE_COLS = ["prev_avg", "high", "low", "avg", "last"]
COLS = ["date", "ticker", "name", *PRICE_COLS, "volume", "snap_time", "src"]
KEY = ["date", "ticker"]
SRC_OFFICIAL = "official"
SRC_TSD = "tw-stock-data"
SRC_PRIORITY = {SRC_TSD: 0, SRC_OFFICIAL: 1}
TICKER_PATTERN = r"\d{4}"
MIN_TICKERS = 250                                # 2026-12-09 實測 380；TSD 2026-09～12 約 360–380
READY = time(18, 0)
PRICE_TOL = 0.005                                # verify 比 avg 的容差（元）
VERIFY_MIN = 0.99
TSD_DAILY = "data/universe/daily"

OK, TOO_EARLY, ERROR = "ok", "too_early", "error"


def _get_json(url: str = URL, retries: int = _retry.TRIES) -> list | None:
    """requests＋UA、timeout 60 → r.json()；不是 list → 當失敗；失敗走 _retry.wait_after_failure；全失敗回 None。"""
    ...


def _price(v) -> float:
    """價格字串 → float；""／"-"／"--"／None／"0"／"0.00"（任何等於 0 的值）→ NaN。轉不動 → NaN。"""
    ...


def _volume(v) -> int:
    """成交量字串 → int：去千分位；""／"-"／"--"／None → 0。轉不動 → raise ValueError。"""
    ...


def _roc_date(s: str) -> date:
    """民國 7 碼 "1151209" → date(2026, 12, 9)。格式不對 → raise ValueError。"""
    ...


def parse(payload: list | None, now: datetime | None = None) -> tuple[pd.DataFrame | None, str]:
    """官方 list → (表, 狀態)。now 預設台北現在（測試會傳）。
    None／空 list → (None, ERROR)。任一列缺 FIELD_MAP 的鍵 → (None, ERROR)。Date 不只一個值或轉不動 → (None, ERROR)。
    Date == now.date() 且 now.time() < READY → (None, TOO_EARLY)。代號過濾後檔數 < MIN_TICKERS → (None, ERROR)。
    volume == 0 的列價格全 NaN（不管官方給什麼）。做合理性檢查（見檔頭）。否則 (表, OK)，src=official。
    任何 ERROR 都印 ::warning:: 說是哪一關。"""
    ...


def fetch_latest(now: datetime | None = None) -> tuple[pd.DataFrame | None, str]:
    """`parse(_get_json(), now)`。"""
    ...


def import_tsd(tsd_root: Path) -> pd.DataFrame:
    """讀 tsd_root/TSD_DAILY/*.csv 的 emerging 列（見檔頭），src=tw-stock-data、snap_time=""。
    目錄不存在或一列 emerging 都沒有 → raise FileNotFoundError。"""
    ...


def merge_rows(old: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """見檔頭「同主鍵」。回 (依 KEY 排序的表, official 蓋掉 avg／volume 不同的 TSD 列數)；> 0 印 ::warning::。"""
    ...


def compare(a: pd.DataFrame, b: pd.DataFrame) -> pd.DataFrame:
    """共同 (date, ticker) 上比 volume（相等）與 avg（兩邊都 NaN 算相符；都有值時差 ≤ PRICE_TOL 算相符）。
    回每個 date 一列：date, rows, only_a, only_b, ratio（相符格數 / 比較格數）。無共同日 → 空表（有欄名）。"""
    ...


def _typed(df: pd.DataFrame) -> pd.DataFrame:
    """欄序照 COLS；date→datetime64[ns]（normalize）、ticker／name／snap_time／src→str（NaN→""）、PRICE_COLS→float64、
    volume→int64。空表也回帶 COLS 的空表。"""
    ...


def write(df: pd.DataFrame, out: Path = OUT) -> None:
    """寫 parquet（zstd）。寫前檢查：KEY 不重複、src ⊆ SRC_PRIORITY、volume ≥ 0、PRICE_COLS 沒有 ≤ 0 的值（NaN 可以）；
    不符 → raise ValueError 不寫。父目錄不存在就建。"""
    ...


def _read(out: Path = OUT) -> pd.DataFrame:
    """OUT 存在 → read_parquet 後 `_typed`；不存在 → `_typed(空表)`。"""
    ...


def main(argv=None, now: datetime | None = None) -> int:
    """CLI（見檔頭用法）。路徑一律在呼叫時讀模組層 `OUT`（測試會 monkeypatch）。
    - 無參數：fetch_latest(now)；TOO_EARLY → 印「回應是今天盤中快照（Time …），READY 後再跑」回 1、不寫；
      ERROR → ::error:: 回 1。OK → merge_rows → write；印「資料日期 YYYY-MM-DD｜快照 HH:MM:SS｜N 檔（有成交 M）｜
      新增 X 列｜overridden Y｜累積 W 天」回 0。
    - --import-tsd ROOT：merge_rows(新匯入當 old、舊檔當 new) → write；印「匯入新增 X 列｜累積 W 天｜最早…最晚…」回 0。
    - --verify-tsd ROOT：fetch_latest 與 import_tsd 同日 compare；印表；TSD 沒那天 → 印「官方 D TSD 沒有，略過」回 0；
      ratio < VERIFY_MIN 或 fetch 非 OK → 回 1。不寫檔。"""
    ...


if __name__ == "__main__":
    sys.exit(main())
