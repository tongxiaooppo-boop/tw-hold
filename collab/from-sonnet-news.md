# from-sonnet-news（重大訊息進雷達）

## 完成項
- §1 資料檔規格：OK（欄位、去重、排序、365 天滾動）
- §2 reference/material_news.py：OK
- §3 scripts/collect_material_news.py：OK
- §4 rebuild.yml 新增步驟：OK（放在「因子表 → derived-latest release」之後）
- §5 app/stock_pack.py：OK（DERIVED_PARQUETS、basis/news.csv、manifest.news_coverage、README、brief 段、讀法）
- §6 測試：OK（test_material_news.py 11 個、test_stock_pack.py 新 5 個）

## commit
見 git log（訊息：重大訊息進雷達：每日收集上市／上櫃 OpenAPI＋TSD 種子、brief 近 90 天段）

## PROOF
51 passed, 1 failed（唯一失敗：既有 test_brief_partial_none_1810，資料相依）

## 需要 Opus 決定／注意的事
1. 讀了任務書範圍外的 stock_pack.py 第 205–295、695–740 行（為了看 put/safe/manifest 組裝），未讀其他檔。
2. 改了 test_stock_pack.py 既有 test_brief_sections_and_size 的預期值：新增一段使 `## ` 段數 15→16，且 _BRIEF_HEADS 加入新標題（否則必失敗）。
3. brief「涵蓋不足 90 天」：N>0 時加在第一行（「資料涵蓋…列最新 N 則：」）尾；N=0 時加在「近 90 天無重大訊息」行尾。
4. 無
