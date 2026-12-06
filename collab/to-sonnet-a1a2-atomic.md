# 【tw-hold】A1＋A2：bundle 下載與 Release 發佈原子化（D:\g\claude\tw-hold）— 任務書 v3 2026-12-06（v1 sol 審 BLOCKED、v2 REVISE；R13–R18 已併入）

## 目的（Opus 定框架，不准改介面）
- A1：`fetch_bundle.py` 現在逐檔「下載→直接寫進 data/upstream→才驗 sha256」，驗到一半失敗時正式目錄已是新舊混雜。app 端 `ensure_assets` 雜湊不符只警告照用。
- A2：`gh release upload --clobber` 是先刪舊資產再上傳；上傳中斷＝累積檔從 Release 消失（openapi_daily 目前靠偵測後 exit 1 人工處理）。

## 保證範圍（明定，不宣稱完全原子）
- A1：保證只有一條——**驗證（路徑、sha256、欄位）失敗時正式目錄一個檔都不改**。換上段逐檔 rename，換上期間、換上失敗或中斷、以及 u1b 資產缺而沿用舊檔時，正式目錄都可能新舊混版（下一次 fetch 整組重來）。CI 每個 job 在各自 runner，不共用 data/upstream；不做跨程序鎖。
- A2（只涵蓋改用 `put` 的上傳指令）：新暫名資產通過大小核對前不刪舊；刪舊後到改名完成前可能缺正式名，由 recover 把**新**資產接回（不保留舊版內容）。未改的指令（例：datapack「來源有沒有變」步驟裡更新 source_stamp 的 `--clobber`、rebuild／selfhost_collect 的上傳）不在保證內，回報列出。

## 只准讀的檔案
- `fetch_bundle.py` 全檔（約 260 行）
- `app/bundle_data.py` 第 1–90 行
- `.github/workflows/openapi_daily.yml` 全檔
- `.github/workflows/selfhost_datapack.yml` 全檔
- `tests/` 內檔名含 `fetch_bundle` 或 `bundle_data` 的測試（當樣板）

## A1 框架
1. `fetch_bundle.py` 的 `fetch(check_only=False)` 改為三段，函式簽名與回傳 dict 不變：
   - 下載段：所有資產（含 `_meta.json` 原始位元組）寫到唯一暫存資料夾 `tempfile.mkdtemp(prefix="_upstream_staging_", dir=UPSTREAM.parent)`（同一磁碟，rename 不跨檔案系統；結束一律 `shutil.rmtree`，用 try/finally），相對路徑同正式目錄。
   - 路徑檢查（下載前）：meta 的每個 `rel` 必須是 `PIPELINE` 的鍵，且不含 `..`、不是絕對路徑；不符 → `raise BundleError`。
   - 驗證段：對 staging 的檔做原本的 sha256 與欄位檢查（G1）。任何一項失敗 → 刪 staging、`raise BundleError`（正式目錄一個檔都不動）。
   - 換上段：全部通過後，依序 `os.replace(staging/rel, UPSTREAM/rel)`；**`_meta.json` 最後換**；最後寫 `_fetch_result.json`、刪 staging。
   - u1b 資產缺（現在是 warning 後 continue）→ 維持 warning，正式目錄保留舊檔。
   - `check_only=True` 維持現行行為原樣（仍連線取 Release 資產清單與遠端 `_meta.json`，對正式目錄現有檔驗雜湊與欄位，缺檔跳過）；不走 staging。
2. 新增小函式（簽名照抄）供 A1 兩處共用：
   ```python
   def download_verified(url: str, pat: str, dest: Path, sha256: str | None) -> bool:
       """下載到 dest 同資料夾的唯一暫存檔（`tempfile.mkstemp(prefix=dest.name + ".", suffix=".part", dir=dest.parent)`），sha256 給了就驗；
       通過才 os.replace 到 dest 回 True；不通過刪暫存檔、dest 不動、回 False。"""
   ```
3. `app/bundle_data.py` `ensure_assets`：下載改用 `fb.download_verified(...)`；回 False 時 `logging.error`，`got[name] = d.exists()`（沿用舊檔，舊檔不在就是 False），不再「不符照用」。
4. CLI 失敗時 exit code 非 0（確認 `__main__` 有把 `BundleError` 轉成 `sys.exit(1)`；沒有就補）。

## A2 框架
1. 新增 `scripts/release_put.py`（只用標準庫＋`gh` CLI，subprocess 呼叫），兩個子命令：
   ```
   python scripts/release_put.py put <tag> <檔案路徑> [--name 資產名]
   python scripts/release_put.py recover <tag>
   ```
   - `put`：資產名預設檔名。步驟：① `gh release upload <tag> <檔>#… ` 先以暫名 `<資產名>.__tmp-<GITHUB_RUN_ID或時間戳>` 上傳（用 `cp` 到暫名再傳，不靠 `#` 顯示名）② `gh api repos/{owner}/{repo}/releases/tags/<tag>` 確認暫名資產存在且 size＝本機檔大小，不符→刪暫名、exit 1（舊資產不動）③ 刪舊資產（不存在略過）④ `gh api -X PATCH repos/{owner}/{repo}/releases/assets/<id> -f name=<資產名>` 改名。目標 repo＝環境變數 `GH_REPO`，沒有才用 `GITHUB_REPOSITORY`（兩支 workflow 的 `GH_REPO` 是 `vars.DATA_REPO`＝tw-hold-data，**不是**執行 workflow 的 repo）；所有 `gh release` 指令明帶 `--repo`，`gh api` 路徑用同一值。暫名＝`<資產名>.__tmp-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>-<本機檔位元組數>`（本機無前兩個變數時用 `local-<epoch秒>`）；位元組數嵌在名稱裡，recover 才能核對。
   - 重試要冪等（每步最多 3 次，間隔 10、20 秒）：上傳失敗→先查暫名資產是否已存在且 size 對，對就當成功；刪舊回 404→當完成；改名失敗→用同一 asset id 查目前名稱，已是正式名就當成功。
   - `recover`：列出 tag 下所有資產；對每個 `X.__tmp-*`：若 `X` 不存在 → 候選＝`state == "uploaded"` **且** API 的 `size` 等於名稱內嵌位元組數的暫名（不合格的不改名、超過 1 小時才刪）。`X` 不存在 → 先把 `created_at` 最新的合格候選改名為 `X`、印 `::warning::`；**改名成功後**才刪其餘超過 1 小時的暫名，改名失敗就停、不清理。`X` 已存在 → 只刪 `created_at` 早於 1 小時前的暫名（可能有別班正在用的不刪）。recover 只在同一 concurrency 群組的 workflow 開頭跑（同 tag 只有該 workflow 寫入）。
   - 核心邏輯（給資產清單算出要做的動作）寫成純函式 `plan_recover(assets: list[dict], now: datetime) -> list[tuple[str, str, str]]`（dict 鍵 name、state、size、created_at；回傳順序＝執行順序，rename 一定排在 delete 前）（動作 "rename"/"delete"、來源名、目標名），方便單測；`put` 的步驟順序寫成可注入 runner 的函式 `put(tag, path, name, run=subprocess.run)`。
2. `openapi_daily.yml`：「下載累積檔」步驟裡 `if gh release view openapi-daily` 成立的分支最前面加 `python scripts/release_put.py recover openapi-daily`（release 存在才跑）；「上傳累積檔」所有 `gh release upload openapi-daily X --clobber` 改 `python scripts/release_put.py put openapi-daily X`。既有的「缺檔就 exit 1／停用旁表」偵測保留不動。
3. `selfhost_datapack.yml`：在「來源有沒有變（六個來源檔的更新時間）」步驟、`if gh release view datapack-selfhost` 成立的分支最前面加 `python scripts/release_put.py recover datapack-selfhost`（此步驟沒有 skip 條件）；「發佈」步驟所有 `--clobber` 改 `put`，**順序不變（zip → … → manifest 最後 → source_stamp）**。其他步驟的 `--clobber` 不動。
4. 其他 workflow（rebuild、selfhost_collect）本輪不改，回報裡列出剩下幾處。

## 不准做的事
- 不改 `fetch()` 回傳 dict 的鍵、`BundleError` 類別、`PIPELINE`、`SCHEMA_VERSION`。
- 不改閘門腳本、不改 workflow 其他步驟、不 push。
- 不 stash／reset／checkout；只 `git add` 本任務改的檔；暫存檔放 tw-hold 內，結束前刪掉。不用網路搜尋。
- 疑問最多停下問 2 次（問題一句＋選項＋建議）。

## 測試（新檔，名稱與預期照寫）
`tests/test_bundle_atomic.py`（monkeypatch `fb._read_pat` 回固定假 PAT、`fb._api`／`fb._release_assets`／`fb.UPSTREAM`，tmp_path；每個測試要斷言預期的下載都真的發生、錯誤訊息點名壞的那一檔）：
- `test_一檔雜湊壞正式目錄不動`：正式目錄先放舊檔並記 mtime；meta 中一檔 sha 不符 → `fetch()` raise BundleError；正式目錄所有檔 bytes 與 mtime 不變；staging 不存在。
- `test_全部通過才換上且meta最後`：全部正確 → 正式目錄是新內容；記錄 `os.replace` 呼叫順序，最後一個目標是 `_meta.json`。
- `test_download_verified_不符保留舊檔`：dest 有舊內容、sha 不符 → 回 False、dest 內容不變、無 `.part` 殘留。
- `test_欄位不符正式目錄不動`：sha 都對但一檔欄位與 meta 不符 → raise，正式目錄不變。
- `test_meta路徑越界拒絕`：meta 有 `../x.parquet` → raise，tmp_path 外沒有新檔。
`tests/test_release_put.py`：
- `test_plan_recover_缺正式名改名`：兩個 uploaded 暫名 → created_at 較新的 rename 成 `a.parquet`，較舊的（>1 小時）delete。
- `test_plan_recover_正式名在只刪舊暫名`：正式名在、一個 2 小時前暫名、一個 5 分鐘前暫名 → 只 delete 2 小時前那個。
- `test_plan_recover_未完成上傳不改名`：暫名 state＝starter → 不 rename。
- `test_plan_recover_大小不符不改名`：uploaded 但 size 與名稱內嵌不同 → 不 rename。
- `test_put_大小不符不刪舊檔`：注入假 run，api 回暫名 size 錯 → exit/raise 非 0，且動作序列裡沒有刪舊資產。
- `test_put_順序`：正常情況動作序列＝上傳暫名→查 size→刪舊→改名，且每個指令都帶 GH_REPO 指定的 repo（設 `GH_REPO=o/data`、`GITHUB_REPOSITORY=o/code`，斷言沒有任何指令指向 o/code）。
- `test_put_刪舊404當完成`：刪舊回 404 → 仍繼續改名、成功。
- `test_put_上傳回失敗但遠端已成功`：upload 指令回非 0，但接著查資產有暫名且 size 對 → 不重傳、繼續、成功。
- `test_put_改名回失敗但遠端已成功`：PATCH 回非 0，查同一 asset id 名稱已是正式名 → 成功、不重試 PATCH。
- `test_兩支workflow改用put`（放 `tests/test_release_put.py`）：用 yaml 解析，依完整步驟名「上傳累積檔」「發佈（zip → 還原紀錄 → manifest 最後）」各**唯一**命中且 run 非空；run 內不含 `upload` 搭 `--clobber`；逐項斷言現行每個上傳資產都有對應 put（openapi：fetch_log 與現行步驟內每個 parquet／jsonl／json；datapack：data_pack_selfhost.zip、stock_list_named.csv、adjust_log.csv、raw_prices_merged.parquet、merge_manifest.json、source_stamp.txt），datapack 的相對順序與現行相同、source_stamp 仍在 `FB=0` 條件內；兩支 workflow 都含 `release_put.py recover`；「來源有沒有變」步驟原有指令仍在。

## PROOF_CMD（Opus 會重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_bundle_atomic.py tests/test_release_put.py -q
```
預期：新增 15 個測試全過（bundle 5、release_put 10）；全套 `python -m pytest -q --deselect "tests/test_consistency.py::test_畫面不含舊名詞"` 全過（目前 1889 passed, 4 skipped）。

## 回報（最後回覆，不貼程式碼）
commit hash（結尾 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`，不 push）／PROOF 與全套數字／其他 workflow 剩幾處 `--clobber`／需要決定的事（沒有寫「無」）
