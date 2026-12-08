# 【tw-hold】個股查詢頁：現價連點 3 次更新盤中成交價（v1 2026-12-08）

工作目錄：`D:\g\claude\tw-hold`（直接在主目錄、main 分支做）。

## 紀律
- **只准讀下面列的檔案與行數**；不確定就停下回報，不要摸索、不要讀 PRD。
- **不准改** `app/live_quote.py` 的常數、類別欄位、函式簽名與 docstring，**不准改** `tests/test_live_quote.py`。覺得框架有問題就停下回報。
- 禁 `git stash／reset／checkout／rebase／push`；commit 只 `git add` 自己改的檔；不 push（Opus 驗收後才推）。
- 測試不准真的連網（一律用假的 get／fetcher）。不准用網路搜尋。
- 暫存檔、一次性腳本只准放 `D:\g\claude\tw-hold\collab\_tmp_live\`，結束前刪掉。檔案一律 UTF-8 無 BOM、不用 PowerShell 寫檔。
- 最多停下問 2 次；欄名不同但意義明確的小疑問自行採用並在回報註明。

## 要讀的檔案
- `app/live_quote.py`（整檔，框架）
- `tests/test_live_quote.py`（整檔，預期值）
- `app/streamlit_app.py`：1682–1710（`@st.fragment` 範例）、2053–2167（`_val_card`、`_valuation_block`）、2170–2180（`_risk_table` 開頭）、2683–2693、2759–2765、920–945（`.val-price` 樣式一帶）
- `app/val_view.py`：140–160（PriceView 欄位）、199–215（`asof_line`）、276–285（`card_view` 的 price_sub）、545–550
- `app/valuation.py`：258–360（`hold_stop`）、361–402（`risk_levels`）
- `tests/test_valuation.py`：205–225、330–360（既有寫法）
- `tests/test_app_smoke.py`：100–115、525–560（AppTest 寫法）
- 找 `val_view` 既有測試檔：`grep -ln "val_view" tests/*.py`，只讀其中最相關的一支的前 60 行學寫法

## 背景（已定案，不用再判斷）
個股查詢頁估值速覽的現價是前一交易日收盤。使用者要一個**隱藏**功能：在現價數字上 5 秒內連點 3 次，就抓一次證交所盤中成交價，整張估值卡跟價格有關的數字一起換。只在個股查詢頁生效。沒有成交價時維持收盤價並說明。全站 30 秒只對外打一次。

## 步驟 1：填 `app/live_quote.py`
照每個函式的 docstring 實作，讓 `tests/test_live_quote.py` 全過。

## 步驟 2：`app/valuation.py` 加現價覆寫
- `risk_levels(px, price: float | None = None)`、`hold_stop(px, price: float | None = None)`。
- 給了 `price`（有限且 > 0）就取代原本「最後一列 close」當現價；週 K、週 ATR、大量區、停損線的算法**完全不動**。沒給或不合法＝現況。
- 其他呼叫端（`app/stock_pack.py`）不改。
- 測試加在 `tests/test_valuation.py`：
  - `test_risk_levels_現價覆寫`：同一份 `_ohlcv()`，`price=90.0` 時 `rk["price"] == 90.0`、`rk["watr"]` 與不覆寫時相同、`rk["stop"] == 90.0 - va.STOP_WATR_MULT * rk["watr"]`。
  - `test_risk_levels_覆寫值不合法照舊`：`price=None／0／-1／float("nan")` 結果與不帶參數相同。
  - `test_hold_stop_現價覆寫`：`_flat_fri()`，`price` 給一個比線低的值 → `hd["price"]` 等於該值、`hd["dist"] == hd["line"]/該值 - 1`、`hd["line"]` 與不覆寫時相同。

## 步驟 3：`app/val_view.py` 文字
卡片 dict 可能多一個鍵 `card["px_live"] = {"date": "YYYY-MM-DD", "time": "HH:MM"}`（只有套用盤中價時才有）。
- `card_view` 的 `price_sub`：有 `px_live` → `"盤中成交價（MM/DD HH:MM）"`；沒有＝現況。
- `asof_line`：有 `px_live` → 那一段是 `"現價 YYYY/MM/DD HH:MM 盤中"`；沒有＝現況。
- 545–550 那列 `("現價", …, "原始收盤")`：有 `px_live` → 第三格 `"盤中成交價 HH:MM"`。
- 新增 `live_note(q, px_date: str | None) -> str | None`（`q` 是 `live_quote.LiveQuote` 或 None；`px_date` 是卡片的 `"YYYY/MM/DD"`，取 `MM/DD`；None 時省略日期那幾個字）：
  - None、OK → None
  - NO_TRADE → `"尚無新成交（HH:MM 查詢），仍是 MM/DD 收盤價"`（HH:MM 取 `q.fetched_at` 的時分）
  - ERROR → `"抓不到盤中價，仍是 MM/DD 收盤價"`
  - NOT_FOUND → `"查不到這檔的盤中報價，仍是 MM/DD 收盤價"`
  - BUSY → `"30 秒內只能更新一次，N 秒後再試"`（30 取 `live_quote.COOLDOWN_S`、N＝`q.wait_s`）
- 測試（加在既有的 val_view 測試檔）：`test_price_sub_盤中`、`test_asof_line_盤中`、`test_live_note_各狀態`（上面五種各驗一次完整字串）、`test_沒有px_live文字不變`。

## 步驟 4：`app/streamlit_app.py` 接線
1. `@st.cache_resource` 的 `_live_throttle()` 回 `live_quote.Throttle()`。
2. `_val_card(d, code, live=None)`：
   `px2, applied = live_quote.with_live_price(inputs["px"], live)`；`build_card(**{**inputs, "px": px2})`；
   **回傳的 `inputs` 不改**（河流圖照舊用收盤日線）；`applied` 時 `card["px_live"] = {"date": live.trade_date, "time": live.trade_time[:5]}`。
   2967 行那個呼叫端不改（不帶 live）。
3. `_valuation_block(..., live_ok: bool = False)`；只有 `_stock_page`（2686 行）傳 `live_ok=True`。
   - `live = st.session_state.get("_px_live", {}).get(code) if live_ok else None`，傳給 `_val_card`。
   - `live_ok` 時，現價那一格改成可點的按鈕：把原本一整段 `body` 在 `val-price` 那個 div 前後切成兩段 markdown，中間放按鈕；`live_ok=False` 時輸出與現況逐字相同。
   - 按鈕放在一個 `@st.fragment` 函式 `_px_live_button(code, price_text)`：`st.button(price_text, key="_px_live_btn", type="tertiary")`。被點到時：
     `clicks, fire = live_quote.click_step(st.session_state.get("_px_clicks", []), time.monotonic())`，存回 `_px_clicks`；
     `fire` → `st.session_state["_px_live"] = {code: _live_throttle().get(code, live_quote.fetch)}`，然後 `st.rerun()`（整頁重跑）。沒 `fire` 不做別的事。
   - `val_view.live_note(live, card["px_date"])` 有字就用 `<div class="val-sub">` 顯示在 `price_sub` 下面。
4. 樣式（加在 `.val-price` 那一帶）：`.st-key-_px_live_btn button` 看起來要跟 `.val-price` 一模一樣（同字型大小粗細、同顏色變數、無邊框、無背景、padding 0、min-height 0、靠左、`cursor:default`、`touch-action:manipulation`），hover／focus／active 都不變色、不出現外框。顏色只准用現有 `var(--thc-…)`，不新增色票（`tests/test_theme_tokens.py` 會擋）。
5. `_risk_table`：`card.get("px_live")` 有值時，`va.risk_levels(d["px"], price=card["price"])`、`va.hold_stop(d["px"], price=card["price"])`；否則現況。
6. 2760 行頁尾那句 `"不即時抓單股資料（PRD 明定的紅線）。"`：`card` 有 `px_live` 時改成 `"已手動更新一次盤中成交價（HH:MM），其餘都是收盤後數據。"`，後面的字不動；沒有＝現況。
7. 測試加在 `tests/test_app_smoke.py`（都不連網）：
   - `test_個股頁_現價是按鈕`：帶 `code=2330` 開頁，找得到 key `_px_live_btn` 的按鈕、無例外。
   - `test_個股頁_連點三次才抓`：monkeypatch `app.live_quote.fetch` 成回 `LiveQuote("2330", OK, price=<收盤價+10>, trade_date=<比 bundle 最後一天晚一天>, trade_time="10:15:00", fetched_at=…)` 的假函式並計數；點 2 次 → 計數 0；點第 3 次 → 計數 1、頁面出現「盤中成交價」與「已手動更新一次盤中成交價（10:15）」。測試間要清掉 `_live_throttle` 的快取（`st.cache_resource.clear()` 或直接 monkeypatch `_live_throttle`）。
   - `test_個股頁_沒有成交價維持收盤`：假 fetch 回 NO_TRADE → 頁面出現「尚無新成交」、沒有「盤中成交價（」。
   - `test_多軌體檢頁_現價不是按鈕`：到用 2967 行那個呼叫端的分頁，找不到 `_px_live_btn`。
   若 AppTest 環境沒有 bundle 讓個股頁走不到估值卡，照該檔既有測試的做法（既有 fixture／monkeypatch）處理；做不到就停下回報，不要自己造一套。

## 不准做
- 不改 `screener/val_card.py`、`app/river.py`、`app/stock_pack.py`、`app/feature_catalog.py`、任何 workflow。
- 不加依賴、不改 `requirements.txt`（`requests` 是 streamlit 附帶的，雲端 12/8 實測可用）。
- 不改既有測試的預期值；既有測試因這次改動變紅就停下回報。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest -q -p no:cacheprovider tests/test_live_quote.py tests/test_valuation.py tests/test_app_smoke.py tests/test_theme_tokens.py; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest -q -p no:cacheprovider; echo EXIT=$?
```
預期：兩條都 `EXIT=0`；第二條通過數 ≥ 2074＋新增測試數、0 failed。

## 回報格式（寫在最後訊息，不貼程式碼）
- 完成項：步驟 1–4 各一行
- commit：hash＋訊息
- 測試數字：兩條 PROOF_CMD 的最後一行與 EXIT
- 自行採用的小決定：
- 需要決定的事：
