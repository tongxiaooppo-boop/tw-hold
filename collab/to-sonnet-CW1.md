【tw-hold＋tw-swing】D:\g\claude\tw-hold、D:\g\claude\tw-swing — 階段 C workflow 第一批 CW1（版本 2026-12-06）

## 背景（已由 Opus 核實，不用再查）
核實表 `D:\g\claude\handoff_audit\stageC_wf_verify_1206.md`（不必讀）。結論：除 tw-swing fundamentals.yml 外，沒有任何 workflow 在 push／上傳失敗時另存成果；部分抓取步驟沒有 step timeout，卡住會被 job 硬砍、後面 always() 的 commit 跑不到；兩支 workflow 沒有 job timeout。

## 要讀的檔案（只准讀這些）
- tw-swing：`.github/workflows/daily.yml`、`.github/workflows/fin_fast.yml`、`.github/workflows/fundamentals.yml` 第 90–140 行（保底樣板）、`tests/test_workflow_schedules.py`（看測試寫法）
- tw-hold：`.github/workflows/revenue_watch.yml`、`selfhost_collect.yml`、`openapi_daily.yml`、`pcf_retry.yml`、`global_macro.yml`、`tests/test_workflow_schedules.py`

## 框架（Opus 定，不准改）
### 1. 失敗保底 artifact（6 支）
每支在 job **最後一步**加：
```yaml
      - name: 失敗保底：另存本輪成果（保留 7 天，可手動併回）
        if: failure() || steps.<上傳步驟id>.outputs.unsaved == '1'   # 沒有 unsaved 的支只寫 failure()
        uses: actions/upload-artifact@v4
        with:
          name: <workflow 檔名不含 .yml>-unsaved-${{ github.run_id }}
          path: |
            <路徑，見下表>
          retention-days: 7
          if-no-files-found: ignore
```
| repo／workflow | 路徑來源（照抄該支裡的路徑，不要自己加） | 其他改動 |
|---|---|---|
| tw-swing daily.yml | 「commit」步驟 `git add` 的所有路徑 | push 改成重試 3 次：`for try in 1 2 3; do if git pull --rebase --autostash && git push; then break; fi; git rebase --abort 2>/dev/null \|\| true; if [ "$try" = 3 ]; then echo "::error::push 重試 3 次仍失敗"; exit 1; fi; sleep $((try * 15)); done`（取代原 322–323 行兩行；前面 checkout／clean 兩行不動） |
| tw-swing fin_fast.yml | commit 步驟 `git add` 的路徑 | 無 |
| tw-hold revenue_watch.yml | commit 步驟 `git add` 的路徑 | 無 |
| tw-hold selfhost_collect.yml | 「上傳 Release」步驟 for 迴圈列的 `data/selfhost/<檔>`＋「commit 狀態小檔」`git add` 的路徑 | 無 |
| tw-hold openapi_daily.yml | 「上傳累積檔」步驟會上傳的所有 `data/selfhost/...` 檔 | 該步驟加 `id: upload`（已有 id 就沿用）；預告快照那行 `|| echo "::warning::..."` 改成 `|| { echo "::warning::預告快照上傳失敗，已另存 artifact"; echo "unsaved=1" >> "$GITHUB_OUTPUT"; }` |
| tw-hold pcf_retry.yml | `data/pcf` | 無 |

### 2. 抓取步驟加 step timeout
對下列步驟（用 `run:` 裡的腳本名辨認）加 `timeout-minutes`：
- tw-swing daily.yml：`fetch_watchlist.py`、`fetch_full_delivery.py`、`fetch_revenue.py`
- tw-swing fin_fast.yml：`official_fast.py`
- tw-hold openapi_daily.yml：`selfhost_openapi_daily.py`
- tw-hold revenue_watch.yml：`revenue_mops_collect.py`
- tw-hold selfhost_collect.yml：`selfhost_raw_prices.py`、`selfhost_chips.py`、`selfhost_stophalt.py`、`selfhost_events.py --official `、`selfhost_events.py --official-act`、`selfhost_forecast_snapshot.py`

值的定法（機械，不准憑感覺）：用 `gh run list -R <owner/repo> --workflow <檔名> --status success -L 10 --json databaseId` 取近 10 次成功，`gh run view <id> -R <owner/repo> --json jobs` 讀該步驟 startedAt／completedAt，取最大耗時 M（分鐘）。timeout＝`max(ceil(3×M), 5)`，但不得大於「job timeout − 3」，超過就用 job timeout − 3。步驟近 10 次都被 skip 的用 5。owner＝`tongxiaooppo-boop`。每步的 M 與定值寫進回報表。
### 3. 補 job timeout
tw-hold `pcf_retry.yml`、`global_macro.yml` 的 job 加 `timeout-minutes`＝`max(ceil(3×近 10 次成功 job 最大耗時), 10)`，同樣寫進回報。

### 4. 測試（兩個 repo 各新增 `tests/test_workflow_guard.py`）
用 yaml 讀檔，測試名與內容：
- `test_失敗保底_artifact`：上表各 workflow 最後一步 `uses` 以 `actions/upload-artifact@` 開頭、`if` 含 `failure()`、`retention-days`＝7。
- `test_抓取步驟有timeout`：第 2 節每個步驟有 `timeout-minutes`，且 < 所屬 job 的 `timeout-minutes`。
- `test_run區塊bash語法`：本批 6 支 workflow 每個 `run:` 區塊寫成暫存檔跑 `bash -n`（找不到 bash 就 `pytest.skip`），全過。暫存檔用 pytest `tmp_path`。
- tw-swing 另加 `test_daily_push有重試`：daily.yml commit 步驟 run 含 `for try in 1 2 3`。
- tw-hold 另加 `test_job_timeout`：pcf_retry、global_macro 每個 job 有 `timeout-minutes`。

## 不准做的事
- 只改上面列的 workflow 與新增的兩個測試檔；不改任何 python 腳本、不改其他步驟的邏輯、不改 job timeout（第 3 節兩支除外）。
- 不准 stash／reset／checkout／rebase；只 `git add` 自己改的檔＋回報檔。
- 暫存檔只能放 `D:\g\claude\tw-hold\collab\tmp_CW1\`，結束前刪掉。
- 只准用 `gh run list／gh run view` 查耗時，不准 dispatch 或 rerun 任何 workflow。
- 看不懂就停下回報（最多 2 次）：問題一句＋2–3 選項＋你的建議。小疑問（例：某支 git add 寫在變數裡）自行採用並在回報註明。

## PROOF_CMD
```
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest tests/test_workflow_guard.py tests/test_workflow_schedules.py -q; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_workflow_guard.py tests/test_workflow_schedules.py tests/test_b6_workflows.py -q; echo EXIT=$?
```
預期：兩邊全過、EXIT=0。再各跑全套 `PYTHONIOENCODING=utf-8 python -m pytest -q -x; echo EXIT=$?`，兩邊 EXIT=0 才 commit。

## 完成後
兩個 repo 各一個 commit（訊息：`CW1 workflow 失敗保底 artifact＋抓取 step timeout`，結尾 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`），不要 push。
寫 `D:\g\claude\tw-hold\collab\from-sonnet-CW1.md`：完成項／兩個 commit hash／各步 M 與 timeout 定值表／PROOF 與全套數字／自行採用的小疑問／需要決定的事。不貼程式碼。
