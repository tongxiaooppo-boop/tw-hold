【tw-hold】D:\g\claude\tw-hold — 階段 B「靜默缺資料」任務書（tw-hold 部分）
版本：2026-12-06 v2（Opus；v2＝免費 sol 審查 REVISE 後修 B06–B09）。另一份 tw-swing 部分在 D:\g\claude\tw-swing\collab\to-sonnet-stageB.md，**不要碰 tw-swing**。

本任務書分兩批。派工時會說「做第一批」或「做第二批」，只做那一批。

## 共同規則（兩批都適用）

- 工作目錄：`D:\g\claude\tw-hold`（主目錄，直接在 main 工作）。禁止 `git stash`／`reset`／`checkout`／`rebase`；只 `git add` 自己改的檔。
- **框架已寫好、已測試，不准改**：`reference/completeness.py`（兩 repo 逐字相同）、`tests/test_completeness.py`。用法看該檔開頭 docstring。覺得框架不夠用 → 停下回報，不要自己加函式。
- import 寫法：`from reference import completeness as cp`（scripts 已有 `sys.path.insert(0, str(ROOT))` 的照用；沒有的照同目錄其他 script 的寫法加）。
- 嚴重度：本任務書每項都寫明 `block`／`red`／`warn`，照抄。
- 每個接上的 workflow：job 層加 `env: COMPLETENESS_FLAG: ${{ github.workspace }}/.completeness_red`；該 job 最後加一步（放在 commit／push 步驟**之後**）：
  ```yaml
      - name: 完整度檢查結果
        if: always()
        run: python -m reference.completeness --finish
  ```
  若該 job 已有 `env:` 就併進去。
- 暫存檔、一次性腳本只能放 `D:\g\claude\tw-hold\collab\tmp_stageB\`，結束前刪掉。下載的 Release 檔也放這裡、結束前刪掉。
- 不准用網路搜尋、網頁抓取；需要外部資料就停下回報。可以照 PROOF 指令跑程式打官方端點、用 `gh release download`。
- 小疑問自行採用、回報註明；會改變行為的才停下問。最多停 2 次。
- 測試先跑本批的檔，最後跑全套（下面 FULL_SUITE），**看退出碼**，全綠才 commit。不准 push。
  `FULL_SUITE`＝`PYTHONIOENCODING=utf-8 python -m pytest -q -x --deselect "tests/test_consistency.py::test_畫面不含舊名詞" --deselect tests/test_stock_pack.py::test_brief_partial_none_1810`
  （前者單跑 >10 分鐘；後者是已知資料相依失敗〔停損值寫死〕，不要修。兩條都已排除，所以 FULL_SUITE 必須 exit=0。）
- commit 訊息中文、一項一個 commit，結尾加：
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`
- 回報寫 `collab/from-sonnet-stageB.md`（覆蓋）：欄位固定＝完成項／commit hash／PROOF 輸出原文（數字）／全套測試數字＋退出碼／偏離任務書之處／需要決定的事。不貼程式碼。

---

## 第一批（H1–H3）

### 要讀的檔案（只准讀這些）
- `reference/completeness.py`（全檔）
- `scripts/fetch_inst_flow.py`（全檔，150 行）＋ `tests/` 裡 grep `fetch_inst_flow` 找到的測試檔
- `reference/revenue_mops.py`（全檔）、`scripts/revenue_mops_collect.py`（全檔）、`tests/test_revenue_mops.py`
- `scripts/selfhost_backfill.py`（全檔，75 行）
- `.github/workflows/chip_flow_evening.yml`、`global_macro.yml`、`revenue_watch.yml`（只看 job 開頭 env、跑該腳本的步驟、最後幾步）
- 資料（H2 確認 KY 寫法與 PROOF 回算用，只讀不改）：`data/revenue_mops/runs.csv`、`data/revenue_mops/*.parquet`

### H1 三大法人：官方有回資料但缺分類，被當成假日略過（T-028）

現況：`parse()` 對「stat 不是 OK」（假日）和「stat OK 但缺某分類／加總不符」都回 `None`，`main()` 一律當沒資料略過。後者是真的少一天，卻沒人知道。

`scripts/fetch_inst_flow.py`：
1. 新增 `class IncompleteDay(ValueError)`。
2. `parse()`：stat 不是 OK 或沒有 data → 仍回 `None`（假日，不變）。必填分類維持原程式那 5 個（自營商(自行買賣)、自營商(避險)、投信、外資及陸資(不含外資自營商)、合計），**「外資自營商」維持可選**（缺它照常解析、當 0，原行為）。缺必填分類 → `raise IncompleteDay(f"{j.get('date')} 缺分類：{缺的中文名用、連接}")`；加總不符 → `raise IncompleteDay(f"{j.get('date')} 外資+投信+自營≠官方合計：{parts}")`（取代原本的 `::warning::` + `return None`）。docstring 同步。
3. `main()`：在原本的 `except Exception` **之前**加 `except IncompleteDay as e:`，記到 `bad: list[tuple[date, str]]`、印 `::warning::{e}`、`time.sleep(SLEEP)`、continue（不算進 `fails`）。
4. 迴圈結束後、`if not recs:` 之前：只取「舊檔沒有這天」的 bad 日（舊檔已有值就保留舊值，原本行為，不算缺）→ `fs = cp.date_gaps("三大法人", [], [d for d, _ in 篩過的 bad], level="red")`；`cp.report(fs)`（**不給 ledger**：`data/reference/` 不進版控）。
5. `chip_flow_evening.yml`、`global_macro.yml`：照共同規則加 env 與最後一步（只加在跑 fetch_inst_flow 的 job）。

測試（加進現有的 fetch_inst_flow 測試檔；沒有就新檔 `tests/test_fetch_inst_flow.py`）：
- `test_parse_holiday_returns_none`：`{"stat": "很抱歉，沒有符合條件的資料!"}` → None。
- `test_parse_missing_category_raises`：OK 但少「投信」列 → `IncompleteDay`，訊息含「缺分類：投信」。
- `test_parse_sum_mismatch_raises`：合計差 1000 → `IncompleteDay`。
- `test_parse_foreign_dealer_optional`：只缺「外資自營商」列、其餘加總相符 → 正常回 dict（不 raise）。
- `test_main_flags_only_days_missing_in_old`：monkeypatch `fetch_day`（兩天：一天 IncompleteDay 且舊檔沒有、一天 IncompleteDay 但舊檔有）、`OUT` 指 tmp、`COMPLETENESS_FLAG` 指 tmp → flag 檔只列舊檔沒有的那天（「缺 1 天：YYYY-MM-DD」）。
- 現有測試若斷言「加總不符回 None」，改成斷言 raise，回報註明。

### H2 月營收：半份頁面／KY 整類缺（T-042／T-043／T-044）

現況：只在「這次 0 列且之前有」才算失敗；回半份（例 1,000 家掉到 400 家）或 KY 整類不見照樣 `[OK]`；單一市場抓取失敗 exit 0 沒有任何標記。

設計依據：彙總頁**推定**隨公告逐家累積（`revenue_mops.py` 檔頭），所以同一期**這次的家數不應少於之前已收過的家數**。比的是「同一期已收過的」，**不是上一期總數**（公告期間家數本來就逐日增加）。

`reference/revenue_mops.py` 新增：

```python
def ky_group(market: str, name: str) -> str:
    """名稱含 KY 標記 → f"{market}／KY"，否則 f"{market}／國內"。
    KY 的實際寫法（例「-KY」「KY」全形半形）先用 data/revenue_mops/*.parquet 的 name 欄確認，寫死在常數 KY_MARK 並在 docstring 記下確認結果。"""

def snapshot_findings(market: str, df: pd.DataFrame, existing: pd.DataFrame | None) -> list[cp.Finding]:
    """同一期、同一市場：這次解析出的 df vs 之前已收過的 existing[existing.market == market]。
    - cp.count_vs_prev(f"月營收 {market}", len(df), 之前家數或 None, max_drop=0.1, min_prev=5, level="red")
    - cp.groups_vs_prev("月營收", df 依 ky_group 分格家數, 之前依 ky_group 分格家數, ratio=0.9, min_prev=5, level="red")
    existing 為 None 或該市場 0 列 → []。"""
```

`scripts/revenue_mops_collect.py` `main()`：
1. `findings: list = []`。
2. 抓取失敗（`if err:` 分支）與「回應 0 列」分支：原本行為不變，再加 `findings += cp.failed(f"月營收 {market}", err, level="red")`。
3. 解析成功且非空：`findings += rm.snapshot_findings(market, df, existing)`；**照常** `frames.append(df)`（有總比沒有好、首見時間補不回）。
4. 兩個 return 之前：`cp.report(findings, ledger=None if args.dry_run else rm.MOPS_DIR / "_quality.csv")`。回傳值規則不變。
5. `revenue_watch.yml`：照共同規則加 env 與最後一步。`git add data/revenue_mops` 已涵蓋台帳。

測試（加進 `tests/test_revenue_mops.py`）：
- `test_ky_group`：(`"TWSE"`, KY 公司名) → `"TWSE／KY"`；(`"TPEX"`, `"台積電"`) → `"TPEX／國內"`。KY 公司名用你確認到的實際寫法。
- `test_snapshot_findings_half_page`：existing TWSE 1000 家、df 400 家 → 至少 1 條，其中 count_drop 的 detail＝`"本次 400 筆，上一期 1,000 筆，少 60%（門檻 10%）"`。
- `test_snapshot_findings_ky_missing`：existing TWSE 國內 900＋KY 60、df 國內 905＋KY 0 → 恰 1 條 group_drop，detail＝`"TWSE／KY 本次 0 家，上一期 60 家（門檻 90%）"`。
- `test_snapshot_findings_growing_clean`：existing 500、df 520（KY 比例相同）→ `[]`。
- `test_snapshot_findings_no_existing`：existing None → `[]`。

### H3 補資料工具：子步驟失敗仍 exit 0（T-094，手動工具）

`scripts/selfhost_backfill.py` `main()`：記下每步 `rc`；非 0 的收集到 `failed`。迴圈後：沒有任何步驟被執行（`--only` 與 `--lane` 組合不匹配）→ 印「沒有任何步驟符合 --only／--lane」並 `return 2`；`failed` 非空 → 印「失敗步驟：…」（也寫進 log）並 `return 1`；否則 0。不用 completeness 框架（本機工具，不在 CI）。

測試（新檔 `tests/test_selfhost_backfill_rc.py`）：monkeypatch `subprocess.run` 回 returncode、`LOG` 指 tmp、`sys.argv`：
- `test_backfill_any_failure_returns_1`：兩步，第二步 rc=3 → 1。
- `test_backfill_all_ok_returns_0`。
- `test_backfill_no_step_matched_returns_2`：`--lane twse --only raw`。

### 第一批 PROOF_CMD

```bash
cd /d/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest -q tests/test_completeness.py tests/test_revenue_mops.py tests/test_selfhost_backfill_rc.py <fetch_inst_flow 的測試檔>; echo "exit=$?"
# 預期：全過、exit=0
```
**真實資料回算（必做，結果原文貼回報）**：在 `collab/tmp_stageB/` 寫一次性腳本，讀 `data/revenue_mops/runs.csv`，對每個 (period, market) 依 run_at 排序、只看 error 為空的列，計算「rows < 之前最大 rows × 0.9」的次數；再讀每個 `data/revenue_mops/*.parquet` 印各期 市場×KY／國內 家數。
預期：歷史上正常的 run 觸發次數應為 0 或極少；**若 > 0，逐筆列出 (run_at, period, market, rows, 之前最大)，停下回報，不要改門檻**（這代表「頁面逐家累積」的推定可能不成立，要 Opus 決定）。
```bash
PYTHONIOENCODING=utf-8 python scripts/revenue_mops_collect.py --dry-run; echo "exit=$?"   # 公布期外只抓不寫；印兩市場家數，不應出現 ::error::
PYTHONIOENCODING=utf-8 python scripts/fetch_inst_flow.py --days 3; echo "exit=$?"         # 注意：這會寫 data/reference/inst_flow.parquet（本機檔、不進版控，可接受）；不應出現「缺 N 天」
<FULL_SUITE>; echo "exit=$?"     # 必須 exit=0
```

---

## 第二批（H4–H5）— 第一批驗收後才做

### 要讀的檔案
- `reference/completeness.py`
- `scripts/selfhost_gate.py`（全檔）、`tests/test_selfhost.py` 中 selfhost_gate 相關測試、`tests/test_selfhost_gate_ca.py`（看造資料的方式）
- `scripts/selfhost_zip_gate.py`（全檔）、`tests/test_selfhost_zip_gate.py`

### H4 自建收集閘門：整類漏接、中間缺日、舊資料遺失（T-009／T-013／T-099）

現況：只比整表列數（容許 0.1%）、最新日不倒退、**最新日**各市場家數；某市場最新日整個缺會被 `continue` 跳過；中間某天缺、舊列消失被新列數掩蓋都抓不到。

`scripts/selfhost_gate.py` 新增常數與函式，`main()` 在 `check_dataset` 之後對 `name in DAILY` 的資料集呼叫，回傳的 Finding 依 level 轉成 `errs`（block）或 `warns`（warn），字串＝`f"{name}：{f.detail}"`：

```python
WINDOW_DAYS = 60          # 中間缺日檢查的視窗（live 最近 60 個有資料日）
MID_RATIO = 0.5           # 視窗內某天某市場家數 < 該市場視窗中位數 × 0.5 → 當成那天整批缺
LOST_WARN_MAX = 20        # 舊鍵遺失 ≤ 此數只警告，> 則擋

def sec_class(ticker: str) -> str:
    """代號（去掉 .TW／.TWO 後綴）以 "00" 開頭 → "ETF"，否則 "股票"。"""

def continuity_findings(name: str, live: pd.DataFrame, base: pd.DataFrame | None) -> list[cp.Finding]:
    """1. 最新日缺市場：base 最新日出現的 market，live 最新日沒有 → cp.failed(name, f"最新日 {d} 缺市場 {m}", level="block")
       2. 最新日整類缺：live 最新日 vs base 最新日，依 f"{market}／{sec_class}" 分格家數（不重複 ticker），
          cp.groups_vs_prev(name, now, prev, ratio=0.9, min_prev=5, level="block")
       3. 中間缺日：live 最近 WINDOW_DAYS 個有資料日（全市場聯集）為 expected；每個 market：
          a. cp.date_gaps(f"{name}/{m}", 該市場有資料的日, expected, level="block")
          b. 該市場每天家數 < 視窗中位數 × MID_RATIO 的日子 → cp.failed(f"{name}/{m}", f"{日期} 只有 {n} 檔（視窗中位數 {med}）", level="block")，多天合成一條、列前 5 天
       4. 舊鍵遺失：base 的 (ticker, date) 在 live 不存在的筆數 k；k == 0 → 無；k ≤ LOST_WARN_MAX → warn；否則 block。
          detail＝f"上一版有、這版不見的 {k} 筆（例 {前 3 筆 ticker/date}）"
       base 為 None 時只做 3。live 沒有 ticker 或 market 欄的資料集 → 跳過該項並在回報註明。"""
```

測試（新檔 `tests/test_selfhost_gate_continuity.py`，造小表：2 市場×各 10 檔×70 天）：
- `test_continuity_clean`：live＝base 加一天 → `[]`。
- `test_latest_day_market_missing_blocks`：live 最新日只有 TW → 有 1 條 detail 含「缺市場 TWO」且 level block。
- `test_latest_day_etf_class_missing_blocks`：live 最新日 TW 的 00 開頭全部不見（base 有 6 檔）→ group_drop block。
- `test_mid_window_day_missing_blocks`：**base=None**；live 視窗中間某天 TWO 整天沒有 → 恰 1 條 date_gap 含該日。
- `test_mid_window_day_half_blocks`：**base=None**；中間某天 TWO 只剩 3 檔（中位數 10）→ 恰 1 條。
  （這兩條用 base=None 是為了不同時觸發規則 4 舊鍵遺失；規則 4 由下一條單獨測。）
- `test_lost_keys_warn_then_block`：base＝完整表、live＝base 刪掉**不同 ticker、不同日期、分散在多天**的 5 筆 → 規則 4 那條是 warn；刪 25 筆 → block。只斷言 check／level 與規則 4 那條，不斷言總條數（刪列可能讓 3b 也觸發，故刪的筆數要分散到每天每市場最多 1 筆）。

### H5 資料包 zip 閘門：整類漏檔、已發佈分格整個消失（T-009／T-099）

`scripts/selfhost_zip_gate.py` `check()`：
1. 統計 `stats["price_files_by_group"]`：zip 內日線檔（現有計 `price_files` 的同一批檔名）依 f"{市場後綴 TW/TWO}／{ETF 或 股票（代號 00 開頭＝ETF）}" 計數（dict）。會跟其他 stats 一起寫進 manifest（現有 `man["zip"] = {..., **stats}` 已涵蓋）。
2. 有 published 時：
   a. `cp.groups_vs_prev("zip 日線", stats["price_files_by_group"], published.zip.price_files_by_group 或 {}, ratio=1 - SHRINK_TOL, min_prev=5, level="block")` → 轉成 errs（字串用 f.detail）。published 沒這欄（第一次）→ 不判。
   b. `inst_files`、`margin_files`：`cp.count_vs_prev(..., max_drop=0.05, level="block")` 對 published.zip 同名欄 → errs。
   c. 已發佈 `cday_rows` 有、本次 manifest `cday_rows` 沒有的 key（不在 rows_confirmed）→ errs `f"完整日分格消失：{k}（已發佈 {oldn} 列）"`。

測試（加進 `tests/test_selfhost_zip_gate.py`，照現有造 zip 的 helper）：
- `test_zip_group_etf_missing_blocks`：published 有 `TW／ETF: 10`、本次 0 → errs 含 `TW／ETF`。
- `test_zip_group_first_time_no_judge`：published 沒 `price_files_by_group` → 不因此出錯，且 stats 有該欄。
- `test_zip_inst_files_drop_blocks`：published inst_files 100、本次 90 → errs。
- `test_zip_cday_key_vanished_blocks`：published cday_rows 有 `margin.TWO`、本次沒有 → errs 含 `margin.TWO`。

### 第二批 PROOF_CMD

```bash
cd /d/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest -q tests/test_selfhost_gate_continuity.py tests/test_selfhost_zip_gate.py tests/test_selfhost.py tests/test_selfhost_gate_ca.py; echo "exit=$?"   # 全過
```
**真實資料回算（必做）**：`gh release download selfhost-data -R tongxiaooppo-boop/tw-hold-data -p raw_prices.parquet -p inst.parquet -p margin.parquet -D collab/tmp_stageB/live`，然後
`PYTHONIOENCODING=utf-8 python scripts/selfhost_gate.py --base collab/tmp_stageB/live --live collab/tmp_stageB/live --status collab/tmp_stageB/status.json; echo "exit=$?"`
預期 exit=0、沒有新的 `::error::`。**若「中間缺日」在真實資料上報錯，逐條貼進回報並停下**（可能是真的缺、也可能是颱風假等合法休市只有單一市場——要 Opus 判斷，不要改門檻）。
zip 閘門：若能 `gh release download datapack-selfhost -R tongxiaooppo-boop/tw-hold-data -p merge_manifest.json -D collab/tmp_stageB/pub`，用它當 `--published` 跑一次現有 zip（沒有本機 zip 就跳過並註明）。
```bash
<FULL_SUITE>; echo "exit=$?"     # 必須 exit=0
```
