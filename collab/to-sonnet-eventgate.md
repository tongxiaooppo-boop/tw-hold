【tw-hold】事件還原：除權息接縫驗證＋未結案擋發佈（P2／K12／K13／T12／T13／T17）— 任務書 v2026-12-06b（免費 sol 審 R1／R2 採用、R3 改 log 明細）
路徑：`D:/g/claude/tw-hold`，直接在主目錄改（目前只有你在改程式）。

## 規矩
- 只准讀「要讀的檔案」＋你要改的檔；框架（函式名、簽名、欄名、測試名稱、旗標名）照本書，不准改；不確定就停下回報。
- 禁止 git stash／reset／checkout／push；只 `git add` 自己的檔；不改 author／email。不准上網。暫存檔放 repo 內、結束前刪。python 帶 `PYTHONIOENCODING=utf-8`。
- **不准改** `scripts/selfhost_adjust.py`（還原本身不動，除權息事件不拒收——錯日或真事件丟掉都會造成假跳空，只能擋發佈等人核實）。

## 背景（Opus 12/6 用 Release 最新資料實測）
線上 17,355 件官方除權息事件：前收差 >0.5% 有 9 件，全部事件前有停牌（gap>0），屬正常；漏記可疑 0、疑似錯日 0。所以新閘門上線當天應該是 0 筆、不擋。

## 要讀的檔案
- `scripts/selfhost_event_gaps.py`（全檔，113 行）
- `scripts/selfhost_adjust.py:53-60`（`CLASS`）、`:116-150`（`stop_gap_gate`，接縫算法樣板，照抄 gap_days 算法）
- `scripts/selfhost_daily_merge.py:270-275`、`:385-405`（`OFFICIAL_SOURCES`、`date_shift_suspects`）
- `tests/test_selfhost_event_gaps.py`（全檔，樣板）
- `.github/workflows/selfhost_datapack.yml:120-170`
- `tests/test_workflow_guard.py`（只看前 40 行學怎麼讀 yml）

## 第 1 步 `scripts/selfhost_event_gaps.py`

### 1a 新函式
```python
SEAM_TOL = 0.005
SEAM_COLS = ["ticker", "date", "type", "source", "prev_close", "our_close", "mismatch"]

def div_seam_suspects(raw: pd.DataFrame, events: pd.DataFrame, tol: float = SEAM_TOL) -> pd.DataFrame:
    """除權息接縫驗證：官方除權息事件（source 為 twse_ex／tpex_ex、CLASS 為 div、prev_close>0），
    我方事件日前最後一筆實價＝日曆上前一個交易日（沒有停牌缺口，gap_days==0）且收盤對官方前收差 >tol → 可疑
    （官方事件日或前收對不上我方價格＝錯日或錯價，套用後會造成假跳空）。日曆＝raw 全部日期去重排序（同 stop_gap_gate）。
    有停牌缺口、或事件日前沒有實價 → 放行。回傳欄位 SEAM_COLS，mismatch＝our_close/prev_close−1（帶正負）。"""
```
- **只驗已生效事件**：事件日 > 該檔最後實價日（`raw` 逐檔最大日期）→ 跳過（sol 審查 R1：未來事件 gap_days 會算成 0，拿今天收盤比官方前收會誤擋；兩市場到達時間不同也同理，所以要逐檔、不能用全市場最大日期）。
- `ticker` 一律轉 str、`date` 轉 Timestamp；`CLASS` 從 `selfhost_adjust` import。

### 1b `main` 加旗標 `--block`
- 照舊算 `find_suspects`（漏記），另外算 `div_seam_suspects(raw, ev)` 與 `date_shift_suspects(ev, limit=999)`（從 `selfhost_daily_merge` import）。
- 忽略清單 `IGNORE`（ticker,date）套到三者：漏記與接縫看 (ticker, date)；錯日對（`dates` 兩個日期）任一日期在清單就忽略。抽一個 `_ignore_keys() -> set[tuple[str, str]]` 共用（檔不存在回空集合）。
- 輸出：既有 `event_gap_suspects.csv` 不變；新增 `event_div_seam.csv`（SEAM_COLS，utf-8-sig）、`event_date_shift.csv`（欄 ticker,class,date_a,date_b,factor）。
- 印一行：`事件未結案：漏記 {a}／除權息接縫 {b}／疑似錯日 {c}（已忽略 {n_ign}）`
- 合計 >0：
  - 先印明細（公開 repo 的 log，**不准做 artifact**——tw-hold 公開，artifact 誰都能下載）：三類各最多 20 列，一列一行 `  漏記 2330 2026-12-03 ratio=0.70`、`  接縫 2330 2026-12-03 ex_div 官方前收 98 我方 100 (+2.04%)`、`  錯日 2330 div 2026-12-01/2026-12-03 f=0.98`
  - 有 `--block` → 印 `::error::事件未結案 {合計} 筆——擋發佈；逐筆核實後加進 reference/event_gap_ignore.csv（附理由）或補 manual_events` 並 `return 1`
  - 沒有 `--block` → 印 `::warning::…`（同內容）並 `return 0`（本機用法不變）
- 合計 0 → `return 0`。
- 模組 docstring 更新用法與「--block＝CI 擋發佈」。

## 第 2 步 `.github/workflows/selfhost_datapack.yml`
「漏記事件偵測（只警告）」步驟：
- 改名 `事件未結案閘門（漏記／除權息接縫／疑似錯日，有就擋發佈）`
- **刪掉** `continue-on-error: true`；指令加 `--block`。`if:` 條件不變（不含 status 函式＝隱含 success()，後面產 zip／發佈會跳過）。
- 步驟上方加兩行註解：為什麼擋（假事件連乘污染整條還原序列）、怎麼解（核實後加 ignore／manual_events，重跑 workflow）。

## 第 3 步 測試（加在 `tests/test_selfhost_event_gaps.py` 末尾，名稱照抄）
- `test_除權息接縫_日期錯抓到`：raw 三個連續交易日 100、100、95；事件 ex_div 在第 3 日、prev_close＝98（我方前一日 100，差 2%）→ 1 筆，mismatch≈0.0204
- `test_除權息接縫_前收相符放行`：同上 prev_close＝100 → 0 筆
- `test_除權息接縫_停牌缺口放行`：用另一檔讓日曆多一天（該檔事件前一交易日沒有列）、前收不符 → 0 筆
- `test_除權息接縫_未生效事件不驗`：事件日晚於該檔最後實價日（另一檔日期較晚也一樣）、prev_close 不符 → 0 筆
- `test_除權息接縫_非官方來源與減資不管`：source＝fm_split 或 type＝cap_reduction → 0 筆
- `test_block_有未結案回1`：tmp 目錄放會產生 1 筆接縫的資料，`main(["--in-dir", d, "--block"]) == 1`，`event_div_seam.csv` 有 1 列
- `test_不帶block只警告回0`：同資料不帶 `--block` → 0
- `test_block_忽略清單放行`：同資料、ignore 清單列該 (ticker,date) → `--block` 回 0
- `test_疑似錯日進閘門`：兩筆官方 ex_div 同檔同因子相隔 3 天 → `--block` 回 1、`event_date_shift.csv` 1 列
- 既有 `test_ignore_list_applied` 等全部要過（main 不帶 --block 行為不變）。
- 在 `tests/test_workflow_guard.py` 末尾加 `test_事件閘門擋發佈`：讀 selfhost_datapack.yml，找到跑 `selfhost_event_gaps.py` 的步驟，斷言指令含 `--block`、沒有 `continue-on-error`、且該步驟在「發佈」步驟之前；**閘門到「發佈」之間（含發佈）每個步驟的 `if` 都不含 `always()`**（閘門紅了它們才會跳過）；「停滯紅燈」步驟的 `if` 含 `always()`（照舊）。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost_event_gaps.py tests/test_workflow_guard.py tests/test_selfhost_datapack.py -q ; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python scripts/selfhost_event_gaps.py --in-dir data/selfhost/_probe1206 --block ; echo EXIT=$?
```
預期：第一段 EXIT=0；第二段印 `事件未結案：漏記 0／除權息接縫 0／疑似錯日 0` 且 EXIT=0（`_probe1206` 是 Opus 下載的線上最新資料，不准改、不准 commit；它在 gitignore 內）。

## 回報（寫 `collab/from-sonnet-eventgate.md`，欄位照抄，不貼程式碼）
- 完成項：
- commit（hash＋標題，一個 commit）：
- PROOF 輸出（兩段數字）：
- 偏離框架或自行採用的小決定：
- 需要 Opus 決定的事：
