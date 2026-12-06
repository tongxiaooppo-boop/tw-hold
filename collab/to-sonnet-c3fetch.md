【tw-hold】階段 C 抓取三件：舊日定期重驗（K8）／停止買賣每日快照（K24／T3／T31）／月營收 18 日晨班要寫（T2）— 任務書 v2026-12-06e（terra 審 R03／R05／R06 採用；R01 誤判、R04 實測排除、R02／R07 列已知限制；訂閱 sol 審 R08–R11 全採）
路徑：`D:/g/claude/tw-hold`，直接在主目錄改（目前只有你在改程式）。

## 規矩
- 只准讀「要讀的檔案」＋你要改的檔；框架（函式名、簽名、旗標名、檔名、測試名稱）照本書，不准改；不確定就停下回報（最多停 2 次）。
- 禁止 git stash／reset／checkout／push；只 `git add` 自己的檔；不改 author／email。不准上網、不准實際打官方網站（測試一律 monkeypatch）。暫存檔放 repo 內、結束前刪。python 帶 `PYTHONIOENCODING=utf-8`。
- 一個 commit，標題：`抓取：舊日定期重驗＋停止買賣每日快照＋月營收18日晨班寫入（K8／K24／T2）`。

## 要讀的檔案
- `scripts/revenue_mops_collect.py:60-80`；`reference/revenue_mops.py:45-75`；`tests/test_revenue_mops.py`（只看前 40 行學樣板）
- `scripts/selfhost_stophalt.py`（全檔，140 行）
- `scripts/selfhost_raw_prices.py:40-50`、`:260-320`
- `scripts/selfhost_chips.py:45-50`、`:246-270`、`:330-350`
- `.github/workflows/selfhost_collect.yml`（全檔）
- `.github/workflows/openapi_daily.yml:55-160`
- `tests/test_selfhost.py:450-600`（stophalt、chips、raw_prices 測試樣板）
- `tests/test_workflow_guard.py`（前 40 行學怎麼讀 yml）

---

## 第 1 步 T2：月營收 18 日晨班要寫
背景：公布期收到 17 號（`WINDOW_LAST_DAY=17`），18 號 07:47 晨班是專門補 17 號晚上才出現的公司，但 collector 判 `now.day > 17` 就只抓不寫，等於白跑。

`reference/revenue_mops.py` 新增（放在 `WINDOW_LAST_DAY` 下方）：
```python
MORNING_GRACE_HOUR = 12   # 公布期最後一天的隔天中午前＝最後晨班，仍算公布期（補前一晚才出現的公司）

def in_window(now: pd.Timestamp) -> bool:
    """now（台北時間、naive）是否在公布期：1～WINDOW_LAST_DAY 號，或 WINDOW_LAST_DAY+1 號 MORNING_GRACE_HOUR 點前。"""
```
`scripts/revenue_mops_collect.py`：`if now.day > rm.WINDOW_LAST_DAY and not args.dry_run:` 改成 `if not rm.in_window(now) and not args.dry_run:`；提示字改 `不在公布期（1～{rm.WINDOW_LAST_DAY} 號，及 {rm.WINDOW_LAST_DAY + 1} 號中午前晨班）`。`target_period` 不動（18 號仍是上個月，正確）。

測試加在 `tests/test_revenue_mops.py` 末尾：
- `test_公布期_17號晚上在內`：2026-12-17 23:23 → True
- `test_公布期_18號晨班在內`：2026-12-18 07:47 → True
- `test_公布期_18號中午後不在`：2026-12-18 12:00 → False
- `test_公布期_19號不在`：2026-12-19 07:47 → False

## 第 2 步 K24：停止買賣快照改每天（掛在 openapi_daily，週收集合併）
背景：停止買賣端點只回當天，`selfhost_collect` 每週只跑一天，其他天永久漏掉。openapi_daily 由 Cloudflare 準時觸發（平日 16:07／23:07、週二到六 04:07），每班都抓（冪等），存到 openapi-daily Release 的 `openapi_stophalt.parquet`；週收集再把它併進 `stophalt.parquet`。兩個 Release、兩個檔，不互相覆蓋。

### 2a `scripts/selfhost_stophalt.py`
- `main` 加旗標：
  - `--out PATH`：輸出檔，預設 `OUT`。抓今天時寫這個檔（`merge_into(df, Path(a.out))`）。
  - `--merge-from PATH`：只合併不抓網路——讀 PATH（不存在就印 `（沒有 {PATH}，略過合併）` 回 0），`merge_into(該表, Path(a.out), prefer_old=True)`，印 `合併 {PATH.name}：{加入前}→{加入後} 列`，回 0。與 `--seed` 互斥（argparse mutually exclusive group 放 `--seed`、`--merge-from`）。
- `merge_into` 加關鍵字參數 `prefer_old: bool = False`：True 時同 (date,ticker) 保留**既有**列（`concat([old,new]).drop_duplicates(..., keep="first")`）。理由（sol R09）：週收集可能已存同日較晚的更正版，下週再合併每日檔不可把它蓋回舊版。預設 False（抓今天＝最新為準）行為不變。
- 抓今天成功後：若環境變數 `GITHUB_OUTPUT` 存在，append 一行 `stophalt_changed=true|false`——寫入前後的表內容不同才 true（檔不存在→有檔也算 true；比較用 `read_parquet` 後 `reset_index(drop=True).equals(...)`，不比列數：同日同鍵官方改了原因／條款列數不變也要重傳）。新增小函式 `def _gh_output(key: str, val: str) -> None`（沒有環境變數就不做事）。
- 已知限制（寫進檔頭，不處理）：官方回 0 檔時不留任何列，累積檔分不出「那天真的沒有」和「那天沒抓到」（2026-12-06 週日實測標題為當天、0 檔）。
- 檔頭 docstring：用法補兩行（`--out`、`--merge-from`），「為什麼一定要每天抓」段末加一句：`2026-12-06 起每日由 openapi_daily.yml 抓（openapi_stophalt.parquet），selfhost_collect 週班合併進 stophalt.parquet（K24）。`

### 2b `.github/workflows/openapi_daily.yml`
- 「下載累積檔」的 for 迴圈清單加 `openapi_stophalt.parquet`（照現有寫法：Release 有才下載，有卻下載失敗就中止）。
- 在「收集 OpenAPI 日線／融資券」之後、「上傳累積檔」之前新增步驟：
  ```yaml
      # K24：停止買賣中名單沒有歷史（只回當天），每班都抓、冪等；週收集再併進 stophalt.parquet。失敗不擋日線上傳。
      - name: 上市停止買賣中快照（每日）
        id: stophalt
        if: ${{ !cancelled() && steps.collect.conclusion != 'skipped' }}
        continue-on-error: true
        timeout-minutes: 3
        run: python scripts/selfhost_stophalt.py --out data/selfhost/openapi_stophalt.parquet
  ```
- 「上傳累積檔」**之後**新增獨立步驟（sol R10：不能放在既有上傳步驟裡，前面任一檔上傳失敗 bash 就退出，快照跨日補不回來）：
  ```yaml
      - name: 上傳停止買賣快照
        if: ${{ !cancelled() && steps.stophalt.outputs.stophalt_changed == 'true' }}
        run: python scripts/release_put.py put openapi-daily data/selfhost/openapi_stophalt.parquet
  ```

### 2c `.github/workflows/selfhost_collect.yml`
- 「上市停止買賣中快照」步驟的 `run` 改成（sol R08：`release_put` 換檔是先刪後改名，下載失敗不可當成「沒有檔」）：
  ```bash
          rc=0
          mkdir -p "$RUNNER_TEMP/oa_stop"
          if gh release view openapi-daily --json assets --jq '.assets[].name' | grep -qx openapi_stophalt.parquet; then
            ok=0
            for try in 1 2 3; do
              gh release download openapi-daily -p openapi_stophalt.parquet -D "$RUNNER_TEMP/oa_stop" --clobber && ok=1 && break
              sleep $((try * 10))
            done
            if [ "$ok" = 1 ]; then
              python scripts/selfhost_stophalt.py --merge-from "$RUNNER_TEMP/oa_stop/openapi_stophalt.parquet" || rc=1
            else
              echo "::error::openapi_stophalt.parquet 在 Release 上卻下載失敗——本班不合併（下週再合併，每日檔不會丟）"; rc=1
            fi
          else
            echo "（openapi-daily 尚無 openapi_stophalt.parquet，只用本班快照）"
          fi
          python scripts/selfhost_stophalt.py || rc=1
          exit $rc
  ```上方註解改：`每日快照由 openapi_daily 抓（openapi_stophalt.parquet），這裡先合併再抓本班（K24）。`
- 檔頭註解那句 `⚠️ 停止買賣快照（只回當天）因此每週只有一天，沒有下游用它，可接受。` 改成 `停止買賣快照（只回當天）改由 openapi_daily 每天抓、這裡每週合併（2026-12-06 K24）。`

### 2d 測試（加在 `tests/test_selfhost.py` 停止買賣那組測試後面）
- `test_停止買賣_merge_from_併入且只增不減(tmp_path)`：先 merge_into 一天到 `a.parquet`，另一天到 `b.parquet`；`sh.main(["--out", str(a), "--merge-from", str(b)]) == 0`，a 變 2 列；再跑一次仍 2 列。
- `test_停止買賣_merge_from_不蓋掉既有同鍵(tmp_path)`：a 已有 (2026-10-06,1589) reason「新」，b 同鍵 reason「舊」；`--out a --merge-from b` 後 a 的 reason 仍是「新」。
- `test_停止買賣_merge_from_檔不存在回0(tmp_path)`：`--merge-from` 指向不存在的檔 → 回 0、`--out` 檔不被建立。
- `test_停止買賣_GITHUB_OUTPUT_寫changed(monkeypatch, tmp_path)`：monkeypatch `requests.get` 回 `_stop_json()` 的假回應、`sh.today_tw` 回 `"2026-10-06"`、`GITHUB_OUTPUT` 指向 tmp 檔；第一次跑檔內有 `stophalt_changed=true`，第二次（同日同內容）最後一行是 `stophalt_changed=false`，第三次（同日、停止買賣原因改字）最後一行是 `stophalt_changed=true`。
- 在 `tests/test_workflow_guard.py` 末尾加 `test_停止買賣每日快照接線`：openapi_daily.yml 有跑 `selfhost_stophalt.py --out data/selfhost/openapi_stophalt.parquet` 的步驟且 `continue-on-error` 為真、在「上傳累積檔」之前；下載清單字串含 `openapi_stophalt.parquet`；上傳步驟含 `openapi_stophalt.parquet`。selfhost_collect.yml 的停止買賣步驟 run 含 `--merge-from`，且 `--merge-from` 出現在不帶旗標的那行之前、含 `exit $rc`；openapi_daily.yml 有獨立步驟「上傳停止買賣快照」，`if` 含 `stophalt_changed` 與 `!cancelled()`，且在「上傳累積檔」之後。

## 第 3 步 K8：舊日定期重驗（官方事後更正）
背景：日線近 14 天、法人／融資券近 3 天每次重抓；更早的日子「已有就跳過」，窗口外的官方更正會永遠留舊值。做法：週收集每班多重抓一段舊日子（輪替 14 天），一輪 26 週連續覆蓋 364 天，每個日子在 15～553 天前之間會被重驗 1～2 次；請求量每週約 +60 次。
已知限制（不處理，寫進 `reference/recheck_window.py` 檔頭）：週收集某週沒跑（整週休市／guard 沒放行），那週的 14 天要等下一輪才可能輪到（每個日子一生約輪到 2 次，可接受）。

### 3a 新檔 `reference/recheck_window.py`
```python
"""K8：窗口外官方更正的定期重驗——週收集每班輪替重抓一段舊日子。"""
from datetime import date, timedelta
import pandas as pd

SKIP_RECENT = 15     # 近 15 天由各收集器的日常重抓負責，不在輪替內
SLOT_DAYS = 14       # 每班重驗 14 個日曆日
SLOTS = 26           # 每 26 週一輪

def recheck_window(today: date, slots: int = SLOTS, slot_days: int = SLOT_DAYS,
                   skip_recent: int = SKIP_RECENT) -> tuple[date, date]:
    """k = (today.toordinal() // 7) % slots（連續週序號，不用 ISO 週次：跨年會跳號）；
    end = today - skip_recent - k*(slot_days+7)，start = end - (slot_days-1)。回傳 (start, end)，兩端含。
    為什麼每段退 slot_days+7：每過一週 today 往後 7 天，多退 7 天才會讓連續各週的窗口在**日曆上**首尾相接、不重疊；
    一輪 26 週連續覆蓋 364 天（k=0 時 15～28 天前、k=25 時 540～553 天前），下一輪從新的 today 重來。"""

def count_changed(old: pd.DataFrame, new: pd.DataFrame, keys: list[str],
                  value_cols: list[str]) -> int:
    """new 裡與 old 同鍵、但 value_cols 任一欄值不同的列數（兩邊 NaN 視為相同；old 沒有的鍵不算）。"""

if __name__ == "__main__":   # 印 "START END"（台北今天），給 workflow 用
```
- 另有可測的內部函式 `_window_for_slot(today: date, k: int, slot_days: int, skip_recent: int) -> tuple[date, date]`（上面公式），`recheck_window` 算出 k 後呼叫它。
- `__main__` 用 `reference.tpe_time.taipei_date()` 取今天，印 `f"{s} {e}"`。

### 3b `scripts/selfhost_raw_prices.py`
- `main` 加旗標 `--force`：區間內忽略「已有」（`have` 只保留區間外的日子＝ `{d for d in have if not (start <= d <= end)}`，接在既有 RECHECK 那行後面）。
- `--force` 時，`flush()` 寫檔前算 `count_changed(old, pd.concat(new), ["ticker","market","date"], ["open","high","low","close","volume","value"])` 累加，結束時多印一行：`重驗 {start}~{end}：更正 {n} 列`。不帶 `--force` 行為完全不變。

### 3c `scripts/selfhost_chips.py`
- `run(...)` 加關鍵字參數 `force: bool = False`：True 時 `have` 去掉區間內的 (市場, 日)（休市 `closed` 照舊不重抓）。`flush()` 寫檔前同樣 `count_changed`（keys `["date","ticker","market"]`，value_cols＝該 dataset 的 cols 去掉 date/ticker/market），結束印 `[{dataset}] 重驗 {start}~{end}：更正 {n} 列`。
- `main` 加旗標 `--force`，傳給 `run`。

### 3d `.github/workflows/selfhost_collect.yml`
在「三大法人＋融資券」之後新增：
```yaml
      # K8：窗口外官方更正——每班輪替重抓一段舊日子（reference/recheck_window.py，一年內約每半年輪一次），印「更正 N 列」當證據。
      - name: 舊日重驗（輪替一段，官方事後更正）
        if: steps.guard.outputs.run == 'true'
        continue-on-error: true
        timeout-minutes: 10
        run: |
          read S E < <(python -m reference.recheck_window)
          echo "重驗區間 $S ~ $E"
          rc=0   # Actions 預設 bash -e：第一支失敗會讓第二支不跑，所以各自收 rc、最後彙總
          python scripts/selfhost_raw_prices.py --start "$S" --end "$E" --force || rc=1
          python scripts/selfhost_chips.py --start "$S" --end "$E" --force || rc=1
          exit $rc
```
（若 `python -m reference.recheck_window` 在 repo 根目錄跑不起來，改 `python reference/recheck_window.py` 並在檔內補 sys.path，回報註明。）

### 3e 測試：新檔 `tests/test_recheck_window.py`
- `test_重驗窗口_長度與不碰近期`：任一天 (s,e)：`(e-s).days == 13`、`e <= today - 15天`
- `test_重驗窗口_一輪日曆上首尾相接`：找一個 `(d.toordinal()//7) % 26 == 0` 的日子 d0，對 d0、d0+7、…、d0+7×25 共 26 天各算 `recheck_window`；斷言 26 段兩兩不重疊、聯集是連續 364 天（第 i+1 段的 end ＝ 第 i 段的 start − 1 天）。
- `test_重驗窗口_k25最舊553天`：k=25 時 start＝today−553 天。
- `test_重驗窗口_同週同段`：同一週內（同 `toordinal()//7`）任兩天的 k 相同。
- `test_重驗窗口_slot公式`：`_window_for_slot(date(2026,12,7), 0, 14, 15) == (date(2026,11,9), date(2026,11,22))`；k=1 時 `== (date(2026,10,19), date(2026,11,1))`。
- `test_count_changed_只算同鍵值變`：old 2 列、new 3 列（1 列同鍵改 close、1 列同鍵不變、1 列新鍵）→ 1
- `test_count_changed_NaN相同`：兩邊同鍵 volume 都 NaN → 0
- 在 `tests/test_selfhost.py` 加：
  - `test_日線_force_區間內已有也重抓(monkeypatch, tmp_path)`：照 588 行樣板，先寫好舊列（close 10），該日要早於 `end - RECHECK_DAYS`（sol R11：`RECHECK_DAYS` 內本來就會重抓），例 `--start 2026-11-02 --end 2026-11-13`、舊列日 2026-11-03；fake collect_day 回 close 11；不帶 `--force` 2026-11-03 不被呼叫；帶 `--force` 被呼叫且檔內 close==11。chips 測試同理，舊日要早於 `end - REFRESH_DAYS`。
  - `test_chips_force_區間內重抓但休市照跳(monkeypatch, tmp_path)`：照 533／542 行樣板；舊檔有某日 → `force=True` 時該日被抓；`closed` 檔列的日子不被抓。
- `tests/test_workflow_guard.py` 末尾加 `test_舊日重驗接線`：selfhost_collect.yml 有步驟 run 含 `recheck_window` 與兩個 `--force`，`continue-on-error` 為真、`if` 含 `steps.guard.outputs.run == 'true'`，且在「閘門」步驟之前。

---

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_revenue_mops.py tests/test_selfhost.py tests/test_recheck_window.py tests/test_workflow_guard.py -q ; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m reference.recheck_window
```
預期：第一段 EXIT=0；第二段印兩個日期 `YYYY-MM-DD YYYY-MM-DD`，相差 13 天、結束日早於今天 15 天以上。

## 回報（寫 `collab/from-sonnet-c3fetch.md`，欄位照抄，不貼程式碼）
- 完成項：
- commit（hash＋標題，一個 commit）：
- PROOF 輸出（測試數字、第二段兩個日期）：
- 偏離框架或自行採用的小決定：
- 需要 Opus 決定的事：
