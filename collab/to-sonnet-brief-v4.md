【tw-hold】brief v4：補獲利來源與現金流（任務書 2026-12-01 v1）
完整路徑：D:\g\claude\tw-hold\collab\to-sonnet-brief-v4.md
決策依據：D:\g\ai6\RADAR_DATA_SPEC.md 第一批（B2 業外、B11 歸母、股數、B5 單季現金流）；12/1 試跑 3443／5493 兩個 AI 都要上網拼湊這幾項。

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py` 的 `build_brief`（743–1115，全部）與第 35 行 `BRIEF_MAX_CHARS`
- `tests/test_stock_pack.py` 第 160–330 行
- 範例資料：`D:\g\claude\ai talk\pack_5493_v50\basis\qf.csv`（只看表頭與最後 8 列）

## qf.csv 欄位語意（已由 Opus 確認）
- `pretax_income`、`op_income`、`net_income`、`ni_parent`、`eps`：單季，元（eps 為元／股）。
- `ocf`：單季營業現金流（由年初累計差分）；`ocf_net`：同義、優先用，缺值才用 `ocf`（同 `app/stockcharts.py:231` 寫法）。
- `capex`：單季資本支出，負數；自由現金流＝`ocf_net.fillna(ocf) - abs(capex)`。
- `capital_stock`：股本，元。

## 要做的事（只改 `app/stock_pack.py`、`tests/test_stock_pack.py`）
原則不變：只讀 `files`、不碰磁碟、不連網；欄位缺就寫「無資料（缺 qf.csv）」不丟例外；季別與「近 8 季單季 EPS」同一批（`qf.dropna(subset=["eps"]).tail(8)`）、格式 `2026Q3 25.3%`、季與季之間用全形空白「　」。

1. 標題改 `brief v4`。
2. 在「## 獲利品質（近四季）」之後、「## 雷達體檢」之前，新增一段 `## 獲利來源與現金流（近 8 季）`，依序：
   a. `近 8 季業外占稅前：…`＝(pretax_income − op_income) ÷ pretax_income × 100，1 位小數；pretax_income 缺值或 ≤0 的季寫 `—`。金融業（`is_fin`）整行寫 `近 8 季業外占稅前：不適用（金融業）`。
      非金融且任一季（有數值者）絕對值 ≥30：下一行加 `⚠ 業外占比高：{季別、季別}（≥30%），這幾季 EPS 變動可能來自業外，不是本業`。
   b. `近 8 季歸母占合併淨利：…`＝ni_parent ÷ net_income × 100，1 位小數；net_income 缺值或 ≤0 的季寫 `—`。金融業也印。
      任一季（有數值者）<80：下一行加 `⚠ 歸母占比低於 80% 的季：{季別、季別}；合併淨利有一部分屬子公司少數股東，推估 EPS 要乘歸母占比`。
   c. `股本與股數：股本 {capital_stock/1e8:.2f} 億元；加權股數約 {股數/1e8:.4f} 億股（{季別} 歸母淨利÷EPS）`。股數＝最近一季中 |eps| ≥0.1 且 ni_parent 有值者的 ni_parent ÷ eps；找不到就寫 `加權股數 無資料`。股本取最後一季。
      近 8 季 capital_stock 有變動（最大最小差 >0.5%）：下一行加 `⚠ 近 8 季股本變動：{最早值:.2f}→{最新值:.2f} 億元，可能有現增、減資或股票股利`。
   d. `近 8 季單季營業現金流（億元）：…`、`近 8 季單季自由現金流（億元）：…`，1 位小數、缺值 `—`。金融業兩行都寫「不適用（金融業）」。
3. `_BRIEF_HEADS` 加入新段標題（在「獲利品質」之後），`test_brief_sections_and_size` 的段數 14→15；`test_brief_v3_basic_info` 的 `brief v3` 改 `brief v4`（測試名稱不改）。
4. 「## 讀法」段來源檔對照補 `獲利來源與現金流＝qf`。
5. **「價位」那一行不准動**（線上技能 A／B 還在用）。

## 測試（新增，名稱與預期固定；用合成 qf，透過 `_v3_files(extra={"basis/qf.csv": df})` 傳入）
- `test_brief_v4_nonop_share`：兩季 pretax 100／op 60（→40.0%）、pretax 0（→—）→ 行內含 `40.0%` 與 `—`，且有 `⚠ 業外占比高：` 且含該季。
- `test_brief_v4_parent_share`：net_income 100／ni_parent 50 → `50.0%`，且有 `⚠ 歸母占比低於 80% 的季：`；全部 ≥80 時沒有該 ⚠。
- `test_brief_v4_shares`：最後一季 eps 0.01、前一季 eps 2.24／ni_parent 97984000、capital_stock 436892000 → 含 `股本 4.37 億元` 與 `加權股數約 0.4374 億股`（用前一季，跳過 eps 0.01）。
- `test_brief_v4_capital_change_flag`：capital_stock 從 400000000 變 440000000 → 有 `⚠ 近 8 季股本變動：4.00→4.40 億元`。
- `test_brief_v4_cashflow`：ocf_net 182437000、capex −71964000 → 營業現金流 `1.8`、自由現金流 `1.1`；ocf_net 缺值時改用 ocf。
- `test_brief_v4_financial_na`：industry「金融保險業」→ 業外與兩條現金流行為「不適用（金融業）」，歸母行照印。
- 既有測試全部要過。

## PROOF_CMD
`cd D:\g\claude\tw-hold && python -m pytest tests/test_stock_pack.py -q`
預期：35 passed、1 failed。開工前基準是 29 passed、1 failed；那 1 個是 `test_brief_partial_none_1810`，資料更新後停損參考從 12.9 變 13.5，與本任務無關，**不要修、不要動它**。另外 Opus 會用 5493、3443、2881 實際產 brief 抽查。

## 不准做的事
- 不改其他檔；不改既有段落的數字算法；不加任何價格或估值計算。
- 不 stash／reset／checkout；只 add 自己改的兩個檔；暫存檔放 `D:\g\claude\tw-hold\collab\tmp_sonnet\`，結束前刪掉。
- 欄名不同但意思明確就自行採用並在回報註明；會改變行為的停下回報（最多問 2 次）。

## 回報（寫 `collab/from-sonnet-brief-v4.md`，欄位固定，不貼程式碼）
完成項｜commit hash｜PROOF_CMD 輸出最後一行｜自行採用的小決定｜需要 Opus 決定的事
