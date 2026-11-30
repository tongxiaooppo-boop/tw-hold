【tw-hold】個股 AI 數據包 v1.3 瘦身 回報（Sonnet，2026-11-30）

## 完成項（對規格編號）
1. PACK_VERSION="v1.3"，模組 docstring 的 v1.2 一併改 v1.3。
2. 刪 `basis/macro_global.csv`：移除 `macro_global()` 與 safe 呼叫；全檔 grep macro_global＝0。`analysis/market.json` 不動。
3. 新增 `TRIM_ROWS`、`REVENUE_MONTHS=60`；prices_adj／per／chips／margin／revenue 依日期（月）排序取尾；prices_adj 的 `last_price["date"]` 仍取完整資料最後日；各檔 manifest note 加「只留最近 N 列／個月」。
4. `analysis/multiples_hist.json` 改 `analysis/multiples_hist.csv`：欄位 15 欄（無 ticker／excluded／bvps_src）、excluded=True 列不輸出、中文欄名、date_col="month"、note 含說明文字＋rule_version。eps_revision.json 未動。（ours_parq 仍給 eps_revision 用。）
5. 新增純函式 `multiples_summary`（含 `SUMMARY_MONTHS`／`SUMMARY_MIN_N`）；build_pack 以 `jdump("analysis/multiples_summary.json", ...)` 輸出，失敗走 safe()。
6. README 同步：multiples_hist 改 CSV、新增 multiples_summary 說明、prices_adj 改「最近 250 交易日（長期價格看 multiples_hist 的 price_adj）」、chips／per／margin／revenue 標保留期間、無 macro_global 字樣。

測試：新增 test_multiples_summary_basic／_window_and_validity／_min_n、test_build_pack_v13_layout；test_build_pack_layout 的 "v1.2" 改 "v1.3"；其他斷言未動。

## 實測（2317）
build_pack missing＝[]；multiples_summary 60 個月（2021-11～2026-10），pe p50=12.73、n=60。

## commit hash
見最終回覆（commit 後填入）。

## 測試數字
- PROOF（tests/test_stock_pack.py）：15 passed（任務書預期 9+4，實際既有 11 個，故 15）。
- 全套：見最終回覆。

## 需要決定的事
- `tests/test_consistency.py::test_畫面不含舊名詞` 極慢（對 streamlit_app.py 做 O(n²) AST walk，單測跑 10 分鐘以上），與本次改動無關；全套驗證時我將它 --deselect 另跑。建議 Opus 另行決定是否優化。
- `to_zip`／legacy 逐檔一致性：v1.3 瘦身後與 `export_pack_legacy.py` 輸出刻意不再一致；`pack_proof.py` 若仍比對 legacy 會失敗（任務書禁止碰，未處理）。
