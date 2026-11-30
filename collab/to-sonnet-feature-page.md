【tw-hold】D:\g\claude\tw-hold — 新分頁「功能說明」
版本：v1 2026-11-30（Opus）

## 要讀的檔案（只准讀這些）
- `app/feature_catalog.py`（全檔，內容資料，Opus 定稿；**不准改內容**，測試抓到不一致就停下回報）
- `app/feature_view.py`（全檔，框架：版面規格在檔頭 docstring，三個函式簽名不准改）
- `app/report_view.py` 第 1–120 行（卡片 HTML＋`st.markdown(..., unsafe_allow_html=True)` 的樣板）
- `app/streamlit_app.py` 第 945–1000 行（回測報告分頁的 CSS 區，照這個格式加功能說明用的 class）與第 4066–4075 行、4161–4195 行（NAV 與分頁派送）
- `tests/test_theme_tokens.py`（全檔，知道哪些寫法會被擋）
- `cloudflare/schedule.js`（全檔，測試要解析 `SCHEDULE`）

## 要做的事
1. 實作 `app/feature_view.py` 三個函式（照檔頭版面）。卡片 class 前綴 `thc-feat-`；CSS 加在 `streamlit_app.py` 的 `_CSS` 裡回測報告那段後面，只用既有 `var(--…)` 變數，不新增色。寬螢幕兩欄、手機（≤640px）一欄用 CSS grid＋media query。JOBS 表格用 `st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)`，放在 `st.expander("技術細節：背景排程", expanded=False)` 裡。
2. `streamlit_app.py`：`NAV` 最後加 `"功能說明"`；`main()` 派送加 `elif nav == "功能說明": feature_view.render(st)`；第 29 行 import 加 `feature_view`。其他不動。
3. 新測試 `tests/test_feature_catalog.py`（不 import streamlit_app，NAV 用 regex 從原始碼取，跟 test_theme_tokens 取 `_CSS` 同法；REVENUE_PAGE_ON=False 時排除「月營收」）：
   - `test_每個分頁都有說明`：NAV（排除關閉的月營收）與 `[p["page"] for p in PAGES]` 集合相等，順序相同。
   - `test_鬧鐘時間與schedule_js一致`：解析 schedule.js 的 SCHEDULE（每列 `workflow: "x.yml"`、`times: [..]`，忽略 `/* */` 註解），同一 workflow 的 times 取聯集；JOBS 中 trigger=="鬧鐘" 的 `{檔名: set(times)}` 必須完全相等（兩邊多或少都紅）。JOBS 的 workflow 字串是 `tw-hold/xxx.yml`，比對時取檔名。
   - `test_有cron的workflow都列在JOBS`：`.github/workflows/*.yml` 中含未被註解的 `- cron:` 行的檔，都要以 `tw-hold/<檔名>` 出現在 JOBS。
   - `test_引用的workflow檔存在`：PAGES 與 JOBS 中 `tw-hold/` 開頭的都要存在於 `.github/workflows/`；`tw-swing/` 開頭的只在 `../tw-swing/.github/workflows` 目錄存在時檢查（CI 沒有就 skip 該部分）。
   - `test_trigger值合法`：trigger ∈ TRIGGER_ORDER；非鬧鐘的 times 為空。
   - `test_jobs_rows排序`：鬧鐘在前、手動在後，同組保持原順序，欄名正確。
   - `test_page_card_html跳脫`：summary 含 `<b>` 時輸出是 `&lt;b&gt;`。
4. 本機截圖驗證：`streamlit run app/streamlit_app.py --server.headless true --server.port 8599`（背景），用 `D:\prog\pw-venv` 的 Playwright 開 `http://localhost:8599`，點「功能說明」分頁，存兩張截圖到 `D:\g\claude\tw-hold\collab\tmp_feat\`：寬 1280 與寬 390（手機）。看得到卡片、展開「技術細節」看得到表格。截完關掉 streamlit。截圖保留給 Opus 看（這資料夾不要 commit）。

## 不准做
- 不改 `feature_catalog.py` 的內容、不改其他分頁、不改 workflow／cloudflare。
- 不 stash／reset／checkout；只 `git add` 你改的檔。未追蹤的 `collab/from-cline.md`、`collab/gpt/*` 不要碰。
- 暫存檔只放 `collab/tmp_feat/`；除截圖外結束前刪掉。不用網路搜尋。
- 不確定就停下寫進回報（問題一句＋2–3 選項＋建議），最多停 2 次。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_feature_catalog.py tests/test_theme_tokens.py tests/test_app_smoke.py -q
```
預期：全過（新檔 7 個）。另跑全套 `python -m pytest -q` 不得新增失敗。

## 完成後
只 `git add` 本次檔案並 commit（中文訊息、結尾 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`）→ `git pull --rebase` → push。寫 `collab/from-sonnet-feature-page.md`：完成項（1–4）、commit hash、測試數字（新檔／全套）、截圖路徑、需要決定的事（沒有寫「無」）。不貼程式碼。
