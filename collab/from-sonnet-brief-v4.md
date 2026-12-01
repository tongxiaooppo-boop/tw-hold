# from-sonnet brief v4
完成項：brief 標題改 v4；新增「## 獲利來源與現金流（近 8 季）」（業外占稅前＋⚠、歸母占比＋⚠、股本與股數＋股本變動⚠、單季營業／自由現金流，金融業照規格不適用）；_BRIEF_HEADS 與段數 15；讀法補對照；新增 6 個 v4 測試。
commit hash：見 git log 最新一筆
PROOF_CMD 最後一行：1 failed, 35 passed（失敗為既有 test_brief_partial_none_1810，未動）
自行採用的小決定：欄位缺（如無 ocf 欄）以該季 — 處理；股本變動比例以 (max-min)/max 計；股數找不到寫「加權股數 無資料」；自由現金流若 capex 缺則該季 —。
需要 Opus 決定的事：無
