"""母體與指標（框架：Opus 2026-11-29；實作：Sonnet 照抄）。

**照抄** `D:/g/claude/strat_discuss_2026-11-28/swing/bt/features.py` 的下列名稱，邏輯不准改：
`FIN_INDUSTRY`、`FIN_INDUSTRIES`、`QUARTER_DEADLINE`（若原檔有）、`Panel`、`build_universe`、`universe_at`、`industry_at`、
`revenue_visible_month`、`fin_event_days`、`ma`、`ret`、`is_locked_up`、`is_locked_down`。
其他函式（high_ratio、foreign_ratio、roll_sum_strict、top_k）不抄。

唯一差異：`Panel.__init__` 多建一個 `volume` 寬表（長表要有 `volume` 欄；沒有就丟 KeyError，不要默默補 0）。
寬表欄位清單因此變成：open, high, low, close, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume；mcap 照舊＝raw_close×shares。
"""
from __future__ import annotations
import pandas as pd

FIN_INDUSTRY = '金融保險業'
FIN_INDUSTRIES = {'金融保險業', '金融業'}   # 月營收檔兩種寫法都有（階段 1 實查）；排除金融一律用這個集合


class Panel:
    """把 load_prices() 長表轉成寬表的容器。屬性（皆 DataFrame 寬表）：
    open, high, low, close（還原）, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume, mcap（raw_close×shares）
    cal：交易日 DatetimeIndex（以全部股票任一有成交的日子為準）
    """
    def __init__(self, px: pd.DataFrame):
        for name in ('open', 'high', 'low', 'close', 'raw_open', 'raw_high', 'raw_low',
                     'raw_close', 'ref', 'value', 'shares', 'volume'):
            setattr(self, name, px.pivot(index='date', columns='ticker', values=name).sort_index())
        self.cal = pd.DatetimeIndex(self.close.index)
        self.mcap = self.raw_close * self.shares


def build_universe(p: Panel, industry_of: pd.DataFrame) -> dict[pd.Timestamp, list[str]]:
    """每月最後一個交易日 → 該月底產生的母體（用於下個月）。
    條件：4 碼、非 91xx、上市櫃滿 60 個有成交日、mcap 前 500、20 日平均 value ≥ 3e7。
    industry_of 暫不用（產業排除在各策略做）。
    回傳 dict：key＝月底交易日；查詢某日 T 的母體用 universe_at()。
    """
    age = p.close.notna().cumsum()
    liquid = p.value.rolling(20, min_periods=20).mean()
    ordinary = p.close.columns.str.fullmatch(r'\d{4}') & ~p.close.columns.str.startswith(('0', '91'))
    ends = p.cal.to_series().groupby(p.cal.to_period('M')).last()
    result = {}
    for t in ends:
        cap = p.mcap.loc[t].where(ordinary & age.loc[t].ge(60)).dropna()
        top = cap.sort_values(ascending=False, kind='stable').head(500)
        result[t] = top.index[liquid.loc[t, top.index].ge(3e7)].tolist()
    return result


def universe_at(univ: dict[pd.Timestamp, list[str]], t: pd.Timestamp) -> list[str]:
    """T 日適用的母體＝最近一個 < T 的月底名單（月底當天的掃描用上個月底名單）。2015-01 用 2014-12-31（暖機資料算）。"""
    dates = [d for d in univ if d < t]
    return univ[max(dates)] if dates else []


def industry_at(rev: pd.DataFrame, t: pd.Timestamp) -> pd.Series:
    """T 日看得到的最新產業別（index=ticker）：取 month ≤ T 可見最新營收月的 industry。
    可見規則：月份 m 的營收在 (m+1) 月 10 日收盤後可見（10 日非交易日則順延到之後第一個交易日；這裡只比日期，10 日當天算可見）。"""
    d = rev[rev.month <= revenue_visible_month(t)]
    return d.sort_values('month').drop_duplicates('ticker', keep='last').set_index('ticker').industry


def revenue_visible_month(t: pd.Timestamp) -> pd.Period:
    """T 日看得到的最新營收月份：T.day ≥ 10 → T 的上個月；否則上上個月。"""
    return t.to_period('M') - (1 if t.day >= 10 else 2)


QUARTER_DEADLINE = {1: (5, 15), 2: (8, 14), 3: (11, 14), 4: (3, 31)}   # Q4 截止在隔年


def fin_event_days(cal: pd.DatetimeIndex) -> list[tuple[pd.Timestamp, pd.Period]]:
    """季報事件日：每季法定截止日之後第一個交易日（嚴格大於截止日），回傳 (事件日, 該季 Period)，依日期排序，只回 cal 範圍內者。"""
    events = []
    if len(cal) == 0:
        return events
    for year in range(cal.min().year - 1, cal.max().year + 1):
        for quarter, (month, day) in QUARTER_DEADLINE.items():
            deadline = pd.Timestamp(year=year + (quarter == 4), month=month, day=day)
            if deadline < cal.min():
                continue
            i = cal.searchsorted(deadline, side='right')
            if i < len(cal):
                events.append((cal[i], pd.Period(f'{year}Q{quarter}', freq='Q')))
    return sorted(events)


def ma(close: pd.DataFrame, n: int) -> pd.DataFrame:
    return close.rolling(n, min_periods=n).mean()


def ret(close: pd.DataFrame, n: int, skip: int = 0) -> pd.DataFrame:
    """close(t−skip)/close(t−n) − 1。"""
    return close.shift(skip) / close.shift(n) - 1


def is_locked_up(p: Panel) -> pd.DataFrame:
    """一字漲停（布林寬表）：raw_open==raw_high==raw_low 且 raw_open/ref−1 ≥ 限制−0.005（2015-06-01 前 0.07，之後 0.10）。"""
    threshold = pd.Series(0.095, index=p.cal).where(p.cal >= '2015-06-01', 0.065)
    flat = p.raw_open.eq(p.raw_high) & p.raw_open.eq(p.raw_low)
    return flat & (p.raw_open / p.ref - 1).ge(threshold - 1e-12, axis=0) & p.ref.gt(0)


def is_locked_down(p: Panel) -> pd.DataFrame:
    """一字跌停：raw_open==raw_high==raw_low 且 raw_open/ref−1 ≤ −(限制−0.005)。"""
    threshold = pd.Series(0.095, index=p.cal).where(p.cal >= '2015-06-01', 0.065)
    flat = p.raw_open.eq(p.raw_high) & p.raw_open.eq(p.raw_low)
    return flat & (p.raw_open / p.ref - 1).le(-threshold + 1e-12, axis=0) & p.ref.gt(0)
