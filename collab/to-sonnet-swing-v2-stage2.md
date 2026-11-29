# 【tw-hold】長波段 v2 第 2 階段：CI 接線＋長波段分頁改版＋推薦回顧改記模擬單（任務書 v2，2026-11-29，Opus；sol 審一輪 7 條全採）

專案路徑：`D:/g/claude/tw-hold`（直接在主目錄工作；這段期間只有你在改這個 repo）。
背景一句話：第 1 階段已做好 `build_swing_v2.py`（三條策略今年 1/1 重跑到今天 → `data/derived/swing_v2.json`）。這一階段讓 CI 每天產出它、app 長波段分頁改成顯示它、推薦回顧的長波段線改記主策略模擬單。

## 要讀的檔案（只准讀這些）
框架（Opus 已 commit，介面不准改）：
- `app/swing_v2_view.py`（全檔；檔頭＝版面規格）
- `tests/test_swing_v2_view.py`（全檔；測試名稱與預期值）
- `reference/history.py`（全檔，約 230 行；`long_v2_line` 是新的待填函式）
- `build_swing_v2.py` 第 1～45 行（JSON 格式）
要改的既有檔（只讀指定範圍）：
- `.github/workflows/rebuild.yml` 第 95～190 行、第 262～335 行
- `app/streamlit_app.py`：第 150～180 行（`_load`、`_disclaimer`、`BACKTEST_NOTES` 開頭）、`BACKTEST_NOTES["swing"]` 那一段（`grep -n '"swing": {' app/streamlit_app.py` 找起點，到下一個 `"short": {` 前）、第 1640～1720 行（`_swing_page`）、第 1725～1735 行（`_taipei_today`）、第 1840～1930 行（推薦回顧）、第 4385～4395 行（NAV 分派）
- `scripts/write_history.py` 第 49～72 行（`live()`）
沒列的檔不要讀；不確定就停下回報。

## 規則
- 介面（函式名、參數、回傳、欄名、文字常數）照框架；覺得有問題就停下回報（格式：問題一句＋2～3 選項＋建議），每個任務最多停 2 次。小疑問自行採用並在回報註明。
- 框架裡的文字常數（`LOGIC`、`BACKTEST`、`REF_NOTE`、`DISCLAIMER`…）**一個字都不准改**。
- 不准改：`screener/`、`build_swing_v2.py`、`build_lists.py`、其他 workflow、任何既有測試（`tests/test_history.py` 等照舊要過）。
- 舊 UI 函式（`_swing_exit_table`、`_swing_paper_section`、`_swing_risk_explainer`、`_swing_b_html`、`SWING_DISCLAIMER`）**只拿掉呼叫，不刪定義**（使用者可能要接回）；舊 build（`build_lists.py` 的 swing_list、swing_stops、swing_paper）照跑不動。
- git：只 `git add` 自己改的檔；禁 stash、reset、checkout、rebase、push。commit 訊息中文，結尾 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`。
- 暫存檔只准放 `D:/g/claude/tw-hold/research/swing_v2_parity/`（已 gitignore 的 `sh/` 可用），結束前刪掉一次性的。python 一律 `PYTHONIOENCODING=utf-8`。檔案 UTF-8 無 BOM，不用 PowerShell 寫檔。

## 步驟（每步做完 commit 一次）

### 1. 顯示模組＋推薦回顧函式
- 填 `app/swing_v2_view.py` 所有 `NotImplementedError`。
- 填 `reference/history.py` 的 `long_v2_line`（含 `_REASON` 常數）。
- 實作 `tests/test_swing_v2_view.py` 全部測試（移除 skip）。render 測試用假 st 物件：記錄 `info/warning/success/caption/markdown/subheader/dataframe` 的文字參數；`toggle` 回傳可設定；`expander` 回傳 context manager。

### 2. 接進 app
`app/streamlit_app.py`：
- `BACKTEST_NOTES["swing"]` 整段換成 `{"logic": swing_v2_view.LOGIC, "backtest": swing_v2_view.BACKTEST}`（舊文字含錯的「年化 +38%」，整段刪掉）。`import swing_v2_view` 照檔案裡其他 app 模組的 import 方式（例 `report_view`）。
- `_swing_page` 改成：
  ```python
  def _swing_page() -> None:
      swing_v2_view.render(st, _load("swing_v2.json"), _taipei_today())
      _strategy_backtest_expander("swing")
  ```
  NAV 分派改成（順序：頁面 → 回顧 → 免責）：
  ```python
      elif nav == "長波段":
          _swing_page()
          _history_section(["long_v2"], "long",
                           title="📅 近 30 個工作日回顧（S3＋MA60 模擬單：明天買、持有、明天賣｜點開看）")
          _disclaimer(swing_v2_view.DISCLAIMER)
  ```
- `_history_section` 加參數 `title: str | None = None`，None 時用原標題（短線頁不變）。
- 推薦回顧表格的欄名對照加 `"act": "動作", "ret": "報酬"`；`ret` 欄顯示前用 `swing_v2_view.fmt_pct` 轉字串（只在該欄存在時）。
- 其他頁（多軌體檢的「長波段候選池」字樣等）不動。

### 3. CI 與回顧寫入
- `.github/workflows/rebuild.yml`：
  - 「下載自建事件表（股數事件來源）」那步的 `gh release download` 加 `-p raw_prices.parquet -p shares.parquet`（同一行、同一個重試迴圈），`ls -la` 多列這兩個檔。步驟名改「下載自建事件表＋日線＋股數」。
  - 在「ETF 分頁衍生」之後、「短線條件掃描」之前加：
    ```yaml
      # 長波段 v2（三條每年歸零策略，今年 1/1 重跑到今天）。輸入缺 → 只印 warning、保留舊 JSON（app 會顯示資料停在哪天）。
      - name: 長波段 v2
        id: swing_v2
        continue-on-error: true
        run: python build_swing_v2.py              # → data/derived/swing_v2.json
    ```
  - 在「ETF 失敗就讓 job 變紅」之後加同型的一步：`if: always() && steps.swing_v2.outcome == 'failure'`，`echo "::error::長波段 v2 產生失敗，swing_v2.json 沿用舊檔——看『長波段 v2』那步的 log"`、`exit 1`。
  - commit 那步的 `git add data/derived/` 已涵蓋 swing_v2.json，不用改。
- `scripts/write_history.py` 的 `live()`：拿掉 `swing_list.json`／`H.long_line` 那段，改讀 `data/derived/swing_v2.json`，有就 `H.long_v2_line(doc, "live")` → `H.add_line(a, "long_v2", ln)`，print 前綴 `"long2"`；`long_v2_line` 丟 ValueError 時 print `[WARN]` 不中斷。`backfill_git` 不動。
- 本機跑一次產生器並 commit 產出（讓 app 上線當下就有資料）：
  `gh release download selfhost-data -R tongxiaooppo-boop/tw-hold-data -p raw_prices.parquet -p shares.parquet -D research/swing_v2_parity/sh --clobber`
  → `python build_swing_v2.py --selfhost-dir research/swing_v2_parity/sh` → `git add data/derived/swing_v2.json`。
  （bundle 用本機 `data/upstream/`；若 asof 不是最新交易日照樣 commit，回報寫 asof。）

## PROOF_CMD（Opus 會自己重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_swing_v2_view.py tests/test_swing_v2.py tests/test_history.py -q && PYTHONIOENCODING=utf-8 python -c "import json;d=json.load(open('data/derived/swing_v2.json',encoding='utf-8'));print(d['_meta']['asof'],[s['key'] for s in d['strategies']])" && grep -c "raw_prices.parquet\|build_swing_v2\|steps.swing_v2" .github/workflows/rebuild.yml && grep -c "+38" app/streamlit_app.py; PYTHONIOENCODING=utf-8 python -m pytest -q -x
```
預期：test_swing_v2_view 18 passed、test_swing_v2 17 passed、test_history 全過；印出 asof 與 `['X3', 'X2', 'L1']`；rebuild.yml grep ≥ 3；streamlit_app 的 `+38` 計數比改前少（改前跑一次記下數字寫進回報；長波段那段的 `+38.49%`、`+38.80%` 要消失，其他頁的 `+38.x%` 不管）；全套 0 failed（原本 1712 passed）。

另外 Opus 會本機開 Streamlit 用 390px 寬截圖驗長波段分頁，所以畫面不准撐寬。

## 回報（寫 `collab/from-sonnet-swing-v2-stage2.md`，只填欄位、不貼程式碼）
- 完成項：步驟 1／2／3 各一行
- commit：hash＋一行
- 測試數字：三個檔各 X passed；全套 X passed／X failed
- `+38` 計數：改前 X、改後 X
- swing_v2.json：asof、每條策略 ytd.ret、holdings 數、next_open 買賣數、would_buy 檔數（X3）
- 自行採用的小疑問：逐條
- 需要 Opus 決定的事：逐條（沒有寫「無」）
