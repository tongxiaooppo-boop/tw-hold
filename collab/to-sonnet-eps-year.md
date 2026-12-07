# 【tw-hold】估值卡年度 EPS 改讀年報全年值（v2 2026-12-07，免費 sol 審一輪後改）

工作目錄：`D:/g/claude/tw-hold`（直接在主目錄做；禁 `git stash`／`reset`／`checkout`，只 `git add` 自己改的檔；不 push）。
暫存檔、一次性腳本只准放 `D:/g/claude/tw-hold/collab/tmp_eps_year/`，結束前刪掉。不准寫 `D:\ok`、`D:\g` 以外。
不要上網。不確定就停下回報，不要摸索；最多停下問 2 次。

## 要讀的檔案（只准讀這些）

- `reference/corporate_actions.py`：395–452（`adjust_eps`）
- `app/val_inputs.py`：42–52（`quarterly`）、108–138（`_successor_reader`）
- `reference/successors.py`：1–60、`splice` 函式本體
- `screener/val_card.py`：633–685（`_eps_block`、`eps_years`）
- `tests/test_eps_years.py`：全檔（照它的寫法加測試）

## 背景（規格原文）

上游 bundle 的 `income.parquet` 之後會在 **Q4 列（period_end＝12/31）**多一欄 `eps_year`＝年報全年基本每股盈餘
（當年公布值、未還原；Q1–Q3 列 NaN）。估值卡「近 5 年／更早 5 年 EPS」表現在用四季單季 EPS 加總，
年中股數有變時對不上年報（2603 2022 年報 87.07、加總 93.93）。
改成：**該年 Q4 列有 `eps_year` 就用它，沒有才退回四季加總**。只影響這張表（顯示用），不准動任何價格、TTM、前瞻計算。
app 部署比資料快：bundle 還沒有 `eps_year` 欄時，畫面與數字必須跟現在完全一樣。

## 要改的東西（介面定死）

1. 新函式 `corporate_actions.adjust_annual_eps(q, col="eps_year", ticker_col="ticker", period_col="period_end", types=None, upto=None) -> pd.DataFrame`
   - 年報全年 EPS 搬到最新股本基準，**只用日期規則、不看隱含股數**：該列（Q4 列）的 `col` 有限值時，
     除以所有「事件日 `ts` > `report_deadline(period_end)`」的事件的 m 連乘（事件清單＝`_events(t, types=types, upto=upto)`，與 `adjust_eps` 同一來源）。
     事件日 ≤ 法定期限（含當年度內、隔年 1–3 月）＝年報已用新股數（IAS 33 追溯）→ 不動。
   - 非破壞性（回傳 copy）；沒有 `col` 欄、空表、沒有事件 → 原樣返回。**`adjust_eps` 一個字都不准改。**
2. `val_inputs.quarterly`：`adjust_eps(q)` 之後，若有 `eps_year` 欄：`q["eps_year_raw"] = q["eps_year"]` 再 `q = adjust_annual_eps(q)`；沒有這欄就照舊（輸出欄位與現在完全相同）。
3. `val_inputs._successor_reader.quarterly_panel`：**不要**把 `eps_year`／`eps_year_raw` 放進 `splice` 的 `per_share`（`splice` 用 per_share 欄判斷新代號從哪一季開始，放進去會改變截點、動到 TTM）。
   改成：呼叫 `splice` 前，`q_old` 有這兩欄就先各自 ÷ `self.s.ratio`（copy 後改），`per_share` 參數維持現在的 `PER_SHARE_COLS + ("eps_raw",)`。`successors.py` 不改。
4. `val_card._eps_block`：每年
   - `annual`＝該年 `period_end` 季別為 Q4 的那一列的 `eps_year`（欄存在、恰一列、有限值才算有）。
   - `eps`＝有 `annual` 用 `annual`；否則照舊（四季都有限 → 加總，否則 None）。
   - `eps_raw`＝同規則用 `eps_year_raw`，否則照舊用 `eps_raw` 四季加總。**兩個口徑各自判斷**。
   - 每列多一個鍵 `basis`：`"annual"`／`"sum"`／`None`（看 `eps` 用哪個）。其他回傳鍵不變。
5. `val_card.eps_years` 的 docstring、檔頭說明（第 42 行附近）補一句現行規則。`app/val_view.py`、`app/streamlit_app.py` 不改。

不准改：`adjust_eps`、`reference/successors.py`、`screener/buffett.py`、`reference/loader.py`、任何 build 腳本、畫面文字。

## 測試（加在 `tests/test_eps_years.py`，名稱照下面；資料用假的小表）

- `test_adjust_annual_eps_date_rule`：一檔灌三筆 m=1.2 的配股事件情境（用既有測試灌 `SPLITS` 的方法，各自獨立測）：事件日在該年 8 月 → 該年 `eps_year` 不變；事件日在隔年 2 月（法定期限前）→ 不變；事件日在隔年 7 月 → ÷1.2；更早年度的 `eps_year` 遇到之後所有事件都要 ÷。
- `test_adjust_annual_eps_ignores_quarter_eps`（sol 反例）：前三季 eps 各 1、Q4 eps −4/3、Q4 `eps_year`＝2/1.2，隔年 2 月配股 1.2 → `eps_year` 仍是 2/1.2（不重複還原），且 `eps` 欄完全沒被這個函式動到。
- `test_adjust_annual_eps_noop`：沒有 `eps_year` 欄／沒有事件 → 與輸入 `assert_frame_equal`。
- `test_successor_panel_cut_unchanged_by_eps_year`：新代號最早一列 `eps` NaN 但 `eps_year` 有值、前身有更早的列 → `quarterly_panel` 的截點（新代號保留哪些列）與沒有 `eps_year` 欄時相同；前身列的 `eps_year` 有 ÷ ratio（用 ratio≠1 的假接續測，monkeypatch `successors.SUCCESSORS`）。
- `test_eps_block_prefers_annual`：某年四季 `eps` 加總 93.93、Q4 列 `eps_year=87.07` → 該年 `eps == 87.07`、`basis == "annual"`。
- `test_eps_block_falls_back_to_sum`：`eps_year` NaN 的年 → 四季加總、`basis == "sum"`；四季不齊且沒年報值 → `eps is None`、`basis is None`。
- `test_eps_block_annual_without_four_quarters`：某年只有 Q4 一列但有 `eps_year` → 用年報值。
- `test_eps_block_no_column_same_as_before`：`q` 沒有 `eps_year` 欄 → `eps_years()` 回傳除了各列多 `basis` 鍵外，與改動前相同。
- `test_eps_block_raw_basis_independent`：有 `eps_year_raw` → `eps_raw` 用它；沒有 `eps_year_raw` 但有 `eps_year` → `eps_raw` 退四季加總。
- `test_quarterly_keeps_eps_year_raw`：`val_inputs.quarterly` 輸入的 income 有 `eps_year` → 輸出有 `eps_year_raw` 且等於原值。

## PROOF_CMD

```
cd D:/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest tests/test_eps_years.py tests/test_stock_pack.py tests/test_ai_kit.py -q ; echo exit=$?
PYTHONIOENCODING=utf-8 python -m pytest tests -q -k "corporate_actions or successors or val_card or val_view or val_inputs" ; echo exit=$?
```

預期：兩條退出碼都 0（`test_stock_pack.py::test_brief_partial_none_1810` 是既有失敗，若它紅請在回報註明、其餘須全綠）；新增 10 個測試都在。

## 回報（寫 `collab/from-sonnet-eps-year.md`，只填欄位、不貼程式碼）

- 完成項：
- commit（hash＋一行說明）：
- 測試數字（兩條 PROOF 的通過數／退出碼）：
- 與任務書不符或自行採用的小決定：
- 需要 Opus 決定的事：
