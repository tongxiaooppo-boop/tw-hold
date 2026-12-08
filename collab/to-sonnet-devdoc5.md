# 【tw-hold＋tw-swing】任務書 devdoc5 v1（2026-12-08）

工作目錄：`D:/g/claude/tw-hold`（A、B、C、D）與 `D:/g/claude/tw-swing`（C、E）。直接在主目錄做。

## 紀律
- 只准讀「要讀的檔案」列出的檔與行數範圍；不確定就停下回報，不摸索。
- 禁止 `git stash`／`reset`／`checkout`／`push`；只 `git add` 自己改的檔；兩個 repo 各 commit 一次（訊息中文，結尾加 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`）。commit 前 `git config user.email` 必須是 `...@users.noreply.github.com`，不是就停。
- 不改函式簽名、不改本任務書沒列的檔。暫存檔只准放 `D:/g/claude/tw-hold/collab/_tmp_devdoc5/`，結束前刪掉。
- python 一律 `PYTHONIOENCODING=utf-8`；檔案 UTF-8 無 BOM；不用 PowerShell 寫檔。
- 畫面文字白話、不寫死顏色（只用既有 class／CSS 變數）。
- 最多停下問 2 次。小疑問自行採用並在回報註明。

## 要讀的檔案
- tw-hold `reference/refdata.py` 245–260
- tw-hold `.github/workflows/selfhost_collect.yml` 153–161
- tw-hold `tests/test_release_put.py`（找既有「兩 repo 逐字相同」寫法，沒有就照下面 C 的樣板）
- tw-swing `tests/test_release_put.py` 176–190（樣板）
- tw-hold `reference/freshness.py` 全檔、`app/feature_view.py` 全檔、`tests/test_feature_catalog.py` 1–15
- tw-hold `app/streamlit_app.py` 982–1000（功能說明的 CSS，看有哪些 class 可沿用）
- tw-swing `scripts/build_u1b_bundle.py` 191–215
- 找 refdata 既有測試：`grep -ln "_upload" tests/*.py`，只讀命中的那個檔

## A. `refdata._upload` 孤兒 `.new` 保護（tw-hold `reference/refdata.py`）
現況：開頭無條件刪掉上次留下的 `<name>.new`。若 Release 上沒有 `<name>`、只剩 `<name>.new`（上次刪舊後改名失敗），這次 POST 又失敗 → 兩份都沒有。
改成（簽名不變）：
- `cur`＝資產名為 `name` 的；`orphan`＝資產名為 `name + ".new"` 的。
- **有 `cur`**：流程同現在（刪 orphan → 傳 `.new` → 刪 cur → 改名）。
- **沒有 `cur` 但有 `orphan`**：暫名改用 `name + ".new2"`（先刪同名殘留的 `.new2`）→ POST 成功 → PATCH 改名成 `name` → **最後**才刪 orphan。任何一步失敗，orphan 都還在。
- 兩者都沒有：同現在。
- 更新 docstring。
測試（加在既有 refdata 測試檔，用假的 `_req` 記錄呼叫順序）：
- `test_upload_孤兒new在上傳失敗時保留`：只有 orphan、POST 丟例外 → 沒有任何 DELETE 打到 orphan 的 id。
- `test_upload_孤兒new成功後才刪`：只有 orphan、全成功 → 呼叫順序 POST(.new2) → PATCH → DELETE(orphan)。
- `test_upload_有正式檔時流程不變`：cur＋orphan → DELETE(orphan) → POST(.new) → DELETE(cur) → PATCH。

## B. 週收集事件那步拆行（tw-hold `.github/workflows/selfhost_collect.yml:158-160`）
`run:` 改成：
```
START=$(date -u -d "$(date -u +%Y-%m-01) -2 month" +%Y-%m-%d)
rc=0
python scripts/selfhost_events.py --official "$START" || rc=1
python scripts/selfhost_events.py --finmind-split || rc=1
python scripts/selfhost_events.py --build || rc=1
exit $rc
```
其他屬性不動。上方註解補一句「三段分開跑：除權息某個月失敗不拖累分割與 build」。

## C. `completeness.py` 兩 repo 逐字相同的測試
tw-hold `reference/completeness.py` ＝ tw-swing `src/twswing/data/completeness.py`。
- tw-hold `tests/test_completeness.py` 加 `test_與tw_swing逐字相同`；tw-swing `tests/test_completeness.py` 加 `test_與tw_hold逐字相同`。
- 寫法照樣板：對方路徑用 `ROOT.parent / "tw-swing"`（或 `"tw-hold"`）相對定位；對方不存在 `pytest.skip`；`read_text(encoding="utf-8")` 相等。
- 同樣補 tw-hold `tests/test_release_put.py` 一條 `test_與tw_swing逐字相同`（若該檔已有等價測試就不加，回報註明）。

## D. 功能說明分頁加「目前警報」（tw-hold）
### D1 新檔 `reference/alert_text.py`（純函式，不 import streamlit）
```python
def interpret(result: dict, rebuilt_at: str | None, macro_stale: dict | None = None) -> list[dict]:
    """freshness.run() 的結果 → 白話警報清單；沒事回 []。
    每筆 {"title": str, "meaning": str, "action": str}。
    rebuilt_at＝_meta.json 的 rebuilt_at（ISO、UTC），換成台北日期後跟 result["today"] 比。"""

def load_rebuilt_at() -> str | None:
    """讀 data/derived/_meta.json 的 rebuilt_at；讀不到回 None。"""
```
`result["checks"]` 順序固定：[0] 清單（bundle）、[1] 0050、[2] 006201。規則（照順序產生，文字照抄，`{}` 代入）：
1. checks[0] 不 ok 且 `last_date` 為 None：
   title「清單資料讀不到」／meaning「找不到清單的資料檔，三張清單與個股查詢可能是空的。」／action「到 tw-hold 的 Actions 看 rebuild 最近一班是不是紅的。」
2. checks[0] 不 ok、rebuilt_at 的台北日期 ≥ today − 1 天：
   title「清單資料停在 {last_date}，應該到 {expected}」／meaning「重算昨天或今天有跑，但拿到的資料包本身是舊的，問題在上游：資料包沒有發新版。」／action「看 tw-swing 的 publish_bundle 與 daily 最近一班。」
3. checks[0] 不 ok、其餘情況（rebuilt_at 較舊或 None）：
   title 同 2／meaning「重算最近沒有產出新結果（上次是 {rebuilt 台北 YYYY-MM-DD HH:MM｜未知}）。可能是接力沒送到，或重算自己失敗。」／action「看 tw-hold 的 rebuild 最近幾班有沒有跑、是不是紅的。」
4. checks[1]／checks[2] 不 ok（各一筆，名稱＝「0050」「006201」，卡片＝「上市」「上櫃」）：
   title「總經導航{卡片}卡的 {名稱} 停在 {last_date｜無資料}」／meaning「這支大盤代理自己沒更新：抓取失敗，或新資料沒通過檢查所以保留舊的。只影響總經導航這張卡，清單不受影響。」／action「看 rebuild 裡『市場代理快照』那兩步的紀錄。」
5. macro_stale 非空（`{symbol: {"latest","lag_days"}}`）：一筆
   title「國際市場有 {N} 個指標比其他的舊」／meaning「{symbol（落後 lag_days 天）、… 最多列 5 個，超過加『等』}。卡片上已個別標示。」／action「通常隔天會自己補上；連續多天才需要看 global_macro 那班。」
另一個常數 `NOTE = "休市日已排除；颱風假這類臨時休市當天可能誤報。容忍落後 2 個交易日。"`（2 取自 `freshness.SLACK_TRADING_DAYS`，用 f-string）。

### D2 `app/feature_view.py`
```python
def alerts_html(alerts: list[dict], checked: str) -> str:
    """「目前警報」區塊 HTML。alerts 空 → 一行「目前沒有警報」；否則每筆一塊：title（粗）、meaning、「怎麼查：」action。
    最後一行小字：檢查時間 {checked}。{alert_text.NOTE}。全部文字 html.escape。"""
```
- `render(st)`：在標題之後、「一天的資料接力」之前插入。資料來源：`freshness.run()`、`alert_text.load_rebuilt_at()`、`global_macro.load_stale_map()`、`checked`＝台北現在時間 `MM/DD HH:MM`（`reference.tpe_time` 現成函式，沒有合適的就 `datetime.now(ZoneInfo("Asia/Taipei"))`）。整段包 `try/except Exception`：出錯顯示一行「警報檢查暫時讀不到」，不擋整頁。
- 外觀沿用既有 `thc-feat-flow`／`thc-feat-title`／`thc-feat-upd` 等 class；有警報時標題前加「⚠️」。真的需要新 class 才加在 `streamlit_app.py` 功能說明 CSS 那段，只用既有 CSS 變數（`tests/test_theme_tokens.py` 會擋寫死色）。
- 更新檔頭版面說明。`app/feature_catalog.py`：`UPDATED` 改 `2026-12-08`；「功能說明」那筆 PAGES 的 summary 或 update 補一句有「目前警報」。

### D3 測試 新檔 `tests/test_alert_text.py`
- `test_全部正常回空`
- `test_清單舊且重算有跑_指向上游`（today 2026-12-08、last 2026-12-02、rebuilt_at `2026-12-08T05:47:45+00:00` → 一筆、meaning 含「資料包沒有發新版」）
- `test_清單舊且重算也舊_指向重算`（rebuilt_at `2026-12-01T05:00:00+00:00` → meaning 含「重算最近沒有產出新結果」）
- `test_清單檔不存在`
- `test_只有006201舊_不提清單`（一筆、title 含「上櫃」「006201」）
- `test_國際指標過期列名稱且最多五個`
- `test_alerts_html_空與非空`（空 → 含「目前沒有警報」；非空 → 含 title、「怎麼查：」，且 `<script>` 這類字串被 escape）
用 `freshness.check_one(label, last_date, today)` 組假的 result，不碰真檔。

## E. bundle 的 chips 去掉空代號列（tw-swing `scripts/build_u1b_bundle.py::_chips`）
`inst.parquet` 裡不在 stock_list 的代號 ticker 是空的（每天約 9 列，累計約 2.7 萬列），下游都按代號讀、用不到。照同檔 `_margin` 的寫法，在 `_chips` 讀檔後加：
```python
d = d[d["ticker"].notna() & (d["ticker"].astype(str) != "")]   # 不在 stock_list 的代號 ticker 為空
```
並在回傳前 `ticker` 轉 `str`。測試：在 tw-swing 既有測 `build_u1b_bundle` 的測試檔（`grep -ln "build_u1b_bundle" tests/*.py`）加 `test_chips_去掉空代號列`（monkeypatch `store.STORE_DIR` 到 tmp_path、寫 3 列其中 1 列 ticker=None → 回傳 2 列）；找不到既有檔就新建 `tests/test_bundle_chips_blank.py`。

## PROOF_CMD（都要退出碼 0）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_alert_text.py tests/test_feature_catalog.py tests/test_completeness.py tests/test_release_put.py tests/test_theme_tokens.py tests/test_workflow_guard.py tests/test_workflow_schedules.py -q -k "not 畫面不含舊名詞"; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests -q -k "refdata or upload"; echo EXIT=$?
cd D:/g/claude/tw-swing && PYTHONIOENCODING=utf-8 python -m pytest tests/test_completeness.py tests/test_release_put.py -q -k "逐字 or clobber or chips_去掉 or completeness"; echo EXIT=$?
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -c "from reference import freshness, alert_text, global_macro; r=freshness.run(); print(alert_text.interpret(r, alert_text.load_rebuilt_at(), global_macro.load_stale_map()))"
```
（E 的新測試若在別的檔，回報裡補上實際跑的指令與結果。）

## 回報（寫 `D:/g/claude/tw-hold/collab/from-sonnet-devdoc5.md`，不貼程式碼）
- 完成項：A／B／C／D／E 各一行
- commit：tw-hold hash、tw-swing hash
- 測試數字：每條 PROOF_CMD 的 passed／failed 與 EXIT
- 自行採用的小決定
- 需要決定的事
