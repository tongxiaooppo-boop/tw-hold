【tw-hold】brief v3：補 AI 解說要用的欄位（任務書 2026-12-01 v1）
完整路徑：D:\g\claude\tw-hold\collab\to-sonnet-brief-v3.md
決策依據：D:\g\claude\ai talk\t5\DECISION.md（AI 報告 v5 四頁；只用 brief.md＋技能 A，不再用 zip）

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py`：`build_pack`（192–723，只看 `peers()`、`_g`／`D.update`（約 492–502）、manifest 組裝（約 690–705）、`put`／`jdump`）與 `build_brief`（724–1005 全部）
- `app/bundle_data.py` 的 `dividends()`（244–256）
- `tests/test_stock_pack.py`（全部）
- 範例輸出：`D:\g\claude\ai talk\pack_5493_v40\brief.md`、同包 `basis/qf.csv` 前 3 行、`basis/peers.csv`、`manifest.json`

## 要做的事（只改 `app/stock_pack.py`、`tests/test_stock_pack.py`）
原則不變：`build_brief` 只讀 `files`、不碰磁碟、不連網；任何來源缺就寫「無資料（缺 <檔名>）」不丟例外；數字照檔案取，只允許下面明列的機械換算。

1. **標題改 brief v3**：`# {code} {name} 股市雷達摘要（brief v3）`。
2. **新段「## 基本資料」**（放在「資料截止」之後），取自 manifest `company`：
   - `市場別：上市`／`上櫃`（market＝twse→上市、tpex→上櫃，其他原樣）；`Yahoo 代號：{code}.TW`（上市）或 `{code}.TWO`（上櫃）
   - `產業別：{industry}`；`市值：{market_cap_yuan/1e8:.0f} 億元（市值排名 {mktcap_rank}）`；`上市日：{listed_date}`
3. **「價格與雷達估值」加一行現值**：`目前倍數：本益比 {per}／淨值比 {pbr}／殖利率 {dividend_yield}%（{date}）`，取 `basis/per.csv` 最後一列。
4. **「估值材料」段改名**為 `## 雷達三價算法（照抄，不是目標價）`，段內內容不變。`tests/test_stock_pack.py` 的 `_BRIEF_HEADS` 同步改。
5. **「獲利品質」段加兩行逐季**（近 8 季，與「近 8 季單季 EPS」同一批季別、同樣格式 `2025Q4 12.8%`）：
   - `近 8 季單季毛利率：…`＝`gross_profit / revenue × 100`，1 位小數
   - `近 8 季單季營益率：…`＝`op_income / revenue × 100`，1 位小數
   - revenue ≤0 或缺值的季寫 `—`；金融業（`is_fin`）兩行都寫「不適用（金融業）」。
6. **新段「## 股利與除權息」**：
   - `build_pack` 新增 `basis/dividend_recent.csv`：`_g(bd.dividends, code)` 取最近 5 列（依 year），欄位 year、cash（＝CashEarningsDistribution＋CashStatutorySurplus，缺值當 0）、ex_date（CashExDividendTradingDate，日期字串）；用既有 `put(...)` 寫入、中文欄名照現有風格；無資料走既有 `missing`／`safe` 機制。README（`_readme`）basis 清單補一句。
   - brief：`近年現金股利：2025 3.0 元（除息 2025-07-15）；2024 …`，最多 5 筆、新到舊。
7. **新段「## 同業（官方產業別市值前 5，機械挑選，不代表真正競品）」**：取 `basis/peers.csv` 中 `is_target` 為 False 的列，每檔一行 `{name}({ticker})：本益比 {per}／淨值比 {pbr}／殖利率 {dividend_yield}%／營收年增 {rev_yoy_pct}%（{rev_month}）／毛利率 {gross_margin_pct}%（{gross_margin_quarter}）`，缺值寫 `—`。
8. **新段「## 接下來的公布時程（法定期限）」**，由「資料截止」機械推算：
   - `下次月營收：{營收月+1 個月} 營收，期限 {營收月+2 個月}-10`（例：營收月 2026-10 → `2026-11 營收，期限 2026-12-10`）
   - `下次財報：{下一季} ，期限 {日期}`：財報季 03-31→Q2 期限同年 08-14；06-30→Q3 期限同年 11-14；09-30→年報 期限次年 03-31；12-31→Q1 期限次年 05-15。金融業（`is_fin`）改寫「下次財報：{下一季}，期限依金融業法定期限」。
9. **「讀法」段**改成：`AI 報告只需要本摘要＋技能 A；同一包的 analysis/、basis/ 是原始數據，供使用者自行查核。` 第二行來源檔對照補上 `基本資料＝manifest；股利＝dividend_recent；同業＝peers；時程＝manifest 推算`。
10. `BRIEF_MAX_CHARS` 改 9000。

## 不准做的事
- 不改其他檔（ai_kit、streamlit_app、guide 等下一輪另派）；不改既有段落的數字算法；不加新的價格或估值計算。
- 不 stash／reset／checkout、只 add 自己改的兩個檔；暫存檔放 `D:\g\claude\tw-hold\collab\tmp_sonnet\`，結束前刪掉。
- 規格看不懂或資料欄位跟描述不同：欄名不同但意思明確就自行採用並在回報註明；會改變行為的停下回報（最多問 2 次）。

## 測試（新增到 tests/test_stock_pack.py，名稱與預期固定）
- `test_brief_v3_basic_info`：manifest market＝tpex、code 5493 → 含 `市場別：上櫃`、`Yahoo 代號：5493.TWO`
- `test_brief_v3_current_multiples`：per.csv 末列 per 12.33 → 含 `本益比 12.33`
- `test_brief_v3_quarterly_margins`：某季 gross_profit 128、revenue 1000 → 該季 `12.8%`；revenue 0 → `—`
- `test_brief_v3_margins_financial_na`：金融業 → `不適用（金融業）`
- `test_brief_v3_dividend_section`：dividend_recent 兩列 → 新到舊兩筆、含除息日
- `test_brief_v3_peers_section`：peers 含本股＋2 檔 → 只列 2 檔、本股不列
- `test_brief_v3_schedule`：營收月 2026-10、財報季 2026-09-30 → 含 `2026-12-10`、`年報`、`2027-03-31`；財報季 2026-12-31 → `2027-05-15`
- `test_brief_v3_missing_new_files`：files 不含 dividend_recent／peers → 對應行寫「無資料（缺 …）」、不丟例外
- 既有測試全部要過（`_BRIEF_HEADS` 依第 4 點更新）。

## PROOF_CMD（Opus 會重跑）
```
cd D:/g/claude/tw-hold && python -m pytest tests/test_stock_pack.py tests/test_ai_kit.py -q
```
預期：全部 passed，含上面 8 個新測試名稱。另外：
```
cd "D:/g/claude/ai talk/tools" && python export_pack.py 5493 "D:/g/claude/ai talk/pack_5493_v50" && python export_pack.py 2881 "D:/g/claude/ai talk/pack_2881_v50"
```
預期：兩包 brief.md 都有 基本資料／股利與除權息／同業／接下來的公布時程 四段、標題 brief v3、長度 < 9000 字元；2881 的逐季毛利率寫「不適用（金融業）」。

## 回報（寫 `collab/from-sonnet-brief-v3.md`，欄位固定，不貼程式碼）
- commit：hash＋訊息（commit 用全域隱私信箱，不加 --author）
- 測試：passed／failed 數字、8 個新測試是否都在
- PROOF 兩包 brief 字元數
- 自行採用的小疑問（欄名差異等）
- 需要 Opus 決定的事
