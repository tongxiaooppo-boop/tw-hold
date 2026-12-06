# from-sonnet-CW1（2026-12-06）

## 完成項
- 6 支 workflow 最後一步加失敗保底 artifact（tw-swing daily／fin_fast；tw-hold revenue_watch／selfhost_collect／openapi_daily／pcf_retry）；global_macro 只補 job timeout。
- tw-swing daily.yml push 改重試 3 次。
- openapi_daily：上傳步驟加 id: upload，預告快照失敗寫 unsaved=1，artifact 條件含 `steps.upload.outputs.unsaved == '1'`。
- 抓取步驟 step timeout、pcf_retry／global_macro job timeout 全補。
- 兩 repo 各新增 tests/test_workflow_guard.py。
- commit：tw-swing 72a712b；tw-hold 見 git log 最新一筆（未 push）。

## timeout 定值（M＝近 10 次成功最大耗時，分鐘；公式 max(ceil(3M),5)，≤job−3）
| 步驟 | M | 定值 | job timeout |
|---|---|---|---|
| swing daily fetch_watchlist | 0.15 | 5 | 45 |
| swing daily fetch_full_delivery | 0.08 | 5 | 45 |
| swing daily fetch_revenue | 0.17 | 5 | 45 |
| swing fin_fast official_fast | 1.87 | 6 | 15 |
| hold openapi_daily selfhost_openapi_daily | 0.72 | 5 | 15 |
| hold revenue_watch revenue_mops_collect | 0.12（6 次成功） | 5 | 30 |
| hold selfhost raw_prices | 1.02（3 次） | 5 | 60 |
| hold selfhost chips | 1.57（3 次） | 5 | 60 |
| hold selfhost stophalt | 0.05（3 次） | 5 | 60 |
| hold selfhost events --official | 1.00（3 次） | 5 | 60 |
| hold selfhost events --official-act | 0.73（3 次） | 5 | 60 |
| hold selfhost forecast_snapshot | 0.03（3 次） | 5 | 60 |
Job timeout（hold）：pcf_retry retry M=0.35 → 10；global_macro gate M=0.58、fetch M=1.85 → 各 10。

## 測試數字
- PROOF：tw-swing 10 passed EXIT=0；tw-hold 20 passed EXIT=0。
- 全套：tw-swing 1214 passed EXIT=0；tw-hold 1952 passed／4 skipped EXIT=0。

## 自行採用的小疑問
- 任務書寫「pcf_retry、global_macro 的 job」，測試要求「每個 job」，故把兩支裡所有 job（含 gate、notify-failure）都加 timeout-minutes: 10。notify-failure 沒有成功歷史，直接用下限 10。
- selfhost_collect 只有 3/10 次實際跑收集（其餘被 guard 跳過），M 取該 3 次。
- artifact 路徑：selfhost_collect 列 Release 上傳清單 11 個檔＋data/derived/selfhost_status.json；openapi_daily 列上傳步驟涉及的 8 個 openapi_* 檔（含 fetch log）；pcf_retry 為 data/pcf。
- pcf_retry artifact 步驟放在 retry job 最後（notify-failure job 之前）。
- tw-hold 多數 workflow 是 CRLF，已保持 CRLF。

## 需要決定的事
- selfhost_collect 的 artifact 可能達百 MB 級（parquet 全量），失敗時上傳會佔 artifact 儲存；若不要可改只存 selfhost_status.json。
- step timeout 被觸發時該步變失敗；daily.yml 那三步後面非 always() 的步驟會被跳過（commit 步驟是 always() 仍會跑）。這是任務書指定的行為，僅提醒。

## 修正輪 1（Opus 退回：公開 repo artifact 會外流私有資料）
- tw-hold：移除 openapi_daily／selfhost_collect／pcf_retry 的失敗保底 artifact；openapi_daily 預告快照那行還原原文、拿掉 `id: upload`；三支的 step／job timeout 保留；revenue_watch 保底保留。
- pcf_repair.yml：修補前備份改傳私有 DATA_REPO 的 Release `pcf-backup`（建 release 若不存在，再用 release_put.py put），不再用 upload-artifact。
- tests：保底清單只剩 revenue_watch；新增 `test_公開repo不另存私有資料`（白名單只有 revenue_watch.yml）。
- tw-swing：daily.yml 三個抓取步驟加 continue-on-error（含註解）；timeout 測試順帶斷言。
- 測試：tw-swing PROOF 10 passed、全套 EXIT=0；tw-hold PROOF 18 passed、全套 1950 passed／4 skipped EXIT=0。
- 注意：pcf_repair 的 release_put.py put 我沒實跑（不准 dispatch），僅照指示寫入。
