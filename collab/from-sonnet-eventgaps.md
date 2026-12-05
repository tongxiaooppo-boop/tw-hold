# from-sonnet-eventgaps（T-074 第一步）
完成項：reference/manual_corp_actions.csv（僅 8101）、scripts/selfhost_manual_events.py、scripts/selfhost_event_gaps.py、接入 selfhost_adjust（PRIORITY manual:5＋main merge）與 resolve_splits（讀 corp 後 merge）、tests/test_selfhost_event_gaps.py（7 個）。
PROOF：pytest 12 passed；偵測器可疑 11 筆。8101 不在清單；1529、6131、6222、2314 都在清單。
其他可疑：1418 x2、1538、2323、2348、3067、6172。其中 1418 2017、1529、1538、2314、2323 的 near_event 有值（事件差一天）。
resolve_splits 乾跑：8101 2024-11-19 cap_reduction m=None pf=0.2，沒有報錯。
需要決定的事：
- 偵測器用 isin 型日期完全比對；事件差一天的（near_event 有值）仍列為可疑，這是設計。
- event_gap_suspects.csv 已被 gitignore（data/selfhost 底下），沒有 commit。
