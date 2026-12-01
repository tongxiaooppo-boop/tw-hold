【tw-hold】任務書：個股頁 AI 報告下載區換成 ai6（技能 A／B 退役）
版本：2026-12-01 v1（Opus）　工作目錄：`D:\g\claude\tw-hold`（直接在主目錄做，不開 worktree）

## 背景（一句）
使用者已定：只留一份技能（ai6 縮減版）＋brief；舊技能 A／B（v4.0，含最高買價、與現行決策衝突）退役；zip 保留當原始數據給人查核。

## 要讀的檔案（只准讀這些；stock_pack 行號是 v5 前的，偏移就用段落標題 grep 定位）
- `app/ai_kit_view.py`（全檔）
- `app/ai_kit/guide.md`（全檔，只為知道要換掉什麼）
- `tests/test_ai_kit.py`（全檔）
- `D:\g\ai6\SKILL_ai6_lite.md`（全檔，新技能本體）
- `app/stock_pack.py`：905–960（「EPS 與倍數」段與「價位」那一行）、1181–1216（重大訊息段）、1350–1356（讀法段來源對照）
- `tests/test_stock_pack.py`：380–438（重大訊息測試樣板）
- `tests/test_stock_pack.py`：218–232
- `app/feature_catalog.py`：95–102

## 要做的事
1. **技能檔**：把 `D:\g\ai6\SKILL_ai6_lite.md` 原樣複製成 `app/ai_kit/skill_ai6.md`（UTF-8 無 BOM，內容一字不改）。`git rm app/ai_kit/skill_a.md app/ai_kit/skill_b.md`。
2. **`app/ai_kit_view.py`**：
   - `KIT_FILES` 改成 `{"skill": ("AI 分析技能 ai6", "skill_ai6.md"), "guide": ("使用說明書", "guide.md")}`；模組 docstring 同步。
   - caption 改：`用法：開新對話（要能上網）→ 貼上技能 → 貼上或拖進 brief.md → 輸入「分析 {代號}」。先看使用說明書。`（`{代號}` 換成實際 code）
   - 下載鈕：`⬇️ 下載 brief.md（給 AI）`（原 A 鈕）、`⬇️ 原始數據包 zip（自己查核用，不必給 AI）`（原 B 鈕）；`files is None` 的提示改「要下載，先按『準備數據包』。」
   - 技能只剩一組 toggle＋下載鈕：`看技能`／`⬇️ 技能`，下載檔名 `skill_ai6.md`。key 用 `_kit_skill_{code}`、`_kit_skill_dl_{code}`。
3. **`app/ai_kit/guide.md`** 全部重寫，≤60 行，白話，包含：
   - 開頭一段：雷達把數字整理成 brief，AI 讀公告、新聞、產業，自己算目標價、給評等。
   - 報告給什麼：評等（偏多／中性／偏空／證據不足）、樂觀／基準／悲觀三劇本目標價附機率與加權、期限 6 或 12 個月；**不給買入價、停損、倉位**；第 1 頁有價格梯（上 AI 目標價、下雷達三價對照）與信心一行。
   - 三個檔案表：brief.md（給 AI）、技能（給 AI）、zip（自己查核，不必給 AI）。
   - 用法 4 步（同 caption），ChatGPT 要打開搜尋。
   - 資料不足時：個別缺寫「未取得」；基準 EPS 撐不起給「證據不足」、不給數字目標價；brief 本身有問題（代號不符、EPS 段整段無資料、股價過期）AI 會只交一頁說明缺什麼，請重新下載。
   - 用量：搜尋＋抓頁最多 15 次、每份約 10 萬 token 以內。
   - 進階：裝成 Claude 技能（檔名改 `SKILL.md`、放資料夾壓 zip 上傳）。
   - 免責一句：報告是 AI 寫的，不是股市雷達的建議也不是投資建議，外部數字請自己點來源核對。
   - **不准出現**：最高買價、失效價、技能 A、技能 B、下載 A、下載 B。
4. **brief 拿掉「價位」行**（決策第 14 項：ai6 上線時拿掉）：`stock_pack.build_brief` 刪掉 `L.append(row("價位", ...))` 那行與只供它用的內部函式；讀法段來源對照的「價格與估值＝val_card、price_levels」改成「價格與估值＝val_card」。`analysis/price_levels.json` 檔本身照產，不動 build_pack。
4b. **brief 兩處小改（12/1 試跑 9911／2454 發現）**：
   - 「EPS 與倍數」段 `pe_fwd：` 那行標籤改成 `pe_fwd（價格÷近 3 季實際＋進行中 1 季估計 EPS，仍是近四季口徑）：`，數字不動；`pe：` 行標籤改成 `pe（價格÷近四季 EPS）：`。（若現行字串不是 `pe：`／`pe_fwd：` 開頭，照實際字串改並在回報註明。）
   - 「重大訊息」段：最新 15 則照舊；另外把近 90 天內**沒排進前 15**、但主旨含 `增資|可轉|轉換公司債|減資|質押|處置|注意|更正|重編|訴訟|申讓|轉讓|私募|背書|資金貸與` 任一字的，依日期新到舊接在後面（標題列 `- 較早的排雷相關：`，最多 15 則）；最後一行 `其餘 N 則未含排雷關鍵字（例行公告）`（N＝近 90 天總數−已列數；N=0 不印）。
   - 測試：`test_brief_pe_labels`（產 brief 斷言兩個新標籤字串在內）、`test_brief_news_risk_overflow`（造 20 則：最新 15 則例行、第 17 則主旨含「可轉換公司債」→ 出現在「較早的排雷相關」下，且有 `其餘 4 則未含排雷關鍵字`）。
5. **`app/feature_catalog.py`** 第 99 行描述改：`AI 分析師報告區：下載摘要 brief／原始數據包／ai6 技能／說明書，交給聯網 AI 寫個股報告`；若 catalog 有 `UPDATED` 欄位，更新成 2026-12-01。
6. **測試**（`tests/test_ai_kit.py` 改寫；名稱照寫）：
   - `test_kit_files_exist`（保留邏輯）
   - `test_skill_matches_ai6_source`：若 `D:/g/ai6/SKILL_ai6_lite.md` 存在，內容與 `skill_ai6.md` 完全相同；不存在就 `pytest.skip`。
   - `test_skill_core_rules`：skill 含 `偏多`、`證據不足`、`不給買入價`（若原文措辭不同，改用原文實際字串並在回報註明）、`15 次`。
   - `test_no_old_terms`：skill 與 guide 都不含 `最高買價`、`失效價`、`技能 A`、`技能 B`、`下載 A`、`下載 B`。
   - `test_brief_name_format`、`test_view_no_heavy_import` 保留。
   - 刪 `test_skill_split`、`test_shared_block_identical`、`test_no_rating_words`、`test_guide_mentions_all`。
   - `tests/test_stock_pack.py`：刪掉 `test_brief_partial_none_1810`（它只測已拿掉的價位行，且寫死會變動的停損值）；新增 `test_brief_no_price_levels_line`：用檔內既有的 `_v3_files`／`_v4` 樣板產 brief，斷言沒有任何行以 `價位：` 開頭。

## PROOF_CMD（Opus 會重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_ai_kit.py tests/test_stock_pack.py tests/test_feature_catalog.py -q
```
預期：全部 passed，0 failed。
再跑全套（排除慢測）：
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest -q --deselect "tests/test_consistency.py::test_畫面不含舊名詞" -p no:cacheprovider
```
預期：0 failed。若有其他測試因 `skill_a`／`技能 A` 字串失敗，照新名稱改該測試並在回報列出。

## 不准做
- 不改技能內容（只複製）；不改 build_pack、不刪 price_levels.json；不改其他頁面。
- 不 push；不加 cron／workflow；不用網路。
- 暫存檔只放 `collab/tmp_sonnet/`，結束前刪。禁 stash／reset／checkout；只 `git add`／`git rm` 自己動的檔。
- 不確定就停下寫進回報（問題一句＋2–3 選項＋建議）。

## 完成後
- 一個 commit：`AI 報告區換 ai6：技能 A／B 退役、說明書重寫、brief 拿掉價位行`，結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`；commit 前確認 `git config user.email` 是隱私信箱 `300864627+tongxiaooppo-boop@users.noreply.github.com`。
- 回報 `collab/from-sonnet-ai6-kit.md`：完成項／commit／兩條 PROOF 最後一行／改到的其他測試／需要決定的事。不貼程式碼。
