"""長波段 v2 對帳：A 同輸入（swing_v2 vs bt 原引擎）、B 線上輸入（live 載入 vs A）。

用法（repo 根目錄）：PYTHONIOENCODING=utf-8 python research/swing_v2_parity/parity.py
前置：research/swing_v2_parity/sh/ 內要有 raw_prices.parquet、shares.parquet（gh release download，見任務書）。
"""
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BT = Path("D:/g/claude/strat_discuss_2026-11-28/swing/bt")
SH = ROOT / "research" / "swing_v2_parity" / "sh"
YEARLY = BT.parent / "yearly" / "yearly_N5.json"

os.environ["BT_END"] = "2026-11-27"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(BT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import data  # noqa: E402  bt/data.py
import engine as bt_engine  # noqa: E402
import features as bt_F  # noqa: E402
import strategies as bt_S  # noqa: E402
import ext_strats as bt_X  # noqa: E402

from screener.swing_v2 import engine, features as F, live, strategies as S  # noqa: E402

KEYS = {"X2": "X2M60", "X3": "X3M60", "L1": "L1M60"}
YEARS = {2025: ("2025-01-01", "2025-12-31"), 2026: ("2026-01-01", "2026-11-27")}
TRADE_FIELDS = ("ticker", "signal_date", "entry_date", "exit_date", "entry_px", "exit_px", "amount", "reason")
fail = False


def die(msg):
    print("FAIL:", msg)
    sys.exit(1)


def tkey(t):
    return tuple(getattr(t, f) for f in TRADE_FIELDS)


def ret_of(res):
    return float(res.nav.iloc[-1] / 1_000_000 - 1)


def hold_over_120(res, cal):
    n = 0
    for t in res.trades:
        if cal.get_loc(t.exit_date) - cal.get_loc(t.entry_date) > 120:
            n += 1
    return n


# ---------------- A：同輸入 ----------------
print("== A 同輸入對帳 ==")
px = data.load_prices()
vol = pd.read_parquet(BT / "sh_1127" / "adj_prices.parquet", columns=["ticker", "date", "volume"])
px_long = px.merge(vol, on=["ticker", "date"], how="left")
panel = F.Panel(px_long)
panel_bt = bt_F.Panel(px)
rev = data.load_revenue()
idx = data.load_0050()
univ = F.build_universe(panel, rev)
univ_bt = bt_F.build_universe(panel_bt, rev)
if set(univ) != set(univ_bt) or any(univ[k] != univ_bt[k] for k in univ):
    die("母體 swing_v2 與 bt 不同")
signals = S.build_signals(panel, univ, idx)
bt_sigs = bt_X.build_signals(panel_bt, univ, idx)
yearly = json.loads(YEARLY.read_text(encoding="utf-8"))

res_a = {}
cover = []
print(f"{'策略':<4}{'年':<6}{'ret':>9}{'基準':>9}{'筆數':>6}{'基準n':>6}  nav差  交易")
for name in ("X2", "X3", "L1"):
    for yr, (a, b) in YEARS.items():
        st = S.make_strategy(name, signals)
        r = engine.run(st, panel, univ, rev, None, idx, start=a, end=b, keep_open=False, **S.RUN_KW)
        st_bt = bt_S.L1GrowthMomentum() if name == "L1" else bt_X.make(name, bt_sigs)
        rb = bt_engine.run(st_bt, panel_bt, univ, rev, None, idx, start=a, end=b, **S.RUN_KW)
        diff = float((r.nav - rb.nav).abs().max())
        if not (diff < 1e-6):
            bad = (r.nav - rb.nav).abs()
            first = bad[bad >= 1e-6].index[0]
            die(f"{name} {yr} nav 不同，第一個日期 {first.date()}：v2={r.nav[first]} bt={rb.nav[first]}")
        ta, tb = [tkey(t) for t in r.trades], [tkey(t) for t in rb.trades]
        if ta != tb:
            for k, (x, y) in enumerate(zip(ta, tb)):
                if x != y:
                    die(f"{name} {yr} 第 {k} 筆交易不同：v2={x} bt={y}")
            die(f"{name} {yr} 交易筆數不同：v2={len(ta)} bt={len(tb)}")
        base = yearly[KEYS[name]][str(yr)]
        n = sum(1 for t in r.trades if t.entry_date.year == yr)
        rr = ret_of(r)
        if abs(rr - base["ret"]) > 0.0005 or n != base["n"]:
            die(f"{name} {yr} 與 yearly_N5 不符：ret {rr:.4f} vs {base['ret']:.4f}，n {n} vs {base['n']}")
        rk = engine.run(S.make_strategy(name, signals), panel, univ, rev, None, idx, start=a, end=b,
                        keep_open=True, **S.RUN_KW)
        if float((rk.nav - r.nav).abs().max()) != 0.0:
            die(f"{name} {yr} keep_open True/False nav 不同")
        res_a[(name, yr)] = rk
        print(f"{name:<4}{yr:<6}{rr:>+9.2%}{base['ret']:>+9.2%}{n:>6}{base['n']:>6}  {diff:.1e}  {len(ta)} 筆相同")
        reasons = Counter(t.reason for t in r.trades)
        cover.append((name, yr, dict(reasons), r.skipped_buys, r.delist_exits, hold_over_120(r, panel.cal)))
print("A 六格全符")

print("\n== 情境覆蓋表（只印不擋）==")
print(f"{'策略':<4}{'年':<6}{'出場原因筆數':<48}{'skipped_buys':>13}{'delist':>8}{'L1續抱>120日':>14}")
for name, yr, reasons, sk, dl, ho in cover:
    print(f"{name:<4}{yr:<6}{str(reasons):<48}{sk:>13}{dl:>8}{ho:>14}")

# ---------------- B：線上輸入 ----------------
print("\n== B 線上輸入對帳 ==")
px_b, info = live.load_prices_long(selfhost_dir=SH)
print("info:", info)
panel_b = F.Panel(px_b)
rev_b = live.load_revenue_live()
idx_b = live.load_0050_live()
univ_b = F.build_universe(panel_b, rev_b)
signals_b = S.build_signals(panel_b, univ_b, idx_b)
asof = pd.Timestamp(info["asof"])
print(f"{'策略':<4}{'年':<6}{'A ret':>9}{'B ret':>9}{'差':>8}{'A筆':>5}{'B筆':>5}{'Jaccard':>9}")
b_fail = False
res_b = {}
for name in ("X2", "X3", "L1"):
    for yr, (a, b) in YEARS.items():
        end = min(pd.Timestamp(b), asof)
        rb = engine.run(S.make_strategy(name, signals_b), panel_b, univ_b, rev_b, None, idx_b,
                        start=a, end=end, keep_open=(yr == 2026), **S.RUN_KW)
        ra = engine.run(S.make_strategy(name, signals), panel, univ, rev, None, idx, start=a, end=end,
                        keep_open=False, **S.RUN_KW)
        res_b[(name, yr)] = rb
        sa = {(t.ticker, t.entry_date) for t in ra.trades}
        sb = {(t.ticker, t.entry_date) for t in rb.trades} | {(p.ticker, p.entry_date) for p in rb.open_positions}
        if yr == 2026:  # A 的 False 版 2026 trades 含 'end'，已涵蓋持股
            pass
        jac = len(sa & sb) / len(sa | sb) if (sa | sb) else 1.0
        da, db = ret_of(ra), ret_of(rb)
        ok = abs(da - db) <= 0.03 and jac >= 0.80
        print(f"{name:<4}{yr:<6}{da:>+9.2%}{db:>+9.2%}{db - da:>+8.2%}{len(sa):>5}{len(sb):>5}{jac:>9.2f}  {'OK' if ok else 'FAIL'}")
        if not ok:
            b_fail = True
            only_a = sorted(sa - sb)[:5]
            only_b = sorted(sb - sa)[:5]
            for lab, lst, pn in (("A有B沒有", only_a, panel), ("B有A沒有", only_b, panel_b)):
                for tk, ed in lst:
                    for lab2, p in (("A", panel), ("B", panel_b)):
                        try:
                            i = p.cal.get_loc(ed)
                            sd = p.cal[i - 1]
                            inu = tk in F.universe_at(univ if p is panel else univ_b, sd)
                            print(f"   {lab} {tk} {ed.date()} [{lab2}] signal_day={sd.date()} close={p.close.at[sd, tk]} "
                                  f"vol={p.volume.at[sd, tk]} mcap={p.mcap.at[sd, tk]} in_univ={inu}")
                        except Exception as e:  # noqa: BLE001
                            print(f"   {lab} {tk} {ed.date()} [{lab2}] 查無資料 ({e})")

print("\n2026 期末快照 A vs B：")
for name in ("X2", "X3", "L1"):
    ra, rb = res_a[(name, 2026)], res_b[(name, 2026)]
    snap = lambda r: (sorted(p.ticker for p in r.open_positions), sorted(t for t, _, _ in r.pending_buys),
                      sorted(r.pending_sells))
    sa_, sb_ = snap(ra), snap(rb)
    print(f"  {name}: {'相同' if sa_ == sb_ else '不同'}  A={sa_}  B={sb_}")
if b_fail:
    die("B 有格子超出容許範圍")
print("B 六格在容許範圍")
