# 【tw-hold】任務書：前身接續（3718←5371）＋金控財報未到提示 — v2 2026-11-29（sol 審一輪：R1 測試季數、R2 卡片合併後才接、R4 proof 要過 build_card、R5 不補洞）

工作目錄：`D:/g/claude/tw-hold`（直接在主目錄做；禁 stash／reset／checkout，只 add 自己改的檔）。
python 一律 `PYTHONIOENCODING=utf-8`；檔案 UTF-8 無 BOM、不用 PowerShell 寫檔。暫存檔只放 `D:/g/claude/tw-hold/collab/tmp_successors/`，結束前刪掉。不准上網。

## 要讀的檔案（只准讀這些；大檔只讀指定範圍）
- `reference/successors.py`（全）— 框架，docstring 就是規格
- `tests/test_successors.py`（全）— 測試名稱與預期值
- `reference/corporate_actions.py` 300–335 行（report_deadline、HOLDCO、holdco_deadline）
- `screener/detect.py` 95–165 行（data_checks、holdco_pending）
- `screener/val_card.py` 230–275 行（build_card 前段）
- `reference/loader.py` 50–142 行（_read、merge_statements、load_quarterly）
- `app/val_inputs.py` 74–104 行（card_inputs）
- `build_classification.py` 320–345 行（讀 REVENUE 的地方）
- `build_multiples.py` 55–120 行（讀月營收、收盤、per 的地方）
- `build_lists.py` 40–50 行（HOLDCO）

## 不准做
- 不改框架的函式名、參數、常數名與值、dataclass 欄位、測試名稱與預期值。覺得有問題 → 停下回報（格式：問題一句＋2–3 選項＋建議）。
- 不動上面「接入點」以外的讀取者（只在回報列出 `grep -rn "revenue.parquet\|load_quarterly\|prices_raw_close" --include=*.py` 還有誰）。
- 不重跑 build_classification／build_multiples 覆寫 `data/derived/`（那是 CI 的事）。

## 步驟（每步一個 commit）
1. **實作 successors.py 三個函式＋前 9 個 successors 測試**。`apply_panel` 依 docstring。
2. **接入點 1–4**（見 successors.py 模組說明）＋ `test_load_quarterly_3718_real`（本機 `data/upstream` 讀不到 income 就 `pytest.skip`）。
   card_inputs 讀前身用同一個 bundle 物件；前身讀不到就照舊。
3. **金控**：`corporate_actions.holdco_deadline` 實作；`build_lists.HOLDCO` 改成 `from reference.corporate_actions import HOLDCO`（名稱照留給既有程式用）；
   `detect.holdco_pending` 實作（detect.py 加 `from reference import corporate_actions as ca`）；
   `val_card.build_card` 在 `checks = dt.data_checks(...)` 之後：`if financial: c = dt.holdco_pending(str(cls.get("ticker") or ""), q, asof); if c: checks.append(c)`；後 3 個測試。

## PROOF_CMD（三條都要過，輸出貼進回報）
```
cd D:/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest -q -p no:cacheprovider tests/test_successors.py      # 預期 13 passed（真資料那條若 skip 要說明）
PYTHONIOENCODING=utf-8 python -m pytest -q -p no:cacheprovider                               # 預期 全部 passed（原 1730 passed, 4 skipped，加 13 條）
PYTHONIOENCODING=utf-8 python collab/tmp_successors/proof.py
```
`proof.py`（你寫，結束前刪）：`kw = app.val_inputs.card_inputs(code, pd.Timestamp("2026-11-29"), cls, bundle=<build_value_rank.py 的 LocalBundle>)`，再 `card = screener.val_card.build_card(**kw)`（`"missing" in kw` 就停下回報），跑下列各檔並印出：
- **3718**：cls＝`data/derived/stock_class.json` 裡 5371 那筆、`ticker` 改 "3718"（找不到 5371 就停下回報）。印 `card["eps"]["ttm"]` 的 quarters 季別與 eps、`card["reason"]`、`card["tier"]`。預期季別 2025Q4..2026Q3、合計 0.04，reason 不是「財報不足 4 季」。
- **2881**：cls 用 stock_class.json 原本那筆。印 `card["status"]["data"]["items"]`。預期有 `財報未到`／`2026Q3 財報法定期限 11/30，目前用到 2026Q2`（若本機資料 2881 已有 2026Q3，改印 2887 或 2882，回報註明）。
- 再印 `5371` 用 stock_class 原本那筆跑出的 ttm eps，確認前身自己的卡沒變。
- 印 `data/upstream/fundamentals/universe.parquet` 裡 5371、3718 兩列的 `in_mktcap500`（預期 5371 不在或 False）。

## 回報（寫 `collab/from-sonnet-successors.md`，欄位寫死，不貼程式碼）
- 完成項（每步一行）
- commit 清單（hash＋訊息）
- PROOF 三條的輸出數字
- 其他讀同表的程式清單（grep 結果，只列檔名:行）
- 小決定（自行採用的小疑問）
- 需要決定的事（沒有寫「無」）

不要 push。
