"""台北時間（固定 UTC+8，不用 zoneinfo）。

照抄 tw-swing `src/twswing/data/snapshot.py` 的 TAIPEI／taipei_today／taipei_now，兩邊行為相同。

⚠️ 不可以用 `pd.Timestamp.now`、`date.today`、`datetime.now`——取的是執行機器的本地時區。
GitHub runner 是 UTC，台灣 00:00–07:59 執行時，算出來的「今天」會是昨天。
"""
from __future__ import annotations

import datetime as _dt
from datetime import datetime, timedelta, timezone

import pandas as pd

TAIPEI = timezone(timedelta(hours=8))


def taipei_today() -> pd.Timestamp:
    """今天（台北），午夜歸零。"""
    return pd.Timestamp(datetime.now(TAIPEI).date())


def taipei_now() -> pd.Timestamp:
    """現在（台北），帶時分秒但不帶時區資訊（naive），可直接和母表日期欄相減。"""
    return pd.Timestamp(datetime.now(TAIPEI).replace(tzinfo=None))


def taipei_date() -> _dt.date:
    """今天（台北）的 datetime.date。"""
    return taipei_today().date()
