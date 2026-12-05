# 【tw-hold】T-019 面額≠10 的市值修正（D:\g\claude\tw-hold）

版本：v1 2026-12-05（Opus）。工作目錄 `D:\g\claude\tw-hold`，直接在主目錄 master 上做（不要開 worktree）。

## 問題（已核實）
`screener/screen.py` 用「股本 ÷ 10」當股數。面額不是 10 元的約 25 檔（2327 面額 2.5、5904 面額 1、6548 面額 0.4、KY 股等）股數全錯：
- `screen_value`（:203）市值錯 → `fcf_yield`、`ev_ebit`、`net_cash_to_mktcap` 錯 → 價值軌便宜度排名錯。
- `screen_deposit`（:114）`fcf_cover` 的股數錯 → 「FCF 不覆蓋股利」門檻錯。
正確市值已存在：`build_factors._universe_financials()` 回傳的 `fin_mktcap`（universe 的 market_cap＝交易所掛牌股數×收盤，Opus 已驗與官方股數一致）。`screen_deposit` 已經有 `market_cap` 參數在用它，`screen_value` 沒有。

## 要讀的檔案（只准讀這些）
- `screener/screen.py` 全檔（約 260 行）
- `build_factors.py` 第 270–345 行
- `tests/test_screen_capital_net.py`（樣板：照它的建測資料方式寫新測試）
- `tests/test_value.py`（只看 screen_value 測資怎麼建，前 80 行）

## 要改（框架已定，不准改其他介面）
1. `screener/screen.py`
   - `screen_value` 新增關鍵字參數 `market_cap: pd.Series | None = None`（放在最後，預設 None，docstring 照 `screen_deposit` 那段寫）。有 prices 時：先算舊值 `close × _cap_basis/10`，若 `market_cap` 不是 None，用 `market_cap.reindex(d.index)` 有值者覆蓋（`.fillna(舊值)` 的寫法，與 `screen_deposit` 一致）；之後 `fcf_yield`、`ev`、`net_cash_to_mktcap` 都用覆蓋後的 `d["market_cap"]`。
   - `screen_deposit` 的 `shares`（:114）改成：`d["market_cap"] / d["close"]`，該值缺（NaN 或 inf）才退 `_cap_basis(d) / 10.0`。
   - `_market_cap` 函式本身不改。
2. `build_factors.py:340` 呼叫 `screen_value` 時加 `market_cap=fin_mktcap if not fin_mktcap.empty else None`（同 :338 寫法）。
3. 新增 `tests/test_screen_par_value.py`，五個測試（名稱照抄，預期值照寫）：
   - `test_value_uses_universe_market_cap`：一檔 capital_net 1000、close 10、ttm_fcf 100，傳 `market_cap=pd.Series({代號: 4000.0})` → `market_cap`==4000、`fcf_yield`==0.025。
   - `test_value_fallback_without_market_cap`：同上不傳 market_cap → `market_cap`==1000、`fcf_yield`==0.1（舊行為不變）。
   - `test_value_fallback_when_ticker_missing`：傳的 Series 沒有該代號 → `market_cap`==1000。
   - `test_deposit_fcf_cover_uses_market_cap_shares`：capital_net 1000、close 10、ttm_fcf 400、last_cash_dividend 1.0、傳 market_cap 4000 → 股數 400、`fcf_cover`==1.0。
   - `test_deposit_fcf_cover_fallback`：同上不傳 market_cap → 股數 100、`fcf_cover`==4.0。

## 不准做
- 不改 `build_factors.py:297–310`（`_top500_by_mktcap` 退化估法）、不改 `research/`、不改其他檔。
- 不跑 `build_factors.py`／`build_lists.py`（會改寫 data/derived），不改 `data/`。
- 不 push。暫存檔只放 `D:\g\claude\tw-hold\collab\tmp_par\`，結束前刪掉。
- 遇到不確定：小事（測資欄名）自行處理並在回報註明；改變上面框架行為的事停下回報。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_screen_par_value.py tests/test_screen_capital_net.py tests/test_value.py tests/test_bug3.py tests/test_checklist.py -q
```
預期：全部 passed（新檔 5 passed），0 failed。

## 完成後
1. 一個 commit：`fix(screen): 價值／定存市值改用掛牌股數，修面額≠10（T-019）`，結尾加 `Co-Authored-By: Claude Sonnet <noreply@anthropic.com>`；commit 前確認 `git config user.email` 是 `300864627+tongxiaooppo-boop@users.noreply.github.com`，不是就停下。只 add 自己改的三個檔。
2. 寫 `collab/from-sonnet-par.md`，欄位：完成項／commit hash／PROOF 輸出最後一行／需要決定的事。不貼程式碼。
