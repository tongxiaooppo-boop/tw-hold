【tw-hold】D:/g/claude/tw-hold — brief.md 修正 v1.5（任務書 v1，2026-11-30，Opus）

## 起因
1810 和成的 brief：val_card 走 PB 路線、`fwd_prices` 為 None、price_levels 的 `sup_px` 為 None → `build_brief` 的 `row()` 遇到任一欄位例外就整行寫「無資料（缺 檔名）」，誤報缺檔。機械基準又硬用 PE（近四季 EPS 3.6 幾乎全是 2026Q1 一次性 3.64）→ +37% 失真。雷達本身已依類型選路線（1810＝景氣循環→PB，合理價 17.87）。

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py` 的 `build_brief`（724 行起到函式結束）
- `tests/test_stock_pack.py` 的 brief 相關測試
- 匯出兩包對照欄位：`python "d:/g/claude/ai talk/tools/export_pack.py" 2317 "d:/g/claude/tw-hold/_tmp_2317"`、同法 1810 → `_tmp_1810`；只讀其中 `analysis/val_card.json`、`analysis/price_levels.json`、`brief.md`。結束前刪 `_tmp_*` 資料夾與 zip。

## 規格（Opus 定，不准改）
1. `PACK_VERSION = "v1.5"`；brief 標題改 `（brief v2）`。
2. **缺值逐欄處理**：檔案不存在才寫「無資料（缺 <檔名>）」；檔案在但某欄是 None／NaN → 只有該欄寫「無資料」，同一行其他欄照常輸出（例：`停損參考 12.9；支撐 無資料；壓力 18.8`）。
3. **`## 機械基準（非雷達建議）` 整段改寫**（val_card 的 `fwd_prices` 不是 None 就用它，否則用 `prices`；兩者都 None 寫無資料）：
   - 第 1 行：`起點：雷達合理價（中）{fair}，較現價 {+y%}`（fair 取 1 位小數，百分比 1 位，用未捨入值算）
   - 第 2 行：`算法：{路線說明} {base_name} {base} × 倍數 {mults[1]}（{metric}，窗口 {window}）`，路線說明＝用前瞻時「前瞻」、否則「近四季」或（metric 為 pb）「淨值」
   - 第 3 行：`倍數區間（調整只能在此內）：便宜 {mults[0]}～偏貴 {mults[2]}`
   - 若用的是 `prices` 且 `fwd_note` 有值：第 4 行 `前瞻：未計算（{fwd_note}）`；若用 `fwd_prices` 且 `prices` 也有：第 4 行 `參考（近四季）：合理價 {prices.fair}，較現價 {+y%}`
   - 固定末行：「評等門檻：≥+15% 買進、0～15% 中立、<0 減碼（由使用技能的 AI 判斷是否偏離此基準）」
   - **刪除**原本用 multiples_summary P50 相乘的兩行（multiples_summary 仍在「EPS 與倍數」段列出）。
4. **EPS 不穩旗標**：在「EPS 與倍數」段近 8 季 EPS 那行之後加一行，條件任一成立就寫 `⚠ EPS 不穩：{原因}；可能有一次性損益或循環波動，目標價宜標低信心`，都不成立不寫：
   - 近 8 季有任一季 EPS < 0（原因「有虧損季」）
   - 近 8 季最大單季 > 其餘 7 季絕對值中位數 × 3，且該中位數 > 0（原因「{季別} 單季 {值} 遠高於其他季」）；中位數為 0 時改判「最大單季 > 其餘季最大值 × 3」
5. 「資料截止」段的「估值路徑」行加企業分類：`估值路徑：{route}（{display_type}；非金融業）`。

## 測試（tests/test_stock_pack.py，名稱照寫；改既有 brief 測試只限版本字樣與被刪的「前瞻：」行）
- `test_brief_base_uses_radar_fair_2317`：2317 brief 有 `起點：雷達合理價（中）248.8`（取 val_card fwd_prices.fair 1 位小數，從同包讀出比對，不寫死）。
- `test_brief_base_pb_route_1810`：1810 brief 起點＝val_card prices.fair 1 位小數，算法行含「淨值」與「每股淨值」，有「前瞻：未計算」。
- `test_brief_partial_none_1810`：1810 brief 的價位行含「停損參考 12.9」且不含「缺 price_levels」。
- `test_brief_eps_unstable_flag`：1810 brief 有「⚠ EPS 不穩」；2317 沒有。
- 原 `test_brief_mechanical_base_2317` 刪除（被上面取代）；`test_brief_missing_files` 保留。

## 不准做
- 只改 `build_brief`（與它用到的小工具）、`PACK_VERSION`、測試檔；不改 build_pack 其他部分、不碰 `streamlit_app.py`、`app/ai_kit/`、`ai talk/`。
- 不 stash／reset／checkout；只 add `app/stock_pack.py tests/test_stock_pack.py collab/from-sonnet-brief15.md`。不跑全套、不開背景程序。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_stock_pack.py tests/test_ai_kit.py -q
```
預期：全過（stock_pack 22＝19−1＋4；ai_kit 5）。

## 回報：`collab/from-sonnet-brief15.md`
完成項／commit／PROOF 數字／1810 與 2317「機械基準」段原文、1810 價位行與 EPS 不穩行原文／需要決定的事。commit 結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`；不 push。
