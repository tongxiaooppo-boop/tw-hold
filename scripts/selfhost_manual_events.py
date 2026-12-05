"""手動事件入口：官方事件表漏列的公司行為，寫在 reference/manual_corp_actions.csv，併進事件表。"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
MANUAL = REPO / "reference" / "manual_corp_actions.csv"
COLS = ["ticker", "market", "date", "type", "prev_close", "ref_price", "factor", "evidence"]


def load_manual(path: Path = MANUAL) -> pd.DataFrame:
    if not Path(path).exists():
        df = pd.DataFrame(columns=COLS)
        df["source"] = pd.Series(dtype=object)
        return df
    df = pd.read_csv(path, dtype={"ticker": str}, encoding="utf-8")
    df["date"] = pd.to_datetime(df["date"])
    df["source"] = "manual"
    return df


def merge_manual(ev: pd.DataFrame, manual: pd.DataFrame) -> pd.DataFrame:
    """把 manual 併進 ev；官方已有同 ticker＋date＋同類別 → 丟掉 manual 那列。"""
    if manual is None or manual.empty:
        return ev
    from selfhost_adjust import CLASS  # 延遲匯入，避免循環
    ev_keys = set(zip(ev["ticker"].astype(str), pd.to_datetime(ev["date"]),
                      ev["type"].map(CLASS)))
    keep = []
    for r in manual.itertuples(index=False):
        k = (str(r.ticker), pd.Timestamp(r.date), CLASS.get(r.type))
        if k in ev_keys:
            print(f"官方已補上，手動事件可刪：{r.ticker} {pd.Timestamp(r.date).date()} {r.type}")
        else:
            keep.append(True)
            continue
        keep.append(False)
    m = manual[keep]
    if m.empty:
        return ev
    return pd.concat([ev, m.reindex(columns=list(ev.columns.union(m.columns, sort=False)))],
                     ignore_index=True)
