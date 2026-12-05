# 股神認證 v1 回報
- 完成項：1) build_buffett.py（兩檔輸出、防呆、--limit）；2) rebuild.yml 加「股神認證」步驟（commit 步驟 git add data/derived/ 已涵蓋）；3) app：_buffett_block（個股頁）、_buffett_rank_section（估值排行頁）、glossary 白名單 1 條；測試新增 test_build_buffett.py（3 項）與 smoke 4 項。
- PROOF_CMD build 行：已寫 buffett_checks.json：股票 1995、資料不足 486、認證 50；buffett_list.json：50 檔，建卡失敗 0
- pytest（4 檔）：111 passed, 4 skipped；全套：1854 passed, 4 skipped, 0 failed
- 需要 Opus 決定的事：無（股票數 1995／資料不足 486 與預期差 1，在 ±5 內）
