# 【tw-hold】D:\g\claude\tw-hold — 個股頁「回上一頁」按鈕（v1 2026-12-07）

框架由 Opus 定，實作者只填實作；**不得改下面的函式名、session key、參數名、按鈕文字**。覺得框架有問題就停下回報，不要自己改。

## 要讀的檔案（只准讀這些）
- `app/streamlit_app.py`：1099–1104（`_tk_link`）、1540–1582、3025–3032、3112–3120（另外四處代號連結）、1917–1927（`_page_footer`，照抄它的按鈕＋`_nav_goto`＋`st.rerun()` 寫法）、2615–2622（`_stock_page` 開頭）、4182（`NAV`）、4210–4217（`_route`）、4252–4300（`main`）
- `tests/test_app_smoke.py`：1–30（`_run` 怎麼建 AppTest）、86–104（照抄測試寫法）

## 需求（使用者原話：「上一頁從哪來回哪裡去」）
在任何分頁點股票代號 → 進個股查詢 → 個股頁最上面出現「← 回〈來源分頁〉」按鈕，按了回到來源分頁。

## 只准改這兩個檔
`app/streamlit_app.py`、`tests/test_app_smoke.py`。不准改其他檔、不准加依賴、不准改 `NAV`、不准動 `_page_footer`。

## 實作（照做）

### 1. 新函式 `_code_href(code) -> str`（放在 `_tk_link` 正上方）
```python
def _code_href(code) -> str:
    """代號連結的 href：`?code=XXXX`，並帶上來源分頁 `&from=`，讓個股頁能顯示「回上一頁」。
    來源＝目前分頁；人已經在個股查詢（從個股頁再點另一檔）就沿用原本的來源。"""
```
規則：
- `nav = st.session_state.get("_nav")`；若 `nav == "個股查詢"` 則改取 `st.session_state.get("_stock_from")`。
- 取到的值在 `NAV` 裡且不是 `"個股查詢"` → 回 `f'?code={_esc(code)}&amp;from={quote(值)}'`（`from urllib.parse import quote`，放檔案頂端 import 區）。
- 其餘（取不到、不在 `NAV`）→ 回 `f'?code={_esc(code)}'`（跟現在一樣）。
- 讀 `st.session_state` 包 `try/except Exception`，出錯就當取不到（單元測試會在沒有 Streamlit 執行環境下直接呼叫這些函式）。

### 2. 五處連結改用 `_code_href`
行 1104、1548、1579、3030、3118：把 `href="?code={...}"` 換成 `href="{_code_href(原本傳進去的代號變數)}"`。**只換 href，其餘 HTML 與顯示文字一個字都不動。** 注意原本各處傳的是「去掉 .TW 後綴的代號」，照原樣傳同一個變數。

### 3. `_route()` 接 `from`
```python
code = (st.query_params.get("code") or "").strip()
if code:
    frm = (st.query_params.get("from") or "").strip()
    st.session_state["_stock_code"] = code
    st.session_state["_nav"] = "個股查詢"
    if frm in NAV and frm != "個股查詢":
        st.session_state["_stock_from"] = frm
    else:
        st.session_state.pop("_stock_from", None)
    del st.query_params["code"]
    if "from" in st.query_params:
        del st.query_params["from"]
```
`_route` 定義在 `NAV` 之後、執行期才跑，直接用 `NAV` 即可。

### 4. `_stock_page()` 最上面加按鈕
在 `st.header("個股查詢", anchor="top")` **之後、`_disclaimer()` 之前**：
```python
frm = st.session_state.get("_stock_from")
if frm in NAV and frm != "個股查詢":
    if st.button(f"← 回{frm}", key="_stock_back"):
        st.session_state["_nav_goto"] = frm
        st.session_state.pop("_stock_from", None)
        st.rerun()
```

### 5. `main()` 離開個股頁就清掉來源
在 `nav = st.radio(...)` 之後加一行：
```python
if nav != "個股查詢":
    st.session_state.pop("_stock_from", None)     # 離開個股頁後，來源就不再有意義
```

## 測試（加在 `tests/test_app_smoke.py` 末尾，名稱與預期不得改）
1. `test_代號連結帶來源分頁`：`_run()` → `_nav` 設「價值」→ 所有 markdown 串起來含 `href="?code=` 且含 `from=`＋`quote("價值")`。
2. `test_個股頁回上一頁按鈕`：`_run()` 後設 `at.session_state["_nav"]="個股查詢"`、`at.session_state["_stock_from"]="估值排行"`、`at.session_state["_stock_code"]="2330"` → `at.run()` → 有 key 為 `_stock_back` 的按鈕、label 是 `← 回估值排行` → `.click().run()` → `at.session_state["_nav"] == "估值排行"` 且 `"_stock_from" not in at.session_state`。
3. `test_個股頁沒有來源就沒有返回按鈕`：同上但不設 `_stock_from` → 找不到 key `_stock_back` 的按鈕。
4. `test_代號連結沒有分頁資訊時不帶來源`：直接 `import streamlit_app as app`（照該檔現有 import 寫法）呼叫 `app._code_href("2330")`，在沒有 `_nav` 的情況下回 `"?code=2330"`。若該檔現有寫法無法直接 import，就用 `_run()` 後在預設分頁驗「不含 `from=個股查詢`」，並在回報註明。

既有 `test_代號連結指向個股查詢`（斷言 `'href="?code='` 與 `target="_self"`）必須照樣通過，不准改它。

## 驗收指令 PROOF_CMD（在 `D:\g\claude\tw-hold` 跑）
```
PYTHONIOENCODING=utf-8 python -m pytest tests/test_app_smoke.py -q -p no:cacheprovider; echo EXIT=$?
```
預期：全部通過、`EXIT=0`，通過數比改之前多 4。

## 紀律
- 直接在 `D:\g\claude\tw-hold` 主目錄工作。禁 `git stash`／`reset`／`checkout`／`pull`／`push`；只 `git add` 上面兩個檔，commit 一次，訊息：`個股查詢：頂端加「回上一頁」按鈕，代號連結帶來源分頁`，結尾加一行 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`。commit 前 `git config user.email` 必須是 `...@users.noreply.github.com`，不是就停下回報。
- 不產生任何暫存檔、一次性腳本；不上網。檔案一律 UTF-8 無 BOM，不用 PowerShell 寫檔。
- 小疑問（行號偏移、變數名與本文略有出入但意義明確）自行採用並在回報註明；會改變框架行為的才停下，最多停 2 次。

## 回報格式（不貼程式碼）
```
完成項：
commit：
PROOF_CMD 輸出最後兩行：
自行採用的小決定：
需要決定的事：
```
