"""重大訊息收集（上市 t187ap04_L／上櫃 mopsfin_t187ap04_O OpenAPI ＋ TSD 備份種子）。純函式＋一支 fetch。
規格：collab/to-sonnet-news.md §1–§2。內文（說明）不存，只存主旨。"""
from __future__ import annotations

import json
import re
import ssl
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from reference.tpe_time import taipei_now  # noqa: E402

TWSE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"
COLS = ["date", "time", "stock_id", "name", "market", "subject", "clause", "fact_date", "source"]
KEEP_DAYS = 365

# Python 3.13+ 預設開 VERIFY_X509_STRICT，證交所／櫃買憑證缺 Subject Key Identifier 會被拒（同 scripts/pcf_fetchers.py）；
# 只關嚴格模式，憑證鏈與主機名仍照常驗證。
_CTX = ssl.create_default_context()
_CTX.verify_flags &= ~ssl.VERIFY_X509_STRICT


def roc_to_iso(s) -> str | None:
    """'1151130'→'2026-11-30'；末 4 碼＝MMDD、前面＝民國年；不合法→None。"""
    if s is None:
        return None
    t = str(s).strip()
    if not re.fullmatch(r"\d{5,7}", t):
        return None
    try:
        return datetime(int(t[:-4]) + 1911, int(t[-4:-2]), int(t[-2:])).strftime("%Y-%m-%d")
    except ValueError:
        return None


def hms(s) -> str | None:
    """'91022'→'09:10:22'；補零到 6 碼；不合法→None。"""
    if s is None:
        return None
    t = str(s).strip()
    if not re.fullmatch(r"\d{1,6}", t):
        return None
    t = t.zfill(6)
    h, m, sec = int(t[:2]), int(t[2:4]), int(t[4:])
    if h > 23 or m > 59 or sec > 59:
        return None
    return f"{t[:2]}:{t[2:4]}:{t[4:]}"


def norm_subject(s) -> str:
    return re.sub(r"\s+", " ", "" if s is None else str(s)).strip()


def fetch_json(url: str, timeout: int = 30, tries: int = 3) -> list[dict]:
    last: Exception | None = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            if i < tries - 1:
                time.sleep(3)
    raise last  # type: ignore[misc]


def _clean(v):
    if v is None:
        return None
    t = str(v).strip()
    return t or None


def _parse(rows: list[dict], code_key: str, name_key: str, market: str) -> pd.DataFrame:
    out = []
    for raw in rows or []:
        r = {str(k).strip(): v for k, v in raw.items()}
        out.append({
            "date": roc_to_iso(r.get("發言日期")),
            "time": hms(r.get("發言時間")),
            "stock_id": _clean(r.get(code_key)),
            "name": _clean(r.get(name_key)),
            "market": market,
            "subject": norm_subject(r.get("主旨")),
            "clause": _clean(r.get("符合條款")),
            "fact_date": roc_to_iso(r.get("事實發生日")),
            "source": f"{market}_openapi",
        })
    return pd.DataFrame(out, columns=COLS)


def parse_twse(rows: list[dict]) -> pd.DataFrame:
    return _parse(rows, "公司代號", "公司名稱", "twse")


def parse_tpex(rows: list[dict]) -> pd.DataFrame:
    return _parse(rows, "SecuritiesCompanyCode", "CompanyName", "tpex")


def read_tsd(news_dir: Path, since: str) -> pd.DataFrame:
    frames = []
    for y in range(int(since[:4]), taipei_now().to_pydatetime().year + 2):
        f = Path(news_dir) / f"{y}.csv"
        if not f.exists():
            continue
        d = pd.read_csv(f, dtype=str, keep_default_na=False)
        frames.append(d)
    if not frames:
        return pd.DataFrame(columns=COLS)
    d = pd.concat(frames, ignore_index=True)
    d = d[d["market"].isin(["sii", "otc"])].copy()
    d["market"] = d["market"].map({"sii": "twse", "otc": "tpex"})
    d = d[d["date"] >= since].copy()
    d["subject"] = d["subject"].map(norm_subject)
    d["clause"] = None
    d["fact_date"] = None
    d["source"] = "tsd"
    return d[COLS].reset_index(drop=True)


def missing_days(df: pd.DataFrame, now: datetime, lookback: int = 7) -> list[str]:
    """最近 lookback 天裡、官方已換日但某市場一筆都沒有的日子，回 ["2026-12-31 tpex", …]。
    官方 OpenAPI 只給前一天整天、沒有日期參數，過了就補不回來（只能靠每週 TSD）。換日：上市隔天清晨、上櫃隔天約 14～15 點，
    所以台北 16 點後才把「昨天」算進來。週末假日也查：2026 全年只有 1 個週日上市 0 筆，其餘天天都有 → 只當提醒。"""
    last = now.date() - timedelta(days=1 if now.hour >= 16 else 2)
    have = set(zip(df["date"], df["market"]))
    out = []
    for i in range(lookback):
        d = last - timedelta(days=i)
        out += [f"{d} {m}" for m in ("twse", "tpex") if (d.isoformat(), m) not in have]
    return sorted(out)


def merge(old: pd.DataFrame | None, new: list[pd.DataFrame], today: str, keep_days: int = KEEP_DAYS) -> pd.DataFrame:
    parts = [x for x in ([old] if old is not None else []) + list(new) if x is not None and len(x)]
    if not parts:
        return pd.DataFrame(columns=COLS)
    d = pd.concat([p[COLS].astype(object) for p in parts], ignore_index=True)
    d["subject"] = d["subject"].map(norm_subject)
    d["_tsd"] = (d["source"] == "tsd").astype(int)
    d = d.sort_values("_tsd", kind="stable").drop_duplicates(["date", "time", "stock_id", "subject"], keep="first")
    cut = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    d = d[d["date"] >= cut]
    d = d.sort_values(["date", "time", "stock_id"], kind="stable")
    return d[COLS].reset_index(drop=True)
