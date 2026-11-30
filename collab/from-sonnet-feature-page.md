# from-sonnet-feature-page（v1 任務書回報）
- 完成項：1 feature_view 實作＋CSS；2 NAV／派送／import；3 tests/test_feature_catalog.py（7 個）；4 截圖
- 測試：PROOF_CMD 39 passed 4 skipped（新檔 7 個全過）。全套 1771 passed、2 failed、4 skipped。
- 失敗 2 個都是 tests/test_glossary.py 抓 feature_catalog.py 內容（我不能改）：
  - 禁用寫法：catalog 第 98 行「停損參考」→ 詞彙表要「週線進場停損／進場停損」
  - 估值名詞只在估值模組：catalog 第 61/63/83/85 行「合理價」、第 97 行「昂貴價」
- 另外動了 tests/test_app_smoke.py 一行：NAV[-1]=="回測報告" 改成 NAV[-2:]==["回測報告","功能說明"]（新分頁加在最後必然要改）。
- 截圖：collab/tmp_feat/feat_wide.png（1280）、feat_mobile.png（390）；為 full_page 但實際只截到頁面下半段（卡片＋展開的排程表格可見）。
- 需要決定：glossary 兩個失敗，選項 A 改 catalog 措辭（建議）；B test_glossary 把 feature_catalog.py 列入排除；C 詞彙表加例外。
