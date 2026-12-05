【tw-hold】D:\g\claude\tw-hold — 任務書 T-074 漏記事件偵測＋手動事件入口（v1，2026-12-05，Opus）

## 背景（不用再查）
自建還原（`scripts/selfhost_adjust.py`）與股數事件（`scripts/resolve_splits.py`）都只吃官方事件表 `data/selfhost/corp_actions.parquet`。官方表會漏：例 8101 華冠 2024-08-21 收 1.90 → 停牌 → 2024-11-19 收 10.45（官方 chg 欄空、發行股數 7,283 萬→2,267 萬），TWTAUU／TWTB8U／TWT49U 都查不到 → 還原價出現 +450% 假報酬。本輪：①做偵測器列出可疑 ②做手動事件入口。**手動事件要填哪些、因子多少由 Opus 之後決定，本輪 csv 只放 8101 一列。**

## 只准讀
- `scripts/selfhost_adjust.py` 第 1–60、166–215 行
- `scripts/resolve_splits.py` 第 1–60、170–190 行
- `tests/test_resolve_splits.py`（看 import 樣式）
- 資料（只讀）：`data/selfhost/raw_prices.parquet`（欄 ticker, market, date, open, high, low, close, volume, value, chg）、`data/selfhost/corp_actions.parquet`（欄 ticker, market, date, type, prev_close, ref_price, factor, source, …）、`data/selfhost/shares.parquet`（欄 ticker, market, date, issued_shares, src）

## 框架（Opus 定，照做、不准改介面）

### 1. 新檔 `reference/manual_corp_actions.csv`（UTF-8 無 BOM）
欄位：`ticker,market,date,type,prev_close,ref_price,factor,evidence`。factor 口徑同 corp_actions（＝ref_price÷prev_close；8101 2018 那筆 2.37→4.74 factor 2.0）。只放一列：
`8101,TW,2024-11-19,cap_reduction,1.90,9.50,5.0,"官方減資表漏列；復牌首日開高低收皆 10.45＝參考價 9.50 漲停；發行股數 72,831,078→22,666,216（tw-stock-data）；Opus 2026-12-05 推算"`

### 2. 新檔 `scripts/selfhost_manual_events.py`
- `MANUAL = REPO / "reference" / "manual_corp_actions.csv"`
- `def load_manual(path: Path = MANUAL) -> pd.DataFrame`：讀 csv，ticker 當字串、date 轉 Timestamp，加 `source="manual"`；檔不存在回空表（欄位同上＋source）。
- `def merge_manual(ev: pd.DataFrame, manual: pd.DataFrame) -> pd.DataFrame`：把 manual 併進 ev（缺的欄補 NaN）。**同 ticker＋date＋同類別（用 selfhost_adjust.CLASS 對應）官方已有 → 丟掉 manual 那列並印一行「官方已補上，手動事件可刪：…」**。回傳合併表。
### 3. 接入（各只加幾行）
- `selfhost_adjust.py`：`PRIORITY` 加 `"manual": 5`；`main()` 讀完 ev 後 `ev = merge_manual(ev, load_manual())`。
- `resolve_splits.py`：讀完 corp（第 181 行附近）後同樣 merge。manual 的 `cap_reduction` 在 resolve_splits 裡怎麼算 m 照它既有規則（detail 沒有 reason → 依既有程式行為，不要特別處理；若既有程式因缺 detail 報錯，停下回報）。
### 4. 新檔 `scripts/selfhost_event_gaps.py`（偵測器，不排程）
- `def find_suspects(raw: pd.DataFrame, events: pd.DataFrame, shares: pd.DataFrame | None, hi: float = 1.3, lo: float = 0.75, near_days: int = 5) -> pd.DataFrame`
  - 每檔依日期排序，prev＝前一筆收盤；ratio＝close÷prev。
  - 條件：非該檔第一筆、`chg` 為 NaN、ratio > hi 或 < lo、該 ticker＋date **沒有**事件（events 已含 manual）。排除代號開頭 `0`（ETF）。
  - 輸出欄：ticker, market, date, prev_date, prev_close, close, ratio, gap_days（日曆日）, shares_before（prev_date 當天或之前最近一筆）, shares_after（date 當天或之後最近一筆，往後最多 10 日曆日）, shares_ratio（after÷before）, near_event（±near_days 日曆日內同檔的事件，格式 `type@YYYY-MM-DD`，多筆用 `;`）。
- `main(argv)`：CLI `--in-dir`（預設 data/selfhost），讀三檔、events 先 merge manual，寫 `data/selfhost/event_gap_suspects.csv`（utf-8-sig），印總數；有可疑就印 `::warning::漏記事件可疑 N 筆`，**exit 0**。
### 5. 測試 `tests/test_selfhost_event_gaps.py`（名稱照寫，全部用小型假資料、不讀真實檔）
- `test_flag_jump_without_event`：一檔 1.90→10.45、chg NaN、無事件 → 1 筆，ratio 5.5。
- `test_skip_when_event_present`：同上但 events 有該日事件 → 0 筆。
- `test_skip_small_limit_move`：0.88 的跳動 → 0 筆。
- `test_near_event_reported`：事件在前一天（1418 型日期錯一天）→ 1 筆且 near_event 有值。
- `test_shares_ratio`：shares 前 100、後 30 → shares_ratio 0.3。
- `test_merge_manual_drops_when_official_exists`：官方同日同類別已有 → manual 被丟。
- `test_adjust_uses_manual`：用 selfhost_adjust.resolve_events＋adjust，事件表只有 manual 一列 factor 5.0 → 事件日前價格 ×5。

## 不准
- 不准改上面沒列的檔、不准動任何 workflow／cron、不准打網路、不准改 corp_actions.parquet 本身。
- 暫存檔只放 tw-hold 內，結束前刪掉。禁 stash／reset／checkout；只 `git add` 本任務新增／修改的檔＋回報檔。工作樹已有別人的未追蹤檔（collab/from-*.md 等），不要碰。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost_event_gaps.py tests/test_resolve_splits.py -q && PYTHONIOENCODING=utf-8 python scripts/selfhost_event_gaps.py
```
預期：測試全過；偵測器印出可疑筆數（本機 10/6 資料，8101 已有 manual 所以**不應**出現在清單；1529 2018-12-24、6131 2019-04-10、6222 2017-01-09、2314 2016-09-29 應在清單）。

## 完成後
commit（「漏記事件偵測器＋手動事件入口（T-074 第一步）」，結尾 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`），**不 push**。`data/selfhost/event_gap_suspects.csv` 不 commit（data/selfhost 應已 gitignore，確認一下，沒有就停下回報）。寫 `collab/from-sonnet-eventgaps.md`：完成項／commit hash／PROOF 輸出最後幾行（可疑筆數）／需要決定的事。不貼程式碼。
