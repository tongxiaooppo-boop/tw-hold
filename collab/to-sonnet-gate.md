# 任務書：寫入前資料品質閘門（D15／D16／D17）— v2 2026-11-30（sol 審一輪：採 #2 #3 #4，#1 不採——真資料上萬列，0.1% 退縮檢查與 E5 不衝突，`check_dataset` 不動）

> 兩個 repo 各一份同內容（tw-hold、tw-swing 的 `collab/to-sonnet-gate.md`）。先做 A（tw-hold），commit 後再做 B（tw-swing）。
> 框架（函式簽名、常數、docstring 規則）已由 Opus 寫好並 commit：**不准改簽名、常數名、規則**；覺得規則有問題就停下回報（每任務最多停 2 次）。小疑問（欄名不同但意義明確）自行採用並在回報註明。

## 只准讀的檔案

- A：`D:/g/claude/tw-hold/scripts/selfhost_gate.py`（全檔）、`scripts/selfhost_events.py` 第 40–60 行（COLS）、第 390–460 行（fetch_fm_reduction／_save_red）、`tests/test_gates.py`（看測試寫法）
- B：`D:/g/claude/tw-swing/src/twswing/data/watchlist.py`（全檔）、`src/twswing/data/snapshot.py`、`scripts/fetch_watchlist.py`、`tests/test_watchlist.py`

## 禁止

- 不准改 workflow、cron、其他腳本；不准 stash／reset／checkout；只 `git add` 自己改的檔。
- 不准上網抓資料（測試全用假資料；PROOF 只讀本機已有檔）。
- 暫存檔只能放各 repo 的 `collab/tmp_gate/`，結束前刪掉。
- python 一律 `PYTHONIOENCODING=utf-8`；檔案 UTF-8 無 BOM；不用 PowerShell 寫檔。

---

## A. tw-hold：公司行為事件閘門

1. 實作 `scripts/selfhost_gate.py` 的 `corp_actions_checks(live, base)`，照 docstring 的 E1–E6、W1–W4。
   「改值」補充：同鍵新舊 factor **一邊有限、一邊非有限（NaN/inf）也算改值**；兩邊都非有限不算。`check_dataset` 對 corp_actions 的既有檢查不動。
2. 接進 `main()`：在 `for name, fn in DATASETS.items()` 迴圈裡，`name == "corp_actions"` 時呼叫，errors 併 `errs`、warnings 併 `warns`。其他資料集不動。
3. 修 `scripts/selfhost_events.py` 的 `fetch_fm_reduction`：某檔 FinMind 回 **空 list**、而該檔「原本有減資事件」時——**保留 `rows` 裡的舊列、不更新 `done[t]`**，印 `::warning::{t} 減資查詢回空、保留舊的 N 件`。「原本有」＝ `rows`（FM_RED）有該檔，**或** `OUT`（corp_actions.parquet）有該檔 `source == "fm_reduction"` 的列（`build()` 會依 done 刪 OUT 的 fm_reduction 列，所以不更新 done 才保得住）。OUT 在迴圈前讀一次即可。回非空時行為不變（以最新查詢為準）。
4. 新測試檔 `tests/test_selfhost_gate_ca.py`（名稱照抄，預期如下）：
   - `test_ca_clean_passes`：base＝live（3 列合法 ex_div，factor＝ref/prev）→ errors＝[]、warnings＝[]
   - `test_ca_missing_column`：live 缺 factor → errors 恰 1 條含「factor」
   - `test_ca_new_bad_factor_blocks`：新列 factor 分別為 0、inf、100 → 各自 errors 有 E2
   - `test_ca_new_bad_ticker_or_type_blocks`：新列 ticker "12345"／type "foo" → E2；type "ex_other:x" → 不擋、warnings 有 W4
   - `test_ca_formula_mismatch_blocks`：新列 prev 100、ref 90、factor 0.95 → E3
   - `test_ca_old_bad_row_only_warns`：base 與 live 同一列 factor 0 → errors＝[]、warnings 有 W3
   - `test_ca_few_changes_warn`：3 個同鍵改值 → errors＝[]、W1
   - `test_ca_mass_change_blocks`：21 個同鍵改值 → E4
   - `test_ca_lost_keys`：base 多 6 個 source="twse_ex" 的鍵 → E5；改成 6 個 source="fm_reduction" → 不擋、也不出 W2
   - `test_ca_duplicate_key_blocks`：live 同鍵兩列 → E6
   - `test_ca_base_none`：base=None、live 合法 → errors＝[]
   - `test_gate_main_blocks_bad_corp_actions`（tmp_path 建 base/live 目錄，live corp_actions 新增一列 factor 0）→ `main([...])` 回 1，status json `gate_ok` 為 false
   - `test_fm_reduction_empty_keeps_old`（monkeypatch `_fm` 回 []、`FM_RED`／`FM_RED_DONE`／`OUT` 指 tmp_path、`time.sleep` 改 no-op）→ FM_RED 舊列還在、`done[t]` 沒變
   - `test_fm_reduction_empty_keeps_out_only`：舊事件只在 OUT（FM_RED 沒有該檔）→ 回空後 `done` 沒有新增 t；接著 `build()` 後 OUT 該事件仍在
5. **真資料量測（必做，結果寫進回報）**：用本機 `data/selfhost/corp_actions.parquet` 跑 `corp_actions_checks(live, live)`（base＝自己）。預期 errors＝[]；記下 W3 數字。再跑 `corp_actions_checks(live, None)`（全部當新列）記下 E2／E3 各違反幾列、哪些 type。**若 base=None 的違反列 > 0，列出前 10 筆（ticker date type prev ref factor source），不要改門檻，照實回報。**

PROOF_CMD（A）：
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest -q tests/test_selfhost_gate_ca.py tests/test_gates.py tests/test_run_gate.py tests/test_selfhost_events_daily.py
```
預期：`test_selfhost_gate_ca.py` 14 passed，其他檔原本數量全過、0 failed。再跑全套 `python -m pytest -q` 0 failed。

## B. tw-swing：處置股快照閘門

1. 實作 `src/twswing/data/watchlist.py` 的 `clean_source_frame`、`prev_source_counts`、`judge_source`，照 docstring。
2. 改 `scripts/fetch_watchlist.py` 的來源迴圈：`df = parse(raw)` 後 → `df, problems = wl.clean_source_frame(df)` → 補 source／fetch_date／tls_verified 欄 → `reason = wl.judge_source(name, df, problems, prev)`（`prev = wl.prev_source_counts(today)` 在迴圈前算一次）。`reason` 為 None → 照舊進 `ok_names`；否則 `failures.append(f"{name}: {reason}")`、印 `[FAIL] {name}: {reason}`，**但 df 仍 append 進 frames**（乾淨列進合併表；最後寫不寫檔仍由 `write_snapshot` 的護舊規則決定：既有檔失敗來源較少就不覆蓋）。其餘邏輯不動（`write_snapshot` 的 failed 清單由 failures 取冒號前名稱，照舊）。
3. 新測試檔 `tests/test_watchlist_gate.py`：
   - `test_placeholder_row_dropped`：`parse_twse_notice([{"Number":"0","Code":"","Name":"","NumberOfAnnouncement":"0","TradingInfoForAttention":"","Date":"","ClosingPrice":"0","PE":"0"}])` → clean 後 0 列、problems＝[]
   - `test_disposal_nat_is_problem`：處置 2 列，其中 1 列 end_date NaT → clean 1 列、problems 1 條含「解析失敗 1 筆」
   - `test_start_after_end_is_problem`：→ 該列丟、problems 1 條含「起日晚於迄日」
   - `test_missing_column`：拿掉 end_date 欄 → 空表、problems 含「缺欄」
   - `test_prev_source_counts`：tmp_path 放 2026-11-26、2026-11-27 兩份快照，before=2026-11-28 → 回 11-27 那份的各 source 列數；佔位列不算；before=2026-11-26 → {}
   - `test_judge_source`：problems 非空 → 字串以「解析：」開頭；clean 0 列＋prev 31 → 含「疑似空回應」；clean 0 列＋prev 0 → None；clean 0 列＋prev 4 → None
   - `test_fetch_watchlist_marks_failed_source`（monkeypatch `fetch_json` 與 `WATCHLIST_DIR`→tmp_path、`taipei_today` 固定；TPEx 處置回含 NaT 期間的列；**當天無舊檔**）→ main 回 1，寫出的 parquet `sources_failed` 含「TPEx 處置」，乾淨列有寫入
   - `test_fetch_watchlist_keeps_complete_old`：同上但當天已有一份 0 失敗來源的舊檔 → main 回 1、舊檔內容不變
4. **真資料量測（必做，寫進回報）**：對 `data/watchlist/` 全部既有快照跑 `clean_source_frame`（依 source 分組），報告：每個 source 被丟的佔位列數、NaT／起>迄列數（預期佔位列＝每檔 1 列 TWSE 注意、其他 0）。

PROOF_CMD（B）：
```
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest -q tests/test_watchlist_gate.py tests/test_watchlist.py
```
預期：`test_watchlist_gate.py` 8 passed、`test_watchlist.py` 12 passed。再跑全套 0 failed。
注意：tw-swing push 前要 `git pull --rebase`（bot 每天推資料）——**但你不要 push**，只 commit，push 由 Opus 做。

---

## 回報（寫 `D:/g/claude/tw-hold/collab/from-sonnet-gate.md`，欄位寫死，不貼程式碼）

```
## A tw-hold
- commit：
- PROOF：（貼 pytest 最後一行）／全套：
- 真資料 base=自己：errors＝ W3＝
- 真資料 base=None：E2 列數＝（依 type）E3 列數＝；前 10 筆：
- 自行採用的小疑問：
## B tw-swing
- commit：
- PROOF：／全套：
- 真資料量測：（每 source：佔位列／NaT／起>迄）
- 自行採用的小疑問：
## 需要 Opus 決定的事
```
