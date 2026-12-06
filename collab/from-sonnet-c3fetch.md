# 回報：階段 C 抓取三件（任務書 v2026-12-06e）

- 完成項：第 1 步 T2（in_window＋晨班可寫）、第 2 步 K24（stophalt --out／--merge-from／prefer_old／GITHUB_OUTPUT、openapi_daily 兩個新步驟與下載清單、selfhost_collect 先合併再抓）、第 3 步 K8（recheck_window.py、raw_prices／chips 的 --force 與更正列數、selfhost_collect 舊日重驗步驟）；測試全數照任務書名稱加入。
- commit：見 git log 最新一筆，標題「抓取：舊日定期重驗＋停止買賣每日快照＋月營收18日晨班寫入（K8／K24／T2）」
- PROOF 輸出：第一段 129 passed、EXIT=0；第二段（本機日期 2026-12-06）印 `2025-10-26 2025-11-08`（相差 13 天、結束日早今天 393 天）。
- 偏離框架或自行採用的小決定：
  - `python -m reference.recheck_window` 在根目錄可直接跑，未改成腳本路徑。
  - `_gh_output` 寫入用 `f"{key}={val}" + "\n"`（避免換行字元問題，行為相同）。
  - count_changed 對含 date 的鍵先 to_datetime 再合併，避免型別不同配不到。
  - 新測試用的輔助函式 `_stop_df`、`_idx` 為測試內部小工具。
- 需要 Opus 決定的事：無
