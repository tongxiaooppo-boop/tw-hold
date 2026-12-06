# 【tw-hold＋tw-swing】階段 C 第二批：事件日期容錯／停止買賣日／市值退路／台北日期（任務書 v2026-12-06b）

工作目錄：`D:/g/claude/tw-hold`、`D:/g/claude/tw-swing`（主目錄直接改；**禁** stash／reset／checkout／rebase；只 `git add` 你改的檔；commit 到 master、**不 push**；commit 訊息結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`）。
暫存檔只放 `D:/g/claude/tw-hold/collab/_tmp_c2/`，結束前刪掉。不准上網。python 前加 `PYTHONIOENCODING=utf-8`。
四件各自 commit（共 4～5 個 commit），做完一件跑該件測試再做下一件。

---

## 件 1　T-072：減資／面額事件日期解析失敗不中斷整批（tw-hold）

要讀：`scripts/selfhost_events.py` 第 80–140、220–300 行。

現況：`_roc()`（約 86 行）遇到沒見過的日期格式會 `ValueError`；`_parse_action_table()`（235 行起）逐列呼叫 `_roc(r[i_date])` 沒有 try，一列壞掉整個 `fetch_official_actions` 中斷。

改法（框架定死）：
- `_roc` **不改**（其他呼叫者靠它拋錯）。新增 `_roc_or_none(s) -> pd.Timestamp | None`：包 `_roc`，`ValueError`／`TypeError`／`IndexError` 回 `None`。
- `_parse_action_table` 迴圈改用 `_roc_or_none`；回 None 的列略過並計數。迴圈結束若略過數 > 0：`print(f"::warning::{source} 日期無法解析 {n} 列，例：{原始值前 3 個}", file=sys.stderr)`，並且 `problems is not None` 時 `problems.append(f"{source} 日期無法解析 {n} 列")`（problems 非空時每日窗口不會宣稱已涵蓋，等於失敗台帳）。
- 測試 `tests/test_selfhost_events_parse.py`（新檔）：
  - `test_日期壞一列不中斷`：一張表 3 列，第 2 列日期 `"115年13月99日"`→ 回 2 列、problems 有一條含「日期無法解析 1 列」。
  - `test_roc_or_none_格式`：`"115/01/13"`、`"1150113"`、`"115年1月13日"` 回正確 Timestamp；`"abc"`、`""` 回 None。

## 件 2　T-073：面額變更／減資保留停止買賣起日（tw-hold）

同一檔。現況：只在 `detail` JSON 存 `row[:10]` 原始格，沒有可查的停牌起日。

改法：
- `_parse_action_table` 開頭找欄位：`i_halt = next((f.index(n) for n in ("停止買賣日期", "停止買賣起日", "停止買賣開始日期", "最後交易日") if n in f), None)`。
- 每列：`i_halt` 不是 None 時 `h = _roc_or_none(r[i_halt])`；`h` 有值就在 `detail` dict 加 `"halt_date": h.strftime("%Y-%m-%d")`。**不新增 DataFrame 欄位**（下游 schema 不動），只進 detail JSON。
- 找不到欄位不警告（有些表本來就沒有）。
- 測試（同上新檔）：`test_detail有halt_date`：fields 含「停止買賣日期」、值 `"115/03/02"` → detail 解析後 `halt_date == "2026-03-02"`；`test_沒有停牌欄不報錯`：fields 不含 → detail 沒有 halt_date 鍵、列照常產出。

## 件 3　市值退路不再「股本÷10」（tw-hold）

要讀：`screener/screen.py` 第 60–130、160–215 行；`build_factors.py` 第 290–345 行；`reference/share_basis.py` 第 1–75、160–200 行；`tests/test_screen_par_value.py`、`tests/test_screen_capital_net.py`（全檔）。

現況：universe 沒給市值時退回 `收盤 × 股本 ÷ 10`（`screen.py:80`、`:115`、`:208`；`build_factors.py:307`），面額不是 10 元的股票（1、2.5、5 元等約 20 檔）會算錯。使用者 12/6 定：改用面額，**拿不到面額就留空（NaN）**。

框架（介面定死，不准改名）：
1. `reference/share_basis.py` 新增
   ```python
   def par_today_known(basic: dict | None) -> float | None:
       """同 common_par_today，但官方面額與「實收資本÷總發行股數」都拿不到時回 None（不退 10）。"""
   ```
2. `build_factors.py` 新增
   ```python
   def _fallback_shares(qf: pd.DataFrame, basic_path=Path("data/upstream/company_basic.parquet")) -> pd.Series:
       """ticker → 今天基準普通股數（退路用）。每檔取最新一季：
       par = par_today_known(該檔 company_basic 列轉 dict)；par 是 None → 不放（NaN）；
       否則 shares_today_basis(ticker, screen._cap_basis(該列), period_end, par, preferred_shares)。
       company_basic 檔不在 → 回空 Series 並 print('::warning::company_basic 不在，市值退路留空')。
       EventsUnavailable → 回空 Series 並 print 同型 warning（不拋）。"""
   ```
3. `screener/screen.py`：
   - `_market_cap(row_capital_stock, close)` 改為 `_market_cap(close: pd.Series, shares: pd.Series | None) -> pd.Series`：`shares` 是 None → 全 NaN；否則 `close * shares.reindex(close.index)`。
   - `screen_deposit`、`screen_value` 各加關鍵字參數 `fallback_shares: pd.Series | None = None`（放在參數最後）。原本 `_market_cap(_cap_basis(d), …)`、`shares.fillna(_cap_basis(d) / 10.0)`、`d["close"] * (_cap_basis(d) / 10.0)` 三處都改成用 `fallback_shares`（沒給 → NaN）。universe `market_cap` 優先的順序不變。docstring 裡「退回股本÷10」的句子改成「退回 fallback_shares×收盤，沒有就留空」。
4. `build_factors._top500_by_mktcap(qf, prices)` 改用 `_fallback_shares(qf)` 乘收盤；`screen_all()` 算一次 `fb = _fallback_shares(qf)` 傳給 `_top500_by_mktcap`（加參數 `fallback_shares`）、`screen_deposit`、`screen_value`。`uni_note` 的「改用 capital_stock×收盤 估市值前500」改成「改用面額×股數 估市值前500」。
5. 全 repo `grep -rn "/ *10\.0" screener build_factors.py build_lists.py` 不得再有股本÷10 的市值／股數算式（其他意義的 /10 不動，回報列出你保留的）。

既有測試：若有測試靠「沒給 market_cap 就 ÷10」的舊行為，**只准**改成明確傳 `fallback_shares=<股本/10 的 Series>` 讓預期值不變，不准改預期數字；回報列出改了哪些測試。
新測試 `tests/test_market_cap_fallback.py`：
- `test_par_today_known`：`{"par_value": 1.0}`→1.0；`{}`→None；`None`→None；`{"paid_in_capital": 1e9, "issued_shares": 4e8}`→2.5。
- `test_沒給退路股數留空`：`screen_deposit`（或 `screen_value`）給 prices、不給 market_cap、不給 fallback_shares → 該檔 `market_cap` 是 NaN（不是股本÷10）。
- `test_退路用面額`：面額 1 元、股本 1e8、收盤 10、給 `fallback_shares=pd.Series({"XXXX": 1e8})` → market_cap＝1e9。
- `test_fallback_shares_缺company_basic`：`basic_path` 指到不存在的檔 → 回空 Series、不拋錯。

## 件 4　台北日期統一（tw-hold＋tw-swing）

現況：GitHub runner 是 UTC，台灣 00:00–07:59 跑會把「今天」算成昨天（tw-swing `snapshot.py` 已有實測事故）。tw-hold 約 30 處、tw-swing 6 處還用主機時間。

框架：
- tw-hold 新增 `reference/tpe_time.py`，**照抄** tw-swing `src/twswing/data/snapshot.py` 的 `TAIPEI`（固定 UTC+8，不用 zoneinfo）、`taipei_today()`、`taipei_now()` 三者實作與 docstring 要點（檔頭註明出處，兩邊行為相同）。另加 `taipei_date() -> datetime.date`（＝`taipei_today().date()`）。
- 取代規則（機械替換，語意不變）：
  | 原寫法 | 換成 |
  |---|---|
  | `date.today()`、`datetime.today().date()`、`datetime.now().date()` | `taipei_date()` |
  | `pd.Timestamp.today().normalize()`、`pd.Timestamp.now().normalize()` | `taipei_today()` |
  | `pd.Timestamp.now()`、`pd.Timestamp.today()` | `taipei_now()` |
  | `datetime.now()`（naive datetime） | `taipei_now().to_pydatetime()` |
  | `datetime.today()` | 同上 |
  已帶 `tz=`／`ZoneInfo`／`timezone.utc` 的不動。
- 範圍：tw-hold `app/ build_*.py fetch_bundle.py reference/ screener/ scripts/`；tw-swing `src/ scripts/`。**不動** `tests/`、`research/`、`data/`、`_archive*`。
- 匯入：tw-hold 用 `from reference.tpe_time import ...`；`scripts/` 底下沒把 repo 根目錄放進 `sys.path` 的，補 `sys.path.insert(0, str(Path(__file__).resolve().parents[1]))`（照該檔已有的 sys.path 寫法）。tw-swing 用 `from twswing.data.snapshot import taipei_today, taipei_now`（scripts 本來就 PYTHONPATH=src；看該檔已有的 twswing import 寫法照做）。
- 真的必須用主機時間的（例：量測耗時），保留並在同一行加註 `# tz-ok: 理由`。
- 測試（兩邊各一檔 `tests/test_no_host_date.py`）：掃上述範圍所有 `.py`，regex `date\.today\(\)|datetime\.(now|today)\(\)|Timestamp\.(now|today)\(\)`，排除同行含 `tz=`、`ZoneInfo`、`timezone.utc`、`TAIPEI`、`# tz-ok` 的；命中數必須是 0，失敗訊息列出檔案:行。tw-hold 另加 `test_tpe_time_跨日`：monkeypatch `reference.tpe_time.datetime` 讓 UTC 時間＝2026-12-06T23:30Z → `taipei_date()`＝2026-12-07（寫法照 tw-swing 既有測試，若有）。

---

## 不准做
- 不改 `_roc` 本體、不改事件 DataFrame 欄位、不改 universe 市值優先順序、不改任何 workflow／cron。
- 件 4 只做表列機械替換；看到其他問題寫進回報，不修。
- 不 push。

## PROOF_CMD（全部要過）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost_events_parse.py tests/test_market_cap_fallback.py tests/test_no_host_date.py tests/test_screen_par_value.py tests/test_screen_capital_net.py tests/test_value.py tests/test_bug3.py -q
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest tests/test_no_host_date.py -q
cd D:/g/claude/tw-hold && grep -rnE "date\.today\(\)|datetime\.(now|today)\(\)|Timestamp\.(now|today)\(\)" app build_*.py fetch_bundle.py reference screener scripts | grep -vE "tz=|ZoneInfo|timezone\.utc|TAIPEI|# tz-ok" | wc -l
cd D:/g/claude/tw-swing && grep -rnE "date\.today\(\)|datetime\.(now|today)\(\)|Timestamp\.(now|today)\(\)" src scripts | grep -vE "tz=|ZoneInfo|timezone\.utc|TAIPEI|# tz-ok" | wc -l
```
預期：pytest 全 passed、0 failed；兩個 grep 數字都是 `0`。
最後各跑全套（看退出碼，貼最後一行）：tw-hold `python -m pytest -q -p no:cacheprovider --deselect "tests/test_consistency.py::test_畫面不含舊名詞"`；tw-swing `python -m pytest -q -p no:cacheprovider`。
另驗匯入（不要跑 build，會改資料）：`cd D:/g/claude/tw-hold && python -c "import build_factors, build_lists, fetch_bundle"` 不報錯。

## 回報 `tw-hold/collab/from-sonnet-c2.md`（欄位寫死，不貼程式碼）
- 完成項（件 1～4）
- commit：每個 hash＋一行訊息（標明 repo）
- PROOF：各 pytest passed／failed、兩個 grep 數字、兩套全套最後一行與退出碼
- 件 3：改了哪些既有測試；保留的 `/10.0` 清單（檔:行＋意義）
- 件 4：加 `# tz-ok` 的位置與理由；補 sys.path 的檔
- 需要決定的事（沒有寫「無」；本任務最多停下問 2 次，問法：問題一句＋2–3 選項＋你的建議）
