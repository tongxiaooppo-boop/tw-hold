# T-030 回報（Sonnet）
- 完成項：fetch_inst_flow.py 加 plan_days／REFETCH_DAYS／--days／INST_FLOW_DAYS、覆寫前比對 notice、失敗保留舊值、更新 docstring；chip_flow_evening.yml 加 inst_days input 與 env；tests 新增 4 個測試
- commit hash：見 git log（最新一筆）
- PROOF 輸出最後一行：13 passed
- 需要決定的事：無（沒有舊檔且全部抓取失敗時沿用原「這次沒有新增」訊息並直接返回）
