【tw-hold】重大訊息進雷達（ai6 DECISIONS 第 15 項）— 任務書 v1（2026-12-01，Opus 定框架）

專案：`D:\g\claude\tw-hold`（直接在主目錄做，不開 worktree）。

## 0. 規矩（不准自行發揮）
- **只准讀這些檔**：本任務書；`app/stock_pack.py`（第 1–200 行、第 380–530 行、第 743–1212 行）；`tests/test_stock_pack.py`（全檔）；`.github/workflows/rebuild.yml`（第 200–230 行）。其他檔不讀。
- 只准改／新增：`reference/material_news.py`（新）、`scripts/collect_material_news.py`（新）、`tests/test_material_news.py`（新）、`app/stock_pack.py`、`tests/test_stock_pack.py`、`.github/workflows/rebuild.yml`。
- 不加依賴（`requirements.txt` 只有 pandas／pyarrow／streamlit／plotly）：抓網路用 `urllib.request`，不准用 requests。
- 不准連網跑測試：測試一律注入假 fetch。不准打 MOPS（`mops.twse.com.tw`）任何端點。
- 暫存檔、一次性腳本只准放 `D:\g\claude\tw-hold\collab\tmp_news\`，結束前刪掉。禁 `git stash／reset／checkout`，只 `git add` 自己改的檔。
- 介面（函式名、參數、欄名、常數名）照本書，不准改；覺得有問題就停下，用「問題一句＋2–3 選項＋建議」寫進回報。最多停 2 次。
- 不要用網路搜尋、網頁抓取。

## 1. 資料檔規格：`data/derived/material_news.parquet`
全市場、上市＋上櫃、滾動保留近 365 天。欄位（全部字串，缺值 None）：

| 欄 | 內容 |
|---|---|
| date | 發言日期 `YYYY-MM-DD` |
| time | 發言時間 `HH:MM:SS` |
| stock_id | 公司代號 |
| name | 公司名稱 |
| market | `twse`／`tpex` |
| subject | 主旨（空白正規化：`\r\n`、`\n`、連續空白 → 單一空白，strip） |
| clause | 符合條款（TSD 來源為 None） |
| fact_date | 事實發生日 `YYYY-MM-DD`（TSD 來源為 None） |
| source | `tsd`／`twse_openapi`／`tpex_openapi` |

排序 date, time, stock_id。去重鍵 (date, time, stock_id, subject)；重複時保留 source 不是 `tsd` 的那列（有 clause）。

## 2. `reference/material_news.py`（新，純函式＋一支 fetch）
```python
TWSE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap04_L"
TPEX_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O"
COLS = ["date", "time", "stock_id", "name", "market", "subject", "clause", "fact_date", "source"]
KEEP_DAYS = 365

def roc_to_iso(s) -> str | None      # "1151130"→"2026-11-30"；"991231"→"2010-12-31"；末 4 碼＝MMDD、前面＝民國年；不合法→None
def hms(s) -> str | None             # "91022"→"09:10:22"；"101052"→"10:10:52"；補零到 6 碼；不合法→None
def norm_subject(s) -> str           # 見上
def fetch_json(url: str, timeout: int = 30, tries: int = 3) -> list[dict]
    # urllib，User-Agent "Mozilla/5.0"，失敗重試（間隔 3 秒），最後一次失敗就 raise；回應用 utf-8 解
def parse_twse(rows: list[dict]) -> pd.DataFrame
    # 鍵先 strip()（實際回應有 "主旨 " 帶尾空白）。鍵：發言日期、發言時間、公司代號、公司名稱、主旨、符合條款、事實發生日
def parse_tpex(rows: list[dict]) -> pd.DataFrame
    # 鍵：發言日期、發言時間、SecuritiesCompanyCode、CompanyName、主旨、符合條款、事實發生日（同樣先 strip 鍵）
def read_tsd(news_dir: Path, since: str) -> pd.DataFrame
    # 讀 news_dir/<年>.csv（年 ≥ since 的年份，檔不存在跳過）；欄 date,time,stock_id,name,market,serial,subject；
    # 只留 market sii→twse、otc→tpex（rotc／pub 丟掉）；date ≥ since；serial 丟掉；source="tsd"；stock_id 讀成字串
def merge(old: pd.DataFrame | None, new: list[pd.DataFrame], today: str, keep_days: int = KEEP_DAYS) -> pd.DataFrame
    # concat → 去重（見 §1）→ 丟 date < today − keep_days 天 → 排序 → 只留 COLS
```
實際回應樣本（2026-12-01 實測，供寫測試）：
- TWSE：`{"出表日期":"1151201","發言日期":"1151130","發言時間":"91022","公司代號":"4977","公司名稱":"眾達-KY","主旨 ":"代子公司…\r\n董事會決議…","符合條款":"第14款","事實發生日":"1151130","說明":"…"}`
- TPEx：`{"Date":"1151130","發言日期":"1151129","發言時間":"70004","SecuritiesCompanyCode":"3489","CompanyName":"長耀地產","主旨":"公告本公司名稱…","符合條款":"第53款","事實發生日":"1151103","說明":"…"}`
- TSD csv：`2026-01-01,00:03:13,4116,明基醫,otc,1,公告本公司代理發言人異動`
「說明」內文不存。

## 3. `scripts/collect_material_news.py`（新，CLI）
參數：`--out`（預設 `data/derived/material_news.parquet`）、`--seed-tsd DIR`（選填，合併 TSD `data/mops/news` 目錄，since＝today−365 天）、`--no-fetch`（不打官方，只合併 TSD）、`--require-existing`（out 不存在就 exit 1、不寫檔）、`--today YYYY-MM-DD`（預設台北今天）。
流程：讀既有 out（有的話）→ 各自 try 抓 TWSE、TPEx（失敗印 `::warning::<哪一個>抓取失敗：<錯誤>`，繼續）→ 若沒帶 `--no-fetch` 且兩個都失敗 → exit 1、不寫檔 → merge → 先寫 `<out>.part` 再 replace → 印一行摘要：`material_news: 總 N 列 (date_min~date_max)；本次 twse=a tpex=b tsd=c；新增 d`。
抓取函式要能在測試裡 monkeypatch（`material_news.fetch_json`）。

## 4. `.github/workflows/rebuild.yml`
在「因子表 → derived-latest release」那一步**之後**加一步（`continue-on-error: true`，`GH_TOKEN: ${{ github.token }}`）：
```bash
mkdir -p data/derived
gh release download derived-latest -p material_news.parquet -D data/derived --clobber || echo "::warning::derived-latest 沒有 material_news.parquet"
python scripts/collect_material_news.py --require-existing
gh release upload derived-latest --clobber data/derived/material_news.parquet
```
（`--require-existing` 防止下載失敗時用當天幾百列蓋掉一年歷史；第一次種子由 Opus 本機上傳。）

## 5. `app/stock_pack.py`
1. `DERIVED_PARQUETS` 加 `"material_news.parquet"`（ensure_derived 會一起拉；docstring「四檔」改「五檔」）。
2. `build_pack`：在 `basis/dividend_recent.csv` 之後產 `basis/news.csv`：讀 `paths.derived_parquet / "material_news.parquet"`，只取 `stock_id == code` 且 `date ≥ now−365 天`，欄 date,time,subject,clause,fact_date,source，依 date,time 新到舊。parquet 不存在 → 走既有 `safe()` 的 missing 路徑；檔在但本股 0 列 → 照寫只有表頭的 csv（0 列是真資料，不是 missing）。欄位中文說明照其他 basis 檔的 put() 寫法。
3. manifest 加頂層鍵 `news_coverage`：`{"from": parquet 的 date 最小值, "to": 最大值}`，parquet 不存在為 `null`。
4. README（`_readme`）：basis 清單加 `news`（近 365 天重大訊息主旨）；第 7 點「本包不含網路新抓資料，也不含 TSD 獨有資料」改成「本包不含網路新抓資料；`news.csv` 較早的部分取自 TSD 備份（重大訊息主旨），其餘為證交所／櫃買中心 OpenAPI 每日收集」。
5. `build_brief`：在「## 股利與除權息」段之後、「## 同業」之前加一段：
```
## 重大訊息（近 90 天，官方公告主旨）
資料涵蓋 {from}～{to}；近 90 天 {N} 則，列最新 {min(N,15)} 則：
- 2026-11-30 主旨（超過 80 字截斷加「…」）
…
近 1 年法說會：{k} 場（最近 {date}）            ← 主旨含「法人說明會」或「法說會」；k=0 寫「近 1 年法說會：0 場」
（只列主旨；內文請至公開資訊觀測站查詢）
```
   - 「近 90 天」以 manifest 的 `generated_at` 對應日期（與 build_pack 的 now 同一天）往回算；用 brief 現有取日期的方式，不要用系統時間。
   - `news_coverage` 的 from 晚於 90 天起點 → 第一行尾加「（涵蓋不足 90 天）」。
   - N=0 → 「近 90 天無重大訊息（資料涵蓋 {from}～{to}）」。
   - 缺 news.csv 或 `news_coverage` 為 null → 「重大訊息：{_NODATA}（缺 material_news）」，比照其他段的缺檔寫法。
   - 「## 讀法」的來源清單加「重大訊息＝news」。
   - `BRIEF_MAX_CHARS` 不改（9000）。

## 6. 測試（名稱照寫，預期值照寫）
`tests/test_material_news.py`（新）：
- `test_roc_to_iso`：上例三個＋`None`→None
- `test_hms`：上例兩個
- `test_norm_subject`：`"a\r\nb  c "`→`"a b c"`
- `test_parse_twse_trailing_space_key`：用上方 TWSE 樣本（鍵 "主旨 "）→ subject 有值、market=twse、date=2026-11-30、time=09:10:22、fact_date=2026-11-30、source=twse_openapi
- `test_parse_tpex`：上方 TPEx 樣本 → stock_id=3489、market=tpex、date=2026-11-29、time=07:00:04
- `test_read_tsd_filters_market_and_since`：tmp csv 含 sii／otc／rotc／pub 各一列＋一列早於 since → 只剩 2 列、market 為 twse／tpex、clause 為 None
- `test_merge_dedup_prefers_openapi`：同鍵一列 tsd、一列 twse_openapi（主旨空白不同但正規化後相同）→ 1 列、source=twse_openapi、clause 有值
- `test_merge_prunes_old`：today=2026-12-01，一列 2025-11-30、一列 2025-12-01 → 只留 2025-12-01
- `test_cli_require_existing_no_file`：out 不存在＋`--require-existing` → exit 1、out 沒產生
- `test_cli_both_fetch_fail`：monkeypatch fetch_json 一律 raise、既有 out 有 1 列 → exit 1、out 內容不變
- `test_cli_one_fetch_fail_still_writes`：TWSE raise、TPEx 回樣本 → exit 0、out 多 1 列

`tests/test_stock_pack.py`：
- `test_ensure_derived_refresh` 照樣過（DERIVED_PARQUETS 變 5 個，測試本身應不必改；若要改只能改預期值）
- `test_pack_news_csv_and_coverage`：tmp derived 目錄放 material_news.parquet（本股 3 列含 1 列 400 天前、他股 1 列），用 PackPaths 指過去 → news.csv 2 列、新到舊、manifest.news_coverage from／to 正確
- `test_pack_news_zero_rows_not_missing`：parquet 只有他股 → news.csv 只有表頭、`missing` 不含 news.csv
- `test_brief_news_section`：20 則近 90 天＋2 則含「法人說明會」→ 列 15 則、第一則最新、法說會 2 場、超長主旨被截斷
- `test_brief_news_short_coverage`：coverage from 在 30 天前 → 出現「涵蓋不足 90 天」
- `test_brief_news_missing`：沒有 parquet → 出現「缺 material_news」
（需要本機 bundle 的測試照現有 `HAS_BUNDLE` skipif 寫法。）

## 7. PROOF_CMD（完成後必跑，貼數字進回報）
```
cd D:/g/claude/tw-hold && python -m pytest tests/test_material_news.py tests/test_stock_pack.py -q
```
預期：`test_material_news.py` 11 passed；`test_stock_pack.py` 只允許既有的 `test_brief_partial_none_1810` 1 個失敗（資料相依，非本任務），其餘全過（原 35 過＋新 5 過＝40 passed, 1 failed）。

## 8. 完成後
- 一個 commit（訊息：`重大訊息進雷達：每日收集上市／上櫃 OpenAPI＋TSD 種子、brief 近 90 天段`），不 push。
- 回報寫 `collab/from-sonnet-news.md`，欄位：完成項（逐節 §1–§6 打勾）／commit hash／PROOF 輸出最後 3 行／需要 Opus 決定的事（沒有寫「無」）。不貼程式碼。
