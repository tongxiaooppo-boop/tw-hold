"""個股查詢的資料層（M4）——雲端執行期從 tw-swing Release 拉 bundle、按需讀。

🔴 **Streamlit Cloud 只有 1GB RAM**（PRD §M4）：
  - bundle parquet 檔一次性下載到容器暫存磁碟（`data/upstream/`），`st.cache_resource`
    只跑一次。
  - 每次查詢用 `pyarrow` 的 `filters=[("ticker","==",x)]` + `columns=[...]` **只讀那一檔
    那幾欄**，絕不整張 `pd.read_parquet()`。

PAT：`fetch_bundle._read_pat()`（.env / 環境變數 / `st.secrets["TWSWING_BUNDLE_PAT"]`）。
"""
from __future__ import annotations

import sys
import json
import logging
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

import fetch_bundle as fb   # noqa: E402  reuse _read_pat / _api / _release_assets
from reference.chips_guard import fill_dealer  # noqa: E402

UPSTREAM = _REPO / "data" / "upstream"

_ASSETS = ["prices_adj.parquet", "prices_raw_close.parquet", "per.parquet", "revenue.parquet",
           "chips.parquet", "margin.parquet", "company_basic.parquet",
           "income.parquet", "balance.parquet", "cashflow.parquet", "dividend.parquet",
           "universe.parquet"]
_FUND = {"income.parquet", "balance.parquet", "cashflow.parquet", "dividend.parquet",
         "universe.parquet"}


def _dest(name: str) -> Path:
    return UPSTREAM / ("fundamentals" / Path(name) if name in _FUND else Path(name))


def ensure_assets() -> dict:
    """下載個股頁需要的 bundle，回傳各檔是否可用。

    優先以記憶體中的 Release meta 雜湊判斷版本，其次用資產 digest；
    兩者皆無時維持大小比對。下載後雜湊不符不覆蓋舊檔、記錄錯誤。
    """
    pat = fb._read_pat()
    if not pat:
        return {n: _dest(n).exists() for n in _ASSETS}
    by_name = {a["name"]: a for a in fb._release_assets(pat)}
    hashes = {}
    try:
        meta = json.loads(fb._api(by_name["_meta.json"]["url"], pat,
                                  accept="application/octet-stream"))
        hashes = {Path(rel).name: info.get("sha256")
                  for rel, info in meta["files"].items()}
    except Exception:
        pass
    got = {}
    for name in _ASSETS:
        d = _dest(name)
        asset = by_name.get(name)
        want_size = asset.get("size") if asset else None
        digest = asset.get("digest", "") if asset else ""
        expected = hashes.get(name) or (digest.removeprefix("sha256:")
                                       if digest and digest.startswith("sha256:") else None)
        local_ok = d.exists() and d.stat().st_size > 0
        if local_ok:
            local_ok = (fb._sha256(d) == expected if expected else
                        want_size is None or d.stat().st_size == want_size)
        if local_ok:
            got[name] = True
            continue
        if asset is None:
            got[name] = d.exists()
            continue
        d.parent.mkdir(parents=True, exist_ok=True)
        if fb.download_verified(asset["url"], pat, d, expected):
            got[name] = True
        else:
            logging.error("%s 下載後 SHA256 不符，保留舊檔（若有）", name)
            got[name] = d.exists()
    return got


def _t(code: str) -> str:
    return str(code).strip().split(".")[0]


def _read(name: str, code: str, suffixed: bool, columns: list[str] | None = None
          ) -> pd.DataFrame:
    """`suffixed` = 這張表的 ticker 帶 .TW/.TWO（prices）；否則裸代號（per / 財報 / 股利）。"""
    p = _dest(name)
    if not p.exists():
        return pd.DataFrame(columns=columns or [])
    c = _t(code)
    vals = [f"{c}.TW", f"{c}.TWO", c] if suffixed else [c]
    if columns:   # 舊 schema 缺新欄時不炸：只讀存在的欄（呼叫端用 .get／有則用）
        import pyarrow.parquet as pq
        have = set(pq.read_schema(p).names)
        columns = [c for c in columns if c in have]
    try:
        df = pd.read_parquet(p, filters=[("ticker", "in", vals)], columns=columns)
    except Exception as exc:
        import pyarrow.parquet as pq
        logging.warning("%s 篩選讀取失敗，改逐批讀取（%s）", name, type(exc).__name__)
        read_columns = None if columns is None else list(dict.fromkeys([*columns, "ticker"]))
        parquet = pq.ParquetFile(p)
        parts = []
        for batch in parquet.iter_batches(columns=read_columns):
            part = batch.to_pandas()
            part = part[part["ticker"].astype(str).map(_t) == c]
            if columns is not None:
                part = part[columns]
            parts.append(part)
        df = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(
            columns=columns if columns is not None else parquet.schema_arrow.names)
    return df.reset_index(drop=True)


def prices(code: str, lookback_days: int = 900) -> pd.DataFrame:
    d = _read("prices_adj.parquet", code, True,
              ["date", "ticker", "open", "high", "low", "close", "volume"])
    if d.empty:
        return d
    d["date"] = pd.to_datetime(d["date"])
    # 面額變更 / 股票分割：上游 data_pack 沒還原 → 分割日前 OHLC ÷ factor；自建包已還原的
    # 事件會被 adjust_prices 偵測到價格連續而跳過（見 reference.corporate_actions）
    from reference.corporate_actions import adjust_prices
    d = adjust_prices(d, ["open", "high", "low", "close"])
    cut = d["date"].max() - pd.Timedelta(days=lookback_days)
    return d[d["date"] >= cut].sort_values("date").reset_index(drop=True)


def revenue(code: str) -> pd.DataFrame:
    """月營收長表 → `[month(Timestamp，當月月初), revenue]`，依月排序。

    新 bundle：`[ticker, month "YYYY-MM", revenue, announced]`。
    舊 bundle（單月快照）：`[ticker, period, revenue, ...]` → 只有一列。
    """
    d = _read("revenue.parquet", code, False)
    if d.empty:
        return pd.DataFrame(columns=["month", "revenue"])
    mcol = "month" if "month" in d.columns else ("period" if "period" in d.columns else None)
    if mcol is None or "revenue" not in d.columns:
        return pd.DataFrame(columns=["month", "revenue"])
    d = d[[mcol, "revenue"]].rename(columns={mcol: "month"})
    d["month"] = pd.to_datetime(d["month"].astype(str), errors="coerce")
    d["revenue"] = pd.to_numeric(d["revenue"], errors="coerce")
    out = (d.dropna(subset=["month", "revenue"])
             .drop_duplicates("month", keep="last")
             .sort_values("month").reset_index(drop=True))
    try:   # MOPS 當晚補缺月（長表優先；失敗不影響）
        from reference.revenue_merge import MOPS_DIR_DEFAULT
        from app.val_inputs import merge_mops_revenue
        asof = pd.Timestamp.now(tz="Asia/Taipei").tz_localize(None).normalize()
        out = merge_mops_revenue(out, _t(code), asof, MOPS_DIR_DEFAULT)
    except Exception as exc:
        logging.warning("MOPS 月營收補缺月失敗（%s）", type(exc).__name__)
    return out


def chips(code: str, lookback_days: int = 400) -> pd.DataFrame:
    """法人買賣超 → `[date, foreign, trust, dealer]`（單位：張＝÷1000），近 `lookback_days` 天。"""
    d = _read("chips.parquet", code, True,
              ["date", "ticker", "foreign_net", "trust_net", "dealer_net", "total_net"])
    if d.empty:
        return pd.DataFrame(columns=["date", "foreign", "trust", "dealer"])
    d = fill_dealer(d)   # 上櫃自營欄 8/27 起空白的讀取端自保（reference/chips_guard.py）
    d["date"] = pd.to_datetime(d["date"])
    for c in ("foreign_net", "trust_net", "dealer_net"):
        d[c] = pd.to_numeric(d[c], errors="coerce") / 1000.0
    d = d.rename(columns={"foreign_net": "foreign", "trust_net": "trust", "dealer_net": "dealer"})
    cut = d["date"].max() - pd.Timedelta(days=lookback_days)
    return (d[d["date"] >= cut][["date", "foreign", "trust", "dealer"]]
            .sort_values("date").reset_index(drop=True))


def margin(code: str, lookback_days: int = 120) -> pd.DataFrame:
    """融資融券餘額 → `[date, margin_balance, short_balance]`（單位：張），近 `lookback_days` 天。
    bundle 沒有這個檔（舊 schema）→ 空表，檢核表那列就不出現。"""
    cols = ["date", "margin_balance", "short_balance"]
    d = _read("margin.parquet", code, True, ["date", "ticker"] + cols[1:])
    if d.empty:
        return pd.DataFrame(columns=cols)
    d["date"] = pd.to_datetime(d["date"])
    cut = d["date"].max() - pd.Timedelta(days=lookback_days)
    return d[d["date"] >= cut][cols].sort_values("date").reset_index(drop=True)


def per_history(code: str) -> pd.DataFrame:
    """交易所每日 PER／PBR／殖利率。配股後交易所 PER 沿用舊股數一段時間 → 用原始季 EPS
    修回同一把尺（`reference.corporate_actions.fix_exchange_ratios`）；只修 PER，PBR、殖利率
    定義未驗證、暫不修。"""
    d = _read("per.parquet", code, False, ["date", "ticker", "per", "pbr", "dividend_yield"])
    if d.empty:
        return d
    d["date"] = pd.to_datetime(d["date"])
    from reference.corporate_actions import EXCHANGE_LAG_TYPES, SPLITS, fix_exchange_ratios
    if any(e.get("type") in EXCHANGE_LAG_TYPES for e in SPLITS.get(_t(code), [])):
        fin = financials(code)
        if not fin.empty:
            d = fix_exchange_ratios(d, quarterly=fin,
                                    raw_close=_read("prices_raw_close.parquet", code, True,
                                                    ["date", "ticker", "close"]))
    return d.sort_values("date").reset_index(drop=True)


def company_basic(code: str) -> dict | None:
    """官方面額、普通股數、特別股數與資料日；缺檔、無該檔或讀取失敗回 None。"""
    try:
        d = _read("company_basic.parquet", code, False)
        if d.empty:
            return None
        row = d.iloc[0]
        listed = float("nan")
        try:
            u = _read("universe.parquet", code, False)
            if not u.empty and "listed_shares" in u.columns:
                listed = float(u.iloc[0]["listed_shares"])
        except Exception:
            pass
        return {"listed_shares": listed,
                **{key: float(row.get(key, float("nan")))
                   for key in ("par_value", "issued_shares", "preferred_shares", "paid_in_capital")},
                "asof": pd.Timestamp(row.get("asof"))}
    except Exception:
        return None


def listing_status(code: str) -> dict | None:
    """名冊（universe.parquet）裡這檔的上市狀態：`{"listed", "last_close_date", "name"}`。

    名冊沒這檔、缺 `listed` 欄（舊 schema）或讀取失敗回 None——呼叫端一律當「上市中」處理，
    只有明確 `listed == False` 才標已下市。
    """
    try:
        u = _read("universe.parquet", code, False,
                  ["ticker", "stock_name", "listed", "last_close_date"])
        if u.empty or "listed" not in u.columns or pd.isna(u.iloc[0]["listed"]):
            return None
        row = u.iloc[0]
        return {"listed": bool(row["listed"]),
                "last_close_date": pd.to_datetime(row.get("last_close_date"), errors="coerce"),
                "name": str(row.get("stock_name") or "")}
    except Exception:
        return None


def delisted_note(code: str, status: dict | None) -> str:
    """已下市股票的頂端提示；上市中、或名冊查不到（status=None）回空字串。"""
    if not status or status.get("listed") is not False:
        return ""
    last = status.get("last_close_date")
    when = f"，最後成交日 {pd.Timestamp(last):%Y-%m-%d}" if pd.notna(last) else ""
    who = f"{code} {status.get('name') or ''}".strip()
    return (f"⚠️ {who} 已下市{when}。以下是下市前的歷史資料，"
            "不提供估值、價位判斷與數據包。")


def financials(code: str) -> pd.DataFrame:
    """income ∪ balance ∪ cashflow，對齊 period_end。"""
    inc = _read("income.parquet", code, False)
    bal = _read("balance.parquet", code, False)
    cf = _read("cashflow.parquet", code, False)
    if inc.empty:
        return inc
    from reference.loader import merge_statements
    return merge_statements(inc, bal, cf, how="left")


def dividends(code: str) -> pd.DataFrame:
    d = _read("dividend.parquet", code, False)
    if d.empty:
        return d
    for c in ("pay_date", "CashExDividendTradingDate"):
        if c in d.columns:
            d[c] = pd.to_datetime(d[c], errors="coerce")
    # 配股／分割前的每股現金股利 ÷ m 搬到最新股本基準（股利表是當時每股；舊註解說 5904
    # 2021–2024 已被 ÷10 是誤判——那幾年 11～25 元對拆前股價 600～700，是當時每股）
    from reference.corporate_actions import adjust_dividends
    d = adjust_dividends(d, ["CashEarningsDistribution", "CashStatutorySurplus"])
    return d.sort_values("year").reset_index(drop=True)


def stock_names() -> dict[str, str]:
    """{代號: 中文名}，來源是 bundle 的 universe.parquet（約 2000 檔）。
    缺檔、讀壞、欄位不在 → 回空 dict（名稱查詢退化成「不可用」，不讓頁面掛掉）。"""
    try:
        d = pd.read_parquet(_dest("universe.parquet"), columns=["ticker", "stock_name"])
    except Exception:
        return {}
    d = d.dropna(subset=["ticker", "stock_name"])
    return {_t(t): str(n).strip() for t, n in zip(d["ticker"], d["stock_name"]) if str(n).strip()}


_CODE_RE = re.compile(r"^[0-9]{4,6}[A-Za-z]?(\.(TW|TWO))?$", re.I)


def normalize_query(s: str) -> str:
    """全形數字／空白 → 半形（NFKC），去頭尾空白。"""
    return unicodedata.normalize("NFKC", str(s)).strip()


def is_code(s: str) -> bool:
    """像股票代號（2330、00981A、2330.TW）就是代號，其餘當中文股名。"""
    return bool(_CODE_RE.match(s))


def _norm_name(s: str) -> str:
    return str(s).strip().replace("臺", "台").replace(" ", "").replace("　", "").casefold()


def match_names(query: str, names: dict[str, str], limit: int = 30) -> list[tuple[str, str]]:
    """中文股名模糊比對，回 [(代號, 名稱)]：完全相符 → 開頭相符 → 包含，各組內依代號排序。
    「臺／台」視為同字；空查詢回空 list。"""
    q = _norm_name(query)
    if not q:
        return []
    exact, head, part = [], [], []
    for code, nm in names.items():
        n = _norm_name(nm)
        if n == q:
            exact.append((code, nm))
        elif n.startswith(q):
            head.append((code, nm))
        elif q in n:
            part.append((code, nm))
    return [x for grp in (exact, head, part) for x in sorted(grp)][:limit]
