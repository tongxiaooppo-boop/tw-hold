【tw-hold】個股查詢頁「下載 AI 數據包」— 任務書 v2（2026-11-30，Opus；v1→v2 依 terra 審查 PK-001～007 修）

工作目錄：`D:\g\claude\tw-hold`（直接在主目錄做，不開 worktree；禁 stash／reset／checkout，只 add 自己改的檔）。
另可寫：`D:\g\claude\ai talk\tools\export_pack.py`（第 2 步改寫）。其他地方一律不准寫；暫存檔放 `D:\g\claude\ai talk\cache\`，結束前刪掉。

## 要讀的檔案（只准讀這些）
1. `app/stock_pack.py`（框架，全讀）——**介面、常數名、docstring 規則不准改**；有問題停下回報。
2. `tests/test_stock_pack.py`（全讀）——測試名稱與預期值不准改，可加測試。
3. `D:\g\claude\ai talk\tools\export_pack_legacy.py`（全讀）——**唯一行為來源**，照 `--v2` 路徑逐段搬，不改口徑、不改文字、不改欄名中文、不改 manifest.files 順序。
4. `D:\g\claude\ai talk\tools\pack_proof.py`（全讀，不准改；它會用舊腳本的產出時間當 now、把舊 README 那句換掉再比）。
5. `app/streamlit_app.py` 只讀：1804–1835（`_ensure_bundle`／`_stock_data`）、2034–2050（`_val_card`）、2525–2560（`_stock_page` 開頭）、2642–2670（`_ensure_derived_factors`）。
6. `app/val_inputs.py` 1–40（`ensure_multiples` 樣板）。
7. `app/feature_catalog.py` 只看 `UPDATED` 那行與 `"page": "個股查詢"` 那一筆（約 90–110 行）。

## 第 1 步：實作 `app/stock_pack.py`
- 把 legacy 的 v2 輸出搬成 `build_pack`；`M()`／v1 分支／寫檔／zip／`gh release download` 都不要搬（v1 不支援；網路只在 `ensure_derived`）。
- `safe()` 語意保留：單檔例外 → `files` 記 `status: missing`；legacy 會 print 的地方改成不印（或 logging.debug）。
- 唯一行為改動（兩處）：① stale 的 `upstream_bundle` 改用 `stale_price()`（見 docstring），不再看檔案修改時間；② README v2 那句 `README_STALE_OLD` 換成 `README_STALE_NEW`，其餘一字不改。
- 讀四個 derived parquet 一律帶 ticker filter（見 build_pack docstring），不准整張讀。
- 其餘 5 個函式（ensure_derived、stale_price、to_zip、zip_name、git_rule_version）照 docstring 寫。

## 第 2 步：`ai talk/tools/export_pack.py` 改成薄殼
- 保留：開頭 `gh release download derived-latest … -D ai talk/cache/derived`（失敗就停）。
- 改成：`build_pack(code, paths=PackPaths(derived_parquet=DERP), rule_version=git_rule_version())` → 把 `files` 寫進 `<輸出資料夾>`（先清空 basis／analysis）→ 同層寫 `<資料夾名>.zip`（用 `to_zip`）。`--v2` 旗標接受但忽略；沒帶也一律 v1.2。
- `.bak_1130`、`export_pack_legacy.py` 不准動。

## 第 3 步：app 按鈕
- `_ensure_derived_factors()`：本體改成呼叫 `stock_pack.ensure_derived(DERIVED)`，decorator 改 `@st.cache_resource(ttl=3600, show_spinner="載入因子表…")`（修「因子表下載一次就永遠不更新」）。其他呼叫端不動。
- 新增：
  ```python
  @st.cache_data(ttl=3600, max_entries=4, show_spinner="組數據包中（約 10–30 秒）…")
  def _stock_pack_zip(code: str, day: str) -> tuple[bytes, list[str]]:
      """回 (zip bytes, missing 檔名)。day＝台北日期，只當快取鍵。"""
  ```
  裡面依序：`_ensure_derived_factors()`、`_ensure_valuation_multiples()`、`stock_pack.build_pack(code, rule_version=stock_pack.git_rule_version())`、`stock_pack.to_zip(...)`。
- 放在 `_stock_page` 的「不在 bundle」判斷 return 之後、`name = code` 之前：
  ```python
  with st.expander("📦 下載 AI 數據包（給聯網 AI 寫個股報告用）"):
      st.caption("股市雷達對這檔的分析（四軌體檢、估值卡、F-Score、價位、名單）＋畫圖底稿，壓成一個 zip。"
                 "內附 README 說明口徑；數字都是本系統產出，不是官方或建議。")
      if st.button("準備數據包", key=f"_pack_btn_{code}"):
          st.session_state["_pack_code"] = code
      if st.session_state.get("_pack_code") == code:
          try:
              data, miss = _stock_pack_zip(code, str(_taipei_today()))
              st.download_button("⬇️ 下載 zip", data, file_name=stock_pack.zip_name(code),
                                 mime="application/zip", key=f"_pack_dl_{code}")
              if miss: st.caption("這次缺：" + "、".join(miss))
          except Exception as e:  # noqa: BLE001
              st.warning(f"數據包組不出來：{type(e).__name__}: {e}")
  ```
  `stock_pack` 加進第 29 行那串 `from app import …`。
- `feature_catalog.py`：個股查詢那筆的說明加一句「可下載給 AI 用的數據包（zip）」，`UPDATED` 不變（已是 2026-11-30）。用詞若被 `test_glossary` 擋就換說法，不准改測試。

## 不准做
- 不改 `bundle_data.py`、`val_inputs.py`、`checklist.py`、`factors/`、`screener/` 任何檔；需要改就停下回報。
- 不新增排程、不動 workflow、不 push（Opus 驗收後 push）。
- 不用網路搜尋／瀏覽器。

## PROOF_CMD（三條都要過）
前置：`D:/g/claude/tw-hold/data/upstream/prices_adj.parquet` 要存在（本機 bundle）；不存在就停下回報，不准改測試去 skip。
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_stock_pack.py -q
  → 11 passed（0 skipped）
cd "D:/g/claude/ai talk/tools" && PYTHONIOENCODING=utf-8 python pack_proof.py 2317 2377 2881
  → PASS 2317 files=N／PASS 2377 files=N／PASS 2881 files=N／ALL PASS
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest -q -x
  → 全套 passed（數字照實回報）
```
pack_proof 跑完會在 `ai talk/cache/proof_*` 留暫存資料夾，回報前刪掉。

## 完成後
- commit（三步可分 3 個 commit；訊息中文，結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`）。`ai talk/` 不在 git，不用 commit。
- 寫 `collab/from-sonnet-pack.md`，欄位：完成項／commit 清單／三條 PROOF 實際輸出（數字）／偏離任務書之處（沒有寫「無」）／需要 Opus 決定的事。不貼程式碼。
- 提問上限 2 次；小疑問自行採用並在回報註明。
