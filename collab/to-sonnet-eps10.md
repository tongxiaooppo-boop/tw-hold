# 【tw-hold】估值卡 EPS：預設近 5 年，可展開看前 5 年＋10 年平均（v1 2026-12-07）

工作目錄：`D:/g/claude/tw-hold`（直接在主目錄做，分支 main）。python 一律 `PYTHONIOENCODING=utf-8`。

## 要讀的檔案（只准讀這些；不確定就停下回報，不要摸索）

- `screener/val_card.py` 行 36–70（docstring 欄位說明）、130–136、300–310、600–670
- `app/val_view.py` 行 163–176、310–358
- `app/streamlit_app.py` 行 2108–2135
- `tests/test_eps_years.py` 全檔（樣板，新測試照這個寫法）
- `tests/test_val2_card.py` 行 80–95

## 使用者的決定（2026-12-07 原話整理）

考慮手機顯示：估值頁**預設顯示 5 年、平均是 5 年平均**（跟現在一樣）；**可以展開看 10 年，展開後顯示 10 年平均**。

## 框架（Opus 定，不准改介面；覺得有問題就停下回報）

### 1. `screener/val_card.py`

- 新增常數 `EPS_YEARS_LONG = 10`（放在 `EPS_YEARS` 下面一行）。
- `eps_years(q, asof, ticker=None, n=EPS_YEARS)` 的簽名不變，回傳 dict **原有鍵全部不變**（`years` 仍是近 5 年、`avg` 仍是 5 年平均），只多一個鍵 `long`：
  - `long` ＝ `None`，或 `{years, avg, avg_raw, n_used, first, last}`，規則與原函式完全相同，只是年數用 `EPS_YEARS_LONG`（`years` 由舊到新共 10 筆，每筆同樣是 `{year, eps, eps_raw, event}`；`event` 同樣由 `ca.SPLITS` 標）。
  - **`long` 為 `None` 的條件**：比近 5 年更早的那 5 年（`long["years"][:5]`）裡，`eps` 全部是 `None`（＝沒有東西可以展開）。
  - `long` 裡不要再放 `after`（沿用外層的），也不要再巢狀 `long`。
- 做法建議：把現有「算 rows＋標 event＋算平均」抽成內部函式給兩種年數共用，不要複製貼上兩份。
- docstring 行 42、65 與 `eps_years` 的說明同步補一句。
- 這張表**只顯示、不進任何價格計算**，不准動任何算價程式。

### 2. `app/val_view.py`

- `EpsCard` 在最後加兩個欄位（有預設值，放最後才不會破壞既有位置參數）：
  - `years_more: VTable | None = None`
  - `years_more_raw: VTable | None = None`
- `years_table`／`years_table_raw`／`years_note`／`years_note_raw` 的內容**一個字都不變**。
- `years_more`（`card["eps_years"]["long"]` 有值才建，否則 `None`；舊卡沒有 `long` 鍵要用 `.get()`，不准 KeyError）：
  - `VTable(title, "strip", heads, rows)`，`title="更早 5 年 EPS（元）"`
  - `heads`＝`long["years"][:5]` 的年份後兩碼，最後一格是平均欄：`long["n_used"] == 10` → `"10 年平均"`，否則 `f"{n_used:d} 年平均"`
  - 第一列＝這 5 年的 `fmt_eps(eps)`＋`fmt_eps(long["avg"])`
  - 這 5 年有任何 `event` 時加第二列（事件文字＋最後一格空字串），寫法同現有 `events`
- `years_more_raw`：`long["avg_raw"]` 不是 `None` 才建，同上但用 `eps_raw`／`avg_raw`。
- 如果這 5 年有 `event`，而 `years_note` 目前是 `None`（近 5 年沒事件、也沒有 `after`），`years_note` 要補成現有那句「舊年度已按現在股數換算（只換算配股、減資、分割）」；`years_note_raw` 同理補「當年公布值（同財經網站），配股前後不能直接比」。其他情況不動。

### 3. `app/streamlit_app.py`（行 2121–2130 那段）

- 現有 5 年表、還原／實際切換、表下小字都不動。
- 在 5 年表之後、小字之前：`v.eps.years_more is not None` 時加 `with st.expander("展開近 10 年"):`，裡面 `_view_table(...)`：切換是「實際」且 `years_more_raw` 有值就用它，否則用 `years_more`。
- 用 `getattr(v.eps, "years_more", None)` 讀（部署時舊模組快取的保險）。
- 不准新增任何說明文字、caption；不准寫死顏色。

## 測試（加在 `tests/test_eps_years.py` 最後，名稱與預期值照下面）

`_q(a, b)` 的每季 eps＝`年 − a ＋ 1`，所以年度 EPS＝`4 × (年 − a ＋ 1)`。

| 測試名稱 | 輸入 | 預期 |
|---|---|---|
| `test_十年_齊全` | `eps_years(_q(2014, 2026), "2026-11-22")` | `r["years"]` 仍 5 筆（2021–2025）、`r["avg"]`＝40.0；`r["long"]["years"]` 10 筆、年份 2016…2025、`n_used`＝10、`first`＝2016、`last`＝2025、`avg`＝30.0；`"long"` 與 `"after"` 不在 `r["long"]` 裡 |
| `test_十年_更早沒資料就不給` | `eps_years(_q(2021, 2025), "2026-11-22")` | `r["long"] is None`，`r["n_used"]`＝5 |
| `test_十年_部分年度` | `eps_years(_q(2019, 2025), "2026-11-22")` | `long["n_used"]`＝7；2016–2018 的 `eps` 是 `None`；`long["avg"]`＝16.0 |
| `test_十年_畫面表` | `card_view(_card(eps_years(_q(2014, 2026), "2026-11-22")), "1234 測試", None)` | `v.eps.years_more.heads`＝`("16","17","18","19","20","10 年平均")`；`title`＝`"更早 5 年 EPS（元）"`；只有一列；最後一格＝`fmt_eps(30.0)`；`v.eps.years_table` 與改之前相同（heads 最後一格 `"平均"`） |
| `test_十年_畫面表_部分年度` | 同上但 `_q(2019, 2025)` | `years_more.heads[-1]`＝`"7 年平均"` |
| `test_十年_舊卡沒有long` | `ey = eps_years(_q(2014, 2026), …)`，`del ey["long"]` 後丟進 `card_view` | `v.eps.years_more is None and v.eps.years_more_raw is None`，不丟例外 |
| `test_十年_實際口徑` | `eps_years(_with_raw(_q(2014, 2026)), …)` 進 `card_view` | `years_more_raw` 不是 `None`、heads 與 `years_more` 相同；沒有 `eps_raw` 欄時 `years_more_raw is None` |
| `test_十年_更早年度有事件補小字` | 用檔內既有的 `ca.SPLITS` monkeypatch 寫法，讓事件落在 2017 年（近 5 年沒有事件、沒有 after） | `years_more.rows` 有兩列；`years_note`＝`"舊年度已按現在股數換算（只換算配股、減資、分割）"` |

現有測試一條都不准改預期值；如果現有測試因為這次改動變紅，停下回報。

## 驗收指令 PROOF_CMD

```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_eps_years.py tests/test_val2_card.py tests/test_val2_p4.py tests/test_stock_pack.py tests/test_ai_kit.py tests/test_app_smoke.py tests/test_theme_tokens.py tests/test_glossary.py -q; echo "exit=$?"
```

預期：`exit=0`、0 failed；`tests/test_eps_years.py` 比現在多 8 條。**看退出碼，不要只看尾巴那行。**
（`tests/test_stock_pack.py::test_brief_partial_none_1810` 若在你動手之前就是紅的，是已知舊問題：先在改動前跑一次確認，回報裡註明，不要修它。）

## 不准做的事

- 不准改上面沒列的檔案；不准改任何算價、分類、名單程式。
- 不准 `git stash`／`reset`／`checkout`／`push`；`git add` 只加你改的 4 個檔與回報檔，不准 `git add -A`（工作目錄有別人的未追蹤檔）。
- 不准用網路搜尋、網頁抓取。
- 暫存檔、一次性腳本只准放 `D:/g/claude/tw-hold/collab/tmp_eps10/`，結束前刪掉。
- commit 信箱必須是 GitHub 隱私信箱（`git config user.email` 已設好，不准帶 `--author`）。
- 最多停下問 2 次；欄名這類小疑問自行採用並在回報註明。

## 完成後

1. commit（一個即可，訊息開頭 `val_card: 近 10 年 EPS 可展開`），**不要 push**。
2. 寫 `collab/from-sonnet-eps10.md`，只填這些欄位，不貼程式碼：
   - 完成項：
   - commit：
   - PROOF_CMD 結果（passed／failed 數字與退出碼）：
   - 改動前就紅的測試：
   - 自行採用的小決定：
   - 需要 Opus 決定的事：
