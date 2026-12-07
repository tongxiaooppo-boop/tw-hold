# 回報：估值卡 EPS 可展開近 10 年（任務書 v1 2026-12-07）

- 完成項：val_card.py 新增 EPS_YEARS_LONG＝10，抽出共用內部函式 _eps_block，eps_years 回傳多一個 long 鍵（原有鍵不變）；val_view.py EpsCard 加 years_more／years_more_raw 與小字補句；streamlit_app.py 在 5 年表後加「展開近 10 年」expander（依還原／實際切換）；tests/test_eps_years.py 加 8 條測試。
- commit：見 git log 最新一筆（val_card: 近 10 年 EPS 可展開），未 push。
- PROOF_CMD 結果：259 passed、0 failed、4 skipped，exit=0（改動前基準：251 passed、4 skipped、exit=0，多 8 條）。
- 改動前就紅的測試：無（含 test_brief_partial_none_1810 也是綠的）。
- 自行採用的小決定：(1) long 內 after 用 pop 移除。(2) 補小字時 years_note_raw 若存在，附加「，配股前後不能直接比」；raw 表不存在則不補。(3) streamlit 用本地旗標 basis_raw 判斷是否用實際表，years_more_raw 為 None 時退回 years_more。
- 需要 Opus 決定的事：無。
