【tw-hold】D:\g\claude\tw-hold — 股神認證 v1（任務書 2026-12-05 v2：併入免費 sol 審查 REVISE 8 條）

## 要讀的檔案（只准讀這些）
1. `screener/buffett.py`（全檔，核心規則，Opus 已寫好、**不准改**）
2. `tests/test_buffett.py`（全檔，看用法）
3. `build_value_rank.py`（全檔，產檔樣板：讀 universe、建估值卡、寫 JSON、失敗不覆寫）
4. `app/streamlit_app.py` 只讀：152–155（`_load`）、2073–2147（`_valuation_block`）、2421–2476（`_value_rank_section`，表格樣板 `_vtable`／`_tk_link`）、2570–2590（個股頁呼叫估值速覽處）、4185–4192（估值排行分頁 nav）
5. `.github/workflows/rebuild.yml` 184–190（「合理價以下排行」步驟）
6. `tests/test_app_smoke.py` 385–400（`_value_rank_section` 舊 JSON 測試樣板）
7. `tests/test_glossary.py` 295–316（`OUTSIDE_OK` 白名單）

## 背景（不用再查）
股神認證＝巴菲特式「好公司」10 年財報檢核，只看公司好不好；價格另外對照雷達合理價（估值卡 `prices.fair`）。核心規則全在 `screener/buffett.py`：
- `end_year(income)`：全市場共用的最新完整年度
- `annual_table(inc, bal, cf, end)`：單股年度表（傳入該股的 income／balance／cashflow 子表）
- `checks(a, fin)`：逐條檢核 list[dict]，鍵 `組／項目／門檻／現值／ok`（ok＝True／False／None）；年度不足回 `[]`
- `verdict(rows)`：`{"passed","total","certified"}`
- `THRESHOLDS`：門檻 dict
- 金融判斷用 `app.checklist.is_finance(industry)`
本機實測（2026-12-05）：1,994 檔、資料不足 485、認證 50 檔（含 2881 富邦金、2395 研華、2059 川湖；2330 台積電 7/8 卡資本支出、2912 統一超 5/8）。

## 要做的事（3 步）

### 步驟 1：`build_buffett.py`（新檔，repo 根目錄，照 `build_value_rank.py` 寫法）
- 讀 `data/upstream/fundamentals/{income,balance,cashflow,universe}.parquet`；股票清單＝universe 全部（ticker 去掉 `.` 後綴，名稱 `stock_name`、產業 `industry`）。
- `end = buffett.end_year(income)`；**end 為 None → stderr 印錯誤、return 1、不覆寫舊檔**。對每檔：用 `groupby("ticker")` 取子表 → `annual_table` → `checks(a, is_finance(industry))` → `verdict`。
- 寫**兩個檔**（分開是為了 git：檢核結果一年只變幾次，價格每天變）：
  - `data/derived/buffett_checks.json`：**內容不放任何時間戳**（沒變就不產生新 commit）。格式：
    ```json
    {"end_year": 2025, "years": 10, "thresholds": {...THRESHOLDS},
     "stocks": {"2330": {"name": "台積電", "industry": "半導體業", "fin": false,
                         "passed": 7, "total": 8, "certified": false,
                         "rows": [{"組": "...", "項目": "...", "門檻": "...", "現值": "...", "ok": true}, ...]}}}
    ```
    資料不足（rows 空）的股票**也要寫**，`rows: []`、`total: 0`，app 用來顯示「財報未滿 10 年」。
    **輸出要穩定**（沒變就 byte 一樣）：`stocks` 依 ticker 排序寫入、`json.dumps(..., ensure_ascii=False, sort_keys=True, separators=(",", ":"))`。
  - `data/derived/buffett_list.json`：只有認證通過的股票，每檔建估值卡拿價格（照 `build_value_rank.py` 的 `val_inputs.card_inputs` → `val_card.build_card` 那段，`stock_class.json` 取 cls）：
    ```json
    {"asof": "2026-12-05", "built_at": "...", "end_year": 2025, "certified_n": 50,
     "rows": [{"ticker","name","industry","fin","price","px_date","cheap","fair","dear","gap"}]}
    ```
    `gap = price / fair − 1`（任一缺 → null）；建卡失敗那檔價格欄全 null、照樣列出（不丟）。排序：gap 由小到大，null 排最後，同 gap 以 ticker 排。
- 防呆：universe 或 income 讀不到 → stderr 印錯誤、return 1、不覆寫舊檔。`--limit N`：只算前 N 檔、寫 `*.limit.json`（同樣板）。
- 結尾印一行：`已寫 buffett_checks.json：股票 N、資料不足 M、認證 K；buffett_list.json：K 檔，建卡失敗 F`。

### 步驟 2：rebuild.yml 接線
在「合理價以下排行」步驟後面加一步，同樣 `continue-on-error: true`、同樣 env `TWSWING_BUNDLE_PAT`，`run: python build_buffett.py`，註解 `# → data/derived/buffett_checks.json、buffett_list.json`。確認後面 commit data/derived 的步驟會帶到這兩個檔（用 grep 看 commit 步驟的路徑；如果是逐檔列名就把兩個檔加進去）。

### 步驟 3：app 兩處（只改 `app/streamlit_app.py`）
- **個股查詢**：新函式 `_buffett_block(code: str) -> None`，在 2579 行 `_valuation_block(...)` 呼叫**之後**呼叫。
  - `data = _load("buffett_checks.json")`；沒檔 → 什麼都不畫（return）。`s = (data.get("stocks") or {}).get(code)`；沒這檔 → return。
  - 標題 `#### 🏅 股神認證`；一行 caption：`巴菲特式好公司檢核：看 {end_year−9}–{end_year} 共 10 年財報，全部打勾才認證。只看公司好不好，價格看上面的估值速覽。`
  - `total == 0` → `st.caption("財報未滿 10 年（或中間缺季），不做認證。")` 後 return。
  - 認證 → `st.success(f"✅ 通過股神認證（{passed}/{total}）")`；沒過 → `st.info(f"未通過（{passed}/{total}）")`。
  - 逐條表：用 `_vtable`，欄 `組｜項目｜門檻｜現值｜狀態`，狀態 ok True→`✅`、False→`❌`、None→`—（資料缺）`。金融股多一行 caption：`金融業只看 ROE 與獲利穩定（毛利率、負債比、資本支出不適用）。`
  - 表下 caption（固定文字）：`做不到的部分：經營者誠信、能力圈、護城河的質性判斷，要自己看。`
  - 全程用 `.get()` 讀 JSON（app 部署比資料快，欄位可能不存在）。`end_year` 不是 int → caption 年份那段改寫「近 10 年」，不做減法；`passed`／`total` 缺 → 當 0；`rows` 不是 list → 當空；每列缺欄顯示 `—`。
- **估值排行分頁**：新函式 `_buffett_rank_section(data: dict | None) -> None`，在 4189–4191 那段 `_growth_rank_section(_vr_data)` **之後**呼叫 `_buffett_rank_section(_load("buffett_list.json"))`。
  - `st.header("股神認證名單")`；沒資料 → `st.info("名單還沒產生（每天盤後重算）")`。
  - caption：`{asof} 收盤。{end_year−9}–{end_year}（end_year 缺 → 寫「近」）10 年財報全部通過股神認證的 {certified_n} 檔，依「距合理價」由低到高。認證只看公司好壞，價格高低看距合理價。`
  - 表照 `_value_rank_section` 的 `_vtable` 寫法：欄 `代號｜股價｜便宜價（元）｜合理價（元）｜距合理價（%）｜產業`；代號欄用 `_tk_link`；num／src 參數比照（手機只留 代號｜股價｜合理價｜距合理價）。
  - 表下 caption：`認證門檻：一般產業 ROE 10 年平均 ≥15% 且每年 ≥10%、10 年無虧損、獲利有長大、毛利率 10 年平均 ≥30%、負債比 ≤50%、10 年自由現金流為正、資本支出 ≤ 淨利一半；金融業 ROE 10 年平均 ≥10% 且每年 ≥6%、無虧損、獲利有長大。合理價依各股歷史倍數，不是買賣建議。`
- `test_glossary` 會擋新出現的「合理價／便宜價」字串：照 `OUTSIDE_OK` 既有格式補白名單，理由寫「股神認證名單；fair／cheap＝估值卡 prices」。**只准加白名單，不准改規則。**

### 測試（新增）
- `tests/test_build_buffett.py`：用 tmp_path 造 3 檔假 parquet（一檔全過、一檔資本支出過高、一檔只有 5 年）跑 `build_buffett.main`（路徑請做成模組層常數讓測試 monkeypatch，例如 `UPSTREAM`、`DERIVED`；估值卡那段 monkeypatch 成回傳固定價格）。驗：checks 檔 3 檔、認證 1、資料不足那檔 `total==0`；checks 檔沒有 `built_at`／`asof` 鍵；list 檔只有 1 列且 gap 正確。
- `tests/test_app_smoke.py` 加：`test_buffett_block_沒檔不炸`、`test_buffett_block_缺欄不炸`（stocks 有這檔但缺 end_year、rows 有 None 值、ok 為 null）、`test_buffett_rank_section_空資料不炸`、`test_buffett_rank_section_缺欄不炸`（缺 end_year／certified_n、rows 內 price／fair 為 null）（照 387 行樣板）。
- `test_build_buffett.py` 另驗：連跑兩次 `buffett_checks.json` byte 相同；income 沒有任何 12-31 → return 1 且舊檔不變。

## 不准做的事
- 不准改 `screener/buffett.py`、`tests/test_buffett.py`；覺得規則有問題 → 停下寫進回報。
- 不准改其他頁面、其他 build 腳本、val_card／val_view。
- 不准 git stash／reset／checkout；只 `git add` 自己新增或改的檔（`data/derived/` 底下現有的修改不是你的，別 add）。
- 暫存檔、一次性腳本只放 `D:\g\claude\tw-hold\collab\tmp_buffett\`，結束前刪掉。
- 不准用網路搜尋或抓網頁。

## 驗收指令 PROOF_CMD（在 D:\g\claude\tw-hold，用 bash；PowerShell 請改 `$env:PYTHONIOENCODING="utf-8"; python ...`）
```
PYTHONIOENCODING=utf-8 python build_buffett.py
PYTHONIOENCODING=utf-8 python -m pytest tests/test_buffett.py tests/test_build_buffett.py tests/test_app_smoke.py tests/test_glossary.py -q
```
預期：第一行印「股票 1994、資料不足 485、認證 50；buffett_list.json：50 檔，建卡失敗 0～3」（數字是 2026-12-05 本機資料快照的回歸值：股票數 ±5 可接受、認證應為 50；不准為了湊數改資料或規則，不符就停下回報）；pytest 全過、0 failed。
最後再跑全套 `PYTHONIOENCODING=utf-8 python -m pytest -q -x --ignore=tests/test_loader_live.py`，回報 passed／failed 數字（既有失敗請列名稱，不要修）。

## 回報（寫 `collab/from-sonnet-buffett.md`，欄位寫死，不貼程式碼）
- 完成項（3 步各一行）
- commit hash 清單（commit 訊息中文，結尾加 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`；**不要 push**）
- PROOF_CMD 輸出（build 那行原文＋pytest 數字）
- 全套測試數字
- 需要 Opus 決定的事（沒有寫「無」）
