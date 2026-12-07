# 【tw-hold】線上小問題一批（v1 2026-12-07）

專案路徑：`D:/g/claude/tw-hold`（直接在主目錄做，分支 main）。框架由 Opus 定，**不得改函式名稱、簽名、文字原文**；覺得框架有問題就停下回報，不要自己改。

## 紀律

- 只准讀下面「要讀的檔案」；不讀 PRD、HANDOFF、其他任務書。
- 只准改「要改的檔案」。不准 `git stash`／`reset`／`checkout`／`push`；commit 只 `git add` 自己改的檔。
- 暫存檔、一次性腳本只放 `D:/g/claude/tw-hold/collab/tmp_batch3/`，結束前刪掉。
- python 一律 `PYTHONIOENCODING=utf-8`。檔案 UTF-8 無 BOM。
- 不確定就停下回報（最多停 2 次）；欄名不同但意義明確的小疑問自行採用並在回報註明。
- 不上網。

## 要讀的檔案

| 檔案 | 範圍 |
|---|---|
| `screener/detect.py` | 100–180 行（`data_checks`、`holdco_pending`） |
| `screener/val_card.py` | 15–22、290–330 行 |
| `screener/classify.py` | 檔尾（加函式的位置） |
| `reference/corporate_actions.py` | 305–332 行（`report_deadline`、`holdco_deadline`、`HOLDCO`） |
| `factors/factors.py` | 88–152 行（`quarterly_factors` 的 `fin_tickers`） |
| `app/val_inputs.py` | 1–60 行 |
| `app/streamlit_app.py` | 1820–1845、1983–1992、2695–2726 行 |
| `app/stock_pack.py` | 385–400、455–470 行 |
| `app/stockcharts.py` | 229–240 行（`cashflow`） |
| `tests/test_successors.py` | 130–160 行（`_fq` 樣板與 holdco_pending 測試） |
| `tests/test_value.py` | 170–195 行（金融股面板樣板） |
| `tests/test_charts.py` | 找 `cashflow` 或任一張圖的測試當樣板 |
| `tests/test_val2_detect.py` | 開頭到 90 行（測資寫法） |

## 步驟 1：金融股的自由現金流遮掉

背景：`build_factors.py` 產清單時有傳 `fin_tickers`，金融股 `ttm_fcf` 是空的；但個股頁 `_stock_data` 與數據包 `qf()` 沒傳，金融股算出無意義的數字（2884 約 991 億），現金流圖也畫了自由現金流線。Opus 已用真實資料確認：傳 `fin_tickers` 只會改 `ttm_fcf` 一欄，其他欄不變。

1. `screener/classify.py` 新增：
   ```python
   def is_financial_cls(cls: dict | None) -> bool:
       """stock_class.json 的單檔項目是不是金融業（industry_group 或 type 為 "financial"）。None → False。"""
   ```
   `screener/val_card.py` 第 297 行的 `financial = ...` 改呼叫它（結果要相同）。
2. `app/val_inputs.py` 新增：
   ```python
   def stock_qf(fin: pd.DataFrame, cls: dict | None) -> pd.DataFrame:
       """個股頁與數據包共用：quarterly_factors(fin)；cls 是金融業就傳 fin_tickers＝fin 的全部 ticker
       （金融業 ttm_fcf 留空）。fin 空 → 原樣回傳。"""
   ```
   `quarterly_factors`、`is_financial_cls` 在函式內 import。
3. `app/streamlit_app.py::_stock_data`：`qf = _g(quarterly_factors, fin) ...` 改成 `_g(val_inputs.stock_qf, fin, _stock_class(code))`（空表判斷照舊）。
4. `app/stock_pack.py` 的 `qf()`：改呼叫 `val_inputs.stock_qf(fin, cls)`，cls 從 `DER / "stock_class.json"` 取該檔項目（讀法照 462–466 行；讀不到或沒有此股 → `None`）。`put(...)` 那行的來源說明把「（未傳 fin_tickers）」改成「（金融業傳 fin_tickers，ttm_fcf 留空）」。
5. `app/stockcharts.py`：
   ```python
   def cashflow(qf: pd.DataFrame, name: str, financial: bool = False) -> go.Figure:
   ```
   `financial=True` 時不加「自由現金流」那條線，標題尾端加「；金融業不看自由現金流」。`streamlit_app.py` 2711 行呼叫端傳 `is_financial_cls(_stock_class(code))`（該函式內拿得到的代號變數名自行對應；`_chart(fn, *args)` 是位置參數）。

## 步驟 2：「不在分類母體」文字

`screener/val_card.py` 313 行 reason 改成（原文照抄）：

`這檔不在分類母體（分類每季重建一次；新掛牌或還沒有季財報的股票要等下一次重建），不做估值`

同檔 19 行 docstring 同步。原因：實際母體＝股票池名冊裡、季度面板至少有一列的股票；財報不滿 12 季的是另一種（類型「資料不足」），舊文字「財報 ≥12 季」不對。

## 步驟 3：過了法定期限、新一季財報還沒進來的提示

背景：現在只有金控 13 家有「財報未到」提示。真實資料 6020、8476、3712 三檔 Q3 財報過了 11/14 還沒進來，卡片照樣給價位、資料狀態顯示正常，沒有任何一句說明用到哪一季。

`screener/detect.py` 新增（`holdco_pending` 不動）：

```python
def report_pending(ticker: str, q: pd.DataFrame, asof: pd.Timestamp, financial: bool = False) -> Check | None:
    """新一季財報過了法定期限還沒進來 → data 組 warn，名稱「財報未到」。
    - ticker（去後綴）在 ca.HOLDCO → 直接回傳 holdco_pending(ticker, q, asof)。
    - P＝q 裡 eps 有限值的最新一季；N＝P 的下一季。q 空、沒有 eps 欄或沒有有限值 → None。
    - 非金融：asof ≤ ca.report_deadline(N 季末) → None；
      否則 why＝f"{N} 財報已過法定期限 {M}/{D} 還沒進來，目前用到 {P}"（M/D 不補零）。
    - 金融（非金控；銀行、證券、保險各自期限不同，這裡不分）：asof ≤ ca.holdco_deadline(N 季末) → None；
      否則 why＝f"{N} 財報已過法定期限還沒進來，目前用到 {P}"（不寫日期）。
    - N、P 寫成 "2026Q3" 格式。"""
```

`screener/val_card.py` 324–327 行改成：不分金融與否都呼叫 `dt.report_pending(str(cls.get("ticker") or ""), q, asof, financial=financial)`，非 None 就接在 checks 後面。

**限制**：這條是 warn，不准因此改變卡片的 tier、三價、position。若發現加了這條後既有測試的 tier／價位變了，停下回報，不要調整其他邏輯來遷就。

## 測試（名稱與預期值照寫）

`tests/test_val2_detect.py`（q 的造法照 `tests/test_successors.py` 的 `_fq`，可複製成本檔的小工具）：

| 測試名 | 輸入 | 預期 |
|---|---|---|
| `test_財報未到_一般公司過期限` | `report_pending("8476", q 最新 2026Q2, 2026-12-07)` | level `warn`、name `財報未到`、group `data`、why＝`2026Q3 財報已過法定期限 11/14 還沒進來，目前用到 2026Q2` |
| `test_財報未到_期限當天不報` | 同上，asof 2026-11-14 | `None` |
| `test_財報未到_已有新季` | q 最新 2026Q3，asof 2026-12-07 | `None` |
| `test_財報未到_非金控金融` | `report_pending("6020", q 最新 2026Q2, asof, financial=True)` | asof 2026-11-20 → `None`；asof 2026-12-07 → why＝`2026Q3 財報已過法定期限還沒進來，目前用到 2026Q2` |
| `test_財報未到_金控沿用舊函式` | `report_pending("2881", q 最新 2026Q2, 2026-11-29, financial=True)` | 與 `holdco_pending("2881", 同 q, 同 asof)` 的 why 相同 |
| `test_財報未到_沒有eps` | q 空表 | `None` |

`tests/test_charts.py`：

| 測試名 | 預期 |
|---|---|
| `test_cashflow_金融不畫自由現金流` | `cashflow(qf, "X", financial=True)` 的 trace 名稱＝`["營運現金流", "資本支出"]`、標題含「金融業不看自由現金流」；不帶參數時有 3 條、含「自由現金流」 |

新檔 `tests/test_stock_qf.py`（面板造法照 `tests/test_value.py` 170–195 行）：

| 測試名 | 預期 |
|---|---|
| `test_stock_qf_金融遮自由現金流` | `stock_qf(fin, {"industry_group": "financial"})` 的 `ttm_fcf` 全空；`ttm_ocf` 最新一列有值 |
| `test_stock_qf_非金融照算` | `stock_qf(fin, {"industry_group": "other", "type": "normal"})` 與 `stock_qf(fin, None)` 最新一列 `ttm_fcf` 有值且兩者相等 |
| `test_is_financial_cls` | `None`→False；`{"type": "financial"}`→True；`{"industry_group": "financial"}`→True；`{"industry_group": "other", "type": "growth"}`→False |

`tests/test_val2_card.py` 第 103 行的斷言（reason 含「分類母體」）不用改，應照過。

## PROOF_CMD

```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_val2_detect.py tests/test_charts.py tests/test_stock_qf.py tests/test_val2_card.py tests/test_successors.py tests/test_stock_pack.py tests/test_value.py -q; echo "exit=$?"
```

預期：全部 passed、`exit=0`，新增測試 10 個都在裡面。全套測試由 Opus 跑，你不用跑。

## 完成後

一個 commit（訊息：`線上小問題一批：金融股自由現金流遮掉、分類母體文字、過期限財報未到提示`），不 push。寫 `collab/from-sonnet-batch3.md`，只填這些欄位、不貼程式碼：

- 完成項：
- commit：
- PROOF_CMD 輸出最後兩行：
- 自行採用的小決定：
- 需要 Opus 決定的事：
