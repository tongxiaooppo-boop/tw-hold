# from-sonnet-pack（任務書 v2 回報）

完成項：1 stock_pack 實作；2 ai talk/tools/export_pack.py 改薄殼（不在 git）；3 app 按鈕＋_ensure_derived_factors 改 ensure_derived＋feature_catalog 一句。
commit：1321e10（stock_pack）、第二個（streamlit_app／feature_catalog，見 git log）。

PROOF：
1. test_stock_pack.py 單跑：11 passed、0 skipped
2. pack_proof 2317 2377 2881：PASS files=22／22／21，ALL PASS
3. 全套 pytest：1782 passed、4 skipped、2 failed（見下，皆非 stock_pack 邏輯錯）

偏離／採用：
- 文字檔換行：legacy 在 Windows 寫出 CRLF（CSV 與 JSON 都是），為了 byte 一致 build_pack 照平台 os.linesep（雲端 Linux 為 LF）。
- stale 季別檢查的 income 最新季改用 bd._read(filter) 取代整張讀 income.parquet（結果同）。
- INDUSTRY_INDEX 上方註解保留。

需要 Opus 決定（2 件）：
A. tests/test_glossary.py::test_glossary_禁用寫法 紅（31 處）：全部來自 app/stock_pack.py 的 AI 數據包文字（README、欄位中文、rule_note 的 TTM／近四季／PE／停損參考…），任務書要求文字一字不改。建議：glossary 的 EXCLUDE_FILES 加 "app/stock_pack.py": "AI 數據包文字，非畫面"（或你指定其他辦法）。我沒動測試。
B. 全套跑時 test_stock_pack.py::test_build_pack_layout 紅（單跑綠）：tests/test_revenue_watch.py 約 209–221 行的測試呼叫 b._install_preloaded_reader() 後沒還原，bundle_data._read 被永久換掉，之後 prices 讀不到。既有測試污染，與 stock_pack 無關。建議在該測試結尾還原 monkeypatch.setattr(bundle_data, "_read", orig)。我沒動。
