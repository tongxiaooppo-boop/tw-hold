# from-sonnet-fetch（v2026-12-06）
- 完成項：1a T-107 short_err＋四支套用；1b T-015 _num/_num_signed 去所有空白；1c T-014 _find_table＋fetch_twse/fetch_tpex 改版當失敗；1d 七個新測試；2a watchlist.fetch_json 重試＋TWCA＋無 verify=False；2b 八個新測試
- commit：tw-hold 5f0c019 fix(selfhost)…；tw-swing cd979ec fix(watchlist)…
- PROOF：(1) tw-hold pytest 145 passed EXIT=0；(2) 1091 865 0；(3) tw-swing pytest 35 passed EXIT=0；(4) 處置 7 True None／上櫃處置 8 True None
- 偏離：short_err 中間用 " … "（含空白，長度 n+3）；SSL 切換不佔重試次數；test_selfhost.py 頂部加 import _retry
- 需要 Opus 決定的事：無
