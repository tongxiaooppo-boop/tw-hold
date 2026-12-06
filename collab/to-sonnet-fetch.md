【tw-hold＋tw-swing】抓取小修 T-014／T-015／T-107／T-075／T-110 — 任務書 v2026-12-06
路徑：tw-hold＝`D:/g/claude/tw-hold`、tw-swing＝`D:/g/claude/tw-swing`。直接在兩個主目錄改（目前只有你在改程式）。

## 規矩
- 只准讀下面「要讀的檔案」；不確定就停下回報，不要摸索。框架（函式名、簽名、常數、行為）照本書，不准改。
- 禁止 git stash／reset／checkout／push；只 `git add` 自己改的檔。commit 用預設信箱（不要設 author）。
- 暫存檔只放各 repo 內並在結束前刪掉。不准上網搜尋；PROOF 的連網檢查照指令跑。
- python 一律 `PYTHONIOENCODING=utf-8`。

## 要讀的檔案
- tw-hold `scripts/_retry.py`（全檔）、`scripts/selfhost_raw_prices.py:60-200`、`scripts/selfhost_chips.py:55-75`、`scripts/selfhost_shares.py:70-85`、`scripts/selfhost_tdcc.py:85-100`、`tests/test_selfhost.py:1-40`、`tests/test_selfhost_openapi_daily.py:700-720`（樣板：monkeypatch `rp._get`）
- tw-swing `src/twswing/data/watchlist.py:1-95`、`src/twswing/data/certs/twca_chain.pem`（Opus 已產，不准改）

---

## 第 1 步 tw-hold（T-015、T-014、T-107）→ 一個 commit

### 1a T-107 錯誤訊息保留頭尾（`scripts/_retry.py` 新增）
```python
def short_err(e: object, n: int = 200) -> str:
    """錯誤訊息過長時保留頭尾、中間以 ' … ' 省略（SSL／連線錯誤的主機與狀態常在尾端）。
    回 f"{type(e).__name__}: {msg}"（e 是 Exception 時）；e 是字串就只處理字串。長度 ≤ n＋3。"""
```
套用：`selfhost_raw_prices.py`、`selfhost_chips.py`、`selfhost_shares.py`、`selfhost_tdcc.py` 的「請求失敗（第 N 次）」那行，`{str(e)[:80]}` → `{_retry.short_err(e)}`（這三支若沒 import `_retry` 就照 raw_prices 第 37 行的方式 import）。其他 `[:80]`／`[:100]` 不動。

### 1b T-015 數字內含空白（`selfhost_raw_prices.py`）
`_num` 與 `_num_signed`：去逗號後再去掉**所有**空白（`re.sub(r"\s+", "", s)`），其餘不變。

### 1c T-014 改版不可當休市（`selfhost_raw_prices.py`）
新增：
```python
def _find_table(tables: list | None, need: tuple[str, ...]) -> dict | None:
    """回第一個 fields 含全部 need 欄名的表（官方改標題時仍找得到）；沒有回 None。"""
```
- `fetch_twse`，stat 為 OK 之後：先照舊用 title 含「每日收盤行情」且有 data 的表；找不到改 `_find_table(j.get("tables"), ("開盤價", "收盤價", "成交股數"))`，該表有 data 才用；**兩者都沒有 → 印 `::warning::TWSE {ymd} stat=OK 但找不到每日收盤行情表（可能改版），當失敗處理` 並回 None**（原本回空表＝休市，這就是 bug）。
- `fetch_tpex`：日期檢查後，`j.get("stat")` 不是 None 且 `str(stat).lower() != "ok"` → warning＋回 None。表改用 `_find_table(j.get("tables"), ("開盤", "收盤", "成交股數"))`；**找不到表 → warning（同上措辭，TPEx）＋回 None**；找到但 `totalCount` 為 0 或 data 空 → 空表（休市）。
  - Opus 12/6 實測：TPEx 休市（2026-12-06、2015-02-18、2010-01-02、未來日 12-09）都回 `stat=ok` 且有「上櫃股票行情」表（fields 19 欄、totalCount 0）；交易日 totalCount 13719。所以「沒有表」從來不是正常休市。
- 其他函式（`collect_day` 等）不改。

### 1d 測試（加在 `tests/test_selfhost.py` 末尾，名稱照抄）
- `test_num_內含空白`：`rp._num_signed("- 0.35") == -0.35`；`rp._num_signed(" +1.5 ") == 1.5`；`rp._mark("- 0.80 ") == ("", -0.8)`；`rp._num("1, 234.5") == 1234.5`
- `test_short_err_保留頭尾`：`s = "a"*300 + "HOST:443"`；`r = _retry.short_err(s)`；`r.endswith("HOST:443")`、`r.startswith("aaa")`、`len(r) <= 203`；短字串原樣；`_retry.short_err(ValueError("x")) == "ValueError: x"`
- `test_fetch_twse_OK但無行情表當失敗`：monkeypatch `rp._get` 回 `{"stat":"OK","date":"20261204","tables":[{"title":"價格指數","fields":["指數"],"data":[["x"]]}]}` → `rp.fetch_twse(date(2026,12,4)) is None`
- `test_fetch_twse_標題改版仍以欄位找到表`：表 title 改成 `"收盤行情(新)"`，fields＝`["證券代號","證券名稱","成交股數","成交筆數","成交金額","開盤價","最高價","最低價","收盤價","漲跌(+/-)","漲跌價差"]`，一列 2330 → 回 1 列、close 正確
- `test_fetch_tpex_休市空表`：`{"stat":"ok","date":"20261206","tables":[{"title":"上櫃股票行情","totalCount":0,"fields":[...19 欄含 開盤/收盤/成交股數...],"data":[]}]}` → 空 DataFrame（不是 None）
- `test_fetch_tpex_無行情表當失敗`：`tables` 為 `None`、`[]`、或只有 fields 不含「收盤」的表 → 三種都 None
- `test_fetch_tpex_stat非ok當失敗`：`stat="error"` → None

## 第 2 步 tw-swing（T-075、T-110）→ 一個 commit

### 2a `src/twswing/data/watchlist.py` 的 `fetch_json`（簽名與回傳 `(資料, 是否驗證了TLS, 錯誤訊息)` 不變）
常數（模組層，名稱照抄）：
```python
CA_TWCA = Path(__file__).with_name("certs") / "twca_chain.pem"   # TWCA 中繼＋根憑證（Opus 2026-12-06 從 TPEx 取下）
RETRY_WAITS = (10, 20)      # 與 tw-hold scripts/_retry.py 相同：最多 3 次，失敗後等 10、20 秒
RETRY_STATUS = {307, 429} | set(range(500, 600))
_sleep = time.sleep         # 測試 monkeypatch 用
```
行為：
1. 最多 3 次嘗試。每次 `requests.get(url, headers=HEADERS, timeout=TIMEOUT, verify=<當前 verify>)`，當前 verify 初始為 `True`。
2. 可重試：`ConnectionError`、`Timeout`、狀態碼在 `RETRY_STATUS`、`r.json()` 失敗（限流時會回 HTML）。重試前 `_sleep(RETRY_WAITS[i])`；最後一次失敗不等。
3. 其他 4xx：不重試，直接回 `([], True, f"HTTPError: {狀態碼} …")`。
4. `SSLError`：把當前 verify 換成 `str(CA_TWCA)` **立即**再試（不等、不算進 3 次之外的額外次數也可，但總請求數 ≤ 4）；換過之後再 SSLError → 回 `([], True, "SSLError: …")`。**全檔不准出現 `verify=False`，刪掉 `urllib3.disable_warnings`。**
5. 成功一律回 `(json, True, None)`。`tls_verified` 欄位保留（下游有讀），值以後恆為 True。
6. 錯誤訊息格式 `f"{type(e).__name__}: {e}"`，超過 200 字保留頭尾（照 tw-hold `short_err` 的寫法在本檔寫一個私有 `_short`，不跨 repo import）。
7. 更新模組 docstring「TPEx 的 TLS 問題」段與 `fetch_json` docstring：改成「不再降級；SSL 失敗改用 repo 內 TWCA 憑證鏈重試，仍失敗＝抓取失敗。2026-08-27、09-02 兩份快照 tls_verified=False 是舊版降級留下的」。

### 2b 測試 `tests/test_watchlist_fetch.py`（新檔，名稱照抄；全部 monkeypatch `requests.get` 與 `wl._sleep`，不連網）
- `test_5xx退避後成功`：503 → 200 → 回資料、verified True、sleeps＝[10]
- `test_非JSON重試`：第一次 200 但 `.json()` 拋 ValueError → 第二次成功；sleeps＝[10]
- `test_4xx不重試`：404 → 呼叫 1 次、err 含 "404"
- `test_重試用盡回錯誤`：三次 502 → 呼叫 3 次、sleeps＝[10, 20]、資料 []、err 非 None
- `test_SSL失敗改用TWCA不關驗證`：第一次 SSLError、第二次成功 → 第二次 kwargs `verify == str(wl.CA_TWCA)`；所有呼叫都沒有 `verify=False`
- `test_SSL兩次失敗回錯誤`：兩次 SSLError → 資料 []、err 以 "SSLError" 開頭
- `test_憑證檔四張`：`CA_TWCA` 存在且 `"BEGIN CERTIFICATE"` 出現 4 次
- `test_src與scripts無verify_False`：掃 `src/`、`scripts/` 所有 .py，沒有 `verify=False` 字樣

## PROOF_CMD（兩步都做完後跑，貼結果數字到回報）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost.py tests/test_selfhost_openapi_daily.py -q ; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -c "import sys;sys.path.insert(0,'scripts');import selfhost_raw_prices as r;from datetime import date;a=r.fetch_twse(date(2026,12,4));b=r.fetch_tpex(date(2026,12,4));c=r.fetch_tpex(date(2026,12,6));print(len(a),len(b),len(c))"
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest tests/test_watchlist_fetch.py tests/test_backfill_valuation.py tests/test_full_delivery.py -q ; echo EXIT=$?
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 PYTHONPATH=src python -c "from twswing.data import watchlist as w;[print(u[:45],len(d),v,e) for u in (w.TWSE_PUNISH,w.TPEX_DISPOSAL) for d,v,e in [w.fetch_json(u)]]"
```
預期：兩個 pytest `EXIT=0`、新測試全過；第二行約 `1000+ 800+ 0`（上市、上櫃 12/4 有資料，12/6 休市 0）；第四行兩列 `True None`、筆數 >0。
**全套測試不用跑**（Opus 驗收時跑）。

## 回報（寫 `D:/g/claude/tw-hold/collab/from-sonnet-fetch.md`，欄位照抄，不貼程式碼）
- 完成項：
- commit（兩 repo 各 hash＋標題）：
- PROOF 輸出（四段數字）：
- 偏離框架或自行採用的小決定：
- 需要 Opus 決定的事：
