# 【tw-hold】長波段 v2 第 2 階段回報（Sonnet，2026-11-29）

- 完成項
  - 步驟 1：填完 `app/swing_v2_view.py`、`reference/history.py` 的 `long_v2_line`（含 `_REASON`），實作 `tests/test_swing_v2_view.py` 全部 18 個測試並移除 skip。
  - 步驟 2：`streamlit_app.py` 接上 swing_v2_view（BACKTEST_NOTES["swing"] 整段換掉、`_swing_page()` 改版、NAV 分派、`_history_section(title=)`、推薦回顧表格加「動作」「報酬」欄與 `fmt_pct`）。
  - 步驟 3：`rebuild.yml`（下載加兩檔、長波段 v2 步驟、失敗變紅步驟）、`write_history.py` 的 `live()` 改寫 long_v2、本機產出 `data/derived/swing_v2.json` 並 commit。
- commit
  - 3f91d4a 步驟 1　96da199 步驟 2　a7ff53b 步驟 3（本報告另一個 commit）
- 測試數字：test_swing_v2_view 18 passed、test_swing_v2 17 passed、test_history 10 passed（三檔合計 45 passed）；全套 1729 passed／1 failed／4 skipped。
  - 唯一失敗：`tests/test_app_smoke.py::test_三清單分頁都有標題`。它斷言長波段頁有 header 含「長波段候選池」，新頁標題是 subheader「長波段」，不含該字樣。任務書禁改既有測試，所以未動，見下方「需要 Opus 決定」。
- `+38` 計數：改前 4、改後 2（長波段段的 `+38.49%`／`+38.80%` 已消失；剩下是其他頁的 +38.6%、+38.1%）
- swing_v2.json：asof 2026-11-27（selfhost 日線最新到這天，已是最新交易日）；濾網 bear（0050 92.40 < 105.19）
  - X3：ytd.ret +99.32%、holdings 0、next_open 買 0／賣 0、would_buy 1 檔（signals 只有 1 檔）
  - X2：ytd.ret +45.08%、holdings 1、買 0／賣 0
  - L1：ytd.ret -15.11%、holdings 0、買 0／賣 0
  - 以真檔跑 `long_v2_line`：n=0（空手、無買賣，note 為濾網中）
- 自行採用的小疑問
  1. 標題用 `st.subheader("長波段")`、小標用 `st.markdown("#### ...")`、表格上方小標用粗體 markdown；任務書只寫「標題」「小標」，未指定元件。
  2. `filter_banner` 的「60」文字用 `meta.filter.ma` 的值（缺才用 60），測試預期不變。
  3. 主策略「明天開盤要買／要賣／目前持股」三個小標是我加的粗體文字（版面規格未寫小標文字）。
  4. 今年已結算交易為空時，expander 內顯示「今年還沒有結算的交易」。
  5. `write_history.py` 的 `long_v2_line` 失敗只攔 ValueError（照任務書）。
  6. 工作目錄的 `app/streamlit_app.py`、`rebuild.yml` 本來就是 CRLF（git autocrlf），我保持原樣編輯；git 側正常。
- 需要 Opus 決定的事
  1. 既有測試 `test_三清單分頁都有標題` 與新頁標題衝突（長波段頁沒有「長波段候選池」）。選項：(a) 把該測試的期望字串改成「長波段」（建議，一行）；(b) 新頁標題改成含「長波段候選池」字樣（與框架版面「標題 長波段」衝突，不建議）；(c) 該測試只對長波段頁改查 subheader。建議 (a)。
