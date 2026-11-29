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
    raise NotImplementedError
