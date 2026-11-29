"""三條策略（框架：Opus 2026-11-29；實作：Sonnet 照抄）。

## 照抄來源（邏輯、門檻數字一個都不准改）
- `D:/g/claude/backtest/three-condition/backtest.py`：`ema`、`rmax`、`rmean`、`prev`、`sig_donchian`（＝三條件 S2）、`sig_rs_trend`（＝三條件 S3）。
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/ext_strats.py`：`build_signals`、`ExtStrategy`、`make`。差異：
  - `build_signals(panel, univ, idx0050, keys=('X2','X3'))`：不讀檔、不快取；volume 用 `panel.volume`；`SIGNALS` 只留 X2、X3。
    其餘（只算曾進母體的股票、逐檔用「有成交的日子」序列、below3＝連 3 日收盤 < 20MA）照抄。
  - `make(name, signals)`：signals 必給（build_signals 的回傳）。
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/strategies.py`：`_wide`、`_return`、`_Base`、`L1GrowthMomentum`。
  `import features as F` 改 `from . import features as F`；`from engine import ...` 改 `from .engine import ...`。

## 新增（Opus 定）
每個策略 class 加 `watch(self, pos, ctx) -> str`：持股的出場距離，一行白話，給 app 顯示。
- ExtStrategy：今天收盤是否 < 20MA、連續第幾天（0～3）。格式：`"站上 20 日線"`／`"跌破 20 日線第 2 天（第 3 天收盤後隔天開盤賣）"`。
  連續天數用**該股有成交的日子**序列計算（跟 below3 同一套：build_signals 裡逐檔的 `b = cc < ma`），
  做法：build_signals 多回傳一個 `streak` 寬表（該股截至當日連續收盤 < 20MA 的成交日數，沒成交的日子 NaN），
  回傳型別改成 `(sig, below3, streak)`；ExtStrategy.prepare 一併存進 ctx.data。不准改 below3 定義。
- L1GrowthMomentum：`"移動停損 {high_close×0.75:.2f}（最高收盤 {high_close:.2f} 回落 25%）；100 日線 {exit_ma:.2f}"`。價格是還原價，文字照寫「還原價」不必。
每個策略 class 加類別屬性 `scan_note: str`：Ext＝"每天收盤掃"；L1＝"每月 10 日（遇假日順延）收盤掃"。

## 註冊表（build_swing_v2.py 依序產出、app 依序顯示）
REGISTRY 每列：key（同回測代號）、label（同報告）、role（'main'｜'ref'）、make（無參數 → 策略實例；Ext 需先 build_signals，由 build 端傳入）。
"""
from __future__ import annotations
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd

from . import features as F
from .engine import Strategy, Position, Ctx  # noqa: F401

# ---- 三條件訊號（照抄 backtest/three-condition/backtest.py）----
def ema(a, n): return pd.Series(a).ewm(span=n, adjust=False).mean().values
def rmax(a, n, shift=1): return pd.Series(a).shift(shift).rolling(n).max().values
def rmean(a, n, shift=0): return pd.Series(a).shift(shift).rolling(n).mean().values
def prev(a, k=1):
    out = np.full(len(a), np.nan)
    if len(a) > k: out[k:] = a[:-k]
    return out


def sig_donchian(o, h, l, c, v, ref):
    """網路版（Donchian 海龜式）：收盤創20日新高 + 量>=20日均量1.5倍 + ADX(14)>25 且 +DI>-DI"""
    pc = prev(c)
    tr = np.nanmax(np.vstack([h - l, abs(h - pc), abs(l - pc)]), axis=0)
    up_m = np.r_[0, h[1:] - h[:-1]]; dn_m = np.r_[0, l[:-1] - l[1:]]
    pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0)
    mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
    wl = lambda a: pd.Series(a).ewm(alpha=1 / 14, adjust=False).mean().values
    atr = wl(tr); pdi = 100 * wl(pdm) / atr; mdi = 100 * wl(mdm) / atr
    adx = wl(100 * abs(pdi - mdi) / (pdi + mdi + 1e-9))
    return (c > rmax(h, 20)) & (v >= 1.5 * rmean(v, 20, 1)) & (adx > 25) & (pdi > mdi)


def sig_rs_trend(o, h, l, c, v, ref):
    """通用版（取自我們的選股原則，僅用公開指標）：相對強度勝0050 + 均線多頭 + 10日新高帶量"""
    ma20 = rmean(c, 20); ma60 = rmean(c, 60)
    r120 = c / prev(c, 120) - 1; b120 = ref / prev(ref, 120) - 1
    return ((r120 > b120) & (ma20 > ma60) & (ma60 > prev(ma60, 5)) & (c > ma20)
            & (c > rmax(c, 10)) & (v > rmean(v, 20, 1)))


SIGNALS = {'X2': sig_donchian, 'X3': sig_rs_trend}


def build_signals(panel, univ, idx0050, keys=('X2', 'X3')):
    """回傳 (sig{name: 寬表 bool 訊號}, below3 寬表, streak 寬表)。只算曾進母體的股票。不讀檔、不快取。"""
    vol = panel.volume
    ref_all = idx0050.set_index('date').close.sort_index()
    tickers = sorted({t for v in univ.values() for t in v})
    sigs = {k: SIGNALS[k] for k in keys}
    sig = {k: pd.DataFrame(False, index=panel.cal, columns=tickers) for k in sigs}
    below3 = pd.DataFrame(False, index=panel.cal, columns=tickers)
    streak = pd.DataFrame(np.nan, index=panel.cal, columns=tickers)
    for t in tickers:
        c = panel.close[t]
        idx = c.index[c.notna()]
        if len(idx) < 30:
            continue
        o, h, l, cc = (getattr(panel, f)[t].reindex(idx).to_numpy(float) for f in ('open', 'high', 'low', 'close'))
        v = vol[t].reindex(idx).to_numpy(float)
        ref = ref_all.reindex(idx).ffill().to_numpy(float)
        with np.errstate(all='ignore'):
            for k, fn in sigs.items():
                s = np.nan_to_num(fn(o, h, l, cc, v, ref), nan=False).astype(bool)
                sig[k].loc[idx, t] = s
            ma = pd.Series(cc).rolling(20).mean().to_numpy()
            b = cc < ma
            b3 = b & np.r_[False, b[:-1]] & np.r_[False, False, b[:-2]]
            below3.loc[idx, t] = b3
            bs = pd.Series(b.astype(int))
            streak.loc[idx, t] = bs.groupby((~b).cumsum()).cumsum().to_numpy(float)
    return sig, below3, streak


class ExtStrategy:
    N = 5; hold_limit = None; renew_mode = 'none'; cooldown_days = 0
    name = 'X1'
    scan_note = '每天收盤掃'

    def __init__(self, signals=None):
        self._signals = signals

    def prepare(self, panel, univ, rev, fin, idx0050):
        sig, below3, streak = self._signals or build_signals(panel, univ, idx0050)
        return SimpleNamespace(sig=sig[self.name], below3=below3, streak=streak, cap=panel.mcap)

    def scan_days(self, cal):
        return set(cal)

    def rank(self, ctx):
        d = ctx.data
        row = d.sig.loc[ctx.date].reindex(ctx.universe).fillna(False)
        hits = row.index[row.to_numpy(bool)]
        return d.cap.loc[ctx.date].reindex(hits).sort_values(ascending=False, kind='stable').index.tolist()

    def daily_exit(self, pos, ctx):
        if bool(ctx.data.below3.at[ctx.date, pos.ticker]) if pos.ticker in ctx.data.below3.columns else False:
            return 'ma20'

    def scan_exit(self, pos, ctx):
        return None

    def renew(self, pos, ctx):
        return False

    def watch(self, pos, ctx):
        streak = ctx.data.streak
        n = 0
        if pos.ticker in streak.columns:
            v = streak[pos.ticker].loc[:ctx.date].dropna()
            n = int(v.iloc[-1]) if len(v) else 0
        if n <= 0:
            return '站上 20 日線'
        n = min(n, 3)
        return f'跌破 20 日線第 {n} 天（第 3 天收盤後隔天開盤賣）'


def make(name, signals):
    cls = type(f'Ext{name}', (ExtStrategy,), {'name': name})
    return cls(signals)


# ---- L1（照抄 bt/strategies.py）----
def _wide(frame, index, field):
    out = frame.pivot(index=index, columns='ticker', values=field).sort_index()
    return out.reindex(pd.period_range(out.index.min(), out.index.max(), freq=out.index.freq))


def _return(close, n, skip=0):
    return F.ret(close, n, skip).where(close.rolling(n + 1).count().eq(n + 1))


class _Base:
    def prepare(self, panel, univ, rev, fin, idx0050):
        d = SimpleNamespace(close=panel.close, cap=panel.mcap, rev=rev,
                            events=dict(F.fin_event_days(panel.cal)), cache={})
        self._prepare(d, panel, rev, fin, idx0050)
        return d

    def scan_days(self, cal):
        if self.scan_kind == 'event':
            return set(dict(F.fin_event_days(cal)))
        series = cal.to_series()
        if self.scan_kind == 'ten':
            series = series[cal.day >= self.scan_day]
            return set(series.groupby(series.index.to_period('M')).first())
        freq = 'W-FRI' if self.scan_kind == 'week' else 'M'
        return set(series.groupby(series.index.to_period(freq)).last())

    def _v(self, ctx, field, ticker):
        return getattr(ctx.data, field).at[ctx.date, ticker]

    def _table(self, ctx):
        if ctx.date not in ctx.data.cache:
            d = ctx.data
            out = pd.DataFrame({'close': d.close.loc[ctx.date], 'cap': d.cap.loc[ctx.date]})
            out['industry'] = F.industry_at(d.rev, ctx.date)
            self._rows(ctx, out)
            d.cache[ctx.date] = out
        return ctx.data.cache[ctx.date]

    def _ordered(self, ctx, fields, eligible=None):
        out = self._table(ctx).reindex(ctx.universe).dropna(subset=fields)
        if eligible is not None:
            out = out[eligible.reindex(out.index).fillna(False)]
        return out.sort_values(fields, ascending=False, kind='stable')

    def _within(self, ctx, ticker, fields, count=None, fraction=None, subset=None):
        ranked = self._ordered(ctx, fields)
        if subset is not None:
            ranked = ranked[ranked.industry.eq(subset)]
        n = math.ceil(len(ranked) * fraction) if fraction is not None else count
        row = self._table(ctx).loc[ticker, fields]
        if row.isna().any() or not len(ranked) or n <= 0:
            return False
        return tuple(row) >= tuple(ranked.iloc[min(n, len(ranked)) - 1][fields])

    def daily_exit(self, pos, ctx):
        return None

    def scan_exit(self, pos, ctx):
        return None

    def renew(self, pos, ctx):
        return False

    def _revenue(self, d, rev, months):
        r = _wide(rev, 'month', 'revenue')
        total = r.rolling(months, min_periods=months).sum()
        d.rev_growth = total / total.shift(self.year_months).where(total.shift(self.year_months) > self.positive_min) - 1

    def _financial(self, d, fin):
        d.fin = {k: _wide(fin, 'quarter', k) for k in
                 ('rev_q', 'opi_q', 'eps_q', 'ocf_q', 'nip_q', 'equity_parent')}
        d.margin = d.fin['opi_q'] / d.fin['rev_q'].where(d.fin['rev_q'] > self.positive_min)
        d.margin_growth = d.margin - d.margin.shift(self.year_quarters)

    scan_day = 10
    positive_min = 0
    year_months = 12
    year_quarters = 4


class L1GrowthMomentum(_Base):
    """L1 成長動能。scan：每月 10 日。hold_limit=120、renew_mode='scan'，renew＝符合進場①～③。
    scan_exit：M 跌出母體前 30% → 'rank'。daily_exit：收盤 < MA100 → 'ma100'；收盤 ≤ high_close×0.75 → 'stop'。"""
    name = 'L1'; N = 5; hold_limit = 120; renew_mode = 'scan'; cooldown_days = 20
    scan_note = '每月 10 日（遇假日順延）收盤掃'
    top_entry = 0.10; top_keep = 0.30; rev3_yoy_min = 0.15; trail = 0.25


    scan_kind = 'ten'; mom_n = 126; skip_n = 21; ma_n = 200; slope_n = 20; exit_ma_n = 100; rev_n = 3
    def _prepare(self, d, panel, rev, fin, idx0050):
        d.m = _return(d.close, self.mom_n, self.skip_n)
        d.ma = F.ma(d.close, self.ma_n); d.ma_prior = d.ma.shift(self.slope_n)
        d.exit_ma = F.ma(d.close, self.exit_ma_n); self._revenue(d, rev, self.rev_n)
    def _rows(self, ctx, out):
        d = ctx.data; out['m'] = d.m.loc[ctx.date]
        out['growth'] = d.rev_growth.reindex([F.revenue_visible_month(ctx.date)]).iloc[0]
        out['ok'] = out.growth.gt(self.rev3_yoy_min) & out.close.gt(d.ma.loc[ctx.date]) & d.ma.loc[ctx.date].gt(d.ma_prior.loc[ctx.date])
    def rank(self, ctx):
        ranked = self._ordered(ctx, ['m', 'cap'])
        ranked = ranked.head(math.ceil(len(ranked)*self.top_entry))
        return ranked[ranked.ok].index.tolist()
    def renew(self, pos, ctx):
        return bool(self._table(ctx).at[pos.ticker, 'ok'] and self._within(ctx, pos.ticker, ['m', 'cap'], fraction=self.top_entry))
    def scan_exit(self, pos, ctx):
        if not self._within(ctx, pos.ticker, ['m', 'cap'], fraction=self.top_keep): return 'rank'
    def daily_exit(self, pos, ctx):
        close = self._v(ctx, 'close', pos.ticker)
        if close <= pos.high_close*(1-self.trail): return 'stop'
        if close < self._v(ctx, 'exit_ma', pos.ticker): return 'ma100'
    def watch(self, pos, ctx):
        hc = pos.high_close
        return f"移動停損 {hc*(1-self.trail):.2f}（最高收盤 {hc:.2f} 回落 25%）；100 日線 {self._v(ctx, 'exit_ma', pos.ticker):.2f}"


REGISTRY: list[dict] = [
    {"key": "X3", "label": "三條件 S3＋MA60", "role": "main"},
    {"key": "X2", "label": "三條件 S2＋MA60", "role": "ref"},
    {"key": "L1", "label": "L1 成長動能＋MA60", "role": "ref"},
]

#: engine.run() 的共同參數（回測〈每年歸零〉口徑，不准改）
RUN_KW: dict = {"capital": 1_000_000, "market_filter": True, "market_ma": 60, "fixed_slot": True}
N = 5


def make_strategy(key: str, signals) -> object:
    """key ∈ {'X2','X3'} → make(key, signals)；'L1' → L1GrowthMomentum()（signals 不用）。N 一律設 5。其他 key → ValueError。"""
    if key in ('X2', 'X3'):
        st = make(key, signals)
    elif key == 'L1':
        st = L1GrowthMomentum()
    else:
        raise ValueError(f'unknown strategy key: {key}')
    st.N = N
    return st
