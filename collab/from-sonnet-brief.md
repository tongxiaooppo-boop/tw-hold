# from-sonnet-brief（v1.4 brief.md＋格式壓縮）

## 完成項（對規格編號）
1. PACK_VERSION="v1.4"。
2. build_brief／BRIEF_MAX_CHARS 已加；build_pack 在 manifest、README 產出後呼叫，寫入 out["brief.md"]，manifest.files 追加一列（source=build_brief）並重寫 manifest。build_brief 例外時記 missing，不影響整包。
3. 10 段標題依序照寫，缺檔／缺欄位該行「無資料（缺 檔名）」。
4. jdump 與 checklist.json 改用 _compact（無縮排、separators、遞迴 _round_floats 4 位）；put 的 float 欄 round(4)。
5. README 開頭加「先讀 brief.md…」段（標題行之後）。
6. export_pack.py 未動。

## commit
見最後回覆。

## PROOF
`python -m pytest tests/test_stock_pack.py -q` → 19 passed。

## 2317 brief.md
2442 字元（上限 6000）。機械基準兩行原文：
前瞻：前瞻 EPS 20.2（期間 2026Q1–2026Q4，含估計 1 季）× pe_fwd P50 12.3 = 248.6，較現價 +13.5%
近四季：近四季 EPS 16.6 × pe P50 12.7 = 211.1，較現價 -3.6%

## 需要決定的事（小疑問已自行採用）
- checklist.json 也改成緊湊格式（規格只提 jdump，但測試要求 analysis 下任一 .json 無縮排；manifest.json 仍維持縮排）。
- 「營益率」qf 無單季比率欄，用 ttm_op_income／ttm_revenue 自算（近四季）；毛利率用 qf.gross_margin（近四季）。
- 「未達項目」取 checklist summary 的「缺口」；超過 5 項寫「…等 N 項」，N＝缺口總數（非剩餘數）。價值軌 未達 6 但缺口只有 5 項（summary 與 counts 不一致，來自 checklist.summarize，未動）。
- 名單判定：持股 in_list＝持股；候補（likely_in／as_if_rebalanced_today）標「候補」；revenue_watch 任一期 in_list 算「月營收成長」。
- 市場段兩行是依筆數對半切（不是依分組）。
- 金融業判斷：company.industry 含「金融」。
