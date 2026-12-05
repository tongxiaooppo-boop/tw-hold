# from-sonnet-eventgaps2（T-074 第二步）
完成項：find_suspects 改為 (prev_date,date] 區間內有事件即不可疑；新增 reference/event_gap_ignore.csv（4 筆）；main() 讀 ignore、shares 缺檔傳 None、輸出寫在 in-dir；selfhost_datapack.yml 「還原」後加偵測步驟；新增 2 測試、test_near_event_reported 改成事件在 date 後一天（11-20）。
PROOF：14 passed；偵測器「可疑 0 筆」「已忽略 3 筆」；yaml ok。
需要決定：本機資料不加 ignore 時只有 3 筆被標（1418、6131、6172），2348 2015-12-15 本機沒被標（可能該日區間內已有事件或資料不同），故顯示已忽略 3 而非 4；ignore 檔仍保留 4 筆，無害。

## 第 2 次修正
find_suspects 改算 residual=close/(prev_close×區間內 resolve_events 去重後 factor 乘積)，residual 超出 hi/lo 才可疑；輸出加 window_factor、residual。測試改/增：halt_window（factor 2.0）、unrelated_event_in_window_still_flagged。PROOF：15 passed；已忽略 4 筆、可疑 0 筆。
