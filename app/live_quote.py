"""個股查詢頁「手動更新盤中成交價」（2026-12-08 使用者要求）。

只在個股查詢頁的現價上連點 TRIGGER_CLICKS 次才抓一次；平常不抓。來源＝證交所盤中報價
（mis.twse.com.tw getStockInfo，上市上櫃同一支；非正式公開 API）。本模組不 import streamlit。

2026-12-08 實測（本機＋Streamlit Cloud）：
- 雲端用系統預設憑證就連得上；12 次請求有 2 次 ConnectionResetError，緊接著重打就成功 → 要重試。
- 不知道一檔是上市還是上櫃：`ex_ch=tse_<代號>.tw|otc_<代號>.tw` 兩個一起查，不存在的那個回
  `{"c": "", "z": "-", ...}`（c 是空字串），要濾掉。
- 成交價 `z` 在兩次撮合之間會是 "-"（連 2330 也會）；收盤後 `z`＝收盤價、`t`＝"13:30:00"。
- `d`＝"YYYYMMDD"、`t`＝"HH:MM:SS"（台北）。

已知限制：停損表用還原價歷史，盤中價是原始價；除權息當天盤中兩者基準差一個股利，沒有另外處理。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

import pandas as pd

MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
TIMEOUT_S = 10
COOLDOWN_S = 30          # 全站共用：兩次對外請求至少隔這麼久
TRIGGER_CLICKS = 3       # 連點幾次才觸發
CLICK_WINDOW_S = 5.0     # 這幾秒內點滿才算（每點一次要一次往返，不能設太短）
MAX_ATTEMPTS = 3         # 一次更新最多打幾發（連線被重設、成交價是 "-" 都算一發）
RETRY_WAIT_S = 2.5       # 成交價是 "-" 時等多久再打（連線被重設不等，直接重打）

OK, NO_TRADE, NOT_FOUND, ERROR, BUSY = "ok", "no_trade", "not_found", "error", "busy"


@dataclass(frozen=True)
class LiveQuote:
    code: str
    status: str                  # OK／NO_TRADE／NOT_FOUND／ERROR／BUSY
    price: float | None = None   # 只有 OK 有值
    trade_date: str | None = None   # "YYYY-MM-DD"（來源 d 欄）；OK、NO_TRADE 有值
    trade_time: str | None = None   # "HH:MM:SS"（來源 t 欄）；OK、NO_TRADE 有值
    fetched_at: str = ""         # 台北時間 "YYYY-MM-DD HH:MM:SS"（我們抓的時刻）
    wait_s: int = 0              # 只有 BUSY：還要等幾秒（無條件進位，至少 1）
    detail: str = ""             # 只有 ERROR：例外類別名稱與訊息前 120 字


def build_url(code: str) -> str:
    """回 `MIS_URL?ex_ch=tse_<code>.tw|otc_<code>.tw&json=1&delay=0`（`|` 不編碼，requests 會處理）。"""
    raise NotImplementedError


def parse(payload: dict, code: str, fetched_at: str) -> LiveQuote:
    """把來源回應轉成 LiveQuote。純函式、不丟例外。
    - 取 `payload["msgArray"]` 裡 `c == code` 的第一列；沒有（或 msgArray 缺、不是 list）→ NOT_FOUND。
    - 該列 `d`（8 碼數字）→ trade_date "YYYY-MM-DD"；`t` → trade_time；格式不對就 None。
    - `z` 轉 float 且 > 0 → OK、price＝該值；否則（"-"、空、非數字、≤ 0）→ NO_TRADE、price None。
    """
    raise NotImplementedError


def fetch(code: str, *, get: Callable | None = None, now: Callable[[], pd.Timestamp] | None = None,
          sleep: Callable[[float], None] = time.sleep) -> LiveQuote:
    """對外抓一次（含重試），不丟例外。
    - get 預設 `requests.get`（函式內才 import）；呼叫 `get(build_url(code), headers={"User-Agent": USER_AGENT},
      timeout=TIMEOUT_S)`，用系統預設憑證（不傳 verify）。
    - now 預設台北現在時間；fetched_at 用它格式化。
    - 最多 MAX_ATTEMPTS 發：
        丟例外（任何 Exception）或 HTTP 非 200 或 JSON 解不開 → 記下來，不等，打下一發；
        parse 結果 NO_TRADE → `sleep(RETRY_WAIT_S)` 後打下一發（最後一發後不 sleep）；
        OK、NOT_FOUND → 立刻回傳。
    - 用完仍沒有 OK：只要其中任何一發拿到 NO_TRADE 就回最後一個 NO_TRADE；否則回 ERROR（detail＝最後一個錯）。
    """
    raise NotImplementedError


class Throttle:
    """全站共用冷卻（放進 st.cache_resource 的單例；多執行緒安全）。"""

    def __init__(self, cooldown_s: float = COOLDOWN_S, clock: Callable[[], float] = time.monotonic):
        self._cooldown, self._clock = cooldown_s, clock
        self._lock = threading.Lock()
        self._last_at: float | None = None
        self._last: LiveQuote | None = None

    def get(self, code: str, fetcher: Callable[[str], LiveQuote]) -> LiveQuote:
        """- 距上次對外請求不到 cooldown 秒：同一檔 → 回上次那個結果（不再打）；
             不同檔 → 回 `LiveQuote(code, BUSY, wait_s=剩餘秒數無條件進位、至少 1)`，不打。
           - 否則呼叫 `fetcher(code)`，記下時刻與結果後回傳（不論結果是什麼狀態都算一次、都進冷卻）。
           - 整段在鎖內（同時兩人點只會打一發）。"""
        raise NotImplementedError


def click_step(clicks: list[float], now: float) -> tuple[list[float], bool]:
    """連點判斷。clicks＝先前的點擊時刻（秒）；加入 now 後只留 `now - t <= CLICK_WINDOW_S` 的。
    留下的數量 ≥ TRIGGER_CLICKS → 回 `([], True)`（觸發並歸零）；否則回 `(留下的, False)`。"""
    raise NotImplementedError


def with_live_price(px: pd.DataFrame | None, q: LiveQuote | None) -> tuple[pd.DataFrame | None, bool]:
    """回 `(給估值卡用的日線, 有沒有套用盤中價)`。不改動傳入的 px。
    px 欄位至少有 date、close（原始收盤，可能還有別的欄）。
    - q 是 None、status 不是 OK、px 是 None 或空、q.trade_date 早於 px 最後一列日期 → `(px, False)`。
    - q.trade_date 等於最後一列日期 → 複本的最後一列 close 改成 q.price → `(複本, True)`。
    - q.trade_date 晚於最後一列日期 → 複本尾端加一列（date＝trade_date 的 Timestamp、close＝q.price、
      其餘欄 NaN）→ `(複本, True)`。
    """
    raise NotImplementedError
