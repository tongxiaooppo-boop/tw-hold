# from-sonnet brief v5
## 完成項
- stock_pack.fetch_gnews（5 秒逾時、不重試、不丟例外、opener 可注入）；build_pack 加 news_fetch（None＝不抓，manifest.gnews=未抓；失敗＝missing）。
- build_brief：brief v5、「新聞標題」段（重大訊息後、同業前）、近 3 年年度自由現金流行、README 第 7 點與 basis 清單、讀法來源對照。
- 呼叫端：streamlit_app.py 與 ai talk/tools/export_pack.py 傳 news_fetch=fetch_gnews。
- 6 個新測試；既有測試連動修改：brief v4→v5 字串、test_brief_sections_and_size 的段落數 16→17（新增一段的必然結果）。
## commit hash
見 git log 最新一筆（commit 後填入對話回覆）。
## PROOF_CMD 最後一行
1 failed, 46 passed（唯一失敗為既有 test_brief_partial_none_1810）
## 冒煙輸出
新聞段：抓取時間 2026-12-01T14:35；查詢「中聯資源 9930 when:30d」；共 2 則；gnews={'status': 'ok', 'query': '中聯資源 9930 when:30d', 'fetched_at': '2026-12-01T14:35', 'n': 2}
## 需要決定的事
- ai talk 資料夾不是 git repo，export_pack.py 的修改（加 news_fetch）未進任何 commit，僅存在檔案中。
- 年度 FCF 取 period_end 月份＝12 的列；fetch_gnews 會排除日期在 now 之後的項目（避免時區造成未來日期），規格未提，自行採用。
