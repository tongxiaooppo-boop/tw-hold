"""組合回測引擎（框架：Opus 定，實作：sol）。規格見 SPEC.md §1、§1b。

一天的流程（第 i 個交易日，T＝cal[i]）——順序固定，不准改：
  A. 開盤：執行昨天收盤排定的單。先賣後買。
     - 賣：當日無資料（暫停交易）→ 留到恢復後第一個開盤；一字跌停 → 順延。成交價＝還原 open。
     - 買：當日無資料或一字漲停 → 放棄（空位等下個掃描日）。成交價＝還原 open。
     - 下市結算：若某持股在 i 日已超過該股最後資料日（delist_last_dates），於該股最後資料日收盤價結算（記 reason='delist'），在 A 步驟處理。
  B. 收盤：更新持股市值（無資料的股票用最近收盤）、held_days += 1（成交日當天＝第 1 日）、high_close＝max。
  C. 收盤出場訊號（只對沒有待賣單的持股）：
     1) strategy.daily_exit(pos, ctx) → 原因字串或 None
     2) 若今天是掃描日：strategy.scan_exit(pos, ctx)
     3) 持有上限：若 strategy.hold_limit 不為 None 且 pos.timer_days ≥ hold_limit：
          - strategy.renew_mode == 'none'：今天收盤就出場（reason='max_hold'）
          - 'scan'：等到第一個掃描日（含當日）呼叫 strategy.renew(pos, ctx)，True＝續抱（timer_days 歸 0，entry_px/high_close 不變），False＝出場（reason='max_hold'）
     任何一個有原因就排定 i+1 開盤賣。原因以 'stop' 開頭者觸發冷卻（cooldown_days，從實際賣出隔天起算）。
  D. 掃描日進場：空位＝N −（持股數 − 今天排定要賣的數）。候選＝strategy.rank(ctx) 依序，跳過已持有、冷卻中、不在 universe_at(T) 的。
     每筆金額＝min(T 收盤淨值/N, 預估可用現金/(1+BUY_COST))；預估可用現金＝現金＋今天排定賣出的持股以 T 收盤×(1−SELL_COST) 估。
     i+1 開盤實際成交時，若現金不足（賣出價跟預估不同），金額縮為 現金/(1+BUY_COST)，不得透支。

期末：END（或 end 參數）當天收盤仍持有的部位，以當天還原收盤扣 SELL_COST 結算，記一筆 Trade(reason='end')；nav 序列本身不扣這筆成本。
待買單若遇到期末之後就作廢。

成本：BUY_COST＝0.001425＋0.001（含滑價）；SELL_COST＝0.001425＋0.003＋0.001。cost_mult 乘在兩者上（敏感度用）。
股數允許小數（零股），金額/價格。
"""
from __future__ import annotations
import copy
from dataclasses import dataclass, field, replace
from typing import Protocol
import pandas as pd

from .features import universe_at, is_locked_up, is_locked_down

BUY_COST = 0.001425 + 0.001
SELL_COST = 0.001425 + 0.003 + 0.001


@dataclass
class Position:
    ticker: str
    entry_date: pd.Timestamp
    entry_px: float          # 還原價
    shares: float
    amount: float            # 買進金額（不含費用）
    held_days: int = 0       # 成交日＝1
    timer_days: int = 0      # 持有上限計時（續抱歸 0；成交日＝1）
    high_close: float = 0.0  # 持有期最高還原收盤（含成交日收盤），續抱不重置
    meta: dict = field(default_factory=dict)   # 策略自用（例：L2 連續不合格次數）


@dataclass
class Trade:
    ticker: str
    signal_date: pd.Timestamp
    entry_date: pd.Timestamp
    exit_date: pd.Timestamp
    entry_px: float
    exit_px: float
    amount: float
    weight: float            # 買進金額 / 下單當時（T 收盤）淨值
    pnl: float               # 扣全部成本後損益（元）
    reason: str


@dataclass
class Ctx:
    i: int
    date: pd.Timestamp
    is_scan: bool
    universe: list[str]
    nav: float
    positions: dict[str, Position]
    data: object             # 策略在 prepare() 自己準備的東西


class Strategy(Protocol):
    name: str
    N: int
    hold_limit: int | None
    renew_mode: str          # 'none' | 'scan'
    cooldown_days: int       # 規格：20

    def prepare(self, panel, univ, rev, fin, idx0050) -> object: ...
    def scan_days(self, cal: pd.DatetimeIndex) -> set[pd.Timestamp]: ...
    def rank(self, ctx: Ctx) -> list[str]: ...
    def daily_exit(self, pos: Position, ctx: Ctx) -> str | None: ...
    def scan_exit(self, pos: Position, ctx: Ctx) -> str | None: ...
    def renew(self, pos: Position, ctx: Ctx) -> bool: ...


@dataclass
class Result:
    nav: pd.Series           # 每日收盤淨值（index＝cal，START～END）
    exposure: pd.Series      # 持股市值 / 淨值
    trades: list[Trade]
    skipped_buys: int        # 一字漲停或無資料放棄的買單數
    delist_exits: int
    # 以下為線上新增：最後一天 D 步驟之後、期末結算之前的快照（keep_open True／False 都填）
    open_positions: list = field(default_factory=list)
    pending_sells: dict = field(default_factory=dict)
    pending_buys: list = field(default_factory=list)
    cash: float = 0.0
    last_ctx: object = None
    last_rank: list = field(default_factory=list)
    last_allowed: bool = True


def run(strategy: Strategy, panel, univ, rev, fin, idx0050, *, start, end,
        capital: float = 1_000_000, cost_mult: float = 1.0, entry_delay: int = 0,
        market_filter: bool = False, market_ma: int = 200, idle_to_0050: bool = False, exclude: tuple[str, ...] = (),
        delist_zero: bool = False, fixed_slot: bool = False, keep_open: bool = False) -> Result:
    """跑一個策略。敏感度開關：
    entry_delay：買單延後 k 個交易日成交（k=0 即 i+1 開盤）
    market_filter：T 收盤 0050 < MA{market_ma}(0050) 時 D 步驟不進場（不強迫賣）；market_ma 預設 200
    idle_to_0050：每日收盤後閒置現金視同持有 0050（按 0050 日報酬增減，不計成本）
    exclude：這些代號永遠不買
    delist_zero：下市結算價改 0
    fixed_slot：每檔金額上限固定為 capital/N（使用者 2026-11-29：100 萬 N=5 每檔最多 20 萬），不隨淨值放大；預設 False＝淨值/N
    keep_open：True＝期末不結算持股（線上用）；與 entry_delay != 0 互斥
    """
    if entry_delay < 0:
        raise ValueError('entry_delay must be nonnegative')
    if keep_open and entry_delay != 0:
        raise ValueError('keep_open requires entry_delay == 0')
    if strategy.N <= 0:
        raise ValueError('N must be positive')
    cal = panel.cal
    active = cal[(cal >= pd.Timestamp(start)) &
                 (cal <= pd.Timestamp(end))]
    prepared = strategy.prepare(panel, univ, rev, fin, idx0050)
    scans = strategy.scan_days(cal)
    up, down = is_locked_up(panel), is_locked_down(panel)
    last = panel.close.apply(pd.Series.last_valid_index)
    marks = panel.close.ffill()
    benchmark = idx0050.set_index('date').close.sort_index()
    benchmark_ma = benchmark.rolling(market_ma, min_periods=market_ma).mean()
    benchmark_return = benchmark.pct_change(fill_method=None).reindex(cal)
    bc, sc = BUY_COST * cost_mult, SELL_COST * cost_mult
    cash = float(capital)
    positions, sells, cooldown = {}, {}, {}
    buys = []
    trades, navs, exposures = [], [], []
    skipped = delisted = 0
    last_ctx, last_rank, last_allowed = None, [], True

    def sell(ticker, date, price, reason, i):
        nonlocal cash
        pos = positions.pop(ticker)
        proceeds = pos.shares * price * (1 - sc)
        cash += proceeds
        trades.append(Trade(ticker, pos.meta['_signal_date'], pos.entry_date, date,
                            pos.entry_px, price, pos.amount, pos.meta['_weight'],
                            proceeds - pos.amount * (1 + bc), reason))
        sells.pop(ticker, None)
        if reason.startswith('stop'):
            cooldown[ticker] = i + strategy.cooldown_days

    for date in active:
        i = cal.get_loc(date)
        # A: permanent endings settle before pending sells and new purchases.
        for ticker in list(positions):
            if date > last[ticker]:
                price = 0.0 if delist_zero else float(marks.at[last[ticker], ticker])
                sell(ticker, last[ticker], price, 'delist', i)
                delisted += 1
        for ticker, reason in list(sells.items()):
            price = panel.open.at[date, ticker]
            if pd.notna(price) and price > 0 and not down.at[date, ticker]:
                sell(ticker, date, float(price), reason, i)
        pending = []
        for due, ticker, amount, signal, signal_nav in buys:
            if due > i:
                pending.append((due, ticker, amount, signal, signal_nav))
                continue
            price = panel.open.at[date, ticker]
            if pd.isna(price) or price <= 0 or up.at[date, ticker]:
                skipped += 1
                continue
            if (ticker in positions or len(positions) >= strategy.N or
                    i <= cooldown.get(ticker, -1)):
                continue
            amount = min(amount, max(0.0, cash) / (1 + bc))
            if amount <= 0:
                continue
            cash -= amount * (1 + bc)
            positions[ticker] = Position(ticker, date, float(price), amount / price, amount,
                                         meta={'_signal_date': signal, '_weight': amount / signal_nav})
        buys = pending
        # Idle cash earns the benchmark return only while held across this session.
        if idle_to_0050 and len(navs):
            daily_return = benchmark_return.at[date]
            if pd.notna(daily_return):
                # Transactions at this open already changed cash; adjust below using
                # the previous close's idle balance, saved at the end of each day.
                cash += idle_cash * daily_return
        # B: suspended holdings retain their most recent closing valuation.
        market_value = 0.0
        for ticker, pos in positions.items():
            close = float(marks.at[date, ticker])
            market_value += pos.shares * close
            pos.held_days += 1
            pos.timer_days += 1
            pos.high_close = max(pos.high_close, close)
        nav = cash + market_value
        navs.append(nav)
        exposures.append(market_value / nav if nav else 0.0)
        ctx = Ctx(i, date, date in scans, universe_at(univ, date), nav, positions, prepared)
        # C: the first exit reason wins; pending sells survive suspensions.
        for ticker, pos in positions.items():
            if ticker in sells:
                continue
            reason = strategy.daily_exit(pos, ctx)
            if reason is None and ctx.is_scan:
                reason = strategy.scan_exit(pos, ctx)
            if (reason is None and strategy.hold_limit is not None and
                    pos.timer_days >= strategy.hold_limit):
                if strategy.renew_mode == 'none':
                    reason = 'max_hold'
                elif ctx.is_scan:
                    if strategy.renew(pos, ctx):
                        pos.timer_days = 0
                    else:
                        reason = 'max_hold'
            if reason is not None:
                sells[ticker] = reason
        # D: reserve slots and estimated cash for all delayed orders, too.
        allowed = True
        if market_filter:
            close = benchmark.get(date, float('nan'))
            mean = benchmark_ma.get(date, float('nan'))
            allowed = not (close < mean)
        ranked = strategy.rank(ctx) if ctx.is_scan else []
        if ctx.is_scan and allowed:
            slots = strategy.N - (len(positions) - len(sells)) - len(buys)
            available = cash + sum(positions[t].shares * marks.at[date, t] * (1 - sc)
                                   for t in sells)
            available -= sum(order[2] * (1 + bc) for order in buys)
            reserved = {order[1] for order in buys}
            for ticker in ranked:
                if slots <= 0:
                    break
                if (ticker in positions or ticker in reserved or ticker in exclude or
                        ticker not in ctx.universe or ticker not in panel.close.columns or
                        i <= cooldown.get(ticker, -1)):
                    continue
                amount = min((capital if fixed_slot else nav) / strategy.N, max(0.0, available) / (1 + bc))
                if amount <= 0:
                    break
                buys.append((i + 1 + entry_delay, ticker, amount, date, nav))
                available -= amount * (1 + bc)
                reserved.add(ticker)
                slots -= 1
        idle_cash = cash
        last_ctx, last_rank, last_allowed = ctx, ranked, allowed

    snap_positions = copy.deepcopy(positions)
    snap_sells = dict(sells)
    snap_buys = [(order[1], order[2], order[3]) for order in buys]
    snap_cash = cash
    snap_ctx = replace(last_ctx, positions=snap_positions) if last_ctx is not None else None
    if len(active) and not keep_open:
        date = active[-1]
        for ticker in list(positions):
            sell(ticker, date, float(marks.at[date, ticker]), 'end', cal.get_loc(date))
    return Result(pd.Series(navs, index=active, dtype=float),
                  pd.Series(exposures, index=active, dtype=float), trades, skipped, delisted,
                  open_positions=list(snap_positions.values()), pending_sells=snap_sells,
                  pending_buys=snap_buys, cash=snap_cash, last_ctx=snap_ctx,
                  last_rank=list(last_rank), last_allowed=last_allowed)
