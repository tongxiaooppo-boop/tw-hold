【tw-hold】D:\g\claude\tw-hold — brief「估值材料」＋下載區 v4.0（任務書 v1，2026-12-01）

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py` 第 170–180 行、480–490 行、820–850 行
- `app/ai_kit_view.py`（全）
- `tests/test_ai_kit.py`（全）
- `tests/test_stock_pack.py` 第 170–230 行
- 技能已由 Opus 寫好並 commit（`83dc5ba`），**不准改** `app/ai_kit/*.md`。

## 規則
- 在主目錄工作，不建 worktree；禁 stash／reset／checkout；只 `git add` 自己改的檔。
- 暫存檔只能放 `D:\g\claude\tw-hold\collab\tmp_sonnet\`，結束前刪掉。
- 不確定就停下，寫進回報「需要決定的事」，不要摸索其他檔案。

## 要做的事
### 1. `app/stock_pack.py` brief 段落（820–850 行）
- 標題 `## 機械基準（非雷達建議）` 改成 `## 估值材料（雷達模型的一種意見，不是目標價起點）`。
- 第一行 `起點：雷達合理價（中）X，較現價 Y` 改成 `雷達合理價（中）：X，較現價 Y`（數字算法不變）。
- `倍數區間（調整只能在此內）：便宜 a～偏貴 c` 改成 `雷達倍數：便宜 a／合理 b／偏貴 c`（b＝`mu[1]`）。
- 「算法」「前瞻：未計算」「參考（近四季）」三行不變。
- 缺資料那行 `起點：{_NODATA}（缺 val_card.json）` 改成 `雷達合理價（中）：{_NODATA}（缺 val_card.json）`。
- **刪掉** `評等門檻：…` 那一行。
### 2. `app/stock_pack.py` 兩處說明文字
- 175 行 README 字串與 487 行 rule_note 的「AI 報告定目標價倍數用 p50」改成「AI 報告保守劇本倍數取 P25～P50」。
### 3. `app/ai_kit_view.py`
- `KIT_FILES` 標籤：`技能 A（簡易版）`、`技能 B（完整版）`。
- 第 26 行 caption 改成：`簡易版：下載 A＋技能 A（免費 ChatGPT 也可以）。完整版：下載 B＋技能 B，可以接在簡易版同一個對話，也可以單獨開新對話。先看使用說明書。`
### 4. 測試
- `tests/test_stock_pack.py`：`_BRIEF_HEADS` 第 3 項換新標題；`起點：雷達合理價（中）` 的斷言改成 `雷達合理價（中）：`；新增斷言 brief 不含「評等門檻」「機械基準」「起點：」；新增斷言 2317 的 brief 有一行以 `雷達倍數：便宜 ` 開頭且含「／合理 」「／偏貴 」。
- `tests/test_ai_kit.py`：
  - `test_skill_split` 改成：A 有 `## 6.` 且沒有 `report.json`；B 有 `report.json`、`## 7.`。
  - 新增 `test_shared_block_identical`：A、B 兩檔中 `<!-- 共用規則開始` 到 `<!-- 共用規則結束 -->`（含標記）的文字完全相同。
  - 新增 `test_no_rating_words`：A、B、guide 三檔都不含 `買進（`、`中立（`、`減碼（`、`評等門檻` 四個字串（「不寫評等（買進／中立／減碼）」這句不會被擋；技能裡提到舊標題「機械基準」是允許的，不要檢查它）。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_ai_kit.py tests/test_stock_pack.py -q
```
預期：全部 passed，0 failed（本機有 bundle，skip 數應為 0）。另外跑全套 `python -m pytest tests -q --deselect "tests/test_consistency.py::test_畫面不含舊名詞"` 也要 0 failed。

## 完成後
1. commit（訊息用中文，結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`），不 push。
2. 寫 `collab/from-sonnet-v40brief.md`，欄位：完成項／commit hash／PROOF 數字（passed／failed／skipped）／全套數字／需要決定的事。不貼程式碼。
