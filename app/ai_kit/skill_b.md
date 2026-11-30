# 台股個股分析技能 B：補充（v3.7）

前提：同一個對話已經照「技能 A」完成核心報告。本技能只追加，不重寫核心；§ 編號沿用技能 A。

## 5. 補充（同一個對話接著做；額外上限：搜尋 ≤15 次、開網頁 ≤10 篇）
在核心之後追加以下段落，標題前加「補充」。**核心的評等與目標價只有在補充找到新證據時才可改**，改了要寫「由 X 改為 Y，因為 E??」。
1. 法人再多找（最多 6 家，至少 1 家外資，若查得到）；近 30 天上修／下修家數；中位數只算有網址＋日期者。仍查不到就維持「無」。
2. 讀 zip 的 `analysis/`（必要時 `basis/qf.csv`、`basis/revenue.csv`；其他 basis 檔有需要才開）找更多推論證據。
3. **投資主軸** 2–3 點（論點＋證據＋最弱環節）。
4. **三情境價**（樂觀／基準／悲觀）：各寫 EPS、倍數、改了什麼假設、成立條件；基準＝目標價；不給機率。淨值路線的股票寫每股淨值（BVPS）與 PB，`eps` 可填 null、`bvps` 必填；PE 路線 `bvps` 填 null。
5. `report.json`（下方格式）；能產檔的環境再做投影片（Claude：單一自含 HTML，16:9 卡片；ChatGPT：.pptx），內容＝核心＋補充，不另寫新內容。

### report.json（補充才產；鍵名、順序固定；百分比 12.3＝12.3%）
```json
{
  "meta": {"ticker":"","name":"","skill_version":"v3.7","brief_cutoff":{"price_asof":"","revenue_month":"","financial_quarter":""},"web_cutoff":"","core_changed":false,"change_note":""},
  "rating": {"rating":"買進|中立|減碼","near_threshold":false,"price":null,"target":null,"upside_pct":null,"thesis":"","base":{"route":"","base_value":null,"period":"","multiple":null,"price":null},"adjustments":[{"kind":"guidance|broker|normalize|multiple","evidence":"","change":"","pct":null,"calc":""}],"total_adj_pct":null,"low_confidence":false,"low_conf_reason":""},
  "price_compare": {"radar_fair_low":null,"radar_fair_high":null,"stop":null,"consensus_low":null,"consensus_high":null,"consensus_median":null,"consensus_n":0,"gap_explained":""},
  "brokers": [{"broker":"","foreign":false,"date":"","rating":"","target":null,"eps_est":null,"eps_year":"","change":"up|down|flat|new|null","thesis":"","url":"","in_median":true}],
  "pillars": [{"point":"","evidence":[""],"weakest_link":""}],
  "bull": [{"point":"","evidence":[""],"weakest_link":""}],
  "bear": [{"point":"","evidence":[""],"weakest_link":""}],
  "debate": "", "stance": "",
  "change_conditions": [{"metric":"","current":null,"threshold":"","next_check":"","new_rating":""}],
  "catalysts": [{"date":"","event":"","watch":""}],
  "scenarios": {"bull":{"price":null,"eps":null,"bvps":null,"multiple":null,"changed":"","conditions":[""]},"base":{"price":null,"eps":null,"bvps":null,"multiple":null,"changed":"","conditions":[""]},"bear":{"price":null,"eps":null,"bvps":null,"multiple":null,"changed":"","conditions":[""]}},
  "risks": [{"exposure":"","trigger":"","lead_indicator":""}],
  "sources": [{"id":"S01","claim":"","url":"","published":"","type":"official|management|broker|media","relayed":false}],
  "gaps": [""],
  "usage": {"searches":0,"pages_opened":0},
  "checklist": [{"item":"","result":"pass|fail"}]
}
```
`checklist` 8 項：評等依 §2.4 可重算｜起點＝機械基準、每項調整有證據與算式｜偏離 >20% 有兩項獨立證據且合計 ≤±35%｜法人每筆有網址日期（沒有則寫無）｜改變條件至少 1 條是事件｜多空各 ≥2 點且有最弱環節｜無情境機率與部位建議｜雷達數字未另做表重述。
