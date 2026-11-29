"""回測／線上共用引擎（框架：Opus 2026-11-29；實作：Sonnet 照抄）。

**照抄** `D:/g/claude/strat_discuss_2026-11-28/swing/bt/engine.py` 全文（docstring、常數、Position／Trade／Ctx／Strategy／Result、run()），
邏輯一行都不准改，只准做下列差異：

1. 不 `from data import START, END`：`run()` 的 `start`、`end` 改成必填（keyword-only，型別 str|Timestamp）。
2. `from features import universe_at, is_locked_up, is_locked_down` 改 `from .features import ...`（模組頂端 import）。
3. 新增參數 `keep_open: bool = False`：
   - False：行為與原碼完全相同（期末持股以收盤扣 SELL_COST 結算記 Trade(reason='end')）。
   - True：期末**不結算**（nav／trades 與 False 時逐值相同，只差沒有 reason='end' 的那幾筆）。
   - `keep_open=True` 且 `entry_delay != 0` → ValueError（待買單一律＝下一個開盤）。
4. `Result` 新增欄位（有預設值）。**一律在最後一天 D 步驟之後、期末結算之前拍快照**，keep_open True／False 都填：
   - `open_positions: list[Position]`   快照當下持股（copy.deepcopy，含 meta）
   - `pending_sells: dict[str, str]`    快照當下 sells（下一個開盤要賣 {ticker: reason}）
   - `pending_buys: list[tuple[str, float, pd.Timestamp]]`  快照當下 buys 的 (ticker, amount, signal_date)；
     注意：實際成交仍受下一個開盤的賣單成交、現金、空位、一字漲停限制（引擎原邏輯），這裡只是「已排定」。
   - `cash: float`                      快照當下現金（結算前）
   - `last_ctx: Ctx | None`             最後一天的 Ctx（給 strategies 的 watch() 用）
   - `last_rank: list[str]`             最後一天若是掃描日：`strategy.rank(ctx)` 的完整結果（**不管 MA60 濾網、不管空位**）；不是掃描日＝[]
   - `last_allowed: bool`               最後一天 MA60 濾網是否允許進場（market_filter=False 時恆 True）
5. rank 只算一次：D 步驟改成「`if ctx.is_scan: ranked = strategy.rank(ctx)`；`if ctx.is_scan and allowed:` 迴圈用 `ranked`」，
   其餘 D 邏輯不變。不准為了 last_rank 另外多呼叫一次 rank。
6. MA60 濾網：0050 當天沒有收盤或 MA 是 NaN 時，原碼 `not (close < mean)` 會放行。**照抄不改**（回測口徑）；
   線上靠 live 的共同截止日（含 0050 最後日）保證最後一天一定有 0050 收盤。
"""
from __future__ import annotations

# Sonnet：從 bt/engine.py 照抄，依上面 1～4 修改。不准新增其他參數、不准改成本常數。
