# from-sonnet-eventgate
- 完成項：div_seam_suspects、_ignore_keys、--block 旗標（漏記／接縫／錯日三類，輸出 event_div_seam.csv、event_date_shift.csv）；workflow 閘門步驟去掉 continue-on-error 並加 --block；9 個新測試＋test_事件閘門擋發佈。
- commit：見 git log 最新一筆（eventgate）
- PROOF：第一段 49 passed；第二段「事件未結案：漏記 0／除權息接縫 0／疑似錯日 0（已忽略 4）」EXIT=0
- 偏離框架或自行採用的小決定：無偏離。「已忽略」數含三類合計（_probe1206 為 4）。接縫忽略也以 (ticker,date) 比對。
- 需要 Opus 決定的事：無
