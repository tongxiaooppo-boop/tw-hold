"""母體與指標（框架：Opus 2026-11-29；實作：Sonnet 照抄）。

**照抄** `D:/g/claude/strat_discuss_2026-11-28/swing/bt/features.py` 的下列名稱，邏輯不准改：
`FIN_INDUSTRY`、`FIN_INDUSTRIES`、`QUARTER_DEADLINE`（若原檔有）、`Panel`、`build_universe`、`universe_at`、`industry_at`、
`revenue_visible_month`、`fin_event_days`、`ma`、`ret`、`is_locked_up`、`is_locked_down`。
其他函式（high_ratio、foreign_ratio、roll_sum_strict、top_k）不抄。

唯一差異：`Panel.__init__` 多建一個 `volume` 寬表（長表要有 `volume` 欄；沒有就丟 KeyError，不要默默補 0）。
寬表欄位清單因此變成：open, high, low, close, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume；mcap 照舊＝raw_close×shares。
"""
from __future__ import annotations

# Sonnet：從 bt/features.py 照抄上列名稱。
