【tw-hold】D:/g/claude/tw-hold — 個股 AI 數據包 v1.4：brief.md＋格式壓縮（任務書 v1，2026-11-30，Opus）

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py` 全檔（你上一輪改過）
- `tests/test_stock_pack.py` 全檔
- 先用 `python "d:/g/claude/ai talk/tools/export_pack.py" 2317 "d:/g/claude/ai talk/pack_2317_v14"` 匯出一包，**只讀**其中的 `analysis/*.json`、`analysis/multiples_*`、`basis/qf.csv`、`basis/revenue.csv`、`basis/chips.csv` 欄位（看欄名用，不必整檔讀）。

## 規格（Opus 定，不准改）
1. `PACK_VERSION = "v1.4"`。
2. **新增純函式**（模組層級）：
   ```python
   BRIEF_MAX_CHARS = 6000
   def build_brief(files: dict[str, bytes]) -> str:
       """由 build_pack 已產出的檔案（rel path → bytes）組 brief.md 文字。只讀 files，不碰磁碟、不連網。
       任何來源檔缺或欄位缺：該行寫「無資料（缺 <檔名>）」，不丟例外。數字一律取自檔案，不另算（機械基準與上漲空間除外）。"""
   ```
   build_pack 在所有檔案產出後呼叫，寫入 `out["brief.md"]`（manifest.files 加一列，source＝"build_brief"）。
3. brief.md 段落與順序固定（標題逐字照寫），全文 ≤ `BRIEF_MAX_CHARS` 字元：
   - `# {代號} {名稱} 股市雷達摘要（brief v1）`，下一行「本摘要是股市雷達規則產出，不是官方資料，也不是投資建議。」
   - `## 資料截止`：股價日、營收月、財報季、數據包版本與產出時間（manifest 的 data_cutoff 等）；`val_card` 的 route（PE／PB）、是否金融業（stock_class 或 company 有就寫，沒有寫無資料）。
   - `## 價格與雷達估值`：現價（日期）；雷達合理價 cheap／fair／dear（近四季 EPS）與前瞻版；停損參考、支撐、壓力（price_levels）。
   - `## 機械基準（非雷達建議）`：兩行公式，數字四捨五入到 0.1、百分比 0.1：
     `前瞻：前瞻 EPS {fwd.eps}（期間 {第一季}–{最後一季}，含估計 {n_est} 季）× pe_fwd P50 {p50} = {X}，較現價 {+y%}`
     `近四季：近四季 EPS {ttm.eps} × pe P50 {p50} = {X}，較現價 {+y%}`
     任一項缺 → 那行寫無資料。下一行固定：「評等門檻：≥+15% 買進、0～15% 中立、<0 減碼（由使用技能的 AI 判斷是否偏離此基準）」。
   - `## EPS 與倍數`：近 8 季單季 EPS（qf.csv，格式 `2026Q3 5.52`，一行列完）；multiples_summary 的 pe／pe_fwd／pb 之 P25／P50／P75 與 n、窗口起訖月。
   - `## 營收（近 13 個月）`：每月一格 `YYYY-MM 金額（億元，1 位小數）年增 %`；年增由 revenue.csv 同月前一年算，沒有前一年寫「—」。
   - `## 獲利品質（近四季）`：qf.csv 最新季的毛利率、營益率、ROE、近四季自由現金流（億元）；金融業不寫毛利率與 FCF（寫「金融業不適用」）。欄名以實際 qf.csv 為準，找不到就無資料。
   - `## 雷達體檢`：四軌各一行「軌名：成立 a／未達 b／無資料 c；未達項目：…（最多 5 項，超過寫『等 N 項』）」；F-Score 總分與季別；企業分類；在榜的名單名稱（沒有寫「目前不在任何名單」）。
   - `## 籌碼（近 20 交易日）`：外資、投信、自營累計買賣超（張，＝股÷1000 取整）；融資餘額 20 日變化（張）。
   - `## 市場（近 1 個月）`：market.json 每列一格「名稱 收盤 近1月%」，一行或兩行列完。
   - `## 讀法`：固定兩行：「完整數據在同一包的 analysis/、basis/（補充時才需要）。」「各段數字的來源檔：價格與估值＝val_card、price_levels；倍數＝multiples_summary；EPS 與獲利＝qf；營收＝revenue；體檢＝checklist、fscore、stock_class、list_status；籌碼＝chips、margin；市場＝market。」
4. **格式壓縮**：
   - `jdump` 改成 `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`（不縮排）。
   - `put` 寫 CSV 前，float 欄一律 `round(4)`；jdump 前把 obj 內所有 float 遞迴 `round(4)`（新增私有 `_round_floats(o, nd=4)`）。整數與字串不動、NaN／None 照舊。
5. README（`_readme`）開頭加一段：「先讀 `brief.md`（可直接貼進對話）；analysis／basis 是補充用的完整數據。」
6. `ai talk/tools/export_pack.py` 不用改（它寫出 res.files 全部，brief.md 自然會出現）。

## 測試（加在 tests/test_stock_pack.py，名稱照寫）
- `test_brief_sections_and_size`：2317 build_pack 的 brief.md，10 個 `## ` 標題依序全在、總長 ≤6000、開頭聲明句在。
- `test_brief_mechanical_base_2317`：從同一包的 val_card fwd.eps 與 multiples_summary pe_fwd.p50 自己算乘積，四捨五入 0.1 後字串出現在 brief 的「前瞻：」那行。
- `test_brief_missing_files`：`build_brief({})` 不丟例外，回傳仍含 10 個標題且有「無資料」。
- `test_json_compact_and_rounded`：analysis 下任一 .json 不含 `"\n "`；`basis/prices_adj.csv` 每個數字小數位 ≤4。
- `test_build_pack_layout` 版本斷言改 `"v1.4"`；其他既有斷言不准改。

## 不准做
- 不改 `streamlit_app.py`、`ai talk/` 底下任何檔（export 匯出的 `pack_2317_v14/` 例外，結束後刪掉該資料夾與 zip）。不改 put／jdump／build_pack 簽名。
- 不 stash／reset／checkout；只 `git add app/stock_pack.py tests/test_stock_pack.py collab/from-sonnet-brief.md`。暫存檔放 tw-hold 內並在結束前刪掉。
- **不要跑全套測試**（太慢，Opus 會跑），只跑下面 PROOF；不要開背景程序，結束前確認沒有你啟動的 python 還在跑。
- 規格有疑問寫進回報，小疑問（欄名不同但意義明確）自行採用並註明。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_stock_pack.py -q
```
預期：19 passed（既有 15＋新 4）。

## 回報：`collab/from-sonnet-brief.md`，欄位固定
完成項（對規格編號）／commit hash／PROOF 數字／2317 brief.md 字元數與「機械基準」兩行原文／需要決定的事。不貼其他程式碼。commit 訊息結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`；不要 push。
