"""K8：窗口外官方更正的定期重驗——週收集每班輪替重抓一段舊日子。

背景：日線近 14 天、法人／融資券近 3 天每次重抓；更早的日子「已有就跳過」，窗口外的官方更正會永遠留舊值。
做法：每班多重抓一段舊日子（輪替 14 天），一輪 26 週連續覆蓋 364 天。

已知限制（不處理）：週收集某週沒跑（整週休市／guard 沒放行），那週的 14 天要等下一輪才可能輪到
（每個日子一生約輪到 2 次，可接受）。
"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SKIP_RECENT = 15     # 近 15 天由各收集器的日常重抓負責，不在輪替內
SLOT_DAYS = 14       # 每班重驗 14 個日曆日
SLOTS = 26           # 每 26 週一輪


def _window_for_slot(today: date, k: int, slot_days: int, skip_recent: int) -> tuple[date, date]:
    end = today - timedelta(days=skip_recent + k * (slot_days + 7))
    return end - timedelta(days=slot_days - 1), end


def recheck_window(today: date, slots: int = SLOTS, slot_days: int = SLOT_DAYS,
                   skip_recent: int = SKIP_RECENT) -> tuple[date, date]:
    """k = (today.toordinal() // 7) % slots（連續週序號，不用 ISO 週次：跨年會跳號）；
    end = today - skip_recent - k*(slot_days+7)，start = end - (slot_days-1)。回傳 (start, end)，兩端含。
    為什麼每段退 slot_days+7：每過一週 today 往後 7 天，多退 7 天才會讓連續各週的窗口在**日曆上**首尾相接、不重疊；
    一輪 26 週連續覆蓋 364 天（k=0 時 15～28 天前、k=25 時 540～553 天前），下一輪從新的 today 重來。"""
    k = (today.toordinal() // 7) % slots
    return _window_for_slot(today, k, slot_days, skip_recent)


def count_changed(old: pd.DataFrame, new: pd.DataFrame, keys: list[str],
                  value_cols: list[str]) -> int:
    """new 裡與 old 同鍵、但 value_cols 任一欄值不同的列數（兩邊 NaN 視為相同；old 沒有的鍵不算）。"""
    if len(old) == 0 or len(new) == 0:
        return 0
    o = old[keys + value_cols].copy()
    n = new[keys + value_cols].copy()
    if "date" in keys:
        o["date"] = pd.to_datetime(o["date"])
        n["date"] = pd.to_datetime(n["date"])
    o = o.drop_duplicates(keys, keep="last")
    n = n.drop_duplicates(keys, keep="last")
    m = n.merge(o, on=keys, how="inner", suffixes=("_n", "_o"))
    if m.empty:
        return 0
    diff = pd.Series(False, index=m.index)
    for c in value_cols:
        a, b = m[c + "_n"], m[c + "_o"]
        diff |= ~((a == b) | (a.isna() & b.isna()))
    return int(diff.sum())


if __name__ == "__main__":   # 印 "START END"（台北今天），給 workflow 用
    from reference.tpe_time import taipei_date
    s, e = recheck_window(taipei_date())
    print(f"{s} {e}")
