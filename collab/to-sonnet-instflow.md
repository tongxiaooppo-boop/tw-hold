【tw-hold】D:\g\claude\tw-hold — 任務書 T-030 三大法人重抓（v1，2026-12-05，Opus）

## 背景（不用再查）
`scripts/fetch_inst_flow.py` 只抓「檔案裡還沒有的日期」。Cloudflare 15:23 班抓到 TWSE BFI82U 的**初值**（官方晚點才定稿），之後各班因日期已存在就不再抓 → 11/16 起 15 天數字跟官方不同（投信差最多）。修法：近 N 天**每次都重抓並覆寫**。

## 只准讀
- `scripts/fetch_inst_flow.py`（全檔，約 110 行）
- `tests/test_chip_flow.py`（看 import 樣式、現有 inst_flow 測試）
- `.github/workflows/chip_flow_evening.yml` 第 10–20、80–95 行

## 要做（框架已定，照做）
1. `fetch_inst_flow.py`
   - 新增純函式（不打網路）：
     `def plan_days(have: set[date], today: date, has_old: bool, refetch_days: int) -> list[date]`
     - 有舊檔：今天往前 `refetch_days` 個**日曆日**（含今天）的所有平日，**不論 have 有沒有**都要抓；再加上 today 往前 `REFRESH_DAYS`（14）日曆日內 have 沒有的平日（refetch_days < 14 時才有差）。結果去重、由舊到新。
     - 沒舊檔：維持原行為（BACKFILL_DAYS 內所有平日）。
   - 新常數 `REFETCH_DAYS = 14`。`main()` 加 argparse `--days N`（預設 `REFETCH_DAYS`，也讀環境變數 `INST_FLOW_DAYS`，非空時優先於預設、但 `--days` 最優先）。
   - 合併沿用 `drop_duplicates("date", keep="last")`（新抓的排後面）。
   - 覆寫前比對：同日期 foreign／trust／dealer／total 任一不同 → 印 `::notice::{日期} 官方數字已更新：投信 {舊億:+.2f}→{新億:+.2f} 億…`（只列有變的欄）；最後一行訊息加「更正 N 天」。
   - 某天抓取失敗／回 None：**保留舊值**，不刪。
   - 更新檔頭 docstring：說明為何每次重抓（15:23 初值問題，2026-12-05）。
2. `chip_flow_evening.yml`：workflow_dispatch 加 input `inst_days`（string，default ""）；「三大法人買賣超」步驟加 `env: INST_FLOW_DAYS: ${{ inputs.inst_days }}`。其他不准動。
3. `tests/test_chip_flow.py` 新增測試（名稱照寫）：
   - `test_plan_days_refetch_existing`：today=2026-12-04（五），have 含 11/20～12/04 所有平日，has_old=True，refetch_days=14 → 回傳 11/20、11/23～27、11/30、12/01～04 共 11 天，不因 have 而跳過。（日期範圍定義＝`today - refetch_days` 到 `today`，兩端都含，跟現有 `range(span, -1, -1)` 一致。）
   - `test_plan_days_fill_gap_outside_refetch`：refetch_days=3，have 缺 11/24 → 結果含 11/24 與最近 3 日曆日內的平日。
   - `test_plan_days_no_old_backfill`：has_old=False → 等於 BACKFILL_DAYS 內所有平日。
   - `test_fail_keeps_old`：用 monkeypatch 讓 `fetch_day` 對某天拋例外、其他天回新值，main 跑完舊值那天還在、別天被覆寫（OUT 用 tmp_path monkeypatch）。

## 不准
- 不准改其他檔、不准動 cron、不准打真實網路（測試全部 monkeypatch）。
- 暫存檔只放 tw-hold 內，結束前刪掉。禁 stash／reset／checkout；只 `git add` 本任務的 3 個檔＋本任務書＋回報檔。工作樹已有別人的未 commit 變更（data/derived/*.json、collab/from-*.md），不要碰。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_chip_flow.py -q
```
預期：全部 passed（含上面 4 個新測試）。

## 完成後
commit（訊息：「三大法人：近 14 天每班重抓覆寫，修 15:23 初值不更新（T-030）」，結尾加 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`），**不 push**。寫 `collab/from-sonnet-instflow.md`，欄位：完成項／commit hash／PROOF 輸出最後一行／需要決定的事。不貼程式碼。
