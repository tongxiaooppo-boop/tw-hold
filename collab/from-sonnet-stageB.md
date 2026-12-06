# from-sonnet-stageB（第一批 H1–H3）

## 完成項
- H1 三大法人：IncompleteDay、parse 缺分類／加總不符改 raise、main 收集 bad 日，只對舊檔沒有的日子 date_gaps(red)；chip_flow_evening／global_macro 加 env＋finish 步驟。
- H2 月營收：ky_group／snapshot_findings、collect 接 findings＋cp.report（台帳 _quality.csv，dry-run 不寫）；revenue_watch 加 env＋finish 步驟。
- H3 selfhost_backfill：失敗回 1、無步驟符合回 2。

## commit
見最後回覆（3 個，一項一個）。

## PROOF
- 本批測試（completeness／revenue_mops／selfhost_backfill_rc／chip_flow）：47 passed，exit=0
- 真實資料回算：runs.csv 錯誤為空的 run，rows < 之前最大 × 0.9 觸發次數＝0。
  各期家數：2026-10 TWSE 國內 999／KY 92、TPEX 國內 868／KY 30；2026-11 TWSE 國內 123／KY 13、TPEX 國內 99／KY 4。
- KY 寫法：全部是「xxx-KY」或「xxx*-KY」，KY_MARK="-KY"；含 KY 但不含 "-KY" 的列＝0。
- revenue_mops_collect.py --dry-run：exit=0，TWSE 136 家、TPEX 103 家，無 ::error::。
- fetch_inst_flow.py --days 3：exit=0 但兩天都 SSL 失敗（本機憑證「Missing Subject Key Identifier」），沒打到資料；非本次改動造成，未驗到「不應出現缺 N 天」的實況（失敗走 fails 分支，不算缺天）。
- FULL_SUITE：1931 passed, 4 skipped, 1 deselected，exit=0。

## 偏離任務書之處
- 測試加在既有 tests/test_chip_flow.py（它含 fetch_inst_flow 測試）；原 test_parse_bfi82u_非OK或缺列或加總不符_回None 拆成新的 raise 斷言測試。
- 台帳 _quality.csv 只在 CI（GITHUB_ACTIONS=true）寫，由框架決定。
- 未 commit 本報告檔。

## 需要決定的事
- 無。（提醒：本機 TWSE SSL 驗證失敗，若 H1 想本機實測要處理憑證，CI 不受影響。）


---

# 第二批（H4–H5）回報

## 完成項
- H4 `scripts/selfhost_gate.py`：新增常數 WINDOW_DAYS／MID_RATIO／LOST_WARN_MAX、`sec_class`、`continuity_findings`（最新日缺市場、最新日整類缺、視窗內中間缺日與半缺、舊鍵遺失），`main()` 對 DAILY 資料集呼叫（經 `cp.guarded`），block→errs、warn→warns。新測試檔 `tests/test_selfhost_gate_continuity.py`（6 條）。
- H5 `scripts/selfhost_zip_gate.py`：stats 加 `price_files_by_group`；有 published 時做分格縮水（published 沒該欄不判）、inst／margin 檔數縮水 5%、已發佈 cday_rows 分格消失。加 4 條測試進 `tests/test_selfhost_zip_gate.py`。

## PROOF
- 指定四檔 pytest：121 passed、exit=0。
- 真實資料（selfhost-data：raw_prices 5,019,953／inst 4,336,965／margin 4,653,037 列，base＝live 同一份）：`閘門 通過`，exit=0，無任何 ::error::／::warning::，三表最新日 2026-12-04。注意 base＝live 故規則 4（舊鍵遺失）在此實跑為恆 0，等實際 workflow 有新舊版才真正考驗。
- zip 閘門：本機無 zip，已下載 datapack-selfhost 的 merge_manifest.json（complete_day 2026-12-04，zip 欄尚無 price_files_by_group，屬「第一次不判」情形）；未跑真實 zip，跳過。
- 全套測試：見最終回覆。

## 偏離任務書之處
- 測試 `test_zip_group_*`：基底 `_zip` 的錨點 0050.TW 本身算 ETF，故斷言「TW／ETF 本次 1」而非 0（published 10 → 1 仍觸發）；股票數同理 7。
- 未改 workflow（任務書 H4/H5 未列接線）；zip 閘門／selfhost_gate 仍走既有 errs＋exit 1，未用 cp.report。

## 需要決定的事
- 無。（建議觀察：舊鍵遺失在 raw_prices 若遇官方事後更正，可能有 warn 噪音。）
