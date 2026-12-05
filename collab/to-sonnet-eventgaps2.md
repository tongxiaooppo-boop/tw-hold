【tw-hold】D:\g\claude\tw-hold — 任務書 T-074 第二步：偵測器去誤報＋接進資料包排程（v1，2026-12-05，Opus）

## 背景（Opus 已逐筆核實第一步的 11 筆）
- 7 筆誤報：事件登記在停牌期間（prev_date 與 date 之間），還原其實正確（1418 2017、1529、1538、2314、2323、3067、6222）。
- 4 筆股數沒變、停牌後真實重新定價，不是漏記：1418 2015-08-21、2348 2015-12-15、6131 2019-04-10、6172 2021-10-26。
- 真漏記只有 8101（已在 manual）。

## 只准讀
- `scripts/selfhost_event_gaps.py`（全檔）
- `tests/test_selfhost_event_gaps.py`（全檔）
- `.github/workflows/selfhost_datapack.yml` 第 120–130 行

## 要做
1. `find_suspects`：「有事件」改成 **該檔在 (prev_date, date] 區間內有任何事件**（含 manual）就不算可疑（取代原本只比同一天）。near_event 欄保留。
2. 新檔 `reference/event_gap_ignore.csv`（UTF-8 無 BOM），欄 `ticker,date,reason`，放上面 4 筆，reason 寫「股數未變、停牌後重新定價，Opus 2026-12-05 核實」。`main()` 讀它（檔不存在當空），輸出前把 ticker＋date 在 ignore 裡的列剔除；印「已忽略 N 筆」。`find_suspects` 介面不變（ignore 在 main 處理）。
3. `main()`：`--in-dir` 底下沒有 `shares.parquet` 時 shares 傳 None（不報錯）；輸出路徑改成寫在 `--in-dir` 底下（`<in-dir>/event_gap_suspects.csv`）。
4. `selfhost_datapack.yml`：在「還原」步驟之後加一步：
   ```yaml
   - name: 漏記事件偵測（只警告）
     if: steps.stamp.outputs.skip == 'false' && steps.same.outputs.skip == 'false'
     continue-on-error: true
     run: python scripts/selfhost_event_gaps.py --in-dir "$M"
   ```
   其他不准動。
5. 測試（新增，名稱照寫）：
   - `test_event_inside_halt_window_not_flagged`：事件日在 prev_date 與 date 之間（非交易日）→ 0 筆。
   - `test_ignore_list_applied`：用 tmp_path 造 in-dir（raw／corp_actions parquet＋ignore csv，monkeypatch ignore 路徑）跑 main → 輸出檔 0 列。
   - 既有 `test_near_event_reported` 若因規則改變失敗，改成事件在 date **之後**一天（仍可疑、near_event 有值），不准刪測試。

## 不准
- 不准改上面沒列的檔、不准動 cron、不准打網路、不准 push。暫存檔放 tw-hold 內並刪掉。禁 stash／reset／checkout；只 add 本任務的檔＋回報檔。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost_event_gaps.py tests/test_resolve_splits.py -q && PYTHONIOENCODING=utf-8 python scripts/selfhost_event_gaps.py && python -c "import yaml;yaml.safe_load(open('.github/workflows/selfhost_datapack.yml',encoding='utf-8'));print('yaml ok')"
```
預期：測試全過；偵測器印「可疑 0 筆」與「已忽略 4 筆」；yaml ok。

## 完成後
commit（「漏記事件偵測器：停牌區間內事件不算可疑、忽略清單、接進資料包排程（T-074 第二步）」，結尾 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`），不 push。寫 `collab/from-sonnet-eventgaps2.md`：完成項／commit／PROOF 最後幾行／需要決定的事。不貼程式碼。
