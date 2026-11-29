"""長波段 v2 產生器：三條策略「今年 1/1 到今天」＋「去年全年」→ data/derived/swing_v2.json（框架：Opus 2026-11-29；實作：Sonnet）。

用法：
    python build_swing_v2.py                      # 預設路徑（CI 與本機一樣）
    python build_swing_v2.py --selfhost-dir DIR   # raw_prices／shares 放別處（本機驗證用）

流程：
1. live.load_prices_long() → features.Panel；live.load_revenue_live()；live.load_0050_live()；features.build_universe(panel, rev)。
2. signals＝strategies.build_signals(panel, univ, idx0050)（X2、X3 共用一次）。
3. 每個 REGISTRY 策略：
   - ytd ＝ engine.run(st, panel, univ, rev, None, idx0050, start=f"{Y}-01-01", end=asof, keep_open=True, **RUN_KW)，Y＝asof 年。
   - prev＝ engine.run(..., start=f"{Y-1}-01-01", end=f"{Y-1}-12-31", keep_open=False, **RUN_KW)；
     去年 1/1 前資料不足 250 個交易日 → prev_year＝null（不要硬跑）。
   每次 run 都 new 一個策略實例（策略內有快取）。
4. 寫 JSON（ensure_ascii=False, indent=1）。數字：報酬用小數（0.346＝+34.6%），價格 2 位、金額整數。

輸入缺（live.MissingInput）→ 印 `::warning::` 與原因，**不覆蓋舊 JSON**，exit 0（不讓 rebuild 變紅；舊 JSON 的 asof 會顯示在 app 上）。
其他例外照常丟出（程式錯要看得到）。

## JSON 格式（固定；app 只讀這些 key，一律 .get()）
{
  "_meta": {
    "asof": "YYYY-MM-DD", "built_at": "ISO8601 台北時間", "data_from": "YYYY-MM-DD",
    "adj_last": "...", "raw_last": "...", "etf_last": "...", "shares_last": "...",
    "capital": 1000000, "N": 5,
    "filter": {"ma": 60, "close_0050": float, "ma_0050": float, "bear": bool}   # bear＝close<ma（今天收盤後判定，明天不進新單）
  },
  "strategies": [
    {
      "key": "X3", "label": "三條件 S3＋MA60", "role": "main", "scan_note": "每天收盤掃",
      "ytd": {"year": 2026, "ret": float, "ret_0050": float, "mdd": float, "n_trades": int,
              "nav": [["YYYY-MM-DD", float], ...]},            # 每個交易日一點，淨值（元，整數）
      "prev_year": {"year": 2025, "ret": float, "ret_0050": float, "mdd": float, "n_trades": int} | null,
      "nav_now": int, "cash": int,
      "holdings": [{"ticker", "name", "entry_date", "entry_px", "close", "ret", "held_days", "amount", "watch",
                    "sell_next_open": reason | null}],         # entry_px／close 是還原價；ret＝close/entry_px−1
      "next_open": {"buy": [{"ticker", "name", "signal_date", "amount"}],
                    "sell": [{"ticker", "name", "reason"}]},
      "signals": [{"ticker", "name", "taken": bool}],          # last_rank 前 30；taken＝在 next_open.buy 裡
      "trades": [{"ticker", "name", "signal_date", "entry_date", "exit_date", "entry_px", "exit_px", "ret", "pnl", "reason"}]
                                                               # 今年已結算（不含持有中），新到舊；ret＝exit_px/entry_px−1（未扣成本）、pnl 已扣成本
    }, ...
  ]
}
n_trades＝今年進場筆數（含持有中），與回測 yearly_N5.json 的 n 同定義（entry_date 在該年）。
ret_0050＝0050 含息 asof 收盤 / 去年最後一個交易日收盤 − 1（prev_year 同理）。
mdd＝nav / nav.cummax() − 1 的最小值。
reason 中文對照放 app，這裡存原碼（'ma20'、'stop'、'ma100'、'rank'、'max_hold'、'delist'）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "derived" / "swing_v2.json"


def build(bundle_dir: Path | None = None, selfhost_dir: Path | None = None,
          universe_path: Path | None = None, etf_dir: Path | None = None) -> dict:
    """跑完三條策略，回傳上面格式的 payload（不寫檔）。None＝用 live 模組預設路徑。"""
    raise NotImplementedError


def main(argv: list[str] | None = None) -> int:
    """解析參數 → build() → 寫 OUT；MissingInput → warning、不寫、return 0。"""
    raise NotImplementedError


if __name__ == "__main__":
    sys.exit(main())
