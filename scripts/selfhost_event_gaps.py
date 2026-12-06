"""事件未結案偵測：漏記事件（價格大跳、官方 chg 空白、事件表卻沒有該日事件）、除權息接縫對不上、疑似錯日（同因子兩日）。

用法：python scripts/selfhost_event_gaps.py [--in-dir data/selfhost] [--block]
輸出：<in-dir>/event_gap_suspects.csv、event_div_seam.csv、event_date_shift.csv。
有未結案：預設只警告 exit 0（本機用法）；--block＝CI 擋發佈，有未結案 exit 1。
忽略清單 reference/event_gap_ignore.csv（ticker,date,reason）。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from selfhost_adjust import CLASS, resolve_events  # noqa: E402
from selfhost_daily_merge import date_shift_suspects  # noqa: E402
from selfhost_manual_events import load_manual, merge_manual  # noqa: E402

SH = REPO / "data" / "selfhost"
IGNORE = REPO / "reference" / "event_gap_ignore.csv"
COLS = ["ticker", "market", "date", "prev_date", "prev_close", "close", "ratio", "gap_days",
        "shares_before", "shares_after", "shares_ratio", "near_event", "window_factor", "residual"]
SEAM_TOL = 0.005
SEAM_COLS = ["ticker", "date", "type", "source", "prev_close", "our_close", "mismatch"]
_OFFICIAL_EX = ("twse_ex", "tpex_ex")


def find_suspects(raw: pd.DataFrame, events: pd.DataFrame, shares: pd.DataFrame | None,
                  hi: float = 1.3, lo: float = 0.75, near_days: int = 5) -> pd.DataFrame:
    r = raw.copy()
    r["ticker"] = r["ticker"].astype(str)
    r["date"] = pd.to_datetime(r["date"])
    r = r[~r["ticker"].str.startswith("0")].sort_values(["ticker", "date"])
    g = r.groupby("ticker", sort=False)
    r["prev_close"] = g["close"].shift(1)
    r["prev_date"] = g["date"].shift(1)
    r["ratio"] = r["close"] / r["prev_close"]
    c = r[r["prev_close"].notna() & r["chg"].isna() & ((r["ratio"] > hi) | (r["ratio"] < lo))]

    ev = events.copy()
    ev["ticker"] = ev["ticker"].astype(str)
    ev["date"] = pd.to_datetime(ev["date"])
    ev_by = {t: x for t, x in ev.groupby("ticker")}
    res = resolve_events(ev) if len(ev) else ev
    res_by = {t: x for t, x in res.groupby("ticker")} if len(res) else {}
    sh_by = {}
    if shares is not None and len(shares):
        s = shares.copy()
        s["ticker"] = s["ticker"].astype(str)
        s["date"] = pd.to_datetime(s["date"])
        sh_by = {t: x.sort_values("date") for t, x in s.groupby("ticker")}

    rows = []
    for x in c.itertuples(index=False):
        e = ev_by.get(x.ticker)
        wf = 1.0
        rs = res_by.get(x.ticker)
        if rs is not None:
            w = rs[(rs["date"] > x.prev_date) & (rs["date"] <= x.date)]
            if len(w):
                wf = float(w["factor"].prod())
        residual = x.close / (x.prev_close * wf)
        if not (residual > hi or residual < lo):
            continue
        near = ""
        if e is not None:
            d = (e["date"] - x.date).abs().dt.days
            nn = e[d <= near_days].sort_values("date")
            near = ";".join(f"{t}@{dt:%Y-%m-%d}" for t, dt in zip(nn["type"], nn["date"]))
        before = after = None
        s = sh_by.get(x.ticker)
        if s is not None:
            b = s[s["date"] <= x.prev_date]
            if len(b):
                before = float(b["issued_shares"].iloc[-1])
            a = s[(s["date"] >= x.date) & (s["date"] <= x.date + pd.Timedelta(days=10))]
            if len(a):
                after = float(a["issued_shares"].iloc[0])
        rows.append({"ticker": x.ticker, "market": x.market, "date": x.date, "prev_date": x.prev_date,
                     "prev_close": x.prev_close, "close": x.close, "ratio": x.ratio,
                     "gap_days": (x.date - x.prev_date).days,
                     "shares_before": before, "shares_after": after,
                     "shares_ratio": (after / before) if before and after else None,
                     "near_event": near, "window_factor": wf, "residual": residual})
    return pd.DataFrame(rows, columns=COLS)


def div_seam_suspects(raw: pd.DataFrame, events: pd.DataFrame, tol: float = SEAM_TOL) -> pd.DataFrame:
    """除權息接縫驗證：官方除權息事件（source 為 twse_ex／tpex_ex、CLASS 為 div、prev_close>0），
    我方事件日前最後一筆實價＝日曆上前一個交易日（沒有停牌缺口，gap_days==0）且收盤對官方前收差 >tol → 可疑
    （官方事件日或前收對不上我方價格＝錯日或錯價，套用後會造成假跳空）。日曆＝raw 全部日期去重排序（同 stop_gap_gate）。
    有停牌缺口、或事件日前沒有實價 → 放行。只驗已生效事件（事件日 <= 該檔最後實價日）。
    回傳欄位 SEAM_COLS，mismatch＝our_close/prev_close−1（帶正負）。"""
    if events is None or events.empty or "prev_close" not in events.columns:
        return pd.DataFrame(columns=SEAM_COLS)
    r = raw[["ticker", "date", "close"]].copy()
    r["ticker"] = r["ticker"].astype(str)
    r["date"] = pd.to_datetime(r["date"])
    cal = np.sort(r["date"].unique())
    by = {t: g.sort_values("date") for t, g in r.groupby("ticker")}
    ev = events.copy()
    ev["ticker"] = ev["ticker"].astype(str)
    ev["date"] = pd.to_datetime(ev["date"])
    ev = ev[ev["source"].isin(_OFFICIAL_EX) & (ev["type"].map(CLASS) == "div")]
    rows = []
    for e in ev.itertuples(index=False):
        pc = e.prev_close
        if pc is None or pd.isna(pc) or pc <= 0:
            continue
        g = by.get(e.ticker)
        if g is None or e.date > g["date"].iloc[-1]:
            continue
        prior = g[g["date"] < e.date]
        if prior.empty:
            continue
        last = prior.iloc[-1]
        gap_days = int(np.searchsorted(cal, e.date.to_datetime64()) - np.searchsorted(cal, last["date"].to_datetime64()) - 1)
        if gap_days != 0:
            continue
        mism = float(last["close"]) / float(pc) - 1
        if abs(mism) > tol:
            rows.append({"ticker": e.ticker, "date": e.date, "type": e.type, "source": e.source,
                         "prev_close": float(pc), "our_close": float(last["close"]), "mismatch": mism})
    return pd.DataFrame(rows, columns=SEAM_COLS)


def _ignore_keys() -> set[tuple[str, str]]:
    if not IGNORE.exists():
        return set()
    ig = pd.read_csv(IGNORE, dtype=str, encoding="utf-8-sig")
    return set(zip(ig["ticker"].astype(str), pd.to_datetime(ig["date"]).dt.strftime("%Y-%m-%d")))


def _key(t, d) -> tuple[str, str]:
    return (str(t), pd.Timestamp(d).strftime("%Y-%m-%d"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", default=str(SH))
    ap.add_argument("--block", action="store_true", help="有未結案事件 exit 1（CI 擋發佈）")
    a = ap.parse_args(argv)
    d = Path(a.in_dir)
    raw = pd.read_parquet(d / "raw_prices.parquet")
    ev = pd.read_parquet(d / "corp_actions.parquet")
    sp = d / "shares.parquet"
    sh = pd.read_parquet(sp) if sp.exists() else None
    ev["date"] = pd.to_datetime(ev["date"])
    ev = merge_manual(ev, load_manual())
    keys = _ignore_keys()
    n_ign = 0

    out = find_suspects(raw, ev, sh)
    mask = [_key(t, dt) in keys for t, dt in zip(out["ticker"], out["date"])]
    n_ign += int(sum(mask))
    out = out[[not m for m in mask]].reset_index(drop=True)

    seam = div_seam_suspects(raw, ev)
    mask = [_key(t, dt) in keys for t, dt in zip(seam["ticker"], seam["date"])]
    n_ign += int(sum(mask))
    seam = seam[[not m for m in mask]].reset_index(drop=True)

    shift_all = date_shift_suspects(ev, limit=999)
    shift = [x for x in shift_all if not any(_key(x["ticker"], dt) in keys for dt in x["dates"])]
    n_ign += len(shift_all) - len(shift)
    shift_df = pd.DataFrame([{"ticker": x["ticker"], "class": x["class"], "date_a": x["dates"][0],
                              "date_b": x["dates"][1], "factor": x["factor"]} for x in shift],
                            columns=["ticker", "class", "date_a", "date_b", "factor"])

    out.to_csv(d / "event_gap_suspects.csv", index=False, encoding="utf-8-sig")
    seam.to_csv(d / "event_div_seam.csv", index=False, encoding="utf-8-sig")
    shift_df.to_csv(d / "event_date_shift.csv", index=False, encoding="utf-8-sig")
    total = len(out) + len(seam) + len(shift_df)
    print(f"事件未結案：漏記 {len(out)}／除權息接縫 {len(seam)}／疑似錯日 {len(shift_df)}（已忽略 {n_ign}）")
    if total:
        for x in out.head(20).itertuples():
            print(f"  漏記 {x.ticker} {pd.Timestamp(x.date):%Y-%m-%d} ratio={x.ratio:.2f}")
        for x in seam.head(20).itertuples():
            print(f"  接縫 {x.ticker} {pd.Timestamp(x.date):%Y-%m-%d} {x.type} 官方前收 {x.prev_close:g} 我方 {x.our_close:g} ({x.mismatch:+.2%})")
        for x in shift_df.head(20).itertuples():
            print(f"  錯日 {x.ticker} {x._2} {x.date_a}/{x.date_b} f={x.factor:g}")
        msg = f"事件未結案 {total} 筆"
        if a.block:
            print(f"::error::{msg}——擋發佈；逐筆核實後加進 reference/event_gap_ignore.csv（附理由）或補 manual_events")
            return 1
        print(f"::warning::{msg}——逐筆核實後加進 reference/event_gap_ignore.csv（附理由）或補 manual_events")
    return 0


if __name__ == "__main__":
    sys.exit(main())
