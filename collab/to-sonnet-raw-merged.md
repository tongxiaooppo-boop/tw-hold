# 【tw-hold】長波段 v2 改讀「合併後原始價」— 任務書 v1（2026-12-01，Opus）

專案：`D:/g/claude/tw-hold`（主目錄直接做，不開 worktree）

## 背景（一句話）
長波段 v2 直接讀週收集 `selfhost-data/raw_prices.parquet`（每週只更新一次），`asof＝min(adj, raw, 0050)` 被拉回上週五。
合併程式 `selfhost_daily_merge.py` 每天已經把「週收集＋每日 OpenAPI」原始價接好（`$M/raw_prices.parquet`），但沒發佈。
使用者定的原則：**下游讀發佈層，不直接讀收集的半成品**。

## 要讀的檔案（只准讀這些）
- `.github/workflows/selfhost_datapack.yml` 第 95–175 行
- `.github/workflows/rebuild.yml` 第 95–153 行
- `screener/swing_v2/live.py`（全檔，114 行）
- `scripts/selfhost_daily_merge.py` 第 40–60、440–460 行（確認合併後 raw_prices 的欄位）
- `scripts/selfhost_adjust.py` 第 160–200 行（確認 `--in-dir $M` 會不會改寫 `$M/raw_prices.parquet`）
- `tests/test_swing_v2.py`（找 load_prices_long 相關測試當樣板）

## 框架（Opus 定死，不准改介面）
1. **發佈**：`selfhost_datapack.yml`「發佈」步驟，在上傳 `merge_manifest.json` **之前**加一行
   `gh release upload datapack-selfhost "$M/raw_prices.parquet#raw_prices_merged.parquet" --clobber`
   ——若 `gh release upload` 的 `#` 只改顯示名不改檔名，就先 `cp "$M/raw_prices.parquet" "$M/raw_prices_merged.parquet"` 再上傳。發佈後 Release 上的資產名必須是 `raw_prices_merged.parquet`。
   - 先確認：`selfhost_adjust.py --in-dir $M` 若會覆寫 `$M/raw_prices.parquet` 成還原價 → **停下回報**（不要自己找替代）。
   - 「內容沒變，不重做」那條路徑不用動（舊檔仍在 Release 上）。
2. **下載**：`rebuild.yml`「下載自建事件表＋日線＋股數」那步之後，新增一步（`continue-on-error: true`，同樣 env GH_TOKEN／GH_REPO）：
   重試 3 次 `gh release download datapack-selfhost -D data/selfhost -p raw_prices_merged.parquet --clobber`；失敗只印 `::warning::`。
3. **live.py**：`load_prices_long` 讀原始價改成
   - `selfhost_dir/raw_prices_merged.parquet` 存在、欄位齊全、且最大日 ≥ 週收集 `raw_prices.parquet` 最大日 → 用 merged；
   - 否則用週收集 `raw_prices.parquet`（現行行為），印 `[WARN] 合併原始價缺或較舊，改用週收集`。
   - `info` 新增 `"raw_source": "merged" | "weekly"`；其他 info 欄位、回傳長表欄位都不變。
   - 週收集 `raw_prices.parquet` 仍是必要檔（缺 → MissingInput，維持現狀）。
   - merged 缺 `value`／`chg` 等必要欄位 → 視同「缺」，走週收集，不 raise。
   - 更新模組 docstring 的「輸入檔」段。
4. `build_swing_v2.py` 若有把 info 寫進 `_meta` 的白名單，就加 `raw_source`；沒有白名單就不動。

## 測試（新增到 `tests/test_swing_v2.py`，名稱照寫）
- `test_raw_merged_preferred`：merged 最大日 > weekly → `info["raw_source"]=="merged"`、`raw_last` 為 merged 最大日。
- `test_raw_merged_older_falls_back`：merged 最大日 < weekly → `"weekly"`。
- `test_raw_merged_missing_cols_falls_back`：merged 缺 `chg` → `"weekly"`，不 raise。
- `test_raw_merged_absent_falls_back`：沒有 merged 檔 → `"weekly"`。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_swing_v2.py tests/test_selfhost_datapack.py -q
```
預期：全過，含上面 4 個新測試名稱。另跑全套 `python -m pytest -q -x`（排除 `tests/test_consistency.py::test_畫面不含舊名詞`，單測太久）回報數字。

## 不准做
- 不改排程／cron、不改 `selfhost_daily_merge.py`／`selfhost_adjust.py` 的邏輯、不動其他讀 `raw_prices.parquet` 的程式（ETF、resolve_splits）。
- 不 push、不碰 Release、不 stash／reset／checkout；只 `git add` 自己改的檔。
- 暫存檔只放 `D:/g/claude/tw-hold/collab/tmp_raw_merged/`，結束前刪掉。
- 不確定就停下回報（每任務最多停 2 次）。

## 回報（寫 `collab/from-sonnet-raw-merged.md`，欄位固定，不貼程式碼）
- 完成項／commit hash（每步一個 commit，訊息中文、結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`）
- `selfhost_adjust --in-dir` 是否改寫 `$M/raw_prices.parquet`（是／否＋行號證據）
- 合併後 raw_prices 欄位清單
- PROOF_CMD 與全套測試數字
- 需要 Opus 決定的事
