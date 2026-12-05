"""漏記事件偵測器：價格大跳、官方 chg 空白、事件表卻沒有該日事件 → 列為可疑（不排程）。

用法：python scripts/selfhost_event_gaps.py [--in-dir data/selfhost]
輸出：<in-dir>/event_gap_suspects.csv；有可疑只警告，exit 0。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from selfhost_adjust import resolve_events  # noqa: E402
from selfhost_manual_events import load_manual, merge_manual  # noqa: E402

SH = REPO / "data" / "selfhost"
IGNORE = REPO / "reference" / "event_gap_ignore.csv"
COLS = ["ticker", "market", "date", "prev_date", "prev_close", "close", "ratio", "gap_days",
        "shares_before", "shares_after", "shares_ratio", "near_event", "window_factor", "residual"]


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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--in-dir", default=str(SH))
    a = ap.parse_args(argv)
    d = Path(a.in_dir)
    raw = pd.read_parquet(d / "raw_prices.parquet")
    ev = pd.read_parquet(d / "corp_actions.parquet")
    sp = d / "shares.parquet"
    sh = pd.read_parquet(sp) if sp.exists() else None
    ev["date"] = pd.to_datetime(ev["date"])
    ev = merge_manual(ev, load_manual())
    out = find_suspects(raw, ev, sh)
    n_ign = 0
    if IGNORE.exists():
        ig = pd.read_csv(IGNORE, dtype=str, encoding="utf-8-sig")
        keys = set(zip(ig["ticker"].astype(str), pd.to_datetime(ig["date"]).dt.strftime("%Y-%m-%d")))
        mask = [(str(t), pd.Timestamp(dt).strftime("%Y-%m-%d")) in keys for t, dt in zip(out["ticker"], out["date"])]
        n_ign = int(sum(mask))
        out = out[[not m for m in mask]].reset_index(drop=True)
    print(f"已忽略 {n_ign} 筆")
    out.to_csv(d / "event_gap_suspects.csv", index=False, encoding="utf-8-sig")
    print(f"漏記事件可疑 {len(out)} 筆 → {d / 'event_gap_suspects.csv'}")
    if len(out):
        print(f"::warning::漏記事件可疑 {len(out)} 筆")
    return 0


if __name__ == "__main__":
    sys.exit(main())
