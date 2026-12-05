"""股神認證：巴菲特式「好公司」10 年財報檢核（純函式，不做 IO）。2026-12-05 v1。

只看公司好不好；價格好不好另外看雷達合理價（使用者 2026-12-05 定：分兩段）。
不打分、不加總成分數——每條獨立打勾，全過才給認證。

做不到、刻意不做的：經營者誠信、能力圈、護城河的質性判斷；保留盈餘 1 元換 1 元市值測試（v1 不做）。

輸入（皆來自 bundle `fundamentals/`）：
- income：**單季**值；`equity_parent`＝歸母淨利（不是權益；缺值用 `net_income` 補），`eps`、`revenue`、`gross_profit`
- balance：季末值；`equity_parent`＝歸母權益（缺值用 `equity` 補）、`total_liabilities`、`total_assets`
- cashflow：**年初累計**值，取 12-31 那列＝全年；`ocf`、`capex`（負數＝支出）
"""
from __future__ import annotations

import math

import pandas as pd

YEARS = 10                # 看幾個完整年度
# 一般產業
ROE_AVG = 0.15            # ROE 10 年平均
ROE_MIN = 0.10            # ROE 每一年
GM_AVG = 0.30             # 毛利率 10 年平均（定價能力／護城河代理）
DEBT_MAX = 0.50           # 最新年底負債比
CAPEX_MAX = 0.50          # 10 年資本支出合計 ÷ 歸母淨利合計（賺的錢不用一直砸回設備）
# 金融業（銀行／保險／證券：結構性高槓桿、沒有毛利率與資本支出概念）
FIN_ROE_AVG = 0.10
FIN_ROE_MIN = 0.06

THRESHOLDS = dict(years=YEARS, roe_avg=ROE_AVG, roe_min=ROE_MIN, gm_avg=GM_AVG, debt_max=DEBT_MAX,
                  capex_max=CAPEX_MAX, fin_roe_avg=FIN_ROE_AVG, fin_roe_min=FIN_ROE_MIN)


def _year(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.year


def _is_dec(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.strftime("%m-%d") == "12-31"


def end_year(income: pd.DataFrame) -> int | None:
    """最新「完整年度」：有 12-31 季資料的股票過半的最後一年。全市場共用一個視窗。"""
    if income is None or income.empty:
        return None
    q4 = income[_is_dec(income["period_end"])]
    if q4.empty:
        return None
    n_all = income["ticker"].nunique()
    cnt = q4.assign(y=_year(q4["period_end"])).groupby("y")["ticker"].nunique()
    ok = cnt[cnt >= 0.5 * n_all]
    return int(ok.index.max()) if len(ok) else None


def annual_table(inc: pd.DataFrame, bal: pd.DataFrame, cf: pd.DataFrame, end: int) -> pd.DataFrame:
    """單一股票的年度表（end−YEARS+1 … end）。只收 4 季齊全的年度。

    欄：y, ni, eps, rev, gp, eq, eq0, debt_ratio, ocf, capex, roe, gm, fcf
    roe＝歸母淨利 ÷ 期初期末歸母權益平均；gm＝毛利 ÷ 營收（營收 ≤0 → NaN）；fcf＝ocf＋capex。
    """
    years = list(range(end - YEARS + 1, end + 1))
    # 同一季末重複列只留最後一筆，避免重複季冒充「4 季齊全」或 merge 膨脹
    inc = inc.drop_duplicates("period_end", keep="last")
    bal = bal.drop_duplicates("period_end", keep="last")
    cf = cf.drop_duplicates("period_end", keep="last")
    i = inc.assign(y=_year(inc["period_end"]))
    i = i[i["y"].isin(years)]
    if "net_income" in i.columns:   # 歸母淨利偶有缺值 → 用合併淨利補
        i = i.assign(equity_parent=i["equity_parent"].fillna(i["net_income"]))

    def s4(x):                       # 4 季都有值才加總；缺一季＝整年缺（pandas sum 會把 NaN 當 0）
        return x.sum(min_count=4)
    a = (i.groupby("y").agg(ni=("equity_parent", s4), eps=("eps", s4), rev=("revenue", s4),
                            gp=("gross_profit", s4), n=("eps", "size")).reset_index())
    a = a[a["n"] == 4].drop(columns="n")
    b = bal[_is_dec(bal["period_end"])].assign(y=lambda x: _year(x["period_end"]))
    # 歸母權益偶有缺值（如 2539 全缺）→ 用總權益代替（無少數股權時兩者相同）
    eqp = b["equity_parent"].fillna(b["equity"]) if "equity" in b.columns else b["equity_parent"]
    b = b.assign(equity_parent=eqp, debt_ratio=b["total_liabilities"] / b["total_assets"])[
        ["y", "equity_parent", "debt_ratio"]]
    a = a.merge(b.rename(columns={"equity_parent": "eq"}), on="y", how="left")
    a = a.merge(b[["y", "equity_parent"]].assign(y=lambda x: x["y"] + 1)
                .rename(columns={"equity_parent": "eq0"}), on="y", how="left")
    c = cf[_is_dec(cf["period_end"])].assign(y=lambda x: _year(x["period_end"]))[["y", "ocf", "capex"]]
    a = a.merge(c, on="y", how="left").sort_values("y").reset_index(drop=True)
    pos = (a["eq"] > 0) & (a["eq0"] > 0)          # 權益 ≤0 或缺 → ROE 算缺（避免 0 分母變 inf）
    a["roe"] = (a["ni"] / ((a["eq"] + a["eq0"]) / 2)).where(pos)
    a["gm"] = a["gp"] / a["rev"].where(a["rev"] > 0)
    a["fcf"] = a["ocf"] + a["capex"]
    return a


def _ok(v) -> bool:
    try:
        return v is not None and math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _pct(v) -> str:
    return f"{v * 100:.1f}%" if _ok(v) else "—"


def _row(group, item, gate, cur, ok):
    return {"組": group, "項目": item, "門檻": gate, "現值": cur, "ok": ok}


def checks(a: pd.DataFrame, fin: bool) -> list[dict]:
    """逐條檢核。`ok`：True／False／None（算不出來＝不過）。年度不足 YEARS 回 []（呼叫端顯示資料不足）。"""
    if a is None or len(a) < YEARS:
        return []
    roe = a["roe"]
    eps = a["eps"].tolist()
    rows: list[dict] = []
    ra, rm = (FIN_ROE_AVG, FIN_ROE_MIN) if fin else (ROE_AVG, ROE_MIN)
    roe_avg = roe.mean() if roe.notna().all() else None
    roe_min = roe.min() if roe.notna().all() else None
    rows.append(_row("賺錢能力", f"ROE {YEARS} 年平均", f"≥ {ra:.0%}", _pct(roe_avg),
                     None if roe_avg is None else bool(roe_avg >= ra)))
    worst_y = int(a.loc[roe.idxmin(), "y"]) if roe_min is not None else None
    rows.append(_row("賺錢能力", "ROE 每一年", f"每年 ≥ {rm:.0%}",
                     f"最低 {_pct(roe_min)}（{worst_y}）" if worst_y else "—",
                     None if roe_min is None else bool(roe_min >= rm)))
    eps_ok = all(_ok(e) for e in eps)
    loss = [int(y) for y, e in zip(a["y"], eps) if _ok(e) and e <= 0]
    if loss:      # 有確定的虧損年就不過，即使別年缺
        rows.append(_row("穩定成長", f"{YEARS} 年都沒虧損", "每年 EPS > 0",
                         f"虧損年 {','.join(map(str, loss))}", False))
    else:
        rows.append(_row("穩定成長", f"{YEARS} 年都沒虧損", "每年 EPS > 0",
                         "無虧損" if eps_ok else "—", True if eps_ok else None))
    if eps_ok:
        head, tail = sum(eps[:3]) / 3, sum(eps[-3:]) / 3
        rows.append(_row("穩定成長", "獲利有長大", "近 3 年平均 EPS > 最早 3 年平均",
                         f"{head:.2f} → {tail:.2f} 元", bool(tail > head)))
    else:
        rows.append(_row("穩定成長", "獲利有長大", "近 3 年平均 EPS > 最早 3 年平均", "—", None))
    if fin:
        return rows
    gm = a["gm"].mean() if a["gm"].notna().all() else None
    rows.append(_row("護城河", f"毛利率 {YEARS} 年平均", f"≥ {GM_AVG:.0%}", _pct(gm),
                     None if gm is None else bool(gm >= GM_AVG)))
    dr = a["debt_ratio"].iloc[-1]
    rows.append(_row("財務體質", "負債比（最新年底）", f"≤ {DEBT_MAX:.0%}", _pct(dr),
                     bool(dr <= DEBT_MAX) if _ok(dr) else None))
    fcf_ok = a["fcf"].notna().all()
    fcf = a["fcf"].sum() if fcf_ok else None
    rows.append(_row("現金", f"{YEARS} 年自由現金流合計", "> 0",
                     f"{fcf / 1e8:,.0f} 億" if fcf is not None else "—",
                     None if fcf is None else bool(fcf > 0)))
    ni_sum = a["ni"].sum()
    capin = (-a["capex"].sum()) / ni_sum if a["capex"].notna().all() and ni_sum > 0 else None
    rows.append(_row("現金", "資本支出 ÷ 淨利（10 年合計）", f"≤ {CAPEX_MAX:.0%}", _pct(capin),
                     None if capin is None else bool(capin <= CAPEX_MAX)))
    return rows


def verdict(rows: list[dict]) -> dict:
    """{"passed": 過幾條, "total": 共幾條, "certified": 全過才 True}。rows 空 → certified False、total 0。"""
    passed = sum(1 for r in rows if r["ok"] is True)
    return {"passed": passed, "total": len(rows), "certified": bool(rows) and passed == len(rows)}
