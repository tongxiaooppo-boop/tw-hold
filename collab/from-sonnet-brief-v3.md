# from-sonnet-brief-v3
- commit：見 git log（訊息「brief v3：基本資料／現值倍數／逐季毛利營益率／股利／同業／公布時程」）
- 測試：tests/test_stock_pack.py＋tests/test_ai_kit.py 共 37 passed、0 failed；8 個 test_brief_v3_* 都在
- PROOF 兩包 brief 字元數：5493＝3376、2881＝2967（皆 <9000；四段齊、標題 brief v3；2881 逐季毛利率「不適用（金融業）」）
- 自行採用：新段（股利／同業／時程）放在「市場」之後、「讀法」之前；test_brief_sections_and_size 的段數 10 改 14、_BRIEF_HEADS 依序補新段；basis/dividend_recent.csv 欄名用 year／cash／ex_date，中文說明在 manifest columns
- 需 Opus 決定：無
