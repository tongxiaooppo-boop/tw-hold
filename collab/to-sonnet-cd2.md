【tw-hold】D:\g\claude\tw-hold — 任務書 C-D2 成交量扣鉅額交易（v2026-12-06 r3：terra 審兩輪（第 1 輪 8 條，採 1/3/4/7/8、部分採 2、不採 5/6；第 2 輪採 R2-01／03、不採 R2-02），見文末）

## 規則
- 直接在 `D:\g\claude\tw-hold`（branch main）工作；禁 stash／reset／checkout；只 `git add` 你改的檔；**不 push**。
- 介面、常數、欄位名照寫；框架有問題停下回報（最多 2 次）。暫存只放 `collab/tmp_cd2/`，結束前刪。
- 網路只准用下面兩個官方端點（測試一律用假資料，不打網路）。python 前加 `PYTHONIOENCODING=utf-8`。

## 背景（使用者 12/6 定：量比、爆量扣除鉅額交易）
自建日線的成交量＝官方成交股數，含鉅額交易；少數股票有大單時量差數十到上千倍（3709 2026-10-08 官方 6,263,225 股，其中上櫃鉅額 2 筆共 6,000,000 股；Yahoo 259,100）。量比、爆量、20 日均量規則會被灌爆。做法：**在產資料包時扣掉當日鉅額成交股數**，下游（tw-swing）不改。
官方來源（Opus 12/6 實測）：
- 上市：`https://www.twse.com.tw/rwd/zh/block/BFIAUU?date=YYYYMMDD&selectType=S&response=json`。2005-04-04 起。`fields` 依年份不同（2010 年多「交割期別」）→ **用欄名「證券代號」「成交股數」找欄位**；最後一列「總計」排除；同代號多筆要加總。休市或無資料：stat 非 OK 且含「沒有符合」→ 空；其他 stat 非 OK → 失敗。
- 上櫃：`https://www.tpex.org.tw/web/stock/block_trade/daily_qutoes/block_day_result.php?l=zh-tw&d=民國年/MM/DD&o=json`。`tables[0]`，欄名「代號」「成交股數」，代號有尾端空白要 strip；`totalCount` 0＝當日沒有。
- 已知限制（不做）：上市「股票組合」型（selectType=M，要逐籃再查才拆得到個股，12/4 全市場才 30.4 萬股）不扣；零股、盤後定價也不扣（使用者只定鉅額）。

## 1. 新檔 `scripts/selfhost_block.py`
```python
OUT_COLS = ["date", "ticker", "market", "block_volume"]   # date＝datetime64，market＝"TW"/"TWO"，block_volume＝int64（股）
STATUS_COLS = ["date", "market", "status", "rows"]        # status ∈ "ok"（有鉅額）／"empty"（官方明確回當天沒有）／"fail"
SLEEP_SEC = 3.0
DEFAULT_DAYS = 10            # 每班重抓最近幾個日曆天（官方偶爾晚上才補齊）
RETRY_BACK_DAYS = 60         # 狀態表裡 60 天內的 fail 日，每班一起重抓

def parse_twse(js: dict, day: pd.Timestamp) -> pd.DataFrame       # 回 OUT_COLS；官方明確無資料回空表；格式不符 raise ValueError
def parse_tpex(js: dict, day: pd.Timestamp) -> pd.DataFrame
def fetch_day(day: pd.Timestamp, get=None) -> dict[str, tuple[str, pd.DataFrame]]
    # {"TW": (status, df), "TWO": (status, df)}；get 回 None 或 parse raise → ("fail", 空表)；空表成功 → "empty"；有列 → "ok"
    # get＝可注入的 HTTP（url→dict|None；預設 import scripts/selfhost_raw_prices.py 現成的 `_get`）
def merge(old: pd.DataFrame | None, old_status: pd.DataFrame | None,
          results: dict[pd.Timestamp, dict[str, tuple[str, pd.DataFrame]]]) -> tuple[pd.DataFrame, pd.DataFrame]
    # 只對 status 為 ok／empty 的 (date, market) 用新結果整批取代舊列；fail 的 (date, market) 舊列原樣保留、狀態記 fail
    # （但舊狀態是 ok／empty 時維持舊狀態，不被這次失敗降級）。回 (block, status)，各自依 date,market(,ticker) 排序。
    # block 的 (date, ticker, market) 必須唯一（同代號多筆在 parse 時已加總），違反 raise。
def main(argv=None) -> int
    # --out PATH（預設 data/selfhost/block_trades.parquet）、--status PATH（預設同目錄 block_status.parquet）
    # --start/--end YYYY-MM-DD（預設：今天台北往回 DEFAULT_DAYS 天＋狀態表 RETRY_BACK_DAYS 內 fail 的日子；台北日期用 reference/tpe_time.taipei_today）
    # 只抓週一到週五（休市日官方回明確無資料＝empty，可接受）。有任何 fail → 最後 exit 1（成功的照寫）。
    # 印「鉅額 N 天 M 列；empty E；失敗 K（日期列出）」
```

## 2. `scripts/selfhost_to_datapack.py`
```python
def subtract_block(px: pd.DataFrame, block: pd.DataFrame | None, status: pd.DataFrame | None,
                   block_sha256: str | None = None) -> tuple[pd.DataFrame, dict]
    # px 有 ticker、market、date、volume。以 (ticker, date, market) 左併；volume = max(volume − block_volume, 0)（缺 block → 不扣）。
    # block None → 原樣回傳、stats {"applied": False}。
    # stats＝{"applied": True, "rows": 扣到的列數, "clipped": 夾 0 的列數, "sha256": block_sha256（CLI 讀 --block 檔的位元組算 sha256 傳入；函式不自己算），
    #         "coverage": {market: [最早 ok/empty 日, 最晚 ok/empty 日]}, "fail_dates": {market: [px 涵蓋期間內 status=fail 或沒有狀態的交易日，最多列 20 個]}}
    #   （「px 涵蓋期間」＝ px 的 date 範圍 ∩ 狀態表最早日之後；沒狀態表 → fail_dates 不算、記 None）
```
- 新參數 `--block PATH`、`--block-status PATH`（可省）。產 price_csv 之前呼叫；stats 寫進 zip 的 manifest（欄 `volume_ex_block`），並註明 `"volume_basis": "官方成交股數扣單一證券鉅額（不扣組合型、零股、盤後）"`；印一行摘要。
- 檔不存在 → 印 warning「未扣鉅額」、不失敗。fail_dates 非空 → 印 warning，**不擋發佈**（使用者原則：自癒優先於擋，下一班會補抓重做）。
- `raw_prices_merged.parquet`（原始層）**不扣**，維持官方原值；manifest 已註明 zip 的 Volume 口徑。

## 3. `.github/workflows/selfhost_datapack.yml`
- 新步驟「鉅額交易（最近 10 天＋待補）」放在「來源有沒有變」**之前**：`gh release download datapack-selfhost -p block_trades.parquet -p block_status.parquet -D "$B"`（沒有不失敗）→ 記下載前兩檔 sha256 → `python scripts/selfhost_block.py --out "$B/block_trades.parquet" --status "$B/block_status.parquet"` → 輸出 `block_changed=true/false`（兩檔雜湊任一變了）。`continue-on-error: true`。**腳本那行要 `set +e; python …; rc=$?; set -e`，先算雜湊、寫完 `$GITHUB_OUTPUT`，最後才 `exit "$rc"`**（否則抓取部分失敗時 block_changed 沒寫出、後面誤 skip）。
- 「來源有沒有變」的 skip 條件改成：原本條件成立 **且** `block_changed != 'true'` 才 skip。
- 「內容有沒有變（併入結果的雜湊）」的「沒變，不重做」也要 `block_changed != 'true'` 才成立。
- 「產 zip」加 `--block "$B/block_trades.parquet" --block-status "$B/block_status.parquet"`；「發佈」在 zip 之後用 `release_put.py put datapack-selfhost` 上傳這兩檔。
- 不加排程、不改其他步驟（閘門 `selfhost_zip_gate.py` 不比成交量，不用改）。

## 4. 歷史回補（Opus 本機跑，不是你跑）
`python scripts/selfhost_block.py --start 2015-01-05 --end <今天> --out data/selfhost/block_trades.parquet`，約 2,900 交易日×2 請求，約 5 小時；跑完 Opus 上傳 Release。你只要確保 `--start/--end` 長區間可中斷重跑（已有的日期仍會重抓，可接受）。

## 5. 測試 `tests/test_selfhost_block.py`（名稱照寫）
1. `test_parse_twse_新格式加總與總計` 兩筆同代號 + 總計列 → 一列、股數相加
2. `test_parse_twse_舊格式交割期別` 2010 欄位 → 正確找到「成交股數」
3. `test_parse_twse_無資料` stat「很抱歉，沒有符合條件的資料!」→ 空表
4. `test_parse_twse_其他錯誤raise`
5. `test_parse_tpex_代號去空白` 3709 兩筆 2,500,000＋3,500,000 → 6,000,000
6. `test_merge_當天全集覆蓋` 舊檔 day1 TW 有 A，新抓 day1 TW ok 只有 B → day1 TW 只剩 B；day0 保留
7. `test_merge_單邊失敗保留舊列` day1 TW fail、TWO ok → TW 舊列與舊狀態（ok）保留、TWO 換新
8. `test_subtract_block_扣減與夾零` 3709 6,263,225 − 6,000,000 → 263,225；扣成負 → 0、clipped 1
9. `test_subtract_block_分市場` 同代號 TW 有鉅額、TWO 那列不被扣
10. `test_subtract_block_無檔不扣` → applied False、volume 不變
11. `test_subtract_block_列出待補日` 狀態表 day2 TW fail → fail_dates["TW"] 含 day2
12. `test_workflow_鉅額步驟` 讀 yml：鉅額步驟在「來源有沒有變」之前且 continue-on-error、run 內有 `set +e` 且 `exit "$rc"` 在寫 GITHUB_OUTPUT 之後、skip 條件含 block_changed、產 zip 帶 `--block`、發佈含 block_trades 與 block_status（照 `tests/test_workflow_guard.py` 的讀 yml 寫法）

## PROOF_CMD
```
cd D:/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest tests/test_selfhost_block.py tests/test_workflow_guard.py -q     # 12 個新測試全過、退出碼 0
PYTHONIOENCODING=utf-8 python scripts/selfhost_block.py --start 2026-10-06 --end 2026-10-09 --out collab/tmp_cd2/b.parquet
#   預期：印「…失敗 0…」，status 檔 4 天×2 市場 8 列皆 ok/empty，檔內 3709 2026-10-08 block_volume = 6000000
```

## 回報 `collab/from-sonnet-cd2.md`（欄位固定：完成項、commit、PROOF 數字、需要決定的事），不貼程式碼。
commit 訊息開頭「自建資料包：成交量扣鉅額交易（C-D2）」，結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`。

## 審查處理（r2，terra 2026-12-06）
- 採：CD2-01（鉅額步驟移到 skip 判斷前、雜湊進 skip 條件）、03／07／08（狀態表 ok/empty/fail、fail 日 60 天內每班重抓、manifest coverage／fail_dates）、04（三鍵併、唯一性檢查）。
- 部分採：CD2-02 只記 coverage 與待補日、不擋發佈（使用者原則：自癒優先、不擋；下一班補抓會重做）。
- 不採：CD2-05 原始層 raw_prices_merged 維持官方原值（它是「原始」層；長波段 v2 的成交量讀 bundle prices_adj，見 screener/swing_v2/live.py:41）；CD2-06 誤判，zip 閘門不比成交量（selfhost_zip_gate.py 檢查 1–7 無 volume）。
- 第 2 輪：採 R2-01（set +e 先寫 output 再 exit rc）、R2-03（block_sha256 參數）；不採 R2-02（已 ok/empty 的日子之後重抓失敗不代表資料錯；官方逾 10 天才補檔罕見，成本不值得）。
