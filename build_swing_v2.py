"""長波段 v2 產生器：三條策略「今年 1/1 到今天」＋「去年全年」→ data/derived/swing_v2.json（框架：Opus 2026-11-29；實作：Sonnet）。

用法：
    python build_swing_v2.py                      # 預設路徑（CI 與本機一樣）
    python build_swing_v2.py --selfhost-dir DIR   # raw_prices／shares 放別處（本機驗證用）

流程：
1. live.load_prices_long() → features.Panel；live.load_revenue_live()；live.load_0050_live()；features.build_universe(panel, rev)。
2. signals＝strategies.build_signals(panel, univ, idx0050)（X2、X3 共用一次）。
3. 每個 REGISTRY 策略：
   - ytd ＝ engine.run(st, panel, univ, rev, None, idx0050, start=f"{Y}-01-01", end=asof, keep_open=True, **RUN_KW)，Y＝asof 年。
   - prev＝ engine.run(..., start=f"{Y-1}-01-01", end=f"{Y-1}-12-31", keep_open=False, **RUN_KW)；
     去年 1/1 前資料不足 250 個交易日 → prev_year＝null（不要硬跑）。
   每次 run 都 new 一個策略實例（策略內有快取）。
4. 寫 JSON（ensure_ascii=False, indent=1）。數字：報酬用小數（0.346＝+34.6%），價格 2 位、金額整數。

輸入缺（live.MissingInput）→ 印 `::warning::` 與原因，**不覆蓋舊 JSON**，exit 0（不讓 rebuild 變紅；舊 JSON 的 asof 會顯示在 app 上）。
其他例外照常丟出（程式錯要看得到）。

## JSON 格式（固定；app 只讀這些 key，一律 .get()）
{
  "_meta": {
    "asof": "YYYY-MM-DD", "built_at": "ISO8601 台北時間", "data_from": "YYYY-MM-DD",
    "adj_last": "...", "raw_last": "...", "etf_last": "...", "shares_last": "...",
    "capital": 1000000, "N": 5,
    "filter": {"ma": 60, "close_0050": float, "ma_0050": float, "bear": bool}   # bear＝close<ma（今天收盤後判定，明天不進新單）
  },
  "strategies": [
    {
      "key": "X3", "label": "三條件 S3＋MA60", "role": "main", "scan_note": "每天收盤掃",
      "ytd": {"year": 2026, "ret": float, "ret_0050": float, "mdd": float, "n_trades": int,
              "nav": [["YYYY-MM-DD", float], ...]},            # 每個交易日一點，淨值（元，整數）
      "prev_year": {"year": 2025, "ret": float, "ret_0050": float, "mdd": float, "n_trades": int} | null,
      "nav_now": int, "cash": int,
      "holdings": [{"ticker", "name", "entry_date", "entry_px", "close", "ret", "held_days", "amount", "watch",
                    "sell_next_open": reason | null}],         # entry_px／close 是還原價；ret＝close/entry_px−1
      "next_open": {"buy": [{"ticker", "name", "signal_date", "amount"}],
                    "sell": [{"ticker", "name", "reason"}]},
      "signals": [{"ticker", "name", "taken": bool}],          # last_rank 前 30；taken＝在 next_open.buy 裡
      "trades": [{"ticker", "name", "signal_date", "entry_date", "exit_date", "entry_px", "exit_px", "ret", "pnl", "reason"}]
                                                               # 今年已結算（不含持有中），新到舊；ret＝exit_px/entry_px−1（未扣成本）、pnl 已扣成本
    }, ...
  ]
}
n_trades＝今年進場筆數（含持有中），與回測 yearly_N5.json 的 n 同定義（entry_date 在該年）。
ret_0050＝0050 含息 end 收盤 / 該年第一個交易日開盤 − 1（2026-11-29 改，同 ETF 頁「年初買一萬」；策略也是 1/1 空手、開盤才買）。
mdd＝nav / nav.cummax() − 1 的最小值。
reason 中文對照放 app，這裡存原碼（'ma20'、'stop'、'ma100'、'rank'、'max_hold'、'delist'）。
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from screener.swing_v2 import engine, features as F, live, strategies as S  # noqa: E402

OUT = ROOT / "data" / "derived" / "swing_v2.json"
MIN_WARMUP_DAYS = 250


def _num(x, nd=None):
    x = float(x)
    if not math.isfinite(x):
        return None
    return round(x, nd) if nd is not None else x


def _date(t) -> str:
    return pd.Timestamp(t).strftime("%Y-%m-%d")


def _idx_ret_open(idx: pd.DataFrame, year: int, end):
    """0050 含息：end 當天（或之前最近）收盤 / year 第一個交易日開盤 − 1；缺資料回 None。"""
    d = idx.set_index("date").sort_index()
    yr = d.loc[pd.Timestamp(f"{year}-01-01"):pd.Timestamp(end)]
    if yr.empty or not pd.notna(yr["open"].iloc[0]) or yr["open"].iloc[0] <= 0:
        return None
    return _num(yr["close"].iloc[-1] / yr["open"].iloc[0] - 1, 6)


def _mdd(nav: pd.Series):
    return _num((nav / nav.cummax() - 1).min(), 6) if len(nav) else None


def build(bundle_dir: Path | None = None, selfhost_dir: Path | None = None,
          universe_path: Path | None = None, etf_dir: Path | None = None) -> dict:
    """跑完三條策略，回傳上面格式的 payload（不寫檔）。None＝用 live 模組預設路徑。"""
    paths = {k: v for k, v in dict(bundle_dir=bundle_dir, selfhost_dir=selfhost_dir,
                                   universe_path=universe_path, etf_dir=etf_dir).items() if v is not None}
    px, info = live.load_prices_long(**paths)
    rev = live.load_revenue_live(**{k: v for k, v in paths.items() if k in ("bundle_dir", "universe_path")})
    idx = live.load_0050_live(**{k: v for k, v in paths.items() if k == "etf_dir"})
    nm = live.names(**{k: v for k, v in paths.items() if k == "universe_path"})
    panel = F.Panel(px)
    univ = F.build_universe(panel, rev)
    signals = S.build_signals(panel, univ, idx)

    asof = pd.Timestamp(info["asof"])
    year = asof.year
    cap = S.RUN_KW["capital"]
    idx_close = idx.set_index("date").close.sort_index()
    marks = panel.close.ffill()
    cal = panel.cal
    name = lambda t: nm.get(t, t)

    close_0050 = idx_close.loc[:asof].iloc[-1]
    ma_0050 = idx_close.rolling(S.RUN_KW["market_ma"]).mean().loc[:asof].iloc[-1]
    meta = {"asof": info["asof"],
            "built_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
            "data_from": info["data_from"], "adj_last": info["adj_last"], "raw_last": info["raw_last"],
            "etf_last": info["etf_last"], "shares_last": info["shares_last"],
            "raw_source": info["raw_source"],
            "capital": cap, "N": S.N,
            "filter": {"ma": S.RUN_KW["market_ma"], "close_0050": _num(close_0050, 2),
                       "ma_0050": _num(ma_0050, 2), "bear": bool(close_0050 < ma_0050)}}

    strategies = []
    for reg in S.REGISTRY:
        key = reg["key"]
        st = S.make_strategy(key, signals)
        r = engine.run(st, panel, univ, rev, None, idx, start=f"{year}-01-01", end=asof,
                       keep_open=True, **S.RUN_KW)
        nav = r.nav
        ytd = {"year": year, "ret": _num(nav.iloc[-1] / cap - 1, 6) if len(nav) else None,
               "ret_0050": _idx_ret_open(idx, year, asof),
               "mdd": _mdd(nav), "n_trades": len(r.trades) + len(r.open_positions),
               "nav": [[_date(d), int(round(v))] for d, v in nav.items()]}

        prev_year = None
        if int((cal < pd.Timestamp(f"{year - 1}-01-01")).sum()) >= MIN_WARMUP_DAYS:
            st2 = S.make_strategy(key, signals)
            rp = engine.run(st2, panel, univ, rev, None, idx, start=f"{year - 1}-01-01",
                            end=f"{year - 1}-12-31", keep_open=False, **S.RUN_KW)
            if len(rp.nav):
                prev_year = {"year": year - 1, "ret": _num(rp.nav.iloc[-1] / cap - 1, 6),
                             "ret_0050": _idx_ret_open(idx, year - 1, f"{year - 1}-12-31"),
                             "mdd": _mdd(rp.nav), "n_trades": len(rp.trades)}

        buys = [{"ticker": t, "name": name(t), "signal_date": _date(sd), "amount": int(round(a))}
                for t, a, sd in r.pending_buys]
        sells = [{"ticker": t, "name": name(t), "reason": why} for t, why in r.pending_sells.items()]
        buy_set = {b["ticker"] for b in buys}
        holdings = []
        for pos in r.open_positions:
            close = float(marks.at[asof, pos.ticker])
            watch = st.watch(pos, r.last_ctx) if r.last_ctx is not None else ""
            holdings.append({"ticker": pos.ticker, "name": name(pos.ticker), "entry_date": _date(pos.entry_date),
                             "entry_px": _num(pos.entry_px, 2), "close": _num(close, 2),
                             "ret": _num(close / pos.entry_px - 1, 6), "held_days": int(pos.held_days),
                             "amount": int(round(pos.amount)), "watch": watch,
                             "sell_next_open": r.pending_sells.get(pos.ticker)})
        trades = [{"ticker": t.ticker, "name": name(t.ticker), "signal_date": _date(t.signal_date),
                   "entry_date": _date(t.entry_date), "exit_date": _date(t.exit_date),
                   "entry_px": _num(t.entry_px, 2), "exit_px": _num(t.exit_px, 2),
                   "ret": _num(t.exit_px / t.entry_px - 1, 6), "pnl": int(round(t.pnl)), "reason": t.reason}
                  for t in sorted(r.trades, key=lambda t: (t.exit_date, t.entry_date), reverse=True)]
        strategies.append({
            "key": key, "label": reg["label"], "role": reg["role"], "scan_note": st.scan_note,
            "ytd": ytd, "prev_year": prev_year,
            "nav_now": int(round(nav.iloc[-1])) if len(nav) else int(cap), "cash": int(round(r.cash)),
            "holdings": holdings,
            "next_open": {"buy": buys, "sell": sells},
            "signals": [{"ticker": t, "name": name(t), "taken": t in buy_set} for t in r.last_rank[:30]],
            "trades": trades})
    return {"_meta": meta, "strategies": strategies}


def main(argv: list[str] | None = None) -> int:
    """解析參數 → build() → 寫 OUT；MissingInput → warning、不寫、return 0。"""
    ap = argparse.ArgumentParser(description="長波段 v2 產生器")
    ap.add_argument("--selfhost-dir", type=Path, default=None, help="raw_prices／shares 所在資料夾")
    args = ap.parse_args(argv)
    try:
        payload = build(selfhost_dir=args.selfhost_dir)
    except live.MissingInput as e:
        print(f"::warning::swing_v2 輸入缺少，保留舊 JSON：{e}")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(f"wrote {OUT}（asof {payload['_meta']['asof']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
