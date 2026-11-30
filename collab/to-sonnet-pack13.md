【tw-hold】D:/g/claude/tw-hold — 個股 AI 數據包 v1.3 瘦身（任務書 v1，2026-11-30，Opus）

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py` 全檔（705 行；重點 1–60、136–165 README、223–263 put／prices_adj、265–306 per／chips／margin／revenue、372–378 macro_global、433–442 ours_parq）
- `tests/test_stock_pack.py` 全檔

## 規格（Opus 定，不准改）
1. `PACK_VERSION = "v1.3"`（模組 docstring 的 v1.2 一起改）。
2. **刪除 `basis/macro_global.csv`**：移除 `macro_global()` 與其 `safe(...)` 呼叫（已由 `analysis/market.json` 取代）。
3. **只留最近 N 列**（依日期排序後取尾）新增模組常數並使用：
   ```python
   TRIM_ROWS = {"basis/prices_adj.csv": 250, "basis/per.csv": 250, "basis/chips.csv": 250, "basis/margin.csv": 120}
   REVENUE_MONTHS = 60     # basis/revenue.csv 只留最近 60 個月（依 month）
   ```
   prices_adj 的 `last_price["date"]` 仍取完整資料的最後日期（裁切不影響 stale 判斷）。manifest 該檔的 `note` 加一句「只留最近 N 列」。
4. **`analysis/multiples_hist.json` 改成 `analysis/multiples_hist.csv`**：用 `put()` 寫 CSV，欄位只留
   `month, date, price_adj, eps_ttm, eps_fwd, bvps, pe, pe_fwd, pb, valid_pe, valid_pe_fwd, valid_pb, n_est_ttm, n_est_fwd, pe_exchange`（去掉 ticker、excluded、bvps_src；**excluded=True 的列直接不輸出**），中文欄名寫進 cols_zh，date_col="month"，note 放原本的說明文字＋rule_version。`analysis/eps_revision.json` 不動。
5. **新增純函式**（模組層級，不碰 I/O）：
   ```python
   SUMMARY_MONTHS = 60
   SUMMARY_MIN_N = 12
   def multiples_summary(mh: pd.DataFrame, months: int = SUMMARY_MONTHS) -> dict:
       """近 months 個月（以 mh.month 最大值往回含本月共 months 個月）有效值的倍數分位。
       有效：pe 用 valid_pe==True、pe_fwd 用 valid_pe_fwd==True、pb 用 valid_pb==True，且值非 NaN、excluded 非 True（欄不存在視為 False）。
       回傳 {"window_months": months, "start_month": "YYYY-MM", "end_month": "YYYY-MM",
             "pe": {"p25":x,"p50":x,"p75":x,"n":k}, "pe_fwd": {...}, "pb": {...}}
       分位用 pandas quantile（預設 linear），四捨五入 2 位；n < SUMMARY_MIN_N 時 p25/p50/p75 為 None、n 照填。"""
   ```
   build_pack 用同一份 multiples_hist（讀 derived parquet）呼叫它，以 `jdump("analysis/multiples_summary.json", ..., rule_note="近 5 年月末倍數分位（只用有效值）；AI 報告定目標價倍數用 p50")` 輸出。失敗走 `safe()`。
6. README（`_readme`）同步：multiples_hist 改 CSV、新增 multiples_summary 一行；prices_adj「約 1,200 曆日」改「最近 250 交易日（長期價格看 multiples_hist 的 price_adj）」；chips／per／margin／revenue 標保留期間；刪 macro_global 字樣（全檔 grep `macro_global` 應為 0）。

## 測試（加在 tests/test_stock_pack.py，名稱照寫）
- `test_multiples_summary_basic`：合成 60 個月、pe=1..60 全有效 → pe.p50==30.5、n==60、start/end 月正確。
- `test_multiples_summary_window_and_validity`：72 個月，前 12 個月 pe=1000（應被窗口排除），窗口內 5 列 valid_pe=False（不計入）→ n==55。
- `test_multiples_summary_min_n`：只有 5 個有效 pb → pb.p50 is None、pb.n==5。
- `test_build_pack_v13_layout`（用 2317 本機資料，比照既有 test_build_pack_layout）：無 `basis/macro_global.csv`；有 `analysis/multiples_hist.csv`、`analysis/multiples_summary.json`、無 `analysis/multiples_hist.json`；chips／per／prices_adj ≤250 列、margin ≤120、revenue ≤60；multiples_hist.csv 無 ticker 欄。
- 既有 `test_build_pack_layout` 的 `"v1.2"` 改 `"v1.3"`，其他既有測試不准改斷言。

## 不准做
- 不改其他檔（`streamlit_app.py`、`ai talk/` 底下任何檔、`pack_proof.py` 都不碰）；不改 put／jdump 簽名。
- 不 stash／reset／checkout；只 `git add` 自己改的兩個檔＋回報檔。暫存檔、一次性腳本放 tw-hold 內並在結束前刪掉。
- 規格看不懂或與程式衝突 → 停下寫進回報，不要自行發揮。

## PROOF_CMD（Opus 會重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_stock_pack.py -q
```
預期：全部 passed（既有 9 個＋新 4 個）。再跑全套 `python -m pytest -q -x` 須全過（目前約 1784 passed）。

## 回報：寫 `collab/from-sonnet-pack13.md`，欄位固定
完成項（逐條對規格編號）／commit hash／測試數字（PROOF 與全套）／需要決定的事（沒有寫無）。不貼程式碼。commit 訊息結尾加 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`，commit 前確認 `git config user.email` 是 GitHub 隱私信箱。完成後**不要 push**。
