"""自建上游資料健檢閘門：新版資料要「不比舊版差」才允許覆蓋 Release。

比對 `--base`（從 Release 下載的上一版）與 `--live`（這輪跑完的版本）：
1. 列數不得減少（容許 0.1% 浮動：去重）；最新日期不得倒退。
2. 最新一個資料日、每個市場的檔數 ≥ 該市場前 20 個資料日中位數的 90%
   （上游曾發生 .TWO 融資券整批缺／某日只有 57% 檔數；我們不重蹈，見 UPSTREAM_PRACTICES_AUDIT M4）。
3. 實價每日檔數絕對下限（上市 ≥ 900、上櫃 ≥ 700）。

4. 內容恆等式（最近 20 個資料日，逐市場）：法人「外資＋投信＋自營＝合計」不符比例／自營缺值比例 ≤ 5%、
   實價 OHLC 一致性（0 < low ≤ min(open, close) ≤ max(open, close) ≤ high）違反比例 ≤ 1%——欄位位置解析錯位或
   整欄空白時列數／檔數都正常，只有這層看得到（2026-08-27 上櫃自營整欄空白五週沒人發現）。
   融資恆等式（前日餘額＋買進−賣出−現償＝今日餘額）：逐日不符比例的**中位數** ≤ 5%，否則擋上傳（上市 2015–2026 全量驗證 99.4%+ 成立；
   官方會「隔日調帳」，個別日子有五成個股不連續，所以單日只警告、不用整窗平均）。

通過 → exit 0，並寫 `data/derived/selfhost_status.json`（各資料集最新日／列數／最新日檔數，給心跳與頁面用）。
失敗 → exit 1，workflow **不得上傳**（壞版本不能蓋掉好版本）。

    python scripts/selfhost_gate.py --base data/selfhost/_base --live data/selfhost
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reference import completeness as cp  # noqa: E402
DATASETS = {"raw_prices": "raw_prices.parquet", "inst": "inst.parquet", "margin": "margin.parquet",
            "corp_actions": "corp_actions.parquet",
            # shares（D04 逐日股本）2026-11-08 退出排程，不再進閘門（Release 種子保留當備用）
            # 累積型旁表（補不回）：一樣要「不得變少、最新日不得倒退」
            "notrade": "notrade.parquet", "refmark": "refmark.parquet", "stophalt": "stophalt.parquet"}
DAILY = {"raw_prices", "inst", "margin"}
ABS_MIN = {"raw_prices": {"TW": 900, "TWO": 700}}
RATIO_MIN = 0.90
SHRINK_TOL = 0.001
IDENT_DAYS = 20
IDENT_MAX = 0.05       # 法人恆等式不符／自營缺值 比例上限
OHLC_MAX = 0.01        # OHLC 違反比例上限
WINDOW_DAYS = 60       # 中間缺日檢查的視窗（live 最近 60 個有資料日）
MID_RATIO = 0.5        # 視窗內某天某市場家數 < 該市場視窗中位數 × 0.5 → 當成那天整批缺
LOST_WARN_MAX = 20     # 舊鍵遺失 ≤ 此數只警告，> 則擋


def _summary(df: pd.DataFrame, daily: bool) -> dict:
    out = {"rows": int(len(df))}
    if daily and len(df):
        d = pd.to_datetime(df["date"])
        out["last_date"] = str(d.max().date())
        last = df[d == d.max()]
        out["last_day_counts"] = {str(k): int(v) for k, v in last.groupby("market").size().items()}
    elif len(df):
        out["last_date"] = str(pd.to_datetime(df["date"]).max().date())
    return out


def check_dataset(name: str, live: pd.DataFrame, base: pd.DataFrame | None) -> list[str]:
    errs: list[str] = []
    daily = name in DAILY
    if base is not None and len(base):
        if len(live) < len(base) * (1 - SHRINK_TOL):
            errs.append(f"{name}：列數 {len(live)} < 舊版 {len(base)}（資料變少）")
        if pd.to_datetime(live["date"]).max() < pd.to_datetime(base["date"]).max():
            errs.append(f"{name}：最新日倒退 {pd.to_datetime(live['date']).max().date()} < {pd.to_datetime(base['date']).max().date()}")
    if daily and len(live):
        d = pd.to_datetime(live["date"])
        cnt = live.assign(_d=d).groupby(["market", "_d"]).size().unstack(0)
        last = cnt.index.max()
        for m in cnt.columns:
            hist = cnt[m].dropna()
            hist = hist[hist.index < last].tail(20)
            if pd.isna(cnt.loc[last, m]):
                continue                       # 該市場最新日沒有資料：由「最新日」比對處理，不在此誤報
            if len(hist) >= 5 and cnt.loc[last, m] < RATIO_MIN * hist.median():
                errs.append(f"{name}/{m}：{last.date()} 只有 {int(cnt.loc[last, m])} 檔，"
                            f"低於前 20 日中位數 {int(hist.median())} 的 {int(RATIO_MIN * 100)}%")
            floor = ABS_MIN.get(name, {}).get(m)
            if floor and cnt.loc[last, m] < floor:
                errs.append(f"{name}/{m}：{last.date()} 只有 {int(cnt.loc[last, m])} 檔，低於絕對下限 {floor}")
    return errs


def sec_class(ticker: str) -> str:
    """代號（去掉 .TW／.TWO 後綴）以 "00" 開頭 → "ETF"，否則 "股票"。"""
    t = str(ticker)
    for suf in (".TWO", ".TW"):
        if t.endswith(suf):
            t = t[: -len(suf)]
            break
    return "ETF" if t.startswith("00") else "股票"


def _group_counts(df: pd.DataFrame) -> dict[str, int]:
    """依「市場／種類」分格的不重複 ticker 數。"""
    if not len(df):
        return {}
    x = df[["market", "ticker"]].drop_duplicates()
    key = x["market"].astype(str) + "／" + x["ticker"].map(sec_class)
    return {str(k): int(v) for k, v in key.value_counts().items()}


def continuity_findings(name: str, live: pd.DataFrame, base: pd.DataFrame | None) -> list[cp.Finding]:
    """T-009／T-013／T-099：整類漏接、中間缺日、舊資料遺失。live 缺 ticker／market 欄的項目會跳過。"""
    out: list[cp.Finding] = []
    if live is None or not len(live) or "date" not in live.columns:
        return out
    has_m, has_t = "market" in live.columns, "ticker" in live.columns
    ld = pd.to_datetime(live["date"]).dt.normalize()
    lv = live.assign(_d=ld)
    if base is not None and len(base) and has_m:
        bd = pd.to_datetime(base["date"]).dt.normalize()
        b_last = bd.max()
        l_last = ld.max()
        b_top = base[bd == b_last]
        l_top = lv[lv["_d"] == l_last]
        miss_m = sorted(set(b_top["market"].astype(str)) - set(l_top["market"].astype(str)))
        for m in miss_m:
            out += cp.failed(name, f"最新日 {l_last.date()} 缺市場 {m}", level="block")
        if has_t and "ticker" in base.columns:
            out += cp.groups_vs_prev(name, _group_counts(l_top), _group_counts(b_top),
                                     ratio=0.9, min_prev=5, level="block")
    if has_m:
        days = sorted(ld.unique())[-WINDOW_DAYS:]
        win = lv[lv["_d"].isin(days)]
        for m, g in win.groupby(win["market"].astype(str)):
            cnt = g.groupby("_d").size()
            out += cp.date_gaps(f"{name}/{m}", cnt.index, days, level="block")
            med = float(cnt.median())
            low = cnt[cnt < med * MID_RATIO]
            if len(low):
                items = "、".join(f"{d:%Y-%m-%d} 只有 {int(n)} 檔" for d, n in low.head(5).items())
                more = "…等" if len(low) > 5 else ""
                out += cp.failed(f"{name}/{m}", f"{items}{more}（視窗中位數 {int(med)}）", level="block")
    if base is not None and len(base) and has_t and "ticker" in base.columns:
        bk = pd.DataFrame({"ticker": base["ticker"].astype(str),
                           "dt": pd.to_datetime(base["date"]).dt.normalize()}).drop_duplicates()
        lk = pd.DataFrame({"ticker": live["ticker"].astype(str), "dt": ld}).drop_duplicates()
        gone = bk.merge(lk, on=["ticker", "dt"], how="left", indicator=True)
        gone = gone[gone["_merge"] == "left_only"]
        k = len(gone)
        if k:
            eg = "、".join(f"{r.ticker}/{r.dt:%Y-%m-%d}" for r in gone.head(3).itertuples())
            out += cp.failed(name, f"上一版有、這版不見的 {k} 筆（例 {eg}）",
                             level="warn" if k <= LOST_WARN_MAX else "block")
    return out


def _recent(df: pd.DataFrame) -> pd.DataFrame:
    d = pd.to_datetime(df["date"])
    cut = sorted(d.unique())[-IDENT_DAYS:][0]
    return df[d >= cut]


def content_checks(name: str, live: pd.DataFrame) -> tuple[list[str], list[str]]:
    """內容恆等式。回傳 (errors, warnings)；空表或缺欄＝略過（缺欄由別處處理）。"""
    errs: list[str] = []
    warns: list[str] = []
    if live is None or not len(live) or "market" not in live.columns:
        return errs, warns
    r = _recent(live)
    for m, g in r.groupby("market"):
        if name == "inst" and {"foreign_net", "trust_net", "dealer_net", "total_net"} <= set(g.columns):
            g = g[pd.to_numeric(g["total_net"], errors="coerce").notna()]
            if not len(g):
                continue
            dl = pd.to_numeric(g["dealer_net"], errors="coerce")
            miss = float(dl.isna().mean())
            s = (pd.to_numeric(g["foreign_net"], errors="coerce").fillna(0)
                 + pd.to_numeric(g["trust_net"], errors="coerce").fillna(0) + dl.fillna(0))
            ok = ~dl.isna()
            bad = float(((s - pd.to_numeric(g["total_net"], errors="coerce")).abs() > 1)[ok].mean()) if ok.any() else 0.0
            if miss > IDENT_MAX:
                errs.append(f"inst/{m}：近 {IDENT_DAYS} 日自營缺值 {miss:.1%} > {IDENT_MAX:.0%}（欄位整欄空白／錯位？）")
            if bad > IDENT_MAX:
                errs.append(f"inst/{m}：近 {IDENT_DAYS} 日 外資＋投信＋自營≠合計 {bad:.1%} > {IDENT_MAX:.0%}（欄位錯位？）")
        elif name == "raw_prices" and {"open", "high", "low", "close"} <= set(g.columns):
            o, h, l, c = (pd.to_numeric(g[k], errors="coerce") for k in ("open", "high", "low", "close"))
            valid = o.notna() & h.notna() & l.notna() & c.notna()
            if not valid.any():
                continue
            lo, hi = pd.concat([o, c], axis=1).min(axis=1), pd.concat([o, c], axis=1).max(axis=1)
            viol = ((l <= 0) | (l > lo + 1e-9) | (h < hi - 1e-9))[valid]
            if float(viol.mean()) > OHLC_MAX:
                errs.append(f"raw_prices/{m}：近 {IDENT_DAYS} 日 OHLC 不一致 {viol.mean():.1%} > {OHLC_MAX:.0%}")
        elif name == "margin" and {"margin_balance", "margin_buy", "margin_sell", "margin_redeem", "ticker"} <= set(g.columns):
            g = g.sort_values(["ticker", "date"]).copy()
            for k in ("margin_balance", "margin_buy", "margin_sell", "margin_redeem"):
                g[k] = pd.to_numeric(g[k], errors="coerce")
            g["_prev"] = g.groupby("ticker")["margin_balance"].shift()
            x = g.dropna(subset=["_prev", "margin_balance", "margin_buy", "margin_sell", "margin_redeem"])
            if len(x):
                # 官方「隔日調帳」：個別日子（長假後、調帳高峰）會有五成個股「前日餘額≠昨日今日餘額」（實測 2019-02-11、2026-04-09），
                # 所以不用整窗平均，改看「逐日不符比例的中位數」——欄位錯位幾乎每天都壞，單日調帳不會
                badrow = ((x["_prev"] + x["margin_buy"] - x["margin_sell"] - x["margin_redeem"]
                           - x["margin_balance"]).abs() > 1)
                per_day = badrow.groupby(x["date"]).mean()
                med = float(per_day.median())
                if med > IDENT_MAX:
                    errs.append(f"margin/{m}：近 {IDENT_DAYS} 日融資餘額恆等式逐日不符比例中位數 {med:.1%} > {IDENT_MAX:.0%}（欄位錯位？）")
                elif float(per_day.max()) > 0.3:
                    warns.append(f"margin/{m}：{per_day.idxmax():%Y-%m-%d} 融資餘額恆等式不符 {per_day.max():.0%}（可能是官方隔日調帳，單日不擋）")
    return errs, warns


# ── D15／D16 公司行為事件值域與更正閘門（2026-11-30 框架 Opus；實作見 collab/to-sonnet-gate.md）──
# 列數不減／日期不倒退（check_dataset）擋不到「同列數、值錯了」：因子一錯，還原價整段歷史跟著錯。
CA_KEY = ["ticker", "date", "type", "source"]
CA_REQUIRED = ["ticker", "date", "type", "factor", "source"]
CA_VALID_TYPES = {"ex_div", "ex_rights", "ex_both", "cap_reduction", "par_change", "split", "reverse_split"}
CA_FACTOR_RANGE = (0.01, 50.0)   # 開區間外＝擋；實作前用真資料量過，量到合法事件落在外面就停下回報
CA_FORMULA_TOL = 1e-6            # factor 與 ref_price/prev_close 的相對誤差上限（兩者都有值時）
CA_CHANGED_MAX = 20              # 單輪「同鍵 factor 改值」超過此數＝整批疑似壞掉，擋
CA_LOST_MAX = 5                  # 單輪舊鍵消失（source != fm_reduction）超過此數，擋


def corp_actions_checks(live: pd.DataFrame, base: pd.DataFrame | None) -> tuple[list[str], list[str]]:
    """公司行為事件（corp_actions）值域與更正檢查。回傳 (errors, warnings)。

    「新列」＝ live 有、base 沒有的鍵（CA_KEY）；「改值列」＝同鍵但 factor 差 > 1e-9，或一邊有限一邊非有限。
    只有新列與改值列會被擋；base 就已存在且沒變的壞列只警告（歷史問題不擋每天的上傳）。
    base 為 None／空 → live 全部當新列。

    errors：
      E1 缺 CA_REQUIRED 任一欄 → 一條錯誤後直接回傳（不做後續檢查）
      E2 新列或改值列有任一：ticker 不是四碼數字、date 為 NaT、type 不在 CA_VALID_TYPES
         （`ex_other:` 開頭不擋、改列 warning）、factor 非有限數或不在 CA_FACTOR_RANGE 開區間內、
         prev_close 或 ref_price 有值但 ≤ 0。訊息含違反列數與前 3 筆 ticker/date/type。
      E3 新列或改值列 prev_close、ref_price 都有值時 |factor − ref/prev| / (ref/prev) > CA_FORMULA_TOL
      E4 改值列數 > CA_CHANGED_MAX
      E5 base 有、live 沒有的鍵（只算 source != "fm_reduction"）數 > CA_LOST_MAX
      E6 live 內同鍵重複
    warnings：
      W1 改值列 1..CA_CHANGED_MAX（列前 5 筆：ticker date type 舊→新）
      W2 消失鍵 1..CA_LOST_MAX（source != fm_reduction）
      W3 base 就存在、未改值、但違反 E2/E3 規則的列數（>0 才出）
      W4 `ex_other:` 類型的新列數（>0 才出）
    """
    errs: list[str] = []
    warns: list[str] = []
    missing = [c for c in CA_REQUIRED if c not in live.columns]
    if missing:
        return [f"corp_actions：缺欄 {'、'.join(missing)}"], warns
    cols = CA_REQUIRED + [c for c in ("prev_close", "ref_price") if c in live.columns]

    def _norm(df: pd.DataFrame) -> pd.DataFrame:
        x = pd.DataFrame(index=df.index)
        x["ticker"] = df["ticker"].astype(str)
        x["date"] = pd.to_datetime(df["date"], errors="coerce")
        x["type"] = df["type"].astype(str)
        x["source"] = df["source"].astype(str)
        x["factor"] = pd.to_numeric(df["factor"], errors="coerce")
        for c in ("prev_close", "ref_price"):
            x[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else np.nan
        return x

    lv = _norm(live[cols])
    if base is None or not len(base) or any(c not in base.columns for c in CA_REQUIRED):
        bv = lv.iloc[0:0]
    else:
        bv = _norm(base[[c for c in cols if c in base.columns]])

    dup = lv.duplicated(CA_KEY, keep=False)
    if dup.any():
        d = lv[dup].drop_duplicates(CA_KEY)
        errs.append(f"E6 corp_actions：live 內同鍵重複 {int(dup.sum())} 列（{len(d)} 組）；前 3 筆 {_ca_head(d)}")

    lu = lv.drop_duplicates(CA_KEY, keep="last").set_index(CA_KEY)
    bu = bv.drop_duplicates(CA_KEY, keep="last").set_index(CA_KEY)
    is_new = ~lu.index.isin(bu.index)
    common = lu.index[~is_new]
    lf = lu.loc[common, "factor"]
    bf = bu.loc[common, "factor"]
    lfin, bfin = np.isfinite(lf.to_numpy(float)), np.isfinite(bf.to_numpy(float))
    diff = np.zeros(len(common), dtype=bool)
    both = lfin & bfin
    diff[both] = np.abs(lf.to_numpy(float)[both] - bf.to_numpy(float)[both]) > 1e-9
    diff |= lfin != bfin
    changed_idx = common[diff]
    changed = pd.Series(False, index=lu.index)
    changed.loc[changed_idx] = True
    newrow = pd.Series(is_new, index=lu.index)

    def _viol(x: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
        f = x["factor"]
        fin = np.isfinite(f.astype(float))
        lo, hi = CA_FACTOR_RANGE
        ex_other = x["type"].str.startswith("ex_other:")
        e2 = (~x["ticker"].str.fullmatch(r"\d{4}") | x["date"].isna()
              | (~x["type"].isin(CA_VALID_TYPES) & ~ex_other)
              | ~fin | (fin & ~((f > lo) & (f < hi)))
              | (x["prev_close"].notna() & (x["prev_close"] <= 0))
              | (x["ref_price"].notna() & (x["ref_price"] <= 0)))
        pc, rp = x["prev_close"], x["ref_price"]
        ok = pc.notna() & rp.notna() & (pc > 0) & (rp > 0) & fin
        exp = (rp / pc).where(ok)
        e3 = ok & ((f - exp).abs() / exp > CA_FORMULA_TOL)
        return e2.fillna(True), e3.fillna(False)

    e2, e3 = _viol(lu.reset_index()) if len(lu) else (pd.Series(dtype=bool), pd.Series(dtype=bool))
    e2.index = e3.index = lu.index
    touched = newrow | changed
    for code, m, what in (("E2", e2 & touched, "值域違規（ticker 非四碼／日期無效／type 不明／factor 超出範圍或非有限／價格≤0）"),
                          ("E3", e3 & touched, "factor 與 ref_price/prev_close 不符")):
        if m.any():
            errs.append(f"{code} corp_actions：新列或改值列 {int(m.sum())} 列{what}；前 3 筆 {_ca_head(lu[m].reset_index())}")
    nchg = int(changed.sum())
    if nchg > CA_CHANGED_MAX:
        errs.append(f"E4 corp_actions：同鍵 factor 改值 {nchg} 列 > {CA_CHANGED_MAX}（整批疑似壞掉）")
    elif nchg:
        items = [f"{k[0]} {pd.Timestamp(k[1]).date() if pd.notna(k[1]) else 'NaT'} {k[2]} {bu.at[k, 'factor']:.6g}→{lu.at[k, 'factor']:.6g}"
                 for k in changed_idx[:5]]
        warns.append(f"W1 corp_actions：同鍵 factor 改值 {nchg} 列（{'；'.join(items)}）")
    lost = bu.index[~bu.index.isin(lu.index)]
    lost = lost[[k[3] != "fm_reduction" for k in lost]] if len(lost) else lost
    if len(lost) > CA_LOST_MAX:
        errs.append(f"E5 corp_actions：舊鍵消失 {len(lost)} 個 > {CA_LOST_MAX}（source≠fm_reduction）；前 3 筆 {'；'.join(' '.join(str(v.date() if isinstance(v, pd.Timestamp) else v) for v in k) for k in lost[:3])}")
    elif len(lost):
        warns.append(f"W2 corp_actions：舊鍵消失 {len(lost)} 個（source≠fm_reduction）")
    old_bad = int(((e2 | e3) & ~touched).sum())
    if old_bad:
        warns.append(f"W3 corp_actions：base 既有且未改值的違規列 {old_bad} 列（歷史問題，不擋）")
    w4 = int((newrow & lu.reset_index()["type"].str.startswith("ex_other:").set_axis(lu.index)).sum())
    if w4:
        warns.append(f"W4 corp_actions：ex_other: 類型新列 {w4} 列")
    return errs, warns


def _ca_head(d: pd.DataFrame) -> str:
    return "；".join(f"{r.ticker}/{r.date.date() if pd.notna(r.date) else 'NaT'}/{r.type}" for r in d.head(3).itertuples())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--live", required=True)
    ap.add_argument("--assets", help="Release 上實際有的檔名清單（一行一個）。清單有、但 --base 缺檔＝下載失敗，一律擋（不可當成「尚無舊版」）")
    ap.add_argument("--status", default=str(ROOT / "data" / "derived" / "selfhost_status.json"))
    a = ap.parse_args(argv)
    base_dir, live_dir = Path(a.base), Path(a.live)
    errs: list[str] = []
    warns: list[str] = []
    # 不放時間戳：資料沒變時狀態檔內容也不變，workflow 就不會每天為此 commit（噪音）
    status = {"datasets": {}}
    if a.assets and Path(a.assets).exists():
        listed = {x.strip() for x in Path(a.assets).read_text(encoding="utf-8").splitlines() if x.strip()}
        for fn in DATASETS.values():
            if fn in listed and not (base_dir / fn).exists():
                errs.append(f"{fn}：Release 上有、但舊版基準缺檔（下載失敗？）——不可當成『尚無舊版』放行")
    for name, fn in DATASETS.items():
        lp = live_dir / fn
        if not lp.exists():
            if (base_dir / fn).exists():
                errs.append(f"{name}：這輪缺檔（舊版有）")
            continue
        live = pd.read_parquet(lp)
        bp = base_dir / fn
        base = pd.read_parquet(bp) if bp.exists() else None
        errs += check_dataset(name, live, base)
        if name in DAILY:
            for f in cp.guarded(name, lambda: continuity_findings(name, live, base), level="block"):
                (errs if f.level == "block" else warns).append(f"{name}：{f.detail}")
        ce, cw = content_checks(name, live)
        errs += ce
        warns += cw
        if name == "corp_actions":
            ce, cw = corp_actions_checks(live, base)
            errs += ce
            warns += cw
        status["datasets"][name] = _summary(live, name in DAILY)
    status["gate_ok"] = not errs
    status["errors"] = errs
    status["warnings"] = warns
    Path(a.status).parent.mkdir(parents=True, exist_ok=True)
    Path(a.status).write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    for w in warns:
        print(f"::warning::{w}")
    for e in errs:
        print(f"::error::{e}")
    print("閘門", "通過" if not errs else f"未通過（{len(errs)} 項）", json.dumps(status["datasets"], ensure_ascii=False))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
