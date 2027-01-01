"""自建上游：官方 OpenAPI 每日收集（只存不使用，不進閘門、不接任何下游）。

## 為什麼存在
2026-10-06 決定（docs/HANDOFF_2026-10-06_night.md §1.6）：每天的尾巴用官方 OpenAPI 日線，解掉 Yahoo 在除權息前一晚就乘因子的問題；
備援順序 OpenAPI → 網站端點（有日期參數）→ 上游。OpenAPI **沒有日期參數、只回最新一天**，漏一天就補不回來，所以每天要跑、要多班。
這支先只做「存」並累積實測，讓之後能回答：OpenAPI 到底缺什麼、官方什麼時候更新。

## 抓什麼（2026-10-07 實測，見 docs/data-dl.md §11）
| 資料集 | 端點 | 備註 |
| :-- | :-- | :-- |
| 上市日線 | openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL | 與網站端點 MI_INDEX 7 欄完全相同 |
| 上櫃日線 | www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes | 與網站 dailyQuotes 889 檔四碼股量額價**全部相同**（2026-10-07 實測）。⚠️ 舊端點 `tpex_mainboard_quotes` 量額有 860／889 檔偏低（總量少 2.2%），不要用 |
| 上櫃融資券 | www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance | 11 個數值欄與網站完全相同 |
上市融資：OpenAPI 的 MI_MARGN 沒有日期欄，不用；改打**網站端點** `rwd/zh/marginTrading/MI_MARGN?date=`（帶日期、回應會回傳自己的日期，
由 `selfhost_chips.margin_twse` 斷言相符，沒資料回「沒有符合條件」＝尚未公布）。每次嘗試前一個平日；「今天」要台北 22:00 之後才試（融資約 22:00 公布）；已存的日子若最後抓取早於隔日 00:00（台北）會再打一次、內容有差才整天替換（官方隔日調帳），之後不再打；src 標 `web_mi_margn`。

## 規矩
- 回應內每列 `Date`（民國 7 碼）必須全部相同、且不是未來；否則丟棄並警告，絕不存。**太舊不算錯**（春節等長假官方日期會停在封關日，
  超過 7 天只印註記；同一資料日重複抓到會因 Last-Modified 沒變而略過）。
- 解析後列數低於下限（上市日線 500、上櫃日線 400、上櫃融資 300、上市融資 300）→ 視為失敗不存（官方改欄名／回殘缺資料時不能悄悄寫入空表）。
- 同一資料日被「較新的 Last-Modified」覆蓋時，新列數若不到舊列數的 90% → 不覆蓋、發警告（`shrunk`），避免半成品換掉完整的一天。
- 每列記 `last_modified`（HTTP 標頭，官方最後一次重新產生檔案的時間）與 `fetched_at`；每次請求另記一行 `openapi_fetch_log.jsonl`
  （端點、HTTP 狀態、資料日、Last-Modified、列數），累積「官方每天什麼時候更新」的實測分布。
- 同一 (資料集, 資料日) 若 Last-Modified 比已存的新 → 整天覆蓋（官方事後更正）；一樣或較舊 → 略過，重跑冪等。
  例外：src 等級較高者（上櫃 openapi_dc 對舊端點存下的 openapi）無視 Last-Modified 覆蓋；反方向略過；縮水保護不分來源。
  舊端點量額偏低的原因見 docs/data-fix.md B4 第 3 點（6488 實測：舊端點不含零股、盤後、鉅額，daily_close_quotes 含鉅額）。
- 每次結尾對交易日曆檢查近 14 天有沒有缺的交易日，有洞就發 `::warning::`（不失敗；網站端點補得回來）。
- 單一端點失敗不影響其他端點；三個 OpenAPI 端點全失敗才非零退出（上市融資是網站端點，不計入，失敗只發警告）。

## 預告表（2026-10-07 加）
上市 `TWT48U_ALL`、上櫃 `tpex_exright_prepost` 兩份除權除息預告表，每次執行抓一次（同市場至少間隔 3 小時），存 `openapi_forecast.jsonl`；
內容與上一份相同只記抓取時間（same_as）。預告表只有未來事件、沒有歷史，用來事後比對「預告值 vs 官方結果表」，並備好當天事件的還原因子。

輸出（`data/selfhost/`）：`openapi_prices.parquet`、`openapi_margin.parquet`、`openapi_inst.parquet`（三大法人，網站端點帶日期，台北 18:00 起）、`openapi_forecast.jsonl`、`openapi_fetch_log.jsonl`。
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).parent))
import _retry  # noqa: E402

SH = Path(__file__).resolve().parents[1] / "data" / "selfhost"
PRICES = SH / "openapi_prices.parquet"
MARGIN = SH / "openapi_margin.parquet"
LOG = SH / "openapi_fetch_log.jsonl"
FORECAST = SH / "openapi_forecast.jsonl"
INST = SH / "openapi_inst.parquet"
NOTRADE = SH / "openapi_notrade.parquet"          # 官方有列、無成交價的 4 碼股票（只有零股或完全沒量）；zip 轉接層靠它把那天沿用前收補回去
EVENTS = SH / "openapi_events.parquet"            # B6：官方除權息／減資／面額變更結果表近幾日窗口（每班抓、同鍵冪等）
EVENTS_META = SH / "openapi_events_meta.json"      # 最近一次成功抓取：through＝事件已涵蓋到哪一天（給 daily_merge 的 events_through）
EVENTS_WINDOW_DAYS = 5                             # 每班抓 [今天−5, 今天]（吃週末與官方延後公告；舊事件週收集會再覆蓋）
UA = {"User-Agent": "Mozilla/5.0"}
TWSE_DAY = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TPEX_DAY = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes"
TPEX_MARGIN = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance"
TWSE_FORECAST = "https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL"      # 上市除權除息預告表（只有未來事件）
TPEX_FORECAST = "https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost"           # 上櫃除權除息預告表
FORECAST_MIN_GAP_HOURS = 3     # 同一市場兩次抓取至少間隔這麼久（官方請求要節制）
TZ = ZoneInfo("Asia/Taipei")
MAX_AGE_DAYS = 7           # 超過只印註記
MIN_ROWS = {"twse_day": 500, "tpex_day": 400, "tpex_margin": 300, "twse_margin": 300, "twse_inst": 500, "tpex_inst": 300}
SHRINK_RATIO = 0.9
SRC_TPEX_DC = "openapi_dc"   # 上櫃改用 daily_close_quotes 後的標記；舊端點（src=openapi）存下的同一天量額偏低，要能被它覆蓋
SRC_WEB_MARGN = "web_mi_margn"
MARGN_TODAY_AFTER_HOUR = 22     # 上市融資約台北 21:00～22:00 才公布：白天到 22:00 前整段不打（今天、前一天都不打）；實測輪詢後再調
PRICE_FROM_HOUR = 16            # 日線（上市＋上櫃）官方約 14:00 起陸續出、使用者設定 16:00 起；之前不請求（官方還沒公布不去打）
PRICE_FINAL_HOUR = 21           # 當日成交量「定版」：鉅額（含組合型）傍晚才併進官方成交股數。2026-10-06～12-31 逐日比對：台北 21 點後抓的兩市全含鉅額、16:08 抓的全不含
PRICE_FINAL_LM_HOUR = 20        # 有 Last-Modified 的（上櫃）看官方檔案產生時間：16:00 版不含、20:00 版起含
PRICE_QUIET_FROM_HOUR = 8       # 隔日清晨班（04:02）仍收；08:00～16:00 一律不請求
INST_FROM_HOUR = 18            # 三大法人約台北 16:15～17:00 才齊（使用者設定 18:00 起）；之前不請求
INST_QUIET_FROM_HOUR = 8        # 隔日清晨班（04:02）補前一晚漏的；08:00～18:00 不請求
INST_MAX_MISMATCH = 0.02        # 法人合計恆等式（外資＋外資自營＋投信＋自營＝合計）不符比例超過這個就不存（多半是欄位錯位）
MARGN_QUIET_FROM_HOUR = 8       # 隔日清晨班（04:02）仍收，用來補前一晚漏的與官方隔日調帳；08:00～22:00 之間一律不打
SRC_WEB_MI_INDEX = "web_mi_index"   # 上市日線改走官網 MI_INDEX（帶日期、回應自述日期必須等於目標日、補得回來）；OpenAPI 上市日線 T+1 清晨約 05:20 才換檔，退為備援
SRC_RANK = {"openapi": 0, SRC_TPEX_DC: 1, SRC_WEB_MI_INDEX: 1}   # 只准單向升級：等級高的可無視 Last-Modified 覆蓋等級低的，反方向一律略過
GAP_WINDOW_DAYS = 14

PRICE_COLS = ["ticker", "market", "date", "open", "high", "low", "close", "volume", "value", "chg", "next_ref", "next_limit_up", "next_limit_down",
              "src", "last_modified", "fetched_at"]   # next_*：上櫃 daily_close_quotes 的官方次日參考價／漲跌停（上市沒有＝NaN）；除權息前一晚可直接拿到官方因子
NT_COLS = ["ticker", "market", "date", "volume", "value", "src"]
INST_OA_COLS = ["date", "ticker", "market", "foreign_net", "fi_prop_net", "trust_net", "dealer_net", "total_net", "src", "fetched_at"]
MARGIN_COLS = ["ticker", "market", "date", "margin_prev", "margin_buy", "margin_sell", "margin_redeem", "margin_balance",
               "short_prev", "short_buy", "short_sell", "short_redeem", "short_balance", "offset", "note",
               "src", "last_modified", "fetched_at"]
# 自建 margin.parquet 欄名 ← OpenAPI 欄名（2026-10-06 上櫃 802 檔逐欄比對全相同）
MARGIN_MAP = {"margin_prev": "MarginPurchaseBalancePreviousDay", "margin_buy": "MarginPurchase", "margin_sell": "MarginSales",
              "margin_redeem": "CashRedemption", "margin_balance": "MarginPurchaseBalance",
              "short_prev": "ShortSaleBalancePreviousDay", "short_buy": "ShortConvering", "short_sell": "ShortSale",
              "short_redeem": "StockRedemption", "short_balance": "ShortSaleBalance", "offset": "Offsetting"}


def _num(x) -> float | None:
    s = str(x).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def roc_to_date(s: str) -> date:
    s = str(s).strip()
    return date(int(s[:-4]) + 1911, int(s[-4:-2]), int(s[-2:]))


def parse_last_modified(v: str | None) -> pd.Timestamp | None:
    if not v:
        return None
    try:
        return pd.Timestamp(parsedate_to_datetime(v)).tz_convert("UTC").tz_localize(None)
    except (TypeError, ValueError):
        return None


def assert_one_date(rows: list[dict], today: date) -> date | None:
    """回應內每列 Date 必須全部相同、且不是未來；否則回 None（呼叫端丟棄）。太舊只是註記，不丟。"""
    try:
        ds = {roc_to_date(r["Date"]) for r in rows}
    except (KeyError, ValueError):
        return None
    if len(ds) != 1:
        return None
    d = next(iter(ds))
    return d if d <= today else None


def parse_prices(rows: list[dict], market: str, d: date, lm, fetched) -> pd.DataFrame:
    out = []
    for r in rows:
        if market == "TW":
            code, o, h, l, c = r.get("Code"), r.get("OpeningPrice"), r.get("HighestPrice"), r.get("LowestPrice"), r.get("ClosingPrice")
            vol, val, chg = r.get("TradeVolume"), r.get("TradeValue"), r.get("Change")
            nxt = (None, None, None)
        else:
            code, o, h, l, c = r.get("SecuritiesCompanyCode"), r.get("Open"), r.get("High"), r.get("Low"), r.get("Close")
            vol, val, chg = r.get("TradingShares"), r.get("TransactionAmount"), r.get("Change")
            nxt = (r.get("NextReferencePrice"), r.get("NextLimitUp"), r.get("NextLimitDown"))
        code = str(code or "").strip()
        close = _num(c)
        if not (code.isdigit() and len(code) == 4) or close is None or close <= 0:     # 與 raw_prices 同規則：4 碼、有成交價
            continue
        out.append({"ticker": code, "market": market, "date": pd.Timestamp(d),
                    "open": _num(o) or close, "high": _num(h) or close, "low": _num(l) or close, "close": close,
                    "volume": _num(vol) or 0.0, "value": _num(val) or 0.0, "chg": _num(chg),
                    "next_ref": _num(nxt[0]), "next_limit_up": _num(nxt[1]), "next_limit_down": _num(nxt[2]),
                    "src": "openapi" if market == "TW" else SRC_TPEX_DC, "last_modified": lm, "fetched_at": fetched})
    df = pd.DataFrame(out, columns=PRICE_COLS)
    return df.astype({"next_ref": float, "next_limit_up": float, "next_limit_down": float})   # 全是 None 時也要 float，否則 parquet 會存成 null 型別


def parse_notrade(rows: list[dict], market: str, d: date) -> pd.DataFrame:
    """官方日線表裡「4 碼、有列但沒有成交價」的股票（上櫃收盤欄 `---`、上市空字串）。量額是零股量額，沒有就 0。
    這些列 `parse_prices` 會丟掉；留下來才分得出「當天沒成交」（zip 要沿用前收）和「根本沒列」（停牌／下市，看事件簿）。"""
    out = []
    for r in rows:
        if market == "TW":
            code, c, vol, val = r.get("Code"), r.get("ClosingPrice"), r.get("TradeVolume"), r.get("TradeValue")
        else:
            code, c, vol, val = r.get("SecuritiesCompanyCode"), r.get("Close"), r.get("TradingShares"), r.get("TransactionAmount")
        code = str(code or "").strip()
        close = _num(c)
        if not (code.isdigit() and len(code) == 4) or (close is not None and close > 0):
            continue
        out.append({"ticker": code, "market": market, "date": pd.Timestamp(d), "volume": _num(vol) or 0.0,
                    "value": _num(val) or 0.0, "src": "openapi" if market == "TW" else SRC_TPEX_DC})
    return pd.DataFrame(out, columns=NT_COLS)


def merge_notrade_day(old: pd.DataFrame, new: pd.DataFrame, market: str, d: date) -> tuple[pd.DataFrame, bool]:
    """把 (市場, 資料日) 的無成交列換成 new（整天換，所以官方更正後原本無成交的股票變有成交會消失）。回 (新表, 有沒有變)。"""
    ts = pd.Timestamp(d)
    keep = old[~((old["market"] == market) & (old["date"] == ts))] if len(old) else old
    cur = old[(old["market"] == market) & (old["date"] == ts)] if len(old) else old
    key = lambda x: sorted(zip(x["ticker"].astype(str), x["volume"].astype(float), x["value"].astype(float))) if len(x) else []   # noqa: E731
    if key(cur) == key(new):
        return old, False
    return pd.concat([keep, new], ignore_index=True)[NT_COLS], True


def _try_merge_notrade(table: pd.DataFrame, build_new, market: str, d: date) -> tuple[pd.DataFrame, bool]:
    """無成交旁表是**附屬資料**：解析或併入出任何錯，只警告、保持原表，絕不能拖垮日線收集（官方日線表只回最新一天，那天沒存就補不回來）。"""
    try:
        return merge_notrade_day(table, build_new(), market, d)
    except Exception as e:      # noqa: BLE001
        print(f"::warning::無成交旁表 {market} {d} 處理失敗（不影響日線）：{str(e)[:120]}", file=sys.stderr)
        return table, False


def _drain_web_notrade() -> pd.DataFrame:
    """取走 selfhost_raw_prices 解析官網 MI_INDEX 時順手記下的無成交列（它是全域清單，不取走會一直累積）。"""
    try:
        import selfhost_raw_prices as rp  # noqa: PLC0415
        rows, rp.NOTRADE[:] = list(rp.NOTRADE), []
        df = pd.DataFrame(rows, columns=NT_COLS) if rows else pd.DataFrame(columns=NT_COLS)
        if len(df):
            df["src"] = SRC_WEB_MI_INDEX
        return df[NT_COLS]
    except Exception as e:      # noqa: BLE001  附屬資料，不拖垮日線
        print(f"::warning::取走官網無成交列失敗（不影響日線）：{str(e)[:120]}", file=sys.stderr)
        return pd.DataFrame(columns=NT_COLS)


def parse_margin(rows: list[dict], market: str, d: date, lm, fetched) -> pd.DataFrame:
    out = []
    for r in rows:
        code = str(r.get("SecuritiesCompanyCode", "")).strip()
        if not (code.isdigit() and len(code) == 4):
            continue
        rec = {"ticker": code, "market": market, "date": pd.Timestamp(d), "note": str(r.get("Note", "") or "").strip(),
               "src": "openapi", "last_modified": lm, "fetched_at": fetched}
        rec.update({k: _num(r.get(v)) for k, v in MARGIN_MAP.items()})
        out.append(rec)
    return pd.DataFrame(out, columns=MARGIN_COLS)


def merge_day(old: pd.DataFrame, new: pd.DataFrame, cols: list[str]) -> tuple[pd.DataFrame, str]:
    """把一個 (市場, 資料日) 併進舊表。回 (新表, 動作)：added／replaced／skipped（Last-Modified 沒比較新）／shrunk（較新但列數縮水，不覆蓋）。"""
    if new.empty:
        return old, "empty"
    mk, d = new["market"].iloc[0], new["date"].iloc[0]
    mask = (old["market"] == mk) & (old["date"] == d) if len(old) else pd.Series([], dtype=bool)
    if len(old) and mask.any():
        old_lm = old.loc[mask, "last_modified"].max()
        new_lm = new["last_modified"].iloc[0]
        old_rank = int(old.loc[mask, "src"].map(SRC_RANK).fillna(0).max()) if "src" in old.columns else 0
        new_rank = SRC_RANK.get(new["src"].iloc[0], 0)
        if new_rank < old_rank:
            return old, "skipped"                                   # 舊端點不能蓋掉新端點的資料（不論 Last-Modified）
        finalize = price_prelim(old.loc[mask], pd.Timestamp(d).date()) and not price_prelim(new, pd.Timestamp(d).date())   # 早版量 → 定版量
        if new_rank == old_rank and not finalize and (pd.isna(new_lm) or (pd.notna(old_lm) and new_lm <= old_lm)):
            return old, "skipped"                                   # 同來源：Last-Modified 沒比較新就略過；只有單向升級才無視它
        if len(new) < SHRINK_RATIO * int(mask.sum()):
            return old, "shrunk"                                    # 縮水保護不分來源
        merged = pd.concat([old.loc[~mask], new], ignore_index=True)
        action = "replaced"
    else:
        merged = pd.concat([old, new], ignore_index=True) if len(old) else new.copy()
        action = "added"
    return merged.sort_values(["date", "market", "ticker"]).reset_index(drop=True)[cols], action


def missing_trading_days(have: set[date], today: date, closed: set[date] | None) -> list[date]:
    """近 GAP_WINDOW_DAYS 天（不含今天與昨天，還沒公布）裡，交易日卻沒有資料的日子。休市表抓不到 → 只排除週末。"""
    out = []
    for i in range(2, GAP_WINDOW_DAYS + 1):          # 昨天不查：官方可能隔天清晨才更新（上市 Last-Modified 是隔天 05:20）
        d = today - timedelta(days=i)
        if d.weekday() >= 5 or (closed and d in closed):
            continue
        if d not in have:
            out.append(d)
    return sorted(out)


def _atomic_parquet(df: pd.DataFrame, p: Path) -> None:
    """先寫暫存檔再換名：被取消／逾時時不會留下寫到一半的 parquet。"""
    tmp = p.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, p)


def _atomic_text(p: Path, text: str) -> None:
    """同 _atomic_parquet：先寫暫存檔再換名，被取消時不留下寫到一半的檔。"""
    tmp = p.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, p)


def _log(entry: dict) -> None:
    SH.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")


def _request_json(url: str):
    """回 (json|None, last_modified|None, http_status|None, 錯誤字串)。重試規則統一在 scripts/_retry.py（最多 3 次，失敗後等 10、20 秒）。
    上櫃 daily_close_quotes 一次回 12,000 多列、約 4MB，官方偶爾回被截斷的 JSON／重置連線（2026-10-07 線上與本機都發生）。
    OpenAPI 只回最新一天、漏了補不回來，所以截斷、連線錯誤、5xx 都重試；4xx 不重試。"""
    err, status, lm = "", None, None
    for i in range(_retry.TRIES):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            lm, status = r.headers.get("Last-Modified"), r.status_code
            r.raise_for_status()
            return r.json(), lm, status, ""
        except Exception as e:      # noqa: BLE001
            status = getattr(getattr(e, "response", None), "status_code", None) or status
            err = str(e)[:120]
            if status is not None and 400 <= status < 500:
                break
            if i < _retry.TRIES - 1:
                print(f"[openapi] 請求失敗（第 {i + 1} 次）：{err}；{_retry.WAITS[min(i, len(_retry.WAITS) - 1)]} 秒後重試", file=sys.stderr)
                _retry.wait_after_failure(i)
    return None, lm, status, err


def fetch(url: str):
    """回 (rows|None, last_modified_header|None, http_status|None, 錯誤字串)；回應必須是非空列表。"""
    j, lm, status, err = _request_json(url)
    if j is None:
        return None, lm, status, err
    if not isinstance(j, list) or not j:
        return None, lm, status, "回應不是非空列表"
    return j, lm, status, ""


def _read(p: Path, cols: list[str]) -> pd.DataFrame:
    return pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=cols).astype({"date": "datetime64[ns]"})


def endpoint_window_ok(name: str, hour: int) -> bool:
    """OpenAPI 端點該不該在這個台北小時請求（官方還沒公布就不去打）：
    日線 16:00～隔日 08:00；上櫃融資與上市融資同窗口（MARGN_TODAY_AFTER_HOUR～隔日 08:00，起點待量測後再調）。"""
    if name in ("twse_day", "tpex_day"):
        return not (PRICE_QUIET_FROM_HOUR <= hour < PRICE_FROM_HOUR)
    if name == "tpex_margin":
        return not (MARGN_QUIET_FROM_HOUR <= hour < MARGN_TODAY_AFTER_HOUR)
    return True


def price_target(today: date, hour: int, closed: set[date] | None = None) -> date:
    """日線「取到就停」的目標日：交易日台北 16:00 後＝今天；其餘（清晨班、週末、國定假日）＝今天之前最近的交易日。
    `closed`＝證交所休市日表；抓不到（None）時只排除週末——國定假日後的清晨班會以假日為目標（拿到空表就停），漏抓的交易日只能等週收集補。"""
    def trading(d: date) -> bool:
        return d.weekday() < 5 and not (closed and d in closed)
    if hour >= PRICE_FROM_HOUR and trading(today):
        return today
    d = today - timedelta(days=1)
    while not trading(d):
        d -= timedelta(days=1)
    return d


def price_stored(table: pd.DataFrame, market: str, d: date) -> bool:
    """目標日已存就不再請求。上市要是官網來源才算（OpenAPI 來源要讓位給官網版）；上櫃任何來源都算。"""
    if not len(table):
        return False
    m = table[(table["market"] == market) & (table["date"] == pd.Timestamp(d))]
    if m.empty:
        return False
    return market != "TW" or bool((m["src"] == SRC_WEB_MI_INDEX).any())


def price_prelim(rows: pd.DataFrame, d: date) -> bool:
    """這一天（單一市場）的成交量是不是「還沒併入鉅額」的早版。看官方檔案產生時間；沒有（上市官網）才看抓取時間。都不知道＝當定版。"""
    for c, h in (("last_modified", PRICE_FINAL_LM_HOUR), ("fetched_at", PRICE_FINAL_HOUR)):
        t = pd.to_datetime(rows[c]).max() if c in rows.columns and len(rows) else pd.NaT
        if pd.notna(t):
            return t < pd.Timestamp(d) + pd.Timedelta(hours=h - 8)      # 兩欄都是 UTC、無時區
    return False


def prelim_days(table: pd.DataFrame) -> set[tuple[str, pd.Timestamp]]:
    """每日日線表裡量還是早版的 (市場, 日)——產資料包時這些日子不能再扣鉅額（selfhost_daily_merge 寫進 manifest）。"""
    return {(mk, pd.Timestamp(d)) for (mk, d), g in table.groupby(["market", "date"]) if price_prelim(g, pd.Timestamp(d).date())}


def needs_final_refetch(table: pd.DataFrame, market: str, d: date, now: datetime) -> bool:
    """已存的是早版、現在又過了定版時間 → 再請求一次，把量換成含鉅額的定版。"""
    if now.replace(tzinfo=None) < datetime(d.year, d.month, d.day, PRICE_FINAL_HOUR):
        return False
    return price_prelim(table[(table["market"] == market) & (table["date"] == pd.Timestamp(d))], d)


def fetch_twse_web(d: date, fetched) -> pd.DataFrame | None:
    """官網 MI_INDEX 上市日線（重用 selfhost_raw_prices 的解析與日期斷言）。None＝失敗；空表＝尚未公布或休市。"""
    if str(Path(__file__).parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).parent))
    import selfhost_raw_prices as rp  # noqa: PLC0415
    df = rp.fetch_twse(d)
    if df is None or df.empty:
        return df
    df = df.copy()
    for c in ("next_ref", "next_limit_up", "next_limit_down"):
        df[c] = float("nan")
    df["src"], df["last_modified"], df["fetched_at"] = SRC_WEB_MI_INDEX, pd.NaT, fetched
    return df[PRICE_COLS]


def margin_candidates(today: date, hour: int = 24) -> list[date]:
    """上市融資要試的日期：前一個平日（已公布）＋今天（台北 MARGN_TODAY_AFTER_HOUR 點之後才試）。週末不試；國定假日會回「沒有符合條件」，不算錯。"""
    out = [today] if today.weekday() < 5 and hour >= MARGN_TODAY_AFTER_HOUR else []
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return out + [d]


def web_margin_to_openapi_schema(df: pd.DataFrame, fetched) -> pd.DataFrame:
    """selfhost_chips.margin_twse 的輸出 → 本檔 openapi_margin 欄位（多 src／last_modified／fetched_at）。"""
    out = df.copy()
    out["src"] = SRC_WEB_MARGN
    out["last_modified"] = pd.NaT
    out["fetched_at"] = fetched
    return out[MARGIN_COLS]


def _stale_fetch(table_rows: pd.DataFrame, d: date) -> bool:
    """該日最後一次抓取早於 D+1 台北 00:00（＝D 16:00 UTC）→ 還沒過「官方隔日調帳」窗口，值得再打一次。"""
    fa = table_rows["fetched_at"].max()
    return pd.isna(fa) or pd.Timestamp(fa) < pd.Timestamp(d) + pd.Timedelta(hours=16)


def _same_content(a: pd.DataFrame, b: pd.DataFrame) -> bool:
    num = [c for c in MARGIN_COLS if c not in ("ticker", "market", "date", "note", "src", "last_modified", "fetched_at")]
    x = a.sort_values("ticker").reset_index(drop=True)[["ticker", *num]]
    y = b.sort_values("ticker").reset_index(drop=True)[["ticker", *num]]
    return x.shape == y.shape and x.equals(y)


def collect_twse_margin(today: date, fetched, table: pd.DataFrame, hour: int = 24) -> tuple[pd.DataFrame, bool]:
    """回 (新表, 是否有變更)。沒資料＝尚未公布，只記 log；回應日期不符或欄位改版→ margin_twse 回 None → 警告。
    已存的 (TW, 日)：若最後抓取早於隔日 00:00（台北）就再打一次，內容有差才整天替換（官方隔日調帳／首次公布不完整），
    縮水（<90%）不覆蓋；過了該窗口就不再打。web 來源沒有 Last-Modified，所以不走 merge_day 的時間判斷。"""
    if MARGN_QUIET_FROM_HOUR <= hour < MARGN_TODAY_AFTER_HOUR:
        return table, False                      # 官方還沒公布的時段：不請求、不記 log
    if str(Path(__file__).parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).parent))
    import selfhost_chips as sc  # noqa: PLC0415
    changed = False
    for d in margin_candidates(today, hour):
        entry = {"fetched_at": str(fetched), "endpoint": "twse_margin", "data_date": str(d)}
        mask = (table["market"] == "TW") & (table["date"] == pd.Timestamp(d)) if len(table) else pd.Series([], dtype=bool)
        stored = bool(mask.any())
        if stored and not _stale_fetch(table.loc[mask], d):
            continue
        df = sc.margin_twse(d)
        if df is None:
            entry["result"] = "失敗（連線／日期不符／欄位改版）"
            print(f"::warning::上市融資 MI_MARGN {d} 失敗（連線、回應日期不符或欄位改版），不存", file=sys.stderr)
        elif df.empty:
            entry["result"] = "尚未公布（沒有符合條件）"
            print(f"[openapi] twse_margin：{d} 尚未公布或休市")
        elif len(df) < MIN_ROWS["twse_margin"]:
            entry["result"] = f"失敗：只有 {len(df)} 列（下限 {MIN_ROWS['twse_margin']}），不存"
            print(f"::warning::上市融資 MI_MARGN {d} 只有 {len(df)} 列（下限 {MIN_ROWS['twse_margin']}）——殘缺？不存", file=sys.stderr)
        elif stored and len(df) < SHRINK_RATIO * int(mask.sum()):
            entry["result"] = f"shrunk {len(df)} 列"
            print(f"::warning::上市融資 MI_MARGN {d} 重打只有 {len(df)} 列（已存 {int(mask.sum())}），不覆蓋", file=sys.stderr)
        elif stored and _same_content(table.loc[mask], df):
            table.loc[mask, "fetched_at"] = fetched                  # 內容沒變：只更新抓取時間，窗口過後就不再重打
            changed = True
            entry["rows"], entry["result"] = len(df), "unchanged（更新抓取時間）"
            print(f"[openapi] twse_margin：資料日 {d}、{len(df)} 列、內容沒變")
        else:
            new = web_margin_to_openapi_schema(df, fetched)
            table = pd.concat([table.loc[~mask], new], ignore_index=True).sort_values(["date", "market", "ticker"]).reset_index(drop=True)[MARGIN_COLS]
            changed = True
            action = "replaced" if stored else "added"
            entry["rows"], entry["result"] = len(df), f"{action} {len(df)} 列"
            print(f"[openapi] twse_margin：資料日 {d}、{len(df)} 列、{action}")
        _log(entry)
    return table, changed


def _roc7_iso(x: str) -> str:
    x = str(x).strip()
    return date(int(x[:-4]) + 1911, int(x[-4:-2]), int(x[-2:])).isoformat()


def normalize_forecast(rows: list[dict], market: str) -> list[dict]:
    """預告表 → 同一種 rows：code、name、ex（除權除息日 ISO）、kind、stock_ratio、sub_ratio、sub_price、cash，
    另存 cash_raw／sub_price_raw 原字串（上市 '' 可能是「不適用」也可能是「待公告」，上櫃「尚未公告」＝待公告、0.00000000＝不適用，
    轉成數字後分不出來）。壞掉的列跳過並計數（整份回應全壞才拋例外）；結果依 (ex, code) 排序，內容比對不受官方排列順序影響。
    官方預告表**沒有參考價**，要用「前收 − 現金股利」等公式自己算（上市截斷到分、上櫃四捨五入到分，2026-10-07 實測各 100% 吻合結果表）。"""
    out, bad = [], 0
    for r in rows:
        try:
            if market == "TW":
                g = {"code": r["Code"], "name": r.get("Name", ""), "ex": _roc7_iso(r["Date"]), "kind": r.get("Exdividend", ""),
                     "stock_ratio": r.get("StockDividendRatio"), "sub_ratio": r.get("SubscriptionRatio"),
                     "sub_price": r.get("SubscriptionPricePerShare"), "cash": r.get("CashDividend")}
            else:
                g = {"code": r["SecuritiesCompanyCode"], "name": r.get("CompanyName", ""), "ex": _roc7_iso(r["ExRrightsExDividendDate"]),
                     "kind": r.get("ExRrightsExDividend", ""), "stock_ratio": r.get("StockDividendRatio"),
                     "sub_ratio": r.get("SubscriptionRatioToNewSharesIssued"), "sub_price": r.get("SubscriptionPricePerShare"),
                     "cash": r.get("CashDividend")}
            g["cash_raw"], g["sub_price_raw"] = str(g["cash"] or "").strip(), str(g["sub_price"] or "").strip()
            for k in ("stock_ratio", "sub_ratio", "sub_price", "cash"):
                g[k] = _num(g[k])
        except (KeyError, ValueError, TypeError):
            bad += 1
            continue
        out.append(g)
    if bad:
        print(f"::warning::預告表 {market} 有 {bad} 列解析失敗，已跳過", file=sys.stderr)
    if rows and not out:
        raise ValueError("預告表整份解析失敗（欄名改版？）")
    return sorted(out, key=lambda g: (g["ex"], g["code"]))


def _load_forecast() -> list[dict]:
    if not FORECAST.exists():
        return []
    out = []
    for i, x in enumerate(FORECAST.read_text(encoding="utf-8").splitlines()):
        if not x.strip():
            continue
        try:
            out.append(json.loads(x))
        except json.JSONDecodeError:
            print(f"::warning::openapi_forecast.jsonl 第 {i + 1} 行壞掉（截斷？），已跳過", file=sys.stderr)
    return out


def collect_forecasts(fetched: pd.Timestamp, recs: list[dict]) -> tuple[list[dict], bool]:
    """每日預告表快照（上市＋上櫃）。每次抓取記一筆 {_fetched, market, source, n, rows|None, same_as}：
    內容與同市場上一份相同 → rows 記 None、same_as 指向上一份的 _fetched（檔案不膨脹，但抓取時間全留）。
    同市場兩次抓取至少間隔 FORECAST_MIN_GAP_HOURS；失敗只警告。預告表只有未來事件，漏抓就補不回來。"""
    changed = False
    for market, url in (("TW", TWSE_FORECAST), ("TWO", TPEX_FORECAST)):
        mine = [r for r in recs if r.get("market") == market]
        if mine and fetched - pd.Timestamp(mine[-1]["_fetched"]) < pd.Timedelta(hours=FORECAST_MIN_GAP_HOURS):
            continue
        entry = {"fetched_at": str(fetched), "endpoint": f"forecast_{market}"}
        try:
            raw, _, _, rerr = _request_json(url)
            if raw is None:
                raise RuntimeError(rerr)
            if not isinstance(raw, list):
                raise ValueError("回應不是列表")
            rows = normalize_forecast(raw, market)
        except Exception as e:      # noqa: BLE001
            entry["result"] = f"失敗：{str(e)[:100]}"
            print(f"::warning::預告表 {market} 失敗：{str(e)[:100]}（預告表只有未來事件，漏抓補不回來）", file=sys.stderr)
            _log(entry)
            continue
        prev_full = next((x for x in reversed(mine) if x.get("rows") is not None), None)
        same = prev_full is not None and prev_full["rows"] == rows
        recs.append({"_fetched": str(fetched), "market": market, "source": "openapi", "n": len(rows),
                     "rows": None if same else rows, "same_as": prev_full["_fetched"] if same else None})
        entry["rows"], entry["result"] = len(rows), "同上一份" if same else "有變動"
        print(f"[openapi] forecast_{market}：{len(rows)} 件、{entry['result']}")
        _log(entry)
        changed = True
    return recs, changed


def inst_candidates(today: date, hour: int) -> list[date]:
    """三大法人要試的日期：台北 18:00 之後試今天；隔日清晨班（hour < 8）補前一個平日；08:00～18:00 不請求。週末不試。"""
    if INST_QUIET_FROM_HOUR <= hour < INST_FROM_HOUR:
        return []
    out = []
    if hour >= INST_FROM_HOUR and today.weekday() < 5:
        out.append(today)
    if hour < INST_QUIET_FROM_HOUR:
        d = today - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        out.append(d)
    return out


def inst_mismatch(df: pd.DataFrame) -> float:
    """法人合計恆等式不符比例：外資＋外資自營＋投信＋自營 ＝ 三大法人合計（2026-10-05 實測上市 1,088／上櫃 795 檔全部吻合）。"""
    x = df.dropna(subset=["total_net"])
    if x.empty:
        return 1.0
    s = x[["foreign_net", "fi_prop_net", "trust_net", "dealer_net"]].fillna(0).sum(axis=1)
    return float(((s - x["total_net"]).abs() >= 1).mean())


def collect_inst(today: date, fetched, table: pd.DataFrame, hour: int = 24) -> tuple[pd.DataFrame, bool]:
    """每日三大法人（上市 T86、上櫃 insti/dailyTrade，都是網站端點、帶日期、回應回傳自己的日期；OpenAPI 沒有可用的）。
    取到就停：已存的 (市場, 日) 不再請求；沒資料＝尚未公布，只記 log；失敗只警告（網站端點補得回來）；
    恆等式不符超過 INST_MAX_MISMATCH 或列數不足 → 不存。重用 selfhost_chips 的解析（欄名辨識、日期斷言）。"""
    cands = inst_candidates(today, hour)
    if not cands:
        return table, False
    if str(Path(__file__).parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).parent))
    import selfhost_chips as sc  # noqa: PLC0415
    changed = False
    have = {(m, x.date()) for m, x in zip(table["market"], table["date"])} if len(table) else set()
    for d in cands:
        for market, fn, name, src in (("TW", sc.inst_twse, "twse_inst", "web_t86"), ("TWO", sc.inst_tpex, "tpex_inst", "web_tpex_insti")):
            if (market, d) in have:
                continue
            entry = {"fetched_at": str(fetched), "endpoint": name, "data_date": str(d)}
            df = fn(d)
            if df is None:
                entry["result"] = "失敗（連線／日期不符／欄位改版）"
                print(f"::warning::三大法人 {name} {d} 失敗（連線、回應日期不符或欄位改版），不存", file=sys.stderr)
            elif df.empty:
                entry["result"] = "尚未公布（沒有資料）"
                print(f"[openapi] {name}：{d} 尚未公布或休市")
            elif len(df) < MIN_ROWS[name]:
                entry["result"] = f"失敗：只有 {len(df)} 列（下限 {MIN_ROWS[name]}），不存"
                print(f"::warning::三大法人 {name} {d} 只有 {len(df)} 列（下限 {MIN_ROWS[name]}）——殘缺？不存", file=sys.stderr)
            elif (mm := inst_mismatch(df)) > INST_MAX_MISMATCH:
                entry["result"] = f"失敗：合計恆等式不符 {mm:.1%}，不存"
                print(f"::warning::三大法人 {name} {d} 合計恆等式不符 {mm:.1%}（欄位錯位？），不存", file=sys.stderr)
            else:
                new = df[["date", "ticker", "market", "foreign_net", "fi_prop_net", "trust_net", "dealer_net", "total_net"]].copy()
                new["src"], new["fetched_at"] = src, fetched
                table = (pd.concat([table, new], ignore_index=True) if len(table) else new).sort_values(["date", "market", "ticker"]).reset_index(drop=True)[INST_OA_COLS]
                changed = True
                entry["rows"], entry["result"] = len(new), f"added {len(new)} 列（恆等式不符 {mm:.2%}）"
                print(f"[openapi] {name}：資料日 {d}、{len(new)} 列、added（恆等式不符 {mm:.2%}）")
            _log(entry)
    return table, changed


# ───────────────────────── B6：官方事件結果表（每日窗口）─────────────────────────
EVENT_KEY = ["ticker", "market", "date", "type", "source"]
EVENT_CMP = ["prev_close", "ref_price", "factor", "detail"]


def events_window_ok(hour: int) -> bool:
    """事件結果表有日期區間，不看小時也能問；但為了不多打官方，只在日線窗口（16:00～隔日 08:00）內抓，與日線同班。"""
    return not (PRICE_QUIET_FROM_HOUR <= hour < PRICE_FROM_HOUR)


def events_through(today: date, hour: int) -> date:
    """這次抓取讓事件表涵蓋到哪一天：16:00 後抓＝今天（事件日 E 的結果表開盤前即有，今天的事件已在）；
    隔日清晨班（hour<8）保守算到昨天——上櫃當日結果表首次出現時間還沒量。"""
    return today if hour >= PRICE_FROM_HOUR else today - timedelta(days=1)


def _same_val(a, b) -> bool:
    if pd.isna(a) and pd.isna(b):
        return True
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= 1e-12 * max(1.0, abs(a), abs(b))
    return a == b


def merge_events(old: pd.DataFrame | None, new: pd.DataFrame, fetched) -> tuple[pd.DataFrame, dict]:
    """把這班抓到的事件併進累積表：同鍵＝官方事後更正才覆蓋（值有變），新鍵新增，沒出現的舊列保留（只增不刪）。
    回傳 (表, {added, replaced})；沒有任何變化時表原樣回傳（呼叫端據此不重傳檔）。"""
    new = new.copy()
    new["fetched_at"] = fetched
    if old is None or old.empty:
        return new, {"added": len(new), "replaced": 0}
    oi, ni = old.set_index(EVENT_KEY), new.set_index(EVENT_KEY)
    added = ni.index.difference(oi.index)
    changed = [k for k in ni.index.intersection(oi.index)
               if not all(_same_val(oi.at[k, c], ni.at[k, c]) for c in EVENT_CMP if c in oi.columns and c in ni.columns)]
    if len(added) == 0 and not changed:
        return old, {"added": 0, "replaced": 0}
    keep = oi[~oi.index.isin(changed)].reset_index()
    add = ni.loc[list(added) + changed].reset_index()
    out = pd.concat([keep, add], ignore_index=True)
    return out.sort_values(EVENT_KEY).reset_index(drop=True), {"added": len(added), "replaced": len(changed)}


def collect_events(today: date, fetched, table: pd.DataFrame | None, hour: int = 24) -> tuple[pd.DataFrame | None, bool, dict | None]:
    """抓官方事件結果表 [今天−N, 今天] 併進累積表。回傳 (表, 表有變, meta 或 None＝本班不在時段／沒抓成功)。
    抓取例外只警告；`selfhost_events` 單一來源失敗已各自警告。"""
    if not events_window_ok(hour):
        return table, False, None
    a, b = pd.Timestamp(today - timedelta(days=EVENTS_WINDOW_DAYS)), pd.Timestamp(today)
    entry = {"fetched_at": str(fetched), "endpoint": "events", "window": f"{a.date()}~{b.date()}"}
    try:
        import selfhost_events as se  # noqa: PLC0415
        df = se.fetch_recent(a, b)
    except Exception as e:      # noqa: BLE001  事件抓取失敗不拖垮日線／融資／法人（週收集仍會補）
        entry["result"] = f"失敗：{str(e)[:120]}"
        print(f"::warning::官方事件結果表抓取例外：{str(e)[:120]}", file=sys.stderr)
        _log(entry)
        return table, False, None
    table2, rep = merge_events(table, df, fetched) if len(df) else (table, {"added": 0, "replaced": 0})
    changed = bool(rep["added"] or rep["replaced"])
    entry["rows"], entry["result"] = len(df), f"added {rep['added']}／replaced {rep['replaced']}"
    print(f"[openapi] events：窗口 {a.date()}～{b.date()}、{len(df)} 件、新增 {rep['added']}、更正 {rep['replaced']}")
    healthy = df.attrs.get("healthy", True)
    if not healthy:
        # 疑似抓壞（stat 異常／欄名對不上／有來源抓取失敗）：抓到的列照存（是真的官方資料），但**不前進 through**，
        # 免得謊報「事件已涵蓋到今天」（Opus 審 H2）。
        entry["result"] += "；不健康：" + "；".join(df.attrs.get("problems", []))[:200]
        print(f"::warning::官方事件結果表疑似抓壞，不前進 events_through：{df.attrs.get('problems')}", file=sys.stderr)
        _log(entry)
        return table2, changed, None
    _log(entry)
    meta = {"through": str(events_through(today, hour)), "fetched_at": str(fetched), "window": entry["window"], "rows": int(len(df))}
    return table2, changed, meta


def run_events(today: date, fetched, hour: int) -> tuple[bool, bool]:
    """抓事件、寫檔，回傳 (events_changed, events_meta_changed)。任何例外只警告、不拖垮 workflow。
    meta 只在 through 前進或事件表有變時才重寫（Opus 審 M4：否則每班 meta 的 updatedAt 都變，datapack 每班都重做）。"""
    events_changed, events_meta_changed = False, False
    try:
        ev_old = pd.read_parquet(EVENTS) if EVENTS.exists() else None
        ev_t, events_changed, ev_meta = collect_events(today, fetched, ev_old, hour)
        if events_changed:
            SH.mkdir(parents=True, exist_ok=True)
            _atomic_parquet(ev_t, EVENTS)
        if ev_meta is not None:                       # 抓成功且健康才更新「事件涵蓋到哪天」（即使沒有新事件，through 也會前進）
            try:
                old_through = json.loads(EVENTS_META.read_text(encoding="utf-8")).get("through") if EVENTS_META.exists() else None
            except (OSError, ValueError, AttributeError):
                old_through = None
            if events_changed or old_through != ev_meta["through"]:
                SH.mkdir(parents=True, exist_ok=True)
                _atomic_text(EVENTS_META, json.dumps(ev_meta, ensure_ascii=False))
                events_meta_changed = True
    except Exception as e:      # noqa: BLE001  事件失敗不拖垮其他端點（週收集會補）
        print(f"::warning::官方事件收集例外：{str(e)[:120]}", file=sys.stderr)
    return events_changed, events_meta_changed


def main() -> int:
    now = datetime.now(TZ)
    today, fetched = now.date(), pd.Timestamp(now.astimezone(ZoneInfo("UTC")).replace(tzinfo=None))
    jobs = [("twse_day", TWSE_DAY, "TW", parse_prices, PRICES, PRICE_COLS),
            ("tpex_day", TPEX_DAY, "TWO", parse_prices, PRICES, PRICE_COLS),
            ("tpex_margin", TPEX_MARGIN, "TWO", parse_margin, MARGIN, MARGIN_COLS)]
    tables = {PRICES: _read(PRICES, PRICE_COLS), MARGIN: _read(MARGIN, MARGIN_COLS)}
    nt_table = pd.DataFrame(columns=NT_COLS).astype({"date": "datetime64[ns]"})
    nt_changed = False
    nt_disabled = bool(os.environ.get("NOTRADE_DISABLED"))   # workflow 偵測到「log 有寫入記錄、Release 卻缺檔」時設（見 openapi_daily.yml）
    if nt_disabled:
        print("::warning::無成交旁表已停用（Release 缺 openapi_notrade.parquet 但 fetch log 有寫入記錄）——日線照收，旁表本班不更新，請人工處理", file=sys.stderr)
    else:
        try:
            nt_table = _read(NOTRADE, NT_COLS)[NT_COLS]
        except Exception as e:      # noqa: BLE001  檔案損毀：**停用**旁表（不能拿空表繼續，下一個新日子會寫出只含一天的檔並蓋掉累積）；日線照收
            nt_disabled = True
            print(f"::warning::讀無成交旁表失敗，本班停用旁表（日線照收）：{str(e)[:120]}", file=sys.stderr)
    ok = 0
    in_window = 0                                     # 本班有幾個端點在請求時段內
    changed = False
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import last_trading_day_guard as g  # noqa: PLC0415
        closed = g.fetch_closed()
    except Exception:       # noqa: BLE001
        closed = None
    for name, url, mk, parser, path, cols in jobs:
        if not endpoint_window_ok(name, now.hour):
            continue                                  # 官方還沒公布的時段：不請求、不記 log
        in_window += 1
        target = price_target(today, now.hour, closed)
        if name in ("twse_day", "tpex_day") and price_stored(tables[PRICES], mk, target) and not needs_final_refetch(tables[PRICES], mk, target, now):
            ok += 1                                   # 已存＝成功（不計的話，目標日都已存的班次會回傳 1、整個 workflow 變紅）
            continue                                  # 取到就停：目標日已存定版（或還沒到定版時間），不再請求
        if name == "twse_day":                        # 官網帶日期端點為主；失敗（None）才退回 OpenAPI 備援；空＝尚未公布，不退備援
            wdf = fetch_twse_web(target, fetched)
            wnt = _drain_web_notrade()                # 不論結果都取走（全域清單）；只有日線被接受時才併入
            wentry = {"fetched_at": str(fetched), "endpoint": "twse_day_web", "data_date": str(target)}
            if wdf is None:
                wentry["result"] = "失敗（連線／日期不符），退回 OpenAPI 備援"
                print("::warning::上市日線官網 MI_INDEX 失敗，改用 OpenAPI 備援", file=sys.stderr)
                _log(wentry)
            elif wdf.empty:
                wentry["result"] = "尚未公布或休市"
                print(f"[openapi] twse_day_web：{target} 尚未公布或休市")
                _log(wentry)
                ok += 1                               # 尚未公布／休市不是錯誤，不讓 workflow 變紅
                continue
            elif len(wdf) < MIN_ROWS["twse_day"]:
                wentry["result"] = f"失敗：只有 {len(wdf)} 列，不存"
                print(f"::warning::上市日線官網只有 {len(wdf)} 列，不存", file=sys.stderr)
                _log(wentry)
                continue
            else:
                tables[path], action = merge_day(tables[path], wdf, cols)
                changed = changed or action in ("added", "replaced")
                if action in ("added", "replaced") and not nt_disabled:
                    nt_table, c3 = _try_merge_notrade(nt_table, lambda: wnt, mk, target)
                    nt_changed = nt_changed or c3
                wentry["rows"], wentry["result"] = len(wdf), f"{action} {len(wdf)} 列"
                print(f"[openapi] twse_day_web：資料日 {target}、{len(wdf)} 列、{action}")
                _log(wentry)
                ok += 1
                continue
        rows, lm_hdr, status, err = fetch(url)
        entry = {"fetched_at": str(fetched), "endpoint": name, "http": status, "last_modified": lm_hdr, "rows": len(rows) if rows else 0}
        if rows is None:
            entry["result"] = f"失敗：{err}"
            print(f"::warning::OpenAPI {name} 失敗：{err}", file=sys.stderr)
            _log(entry)
            continue
        d = assert_one_date(rows, today)
        entry["data_date"] = str(d) if d else None
        if d is None:
            entry["result"] = "日期斷言不過，丟棄"
            print(f"::warning::OpenAPI {name} 回應日期不一致或是未來日期，丟棄", file=sys.stderr)
            _log(entry)
            continue
        if (today - d).days > MAX_AGE_DAYS:
            print(f"[openapi] {name}：資料日 {d} 距今超過 {MAX_AGE_DAYS} 天（長假或官方停更？），照常處理")
        df = parser(rows, mk, d, parse_last_modified(lm_hdr), fetched)
        if len(df) < MIN_ROWS[name]:
            entry["result"] = f"失敗：解析後只有 {len(df)} 列（下限 {MIN_ROWS[name]}），不存"
            print(f"::warning::OpenAPI {name} 解析後只有 {len(df)} 列（下限 {MIN_ROWS[name]}）——官方改欄名或回殘缺資料？不存", file=sys.stderr)
            _log(entry)
            continue
        tables[path], action = merge_day(tables[path], df, cols)
        if action in ("added", "replaced"):
            changed = True
            if name in ("twse_day", "tpex_day") and not nt_disabled:      # 日線被接受時，同一天的無成交列一起換掉（同一份回應，不另外請求）
                nt_table, c3 = _try_merge_notrade(nt_table, lambda: parse_notrade(rows, mk, d), mk, d)
                nt_changed = nt_changed or c3
        if action == "shrunk":
            print(f"::warning::OpenAPI {name} 資料日 {d}：較新的檔案列數縮水（{len(df)} 列），不覆蓋已存的完整版", file=sys.stderr)
        entry["result"] = f"{action} {len(df)} 列"
        print(f"[openapi] {name}：資料日 {d}、{len(df)} 列、{action}（Last-Modified {lm_hdr}）")
        _log(entry)
        ok += 1
    try:
        tables[MARGIN], c2 = collect_twse_margin(today, fetched, tables[MARGIN], now.hour)
        changed = changed or c2
    except Exception as e:      # noqa: BLE001  上市融資失敗不拖垮 OpenAPI 三個端點
        print(f"::warning::上市融資 MI_MARGN 收集例外：{str(e)[:120]}", file=sys.stderr)
    inst_changed = False
    inst_t = _read(INST, INST_OA_COLS)
    try:
        if os.environ.get("INST_DISABLED"):
            print("::warning::三大法人收集已停用（Release 缺 openapi_inst.parquet 但 fetch log 有寫入記錄）——其他端點照跑，請人工處理", file=sys.stderr)
        else:
            inst_t, inst_changed = collect_inst(today, fetched, inst_t, now.hour)
        if inst_changed:
            SH.mkdir(parents=True, exist_ok=True)
            _atomic_parquet(inst_t, INST)
    except Exception as e:      # noqa: BLE001  法人失敗不拖垮其他端點（網站端點帶日期，補得回來）
        print(f"::warning::三大法人收集例外：{str(e)[:120]}", file=sys.stderr)
    forecast_changed = False
    try:
        recs, forecast_changed = collect_forecasts(fetched, _load_forecast())
        if forecast_changed:
            SH.mkdir(parents=True, exist_ok=True)
            _atomic_text(FORECAST, "\n".join(json.dumps(x, ensure_ascii=False) for x in recs) + "\n")
    except Exception as e:      # noqa: BLE001  預告表失敗不拖垮其他端點
        print(f"::warning::預告表收集例外：{str(e)[:120]}", file=sys.stderr)
    SH.mkdir(parents=True, exist_ok=True)
    if changed:         # 沒有變更就不寫檔、workflow 也不重傳 parquet（--clobber 是先刪再傳，傳到一半失敗會永久丟歷史）
        for p, t in tables.items():
            if len(t):
                _atomic_parquet(t, p)
    if nt_changed:
        try:
            _atomic_parquet(nt_table.sort_values(["date", "market", "ticker"]).reset_index(drop=True), NOTRADE)
            _log({"fetched_at": str(fetched), "endpoint": "notrade", "rows": len(nt_table), "result": "written"})   # workflow 靠這筆判斷「該有檔」
        except Exception as e:      # noqa: BLE001  寫不出旁表不能影響日線／融資的輸出與 GITHUB_OUTPUT
            nt_changed = False
            print(f"::warning::無成交旁表寫檔失敗（不影響日線）：{str(e)[:120]}", file=sys.stderr)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"notrade_changed={'true' if nt_changed else 'false'}\n")
            f.write(f"changed={'true' if changed else 'false'}\n")
            f.write(f"forecast_changed={'true' if forecast_changed else 'false'}\n")
            f.write(f"inst_changed={'true' if inst_changed else 'false'}\n")
    # B6 官方事件結果表窗口：**刻意排在日線／融資 parquet 寫檔與 GITHUB_OUTPUT 之後**（Opus 審 H1）——
    # 日線／融資 OpenAPI 只回最新一天、補不回來；事件抓取萬一卡住（官方公告區逾時）超過 job timeout，
    # 前面已落地的檔與 output 不受影響（週收集仍會補事件）。
    events_changed, events_meta_changed = run_events(today, fetched, now.hour)
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"events_changed={'true' if events_changed else 'false'}\n")
            f.write(f"events_meta_changed={'true' if events_meta_changed else 'false'}\n")
    tables[INST] = inst_t
    for name, path, mk in (("上市日線", PRICES, "TW"), ("上櫃日線", PRICES, "TWO"), ("上櫃融資券", MARGIN, "TWO"), ("上市融資券", MARGIN, "TW"),
                           ("上市三大法人", INST, "TW"), ("上櫃三大法人", INST, "TWO")):
        t = tables[path]
        t = t[t["market"] == mk] if len(t) else t
        if not len(t):                      # 累積檔還是空的（首日、端點整個失敗）→ 不查，免得報出假缺口
            continue
        have = {x.date() for x in t["date"].unique()}
        gaps = [d for d in missing_trading_days(have, today, closed) if d >= min(have)]
        if gaps:
            print(f"::warning::OpenAPI {name} 累積檔缺交易日：{', '.join(map(str, gaps))}（網站端點補得回來；上市融資這支不會自動補，需手動）", file=sys.stderr)
    if not in_window:
        # 排程延遲（例：04:02 班延到 08:01）會讓整班落在請求時段外——這不是錯誤；資料停滯由 selfhost_freshness 紅燈負責，不靠這裡
        print("[openapi] 本班全部在時段外（排程延遲？），沒有請求日線／上櫃融資")
        return 0
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
