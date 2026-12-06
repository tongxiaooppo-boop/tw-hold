# 【tw-hold＋tw-swing】階段 C：Release 上傳 `--clobber` 換 `release_put.py`（任務書 v2026-12-06a）

工作目錄：`D:/g/claude/tw-hold`、`D:/g/claude/tw-swing`（直接在主目錄改，**禁** stash／reset／checkout／rebase；只 `git add` 你改的檔；commit 到 master、**不 push**）。
暫存檔只准放 `D:/g/claude/tw-hold/collab/_tmp_clobber/`，結束前刪掉。不准上網、不准跑 `gh` 對遠端做任何寫入。

## 背景（一句話）
`gh release upload --clobber` 是「先刪舊再傳新」，傳到一半斷掉 Release 上就沒檔。tw-hold 已有 `scripts/release_put.py`（先傳暫名→核對大小→刪舊→改名；`recover <tag>` 把遺留的新暫名接回）。openapi_daily／selfhost_datapack 的「發佈」步驟已改好，剩下 9 處上傳。

## 要讀的檔案（只准讀這些）
- `tw-hold/scripts/release_put.py`（全檔，約 250 行；用法在檔頭 docstring：`put <tag> <檔> [--name]` 一次一個檔；目標 repo＝`GH_REPO`，沒有才用 `GITHUB_REPOSITORY`）
- `tw-hold/tests/test_release_put.py`（全檔，樣板：檔尾 `test_兩支workflow改用put`）
- 下表各 workflow 的指定行附近（±30 行）
- `tw-swing/.github/workflows/daily.yml` 第 10–60、135–160、350–385 行

## 一、改上傳（9 處）

| # | 檔案 | 行 | 現況 | 改成 |
|---|---|---|---|---|
| 1 | tw-hold `rebuild.yml` | 231 | `gh release upload derived-latest --clobber $EXISTING` | `for f in $EXISTING; do python scripts/release_put.py put derived-latest "$f"; done` |
| 2 | tw-hold `rebuild.yml` | 242 | 上傳 material_news.parquet | `python scripts/release_put.py put derived-latest data/derived/material_news.parquet` |
| 3 | tw-hold `rebuild.yml` | 448 | 一次傳 multiples_hist＋eps_revision | 兩行各 `put derived-latest <檔>` |
| 4 | tw-hold `selfhost_collect.yml` | 166 | `[ -f ] && gh release upload ... --clobber`（在 for 迴圈裡，失敗會被吞掉） | `if [ -f data/selfhost/$f ]; then python scripts/release_put.py put selfhost-data data/selfhost/$f \|\| exit 1; fi` |
| 5 | tw-hold `selfhost_collect.yml` | 173 | 快照 snap-$D-* 上傳 | 同上寫法（`cp` 成功後 `put ... \|\| exit 1`） |
| 6 | tw-hold `selfhost_datapack.yml` | 118 | FB=0 時傳 source_stamp.txt | `python scripts/release_put.py put datapack-selfhost "$M/source_stamp.txt"`（**留在同一行 `if [ "$FB" = "0" ]` 裡**） |
| 7 | tw-hold `selfhost_datapack.yml` | 205 | 一次傳 shadow_compare.json＋shadow_history.jsonl | 兩行各一個 put（該步驟本來 continue-on-error，不要改） |
| 8 | tw-swing `fundamentals.yml` | 187 | `gh release upload data-latest $ASSETS --clobber` | `for f in $ASSETS; do python scripts/release_put.py put data-latest "$f"; done`（`_meta.json` 已在 ASSETS 最後，保持最後傳） |
| 9 | tw-swing `publish_bundle.yml` | 194 | 同上 | 同上 |

注意：
- 每一步的 `env`（GH_TOKEN／GH_REPO）**不要動**。#1–3 步驟沒有 GH_REPO → 用 GITHUB_REPOSITORY＝tw-hold 本身，跟原本 `gh` 預設一致；#4–7 用 job 層的 GH_REPO；#8–9＝tw-swing 本身。
- `gh release download ... --clobber`（下載覆蓋本機檔）**不用改**，只改 upload。
- `gh release create`／`view`／`delete-asset` 不動。

## 二、補 `recover`（上傳前先接回遺留的暫名，否則「缺正式名」會被誤判成「沒有舊版」）

在下列位置加一行 `python scripts/release_put.py recover <tag>`（失敗要讓步驟失敗，不要 `|| true`；`recover` 在 tag 不存在時會失敗 → 只在確定 Release 已存在的位置呼叫，或寫成 `gh release view <tag> >/dev/null 2>&1 && python scripts/release_put.py recover <tag>` 的 `if` 形式）：

| tag | 檔案 | 位置 |
|---|---|---|
| derived-latest | tw-hold `rebuild.yml` | #1 那步 `gh release view/create` 之後、迴圈之前；#2 那步 `gh release download` 之前 |
| selfhost-data | tw-hold `selfhost_collect.yml` | 第 79 行 `gh release view selfhost-data --json assets ... > _assets.txt` **之前**（這份清單決定「有沒有舊版」，最關鍵） |
| data-latest | tw-swing `fundamentals.yml` | `rm -f data/_meta.json` 之前 |
| data-latest | tw-swing `publish_bundle.yml` | 發佈步驟 `rm -f data/_meta.json` 之前 |

selfhost_collect 那步若本來就在 `gh release view` 確認 Release 存在之後，直接一行 recover 即可；看上下文判斷，在回報註明你用哪種寫法。

## 三、tw-swing 複製檔
- `tw-hold/scripts/release_put.py` → `tw-swing/scripts/release_put.py`（逐字複製，檔頭 docstring 加一行「tw-hold／tw-swing 兩份相同，改一邊要同步」——兩份都加）。
- `tw-hold/tests/test_release_put.py` 前半（`plan_recover`／`put` 的單元測試，到 `test_put_改名回失敗但遠端已成功` 為止）複製成 `tw-swing/tests/test_release_put.py`，路徑改指 tw-swing 的 scripts。
- 新增測試（照樣板 `test_兩支workflow改用put`）：
  - tw-hold `tests/test_release_put.py::test_全部workflow上傳不用clobber`：掃 `.github/workflows/*.yml` 每個 step 的 `run`，`re.search(r"release upload[^\n]*--clobber", run)` 與續行情形（`upload ... \` 下一行 `--clobber`）都不得出現 → 簡單做法：把 run 裡的 `\\\n` 先換成空白再 search；並斷言 `recover derived-latest` 出現在 rebuild.yml、`recover selfhost-data` 出現在 selfhost_collect.yml 且位置在 `_assets.txt` 之前。
  - tw-swing `tests/test_release_put.py::test_全部workflow上傳不用clobber`：同樣掃描；斷言 fundamentals／publish_bundle 含 `release_put.py put data-latest` 與 `recover data-latest`，且兩份 `release_put.py` 內容相同（讀 `D:/g/claude/tw-hold/scripts/release_put.py`，不存在就 `pytest.skip`）。

## 四、tw-swing `daily.yml` 過時註解
第 17、54、140、146、154、358、379 行說處置股／月營收「漏抓永遠補不回來」已不對。改成：官方端點只給當前清單，漏抓**當天不會自動補**；處置股可從 TSD 回補（`scripts/backfill_disposal.py`），月營收有 OpenAPI 隔日／MOPS／revenue_official／TSD 備援。保持原註解長度、只改那幾句；第 146、379 行是 `echo` 給人看的訊息，改成「今天這份要事後回補」之類。**不改任何非註解／非 echo 的程式行，不改排程。**

## 不准做
- 不改 `release_put.py` 的邏輯；不改 openapi_daily／selfhost_datapack 已改好的部分；不改 cron、timeout、concurrency、env。
- 不 push。

## PROOF_CMD（全部要過）
```
cd D:/g/claude && grep -rnE "release upload" tw-hold/.github tw-swing/.github | grep -c -- "--clobber"
```
預期 `0`（另外確認 rebuild.yml 448 那種 `\` 續行的已改掉：`grep -rn -A1 "release upload" tw-hold/.github tw-swing/.github | grep -c -- "--clobber"` 也是 `0`）。
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_release_put.py tests/test_workflow_guard.py tests/test_b6_workflows.py tests/test_workflow_schedules.py -q
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest tests/test_release_put.py tests/test_workflow_guard.py tests/test_workflow_schedules.py -q
```
預期全部 passed、0 failed（記下數字）。再各跑一次全套 `python -m pytest -q -x --timeout=600 --deselect "tests/test_consistency.py::test_畫面不含舊名詞"`（tw-hold；tw-swing 直接 `python -m pytest -q`），看退出碼，貼最後一行。

## 回報 `tw-hold/collab/from-sonnet-clobber.md`（欄位寫死，不貼程式碼）
- 完成項（對應上表 #1–9、二、三、四）
- commit：tw-hold 與 tw-swing 各自 hash＋一行訊息
- PROOF 結果：grep 兩個數字、四組 pytest 的 passed／failed 數字與退出碼
- recover 寫法（selfhost_collect 那處用一行還是 if 形式、理由一行）
- 需要決定的事（沒有寫「無」）
