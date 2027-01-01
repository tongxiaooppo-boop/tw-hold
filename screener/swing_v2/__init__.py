"""長波段分頁 v2：三條每年歸零回測過的策略，每天線上重跑（框架：Opus 2026-11-29；實作：Sonnet）。

使用者 2026-11-29 拍板：長波段分頁換策略。主策略＝三條件 S3＋MA60；參考（標「不穩」）＝三條件 S2＋MA60、L1 成長動能＋MA60。
依據：app「回測報告」分頁〈個股波段：每年歸零比較〉（tw-hold `app/reports/swing_yearly_reset.md`）。

## 口徑（照回測，不准改）
- 每年 1/1 空手 100 萬，跑到今天（asof）；N＝5 檔，每檔上限 100 萬/5（`fixed_slot=True`）。
- 0050（含息還原）收盤 < MA60 → 當天不進新單（不強迫賣）。
- T 收盤出訊號 → T+1 開盤成交；成本 BUY 0.2425%、SELL 0.5425%（engine 常數）。
- 母體：每月底市值前 500、上市櫃滿 60 個成交日、20 日均成交金額 ≥ 3000 萬、4 碼非 0／91 開頭。
- 同日訊號多於空位：依市值大到小（X2／X3）；L1 依動能排序（照原碼）。

## 模組（介面 Opus 定，Sonnet 不准改簽名）
- `engine.py`     照抄回測 `bt/engine.py`；唯一新增 `keep_open`（見該檔 docstring）。
- `features.py`   照抄 `bt/features.py` 用得到的函式；Panel 多一個 `volume` 寬表。
- `strategies.py` 照抄 X2／X3 訊號（`backtest/three-condition/backtest.py`）＋ `bt/ext_strats.py`＋ L1（`bt/strategies.py`）。
- `live.py`       線上資料 → Panel／營收／0050（bundle＋selfhost-data release＋data/reference 的 ETF 檔）。
- 產生器：repo 根目錄 `build_swing_v2.py` → `data/derived/swing_v2.json`。

回測原始碼位置（本機、不在 repo）：`D:/g/claude/strat_discuss_2026-11-28/swing/bt/`、`D:/g/claude/backtest/three-condition/backtest.py`。
"""
