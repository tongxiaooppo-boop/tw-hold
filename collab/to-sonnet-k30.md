【tw-hold】K30 新鮮度認官方休市日曆 — 任務書 v2026-12-06a
路徑：`D:/g/claude/tw-hold`，直接在主目錄改（目前只有你在改程式）。

## 規矩
- 只准讀「要讀的檔案」＋你要改的檔；框架（函式名、簽名、檔名、測試名稱、步驟名）照本書，不准改；不確定就停下回報（最多停 2 次）。
- 禁止 git stash／reset／checkout／push；只 `git add` 自己的檔；不改 author／email。不准上網、不准打官方網站（測試一律假資料／monkeypatch）。暫存檔放 repo 內、結束前刪。python 帶 `PYTHONIOENCODING=utf-8`。
- 一個 commit，標題：`新鮮度認官方休市日曆（K30）`。**不要**自己產生 `data/derived/twse_closed_days.json`（要打網路，Opus 驗收時產）。

## 背景
`reference/freshness.py` 的「預期交易日」只避六日、靠 2 天緩衝，春節等長假每個平日都誤報（app 表頭徽章、heartbeat.yml 共用）。`scripts/last_trading_day_guard.py` 已在抓證交所 `holidaySchedule`（只回當年度）。做法：抓休市表的程式抽成共用模組；rebuild 每班把休市日累積存進 `data/derived/twse_closed_days.json`（會跟著 rebuild 的 `git add data/derived/` commit，app 與 heartbeat checkout 就有）；新鮮度改成略過休市日、以交易日算落後。

## 要讀的檔案
- `reference/freshness.py`（全檔）
- `scripts/last_trading_day_guard.py`（全檔）
- `tests/test_last_trading_day_guard.py`（前 40 行，樣板＋官方列格式）
- `app/streamlit_app.py:4160-4192`（`_freshness_pill` 一帶）
- `.github/workflows/rebuild.yml:280-310`（commit 步驟前後）
- `tests/test_workflow_guard.py`（前 40 行學怎麼讀 yml）

## 第 1 步 新檔 `reference/trading_calendar.py`
```python
"""證交所官方休市日曆（holidaySchedule）——新鮮度、週收集守門共用。官方只回當年度，所以本機／CI 累積存檔（只增不減）。"""
URL = "https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule"
OPEN_MARKERS = ("開始交易日", "最後交易日")
CAL_FILE = <repo>/data/derived/twse_closed_days.json   # {"updated_at": "...台北ISO...", "closed": ["YYYY-MM-DD", ...]}

def _roc(s: str) -> date: ...                       # 從 guard 原樣搬來
def closed_dates(rows: list[dict]) -> set[date]: ... # 從 guard 原樣搬來
def is_trading_day(d: date, closed) -> bool: ...     # 從 guard 原樣搬來
def fetch_closed() -> set[date] | None: ...          # 從 guard 原樣搬來（失敗印 ::warning:: 回 None）
def load_closed(path: Path = CAL_FILE) -> set[date]:
    """讀累積檔；不存在或壞檔回空集合（＝退回只避六日，不可讓新鮮度判斷本身炸掉）。"""
def save_closed(new: set[date], path: Path = CAL_FILE) -> int:
    """與既有檔聯集後寫回（排序、只增不減），回傳總天數。"""
if __name__ == "__main__":
    # 抓官方 → 有就 save_closed 並印「休市日曆：本次 N 天，累積 M 天」；抓不到印 ::warning:: 並 exit 0（不拖垮 rebuild）
```

## 第 2 步 `scripts/last_trading_day_guard.py`
- 刪掉本檔內 `URL`、`OPEN_MARKERS`、`_roc`、`closed_dates`、`is_trading_day`、`fetch_closed` 的定義，改成 `from reference.trading_calendar import URL, OPEN_MARKERS, _roc, closed_dates, is_trading_day, fetch_closed`（模組屬性名稱保持可用：既有測試用 `g.closed_dates`、`g._roc` 等）。需要時補 `sys.path.insert(0, 專案根)`。
- 其餘邏輯不動。既有 `tests/test_last_trading_day_guard.py` 全部要過、不准改。

## 第 3 步 `reference/freshness.py`
- 刪 `SLACK_DAYS`，改 `SLACK_TRADING_DAYS = 2`（容忍落後 2 個交易日；平常週與原本 2 天緩衝等價）。
- `expected_trading_date(today: date, closed: set[date] | frozenset = frozenset()) -> date`：從 today−1 往前找第一個「平日且不在 closed」的日子。
- `trading_days_between(a: date, b: date, closed) -> int`：a 之後（不含）到 b（含）之間的交易日數；b <= a 回 0。
- `check_one(label, last_date, today, closed=frozenset())`：expected 用新函式；回傳 dict 保留既有鍵（label, ok, last_date, expected, gap_days＝日曆天數, reason），新增 `lag_trading_days`；`ok = lag_trading_days <= SLACK_TRADING_DAYS`；reason＝`落後預期交易日 {lag} 個交易日（容忍 {SLACK_TRADING_DAYS}）`。
- `run(today=None, closed=None)`：closed 為 None 時用 `trading_calendar.load_closed()`；三個 check_one 都傳 closed。
- 模組 docstring：把「只用平日近似…蓋不住農曆春節」那段改成：休市日讀 `data/derived/twse_closed_days.json`（rebuild 每班累積官方 holidaySchedule）；檔不存在退回只避六日；颱風假等臨時休市不在預排表，當天仍可能誤報（已知限制）。

## 第 4 步 `app/streamlit_app.py`
`_freshness_pill`（約 4183–4185 行）：`check_one("bundle", meta_trading_date(), taipei_date(), load_closed())`，`load_closed` 從 `reference.trading_calendar` import。只改這兩行，docstring「同一份容忍天數」照舊。

## 第 5 步 `.github/workflows/rebuild.yml`
在「commit data/derived/ + resolved.json」步驟**之前**新增：
```yaml
      # K30：官方休市日曆累積檔（新鮮度徽章／heartbeat 用）；官方只回當年度，所以累積存檔、只增不減。抓不到不擋 commit。
      - name: 官方休市日曆
        continue-on-error: true
        timeout-minutes: 3
        run: python -m reference.trading_calendar
```
（若同 job 有 `if:` 樣式的共同條件，照前一個步驟抄；沒有就不加。）

## 第 6 步 測試
新檔 `tests/test_trading_calendar.py`：
- `test_closed_dates_與guard相同`：用 test_last_trading_day_guard 的 ROWS 格式，國慶 1151009 在內、「最後交易日」「開始交易日」不在。
- `test_save_closed_只增不減(tmp_path)`：先存 {2026-10-09}，再存 {2027-01-01} → 檔內兩天、回傳 2；再存空集合仍 2。
- `test_load_closed_壞檔回空(tmp_path)`：寫入 `not json` → 空集合；不存在 → 空集合。
- `test_main_抓不到exit0(monkeypatch, tmp_path)`：`fetch_closed` 回 None、CAL_FILE 指 tmp → `main()`（或執行 `__main__` 的函式，請把它包成 `def main() -> int`）回 0、不產生檔。

在 `tests/` 新檔 `tests/test_freshness_calendar.py`：
- `test_預期交易日_跳過休市`：closed={2026-02-12, 2026-02-13, 2026-02-16, 2026-02-17, 2026-02-18, 2026-02-19, 2026-02-20}，today=2026-02-20 → expected＝2026-02-11。
- `test_春節期間不誤報`：同上 closed，today=2026-02-19、last_date=2026-02-11 → ok True、lag_trading_days 0。
- `test_沒有日曆退回只避六日`：closed 空，today=2026-02-19、last=2026-02-11 → ok False（舊行為）。
- `test_平常週落後2交易日仍ok_3日不ok`：closed 空，today=2026-12-10（週四）→ expected 12-09；last 12-07 → lag 2 ok；last 12-04 → lag 3 不 ok。
- `test_交易日數_跨週末與休市`：`trading_days_between(2026-10-08, 2026-10-12, {2026-10-09})` == 1。
- `test_run_吃累積檔(monkeypatch, tmp_path)`：monkeypatch `trading_calendar.CAL_FILE`（或 `load_closed` 預設參數無法 patch 時改 patch `freshness` 內使用的 `load_closed`）→ 確認 run 用到 closed（例：today=2026-02-19 時三個 check 的 expected 都是 2026-02-11）。

`tests/test_workflow_guard.py` 末尾加 `test_rebuild有休市日曆步驟`：rebuild.yml 有步驟 run 含 `reference.trading_calendar`、`continue-on-error` 為真、位置在含 `git add data/derived/` 的步驟之前。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_trading_calendar.py tests/test_freshness_calendar.py tests/test_last_trading_day_guard.py tests/test_workflow_guard.py tests/test_pack_source_label.py -q ; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python scripts/freshness_check.py ; echo EXIT=$?
```
預期：第一段 EXIT=0；第二段照常印三行（本機沒有日曆檔＝退回只避六日，EXIT 0 或 1 都可，看本機資料新舊；回報照抄三行）。

## 回報（寫 `collab/from-sonnet-k30.md`，欄位照抄，不貼程式碼）
- 完成項：
- commit（hash＋標題，一個 commit）：
- PROOF 輸出（測試數字、第二段三行）：
- 偏離框架或自行採用的小決定：
- 需要 Opus 決定的事：
