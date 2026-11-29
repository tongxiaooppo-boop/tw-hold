"""前身接續：股份轉換成立的新公司（例：投控）沿用前身公司的歷史財報／月營收／股價。

【框架由 Opus 定（2026-11-29），實作者不得改介面、常數名、dataclass 欄位】函式本體由 Sonnet 實作。

為什麼：3718 中光電投控 2026-08 以 1 換 1 股份轉換承接 5371 中光電（兩者發行股數都是 390,981,110，
5371 最後一筆 8/21），自己只有 2026Q3 一季財報 → 估值卡「財報不足 4 季」、分類母體進不去。
使用者原則（11/19）：EPS 不分類型都要有值。

規則
- per_share 非空（季財報）：截止點＝new 中 per_share 任一欄為有限值的最早 key；new 在截止點之前的列
  （資產負債表／現金流量表帶來的空殼比較期）丟掉；new 的 per_share 全是 NaN → 視同 new 空（前身全部接上，new 列全丟）。
  per_share 空（月營收、收盤、per）→ 截止點＝new[key].min()，規則不變。
- 只接「截止點之前」的前身列（key < 截止點）；新代號內部缺季／缺月**不補**，
  新代號自己的重複 key 原樣保留（去重是下游既有邏輯的事）。新代號一筆都沒有 → 前身全部列都接上。
- 前身原代號的列**保留不刪**（前身自己的歷史查詢、回測照舊）。
- 每股欄位（PER_SHARE_COLS 指定的欄）除以 ratio（＝1 股前身換幾股新公司）；金額欄（營收、淨利、權益）不動。
  ratio=1 時數值完全不變。
- 代號可能帶後綴（"5371.TWO"）：比對用去後綴的代號；接上的列把代號的「代號部分」換成新代號、後綴沿用原列。
- 不在 SUCCESSORS 的代號、表裡沒有前身的列 → 原樣回傳（同一物件或等值複本皆可，不得丟例外）。

接入點（只改這些；其他讀取者不動，回報裡列出還有誰讀同一張表）
1. reference/loader.py `load_quarterly` 在 merge_statements 之後、加 disclosure_date 之前：
   `q = successors.apply_panel(q, "period_end", ("eps",))`
2. build_classification.py 讀月營收（REVENUE）之後：`apply_panel(monthly, "month", ())`
3. build_multiples.py 讀月營收、原始收盤（monthly_raw_close ∪ prices_raw_close 合併後）、per 之後各套一次：
   月營收 `("month", ())`、收盤 `("date", ("close",))`、per `("date", ())`（PER／PBR 是比值，與股數無關）
4. app/val_inputs.py `card_inputs`：財報先各自 `quarterly(income, balance, cashflow)` 合併成季面板，
   再 `splice(q_new, q_old, "period_end", PER_SHARE_COLS, s.ratio, code)`（與 load_quarterly 一樣是合併後才接，
   不逐表接）；revenue（"month", ()）、prices_raw_close（"date", ("close",)）、per（"date", ()）各自 splice。
   前身讀不到（OSError／KeyError／ValueError）→ 用原本的新代號資料，不丟例外。

已知限制（sol 審 R3／R6，2026-11-29 Opus 判低）
- 前身原列保留 → 長表裡新舊代號歷史重複。清單／排行母體看 universe（現行上市櫃），前身已下市不在，不會同時入選；
  回測若用歷史母體，新代號在 switch 前沒有成交價，也選不到。本模組不改母體、不看 switch。
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Successor:
    old: str        # 前身代號（不帶後綴）
    ratio: float    # 1 股前身換幾股新公司
    switch: str     # 新代號開始交易日（ISO），只供說明與檢查，不參與接續判斷
    note: str


#: 新代號 → 前身。新增時要附證據（發行股數或轉換公告），寫在 note。
SUCCESSORS: dict[str, Successor] = {
    "3718": Successor(old="5371", ratio=1.0, switch="2026-08-24",
                      note="中光電投控 股份轉換承接 5371 中光電，1:1（發行股數同為 390,981,110）"),
}

#: 季財報面板裡要除以 ratio 的每股欄位
PER_SHARE_COLS: tuple[str, ...] = ("eps",)


def _base(code) -> str:
    return str(code).split(".", 1)[0]


def predecessor(code: str) -> Successor | None:
    """去後綴後查 SUCCESSORS；沒有 → None。"""
    return SUCCESSORS.get(_base(code))


def _dt(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s)


def splice(new: pd.DataFrame, old: pd.DataFrame, key: str, per_share: tuple[str, ...],
           ratio: float, code: str) -> pd.DataFrame:
    """單一代號：old（前身全部列）中 key < new[key].min() 的列（new 空 → old 全部），
    per_share 欄 ÷ ratio、ticker 欄（有的話）換成 code（保留後綴），接在 new 前面；
    依 key 排序、index 重設。key 欄型別沿用輸入（Timestamp 或 "YYYY-MM" 字串都要能比大小：
    比較時一律 pd.to_datetime 轉，輸出保留原值）。new、old 欄位不同 → 取聯集，缺的填 NaN。"""
    if old is None or len(old) == 0:
        return new.reset_index(drop=True)
    cols = [c for c in per_share if c in new.columns]
    if len(new) and cols:
        valid = new[cols].apply(pd.to_numeric, errors="coerce").notna().any(axis=1)
        if valid.any():                      # 只丟截止點之前的空殼列；之後缺 EPS 的列照留
            cut = _dt(new.loc[valid, key]).min()
            new = new[_dt(new[key]) >= cut]
        else:
            new = new.iloc[0:0]
    if len(new):
        pick = old[_dt(old[key]) < _dt(new[key]).min()].copy()
    else:
        pick = old.copy()
    if len(pick) == 0:
        return new.reset_index(drop=True)
    if ratio != 1:
        for c in per_share:
            if c in pick.columns:
                pick[c] = pd.to_numeric(pick[c], errors="coerce") / ratio
    if "ticker" in pick.columns:
        base = _base(code)

        def swap(t):
            t = str(t)
            return base + (("." + t.split(".", 1)[1]) if "." in t else "")
        pick["ticker"] = pick["ticker"].map(swap)
    parts = [x for x in (pick, new) if len(x)]
    out = pd.concat(parts, ignore_index=True, sort=False)
    order = _dt(out[key]).sort_values(kind="stable").index
    return out.loc[order].reset_index(drop=True)


def apply_panel(df: pd.DataFrame, key: str, per_share: tuple[str, ...],
                ticker_col: str = "ticker") -> pd.DataFrame:
    """多代號長表：對 SUCCESSORS 每一組，取 df 中新代號、前身的列跑 splice，
    結果＝df 去掉新代號原列 ＋ splice 結果（前身原列保留）。依 (ticker, key) 排序、index 重設。"""
    if df is None or len(df) == 0 or ticker_col not in df.columns or key not in df.columns:
        return df
    out = df
    touched = False
    for new_code, s in SUCCESSORS.items():
        base = out[ticker_col].astype(str).str.split(".", n=1).str[0]
        old_rows = out[base == s.old]
        if old_rows.empty:
            continue
        is_new = base == new_code
        spliced = splice(out[is_new], old_rows, key, per_share, s.ratio, new_code)
        out = pd.concat([x for x in (out[~is_new], spliced) if len(x)], ignore_index=True, sort=False)
        touched = True
    if not touched:
        return df
    out = out.assign(_k=_dt(out[key]), _t=out[ticker_col].astype(str))
    out = out.sort_values(["_t", "_k"], kind="stable").drop(columns=["_k", "_t"])
    return out.reset_index(drop=True)
