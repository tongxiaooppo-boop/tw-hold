# 回報：長波段 v2 第 1 階段（任務書 v3）

## 完成項
- 步驟 1：engine／features／strategies 照抄搬入（engine 加 keep_open 與快照欄位、rank 只算一次；Panel 加 volume；X2／X3／L1 加 watch、scan_note、streak），前 8 個測試實作。
- 步驟 2：live.py（load_prices_long／load_revenue_live／load_0050_live／names）、build_swing_v2.py（build／main），其餘測試全實作，17 個無 skip。
- 步驟 3：research/swing_v2_parity/parity.py（A、B 兩段），`.gitignore` 加 `research/swing_v2_parity/sh/`；下載線上輸入並跑完；build_swing_v2.py 實跑成功（swing_v2.json 未 commit）。

## commit
- eb2582c 步驟 1 搬引擎與策略
- e047ef3 步驟 2 線上資料、產生器、其餘測試
- 4124f42 步驟 3 parity.py ＋ .gitignore ＋ live.py 代號後綴修正

## 測試數字
- test_swing_v2：17 passed
- 全套：1712 passed、4 skipped（既有）、0 failed

## parity 表
A 同輸入（nav 逐日差 0.0、逐筆交易完全相同、ret 與 yearly_N5.json 相符、keep_open 版 nav 相同）
| 策略 | 年 | ret | 基準 | 筆數 | 基準 n |
|---|---|---|---|---|---|
| X2 | 2025 | +40.95% | +40.95% | 41 | 41 |
| X2 | 2026 | +45.08% | +45.08% | 43 | 43 |
| X3 | 2025 | +34.60% | +34.60% | 47 | 47 |
| X3 | 2026 | +99.32% | +99.32% | 35 | 35 |
| L1 | 2025 | +53.37% | +53.37% | 16 | 16 |
| L1 | 2026 | -13.39% | -13.39% | 28 | 28 |

B 線上輸入（asof 2026-11-27；容許 |差| ≤ 3%、Jaccard ≥ 0.80，六格皆 OK）
| 策略 | 年 | A ret | B ret | 差 | A 筆 | B 筆 | Jaccard |
|---|---|---|---|---|---|---|---|
| X2 | 2025 | +40.95% | +40.07% | -0.88% | 41 | 40 | 0.88 |
| X2 | 2026 | +45.08% | +45.08% | 0.00% | 43 | 43 | 1.00 |
| X3 | 2025 | +34.60% | +34.60% | 0.00% | 47 | 47 | 1.00 |
| X3 | 2026 | +99.32% | +99.32% | 0.00% | 35 | 35 | 1.00 |
| L1 | 2025 | +53.37% | +53.37% | 0.00% | 16 | 16 | 1.00 |
| L1 | 2026 | -13.39% | -15.11% | -1.72% | 28 | 29 | 0.90 |

2026 期末快照 A、B 相同：X2 持 2412；X3、L1 空手；三者 pending_buys／pending_sells 皆空。

情境覆蓋表（只印不擋）
| 策略 | 年 | 出場原因筆數 | skipped_buys | delist_exits | L1 續抱>120 日 |
|---|---|---|---|---|---|
| X2 | 2025 | ma20 36、end 5 | 0 | 0 | 0 |
| X2 | 2026 | ma20 42、end 1 | 0 | 0 | 0 |
| X3 | 2025 | ma20 42、end 5 | 1 | 0 | 0 |
| X3 | 2026 | ma20 35 | 0 | 0 | 0 |
| L1 | 2025 | ma100 7、stop 2、max_hold 2、end 5 | 0 | 0 | 2 |
| L1 | 2026 | ma100 13、stop 15 | 0 | 0 | 0 |

未被觸發的情境：delist 結算、2026 的 skipped_buys、L1 'rank' 出場（scan_exit）、X 系列 'end' 以外的待賣單在期末快照中皆未出現（期末快照只有 X2 一檔持股）。

build_swing_v2.py 實跑（asof 2026-11-27，0050 收盤 92.40 < MA60 105.19，bear＝True）
| 策略 | ytd.ret | n_trades | prev_year.ret | holdings | next_open 買／賣 |
|---|---|---|---|---|---|
| X3 | +99.32% | 35 | +34.60% | 0 | 0／0 |
| X2 | +45.08% | 43 | +40.07% | 1 | 0／0 |
| L1 | -15.11% | 29 | +53.37% | 0 | 0／0 |

## 自行採用的小疑問
1. 線上 `data/upstream/prices_adj.parquet` 的代號帶 `.TW`／`.TWO` 後綴（且為 categorical），任務書寫「4 碼數字代號」。live.py 先去掉後綴再濾 4 碼；測試的假資料也加後綴以覆蓋。
2. build 的 `prev_year.ret` 取 nav 最後一天 / 本金 − 1（keep_open=False，nav 不含期末賣出成本），與 yearly_N5 同定義（parity A 驗證相符）。
3. `n_trades`（今年）＝已結算筆數＋持有中筆數。
4. watch 的連續天數若超過 3 一律顯示「第 3 天」。
5. `last_ctx` 的 positions 換成快照副本（deepcopy），避免 keep_open=False 時被期末結算清空。
6. load_revenue_live 的 market 欄填 universe 的 market_type。
7. B 段 2026 的 B 版筆數把期末持股計入（keep_open 版無 'end' 筆）以便與 A 的 False 版比對。

## 需要 Opus 決定的事
無。（備註：swing_v2.json 依任務書未 commit；X2 2025 的 B 版少一筆、L1 2026 多一筆，屬 ADX 暖機起點與 shares 停 11/06 的預期差異，未做進一步追查。）
