"""自建上游 C-D2：官方「鉅額交易」每日成交股數 → `block_trades.parquet`＋`block_status.parquet`。

為什麼：自建日線成交量＝官方成交股數，含鉅額交易；少數股票有大單時量差數十到上千倍，量比／爆量規則會被灌爆。
產資料包時（`selfhost_to_datapack.subtract_block`）扣掉當日鉅額股數，下游不改。

來源（2026-12-06 實測）：
- 上市 BFIAUU（selectType=S 單一證券；組合型 M 不扣）：欄名「證券代號」「成交股數」，末列「總計」排除；2005-04-04 起
- 上櫃 block_day_result：`tables[0]`，欄名「代號」「成交股數」；代號有尾端空白

狀態表（date, market, status, rows）：ok＝有鉅額、empty＝官方明確回當天沒有、fail＝抓不到（下一班重抓，60 天內）。

用法：
    python scripts/selfhost_block.py                                   # 最近 10 天＋60 天內 fail 的日子
    python scripts/selfhost_block.py --start 2015-01-05 --end 2026-12-06   # 歷史回補（可中斷重跑）
"""
from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from reference.tpe_time import taipei_today  # noqa: E402

TWSE = "https://www.twse.com.tw/rwd/zh/block/BFIAUU?date={d}&selectType=S&response=json"
TPEX = "https://www.tpex.org.tw/web/stock/block_trade/daily_qutoes/block_day_result.php?l=zh-tw&d={d}&o=json"
OUT = Path(__file__).resolve().parents[1] / "data" / "selfhost" / "block_trades.parquet"

OUT_COLS = ["date", "ticker", "market", "block_volume"]   # date＝datetime64，market＝"TW"/"TWO"，block_volume＝int64（股）
STATUS_COLS = ["date", "market", "status", "rows"]        # status ∈ "ok"／"empty"／"fail"
SLEEP_SEC = 3.0
DEFAULT_DAYS = 10
RETRY_BACK_DAYS = 60
MARKETS = ("TW", "TWO")
GOOD = ("ok", "empty")
SAVE_EVERY = 50               # 長區間回補每處理這麼多天就存檔一次（可中斷重跑）


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "ticker": pd.Series(dtype="object"),
                         "market": pd.Series(dtype="object"), "block_volume": pd.Series(dtype="int64")})


def _empty_status() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "market": pd.Series(dtype="object"),
                         "status": pd.Series(dtype="object"), "rows": pd.Series(dtype="int64")})


def _to_int(v) -> int:
    s = str(v).replace(",", "").strip()
    if s in ("", "--", "---", "nan", "None"):
        return 0
    return int(float(s))


def _collect(fields: list, rows: list, code_name: str, day: pd.Timestamp, market: str) -> pd.DataFrame:
    fields = [str(f).strip() for f in fields]
    if code_name not in fields or "成交股數" not in fields:
        raise ValueError(f"{market} 欄位不符：{fields}")
    ic, iv = fields.index(code_name), fields.index("成交股數")
    acc: dict[str, int] = {}
    for r in rows:
        code = str(r[ic]).strip()
        if not code or code == "總計" or "總計" in code or "合計" in code:
            continue
        acc[code] = acc.get(code, 0) + _to_int(r[iv])
    if not acc:
        return _empty()
    return pd.DataFrame({"date": pd.Timestamp(day), "ticker": list(acc), "market": market,
                         "block_volume": pd.Series(list(acc.values()), dtype="int64")})[OUT_COLS]


def parse_twse(js: dict, day: pd.Timestamp) -> pd.DataFrame:
    if not isinstance(js, dict):
        raise ValueError("上市回應不是 dict")
    stat = str(js.get("stat", ""))
    if stat != "OK":
        if "沒有符合" in stat:
            return _empty()
        raise ValueError(f"上市 stat 非 OK：{stat}")
    fields, data = js.get("fields"), js.get("data")
    if fields is None and js.get("tables"):
        t = js["tables"][0]
        fields, data = t.get("fields"), t.get("data")
    if fields is None or data is None:
        raise ValueError("上市回應缺 fields／data")
    return _collect(fields, data, "證券代號", day, "TW")


def parse_tpex(js: dict, day: pd.Timestamp) -> pd.DataFrame:
    if not isinstance(js, dict):
        raise ValueError("上櫃回應不是 dict")
    tables = js.get("tables")
    if not isinstance(tables, list) or not tables:
        raise ValueError("上櫃回應缺 tables")
    t = tables[0]
    if int(t.get("totalCount", js.get("totalCount", 0)) or 0) == 0 and not t.get("data"):
        return _empty()
    if t.get("fields") is None or t.get("data") is None:
        raise ValueError("上櫃回應缺 fields／data")
    return _collect(t["fields"], t["data"], "代號", day, "TWO")


def fetch_day(day: pd.Timestamp, get: Callable[[str], dict | None] | None = None) -> dict[str, tuple[str, pd.DataFrame]]:
    if get is None:
        from selfhost_raw_prices import _get as get   # noqa: PLC0415
    day = pd.Timestamp(day)
    urls = {"TW": TWSE.format(d=day.strftime("%Y%m%d")),
            "TWO": TPEX.format(d=f"{day.year - 1911}/{day.month:02d}/{day.day:02d}")}
    parsers = {"TW": parse_twse, "TWO": parse_tpex}
    out: dict[str, tuple[str, pd.DataFrame]] = {}
    for mk in MARKETS:
        try:
            js = get(urls[mk])
            if js is None:
                out[mk] = ("fail", _empty())
                continue
            df = parsers[mk](js, day)
            out[mk] = ("ok" if len(df) else "empty", df)
        except Exception as e:   # noqa: BLE001  parse 失敗＝格式不符，當 fail 下一班重抓
            print(f"  {day.date()} {mk} 解析失敗：{e}", file=sys.stderr)
            out[mk] = ("fail", _empty())
    return out


def merge(old: pd.DataFrame | None, old_status: pd.DataFrame | None,
          results: dict[pd.Timestamp, dict[str, tuple[str, pd.DataFrame]]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    blk = (old if old is not None else _empty())[OUT_COLS].copy()
    blk["date"] = pd.to_datetime(blk["date"])
    st = (old_status if old_status is not None else _empty_status())[STATUS_COLS].copy()
    st["date"] = pd.to_datetime(st["date"])
    old_state = {(r.date, r.market): r.status for r in st.itertuples()}
    new_rows, new_status, replaced = [], [], set()
    for day, by_mk in results.items():
        day = pd.Timestamp(day)
        for mk, (status, df) in by_mk.items():
            key = (day, mk)
            if status in GOOD:
                replaced.add(key)
                if len(df):
                    new_rows.append(df[OUT_COLS])
                new_status.append({"date": day, "market": mk, "status": status, "rows": len(df)})
            else:
                if old_state.get(key) in GOOD:
                    continue                         # 舊狀態是 ok／empty：維持，不被這次失敗降級
                new_status.append({"date": day, "market": mk, "status": "fail", "rows": 0})
    if replaced:
        keys = pd.MultiIndex.from_arrays([blk["date"], blk["market"]])
        blk = blk[~keys.isin(list(replaced))]
    if new_rows:
        blk = pd.concat([blk] + new_rows, ignore_index=True)
    blk["block_volume"] = blk["block_volume"].astype("int64")
    if blk.duplicated(["date", "ticker", "market"]).any():
        raise ValueError("block (date, ticker, market) 不唯一")
    blk = blk.sort_values(["date", "market", "ticker"]).reset_index(drop=True)
    if new_status:
        ns = pd.DataFrame(new_status)
        st = pd.concat([st[~pd.MultiIndex.from_arrays([st["date"], st["market"]]).isin(
            list(zip(ns["date"], ns["market"])))], ns], ignore_index=True)
    st["rows"] = st["rows"].astype("int64")
    st = st.sort_values(["date", "market"]).reset_index(drop=True)
    return blk, st


def _read(p: Path, cols: list[str]) -> pd.DataFrame | None:
    return pd.read_parquet(p)[cols] if p.exists() else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--status", help="預設與 --out 同目錄的 block_status.parquet")
    ap.add_argument("--start", help="YYYY-MM-DD")
    ap.add_argument("--end", help="YYYY-MM-DD")
    a = ap.parse_args(argv)
    out = Path(a.out)
    st_path = Path(a.status) if a.status else out.with_name("block_status.parquet")
    old, old_st = _read(out, OUT_COLS), _read(st_path, STATUS_COLS)
    today = taipei_today()
    end = pd.Timestamp(a.end) if a.end else today
    if a.start:
        days = set(pd.date_range(pd.Timestamp(a.start), end, freq="D"))
    else:
        days = set(pd.date_range(end - pd.Timedelta(days=DEFAULT_DAYS), end, freq="D"))
        if old_st is not None and len(old_st):
            s = old_st[(old_st["status"] == "fail") & (pd.to_datetime(old_st["date"]) >= today - pd.Timedelta(days=RETRY_BACK_DAYS))]
            days |= set(pd.to_datetime(s["date"]))
    days = sorted(d for d in days if d.weekday() < 5)
    blk, st = old if old is not None else _empty(), old_st if old_st is not None else _empty_status()
    pending: dict = {}
    run_fail: set[str] = set()

    def flush() -> None:
        nonlocal blk, st, pending
        if not pending:
            return
        nb, ns = merge(blk, st, pending)
        pending = {}
        same = (old is not None and old_st is not None and nb.equals(old) and ns.equals(old_st))
        blk, st = nb, ns
        if same:
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        st_path.parent.mkdir(parents=True, exist_ok=True)
        blk.to_parquet(out, index=False)
        st.to_parquet(st_path, index=False)

    for i, d in enumerate(days):
        pending[d] = fetch_day(d)
        run_fail |= {f"{d.date()}({mk})" for mk, (s_, _) in pending[d].items() if s_ == "fail"}
        if i < len(days) - 1:
            time.sleep(SLEEP_SEC)
        if (i + 1) % SAVE_EVERY == 0:
            flush()
    flush()
    if not out.exists():          # 沒有任何日子要抓時也留空檔，讓下游流程一致
        out.parent.mkdir(parents=True, exist_ok=True)
        blk.to_parquet(out, index=False)
        st.to_parquet(st_path, index=False)
    mine = st[st["date"].isin(days)] if days else st.iloc[0:0]
    n_empty = int((mine["status"] == "empty").sum())
    days_ok = mine[mine["status"] == "ok"]["date"].nunique()
    n_rows = int(blk[blk["date"].isin(days)].shape[0]) if days else 0
    print(f"鉅額 {days_ok} 天 {n_rows} 列；empty {n_empty}；失敗 {len(run_fail)}（{', '.join(sorted(run_fail))}）")
    return 1 if run_fail else 0


if __name__ == "__main__":
    sys.exit(main())
