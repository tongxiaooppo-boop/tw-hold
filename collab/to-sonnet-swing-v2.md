# 【tw-hold】長波段 v2 第 1 階段：引擎搬家＋線上資料＋產生器＋對帳（任務書 v3，2026-11-29，Opus；sol 審兩輪：v1 12 條採 7、v2 2 條採 1）

專案路徑：`D:/g/claude/tw-hold`（直接在主目錄工作；這段期間只有你在改這個 repo）。
背景一句話：長波段分頁要換成三條回測過的策略（主：三條件 S3＋MA60；參考：三條件 S2＋MA60、L1＋MA60），每天在 CI 從今年 1/1 重跑到今天。這一階段只做**資料端**（不動 app、不動 workflow）。

## 要讀的檔案（只准讀這些）
框架（Opus 已 commit，介面不准改）：
- `screener/swing_v2/__init__.py`、`engine.py`、`features.py`、`strategies.py`、`live.py`
- `build_swing_v2.py`、`tests/test_swing_v2.py`
照抄來源（本機、不在 repo，只讀不改）：
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/engine.py`（全檔 247 行）
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/features.py`（全檔 127 行）
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/strategies.py` 第 1～95 行（_wide、_return、_Base）、第 178～200 行（L1GrowthMomentum）
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/ext_strats.py`（全檔 98 行）
- `D:/g/claude/backtest/three-condition/backtest.py` 第 14～58 行（helpers、sig_donchian、sig_rs_trend）
- `D:/g/claude/strat_discuss_2026-11-28/swing/bt/data.py` 第 150～165 行（load_0050）、第 1～20 行（BT_END 用法，給對帳腳本）
- 對帳基準：`D:/g/claude/strat_discuss_2026-11-28/swing/yearly/yearly_N5.json`（key：X2M60、X3M60、L1M60 → 年 → ret、n）
沒列的檔不要讀；不確定就停下回報。

## 規則
- 照抄部分**邏輯、門檻、常數一個字都不准改**，只做框架 docstring 列出的差異。
- 介面（函式名、參數、回傳格式、JSON key）照框架；覺得有問題就停下回報（格式：問題一句＋2～3 選項＋建議），每個任務最多停 2 次。小疑問（欄名不同但意義明確）自行採用並在回報註明。
- 不准改：`app/`、`.github/`、`build_lists.py`、任何既有 screener 模組、任何既有測試。
- git：只 `git add` 自己新增／改的檔；禁 stash、reset、checkout、rebase、push。commit 訊息中文，結尾加 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`。
- 暫存檔、一次性腳本只准放 `D:/g/claude/tw-hold/research/swing_v2_parity/`，結束前刪掉一次性的（parity.py 要留）。python 一律 `PYTHONIOENCODING=utf-8`。檔案 UTF-8 無 BOM。

## 步驟（每步做完 commit 一次）
1. **搬引擎與策略**：填 `screener/swing_v2/engine.py`、`features.py`、`strategies.py`（含 watch、scan_note、make_strategy）。實作 `tests/test_swing_v2.py` 前 5 個與 `test_watch_text_*`（移除檔頭 skip，未實作的測試個別標 skip）。
2. **線上資料與產生器**：填 `live.py`、`build_swing_v2.py`；實作其餘測試（全部不 skip）。
3. **對帳**：寫 `research/swing_v2_parity/parity.py`，並把 `research/swing_v2_parity/sh/` 加進 `.gitignore`。先下載線上輸入：
   `gh release download selfhost-data -R tongxiaooppo-boop/tw-hold-data -p raw_prices.parquet -p shares.parquet -D research/swing_v2_parity/sh --clobber`
   parity.py 做兩段：
   - **A 同輸入對帳**：`os.environ['BT_END']='2026-11-27'`，`sys.path` 加 bt 目錄，`import data`；長表＝`data.load_prices()` 併上 `bt/sh_1127/adj_prices.parquet` 的 volume（(ticker,date) left merge）；rev＝`data.load_revenue()`、idx＝`data.load_0050()`。用 **swing_v2** 的 Panel／build_universe／build_signals／engine.run（keep_open=False、`**RUN_KW`、N=5）跑 X2、X3、L1 的 2025（1/1～12/31）、2026（1/1～2026-11-27）。
     同一份 panel／univ／rev／idx 也用 **bt 原引擎與原策略**（`import engine as bt_engine, strategies as bt_S, ext_strats as bt_X`，
     X 用 `bt_X.make(name, bt_X.build_signals(panel_bt, univ, b))`，panel_bt＝`bt features.Panel(data.load_prices())`）跑同樣 6 格。
     **逐日 nav 完全相同**（max |差| < 1e-6 元）且**逐筆交易完全相同**（ticker, signal_date, entry_date, exit_date, entry_px, exit_px, amount, reason），
     ret 與 yearly_N5.json 差 ≤ 0.0005、n 相等。任何一項不符：印出第一個不同的日期／交易並 exit 1。
     另外用 swing_v2 跑同 6 格的 keep_open=True 版：nav 與 False 版相同。
     **情境覆蓋表**（A 的 6 格各一列）：各出場 reason 筆數、skipped_buys（一字漲停／無資料放棄）、delist_exits、L1 續抱次數（同一筆持有超過 120 個交易日的筆數）。只印不擋，Opus 看哪些情境沒被觸發。
   - **B 線上輸入**：`live.load_prices_long(selfhost_dir=research/swing_v2_parity/sh)` 等線上載入，跑 2025（1/1～12/31）、2026（1/1～info['asof']，應為 2026-11-27）。
     **每年 end＝min(該年 12/31, asof)**。與 A 比：|ret 差| ≤ 0.03，且 (ticker, entry_date) 集合 Jaccard ≥ 0.80；
     另比 2026 期末快照（open_positions 代號、pending_buys／pending_sells 代號）A、B 是否相同（不同只印出，不擋）。
     印表（策略×年：A ret、B ret、差、A 筆數、B 筆數、Jaccard；不符時再印 A 有 B 沒有、B 有 A 沒有的前 5 筆交易與該股該日 A/B 的 close、volume、mcap 是否在母體），不符 exit 1。
   最後跑 `python build_swing_v2.py --selfhost-dir research/swing_v2_parity/sh`，印 `data/derived/swing_v2.json` 每策略 ytd.ret、holdings 數、next_open 買賣數。**swing_v2.json 這輪不 commit**（等接 CI）。

## PROOF_CMD（Opus 會自己重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_swing_v2.py -q && PYTHONIOENCODING=utf-8 python research/swing_v2_parity/parity.py && PYTHONIOENCODING=utf-8 python -m pytest -q -x
```
預期：test_swing_v2 17 passed；parity A 六格全符（X2 2025 +40.95%／41 筆、2026 +45.08%／43；X3 +34.60%／47、+99.32%／35；L1 +53.37%／16、−13.39%／28），B 六格在容許範圍；全套測試 0 failed（原本約 1695 passed）。

## 回報（寫 `collab/from-sonnet-swing-v2.md`，只填欄位、不貼程式碼）
- 完成項：步驟 1／2／3 各一行
- commit：hash＋一行
- 測試數字：test_swing_v2 X passed；全套 X passed／X failed
- parity 表：A、B 各六格＋情境覆蓋表（貼 parity.py 印出的表）
- 自行採用的小疑問：逐條
- 需要 Opus 決定的事：逐條（沒有寫「無」）
