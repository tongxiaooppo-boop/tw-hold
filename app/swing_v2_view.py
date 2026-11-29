"""長波段分頁 v2（框架：Opus 2026-11-29；實作：Sonnet）。

讀 `data/derived/swing_v2.json`（格式見 `build_swing_v2.py` docstring，**一律 .get()**），畫長波段分頁。
取代舊的候選池卡片／出場觀察表／模擬單 UI（舊 build 照跑、閒置）。

## 版面（由上到下，使用者 2026-11-29 定）
1. 標題「長波段」＋一行 caption：資料日 asof、重算時間 built_at、`scan_note`。
2. **濾網狀態**（`filter_banner`）：bear → st.warning，否則 st.success。
3. 資料過期（`stale_note` 回非 None）→ st.warning。
4. 主策略（role='main'，只有一條）：
   a. 小標「主策略：{label}」
   b. 今年 vs 0050（`year_rows` → 表格，兩列：今年到 asof、去年全年；prev_year 為 null 就只有一列）
   c. 明天開盤（`next_open_rows`）：買、賣各一張表；買是空的 → 濾網中寫 `EMPTY_BUY_BEAR`，否則寫 `EMPTY_BUY`；賣是空的寫「明天沒有要賣的」。
   d. 濾網中、沒買（`would_buy` 非空才顯示）：小標 `WOULD_BUY_TITLE`＋表格（代號、名稱）＋caption `WOULD_BUY_NOTE`。
   e. 目前持股（`holdings_rows`）：空 → 「目前空手」。持股數／現金一行：`f"持股 {n} 檔 · 淨值 {nav_now:,} 元 · 現金 {cash:,} 元"`。
   f. 今年已結算交易（`trades_rows`）收在 st.expander（標題含筆數），新到舊。
5. 參考策略（role='ref'）：一個 st.toggle「看參考策略（不穩，只參考）」，打開後每條：小標「參考策略：{label}」＋`REF_NOTE[key]` 一行 st.caption＋同 4b～4f
   （4d 也顯示；展開區不能巢狀，所以 4f 在參考策略裡改用小標「今年已結算交易（N 筆）」＋表格直接列、不包 expander）。
6. 呼叫端（streamlit_app）接著放 `_strategy_backtest_expander("swing")`（內容＝下方 LOGIC／BACKTEST）→ 推薦回顧 → `_disclaimer(DISCLAIMER)`（這個順序）。

payload 是 None 或沒有 strategies → st.info(`NO_DATA`) 後 return（呼叫端照常放回測說明與免責）。
表格一律 `st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")`；手機 390px 不准撐寬（欄數 ≤ 6；名稱太長不處理）。

## 數字格式
- 報酬、回撤：`fmt_pct`（+12.3%／−4.0%，一位小數，負號用 "-"，None → "—"）
- 價格：兩位小數字串；金額：千分位整數字串（"200,000"）
- 價格是**還原價**（含息還原）：持股表 caption 寫一次 `PRICE_NOTE`。

## 缺值契約（JSON 可能是舊版或欄位缺，一律不准丟例外）
- 巢狀容器先正規化：`s.get("ytd") or {}`、`s.get("prev_year")`（None＝沒有）、`s.get("holdings") or []`、`s.get("next_open") or {}`、
  `(s.get("next_open") or {}).get("buy") or []`、`s.get("signals") or []`、`s.get("trades") or []`、`meta.get("filter") or {}`。
- 單一數值缺（None 或不是數字）：報酬用 fmt_pct → "—"；價格、金額、天數、日期一律顯示 "—"（不准當 0）。
  淨值／現金那行：nav_now 或 cash 缺就顯示 "—"，例 "持股 0 檔 · 淨值 — 元 · 現金 — 元"。
- 內部用兩個小工具（自行實作、名稱固定）：`_px(x) -> str`（兩位小數或 "—"）、`_amt(x, sign=False) -> str`（千分位整數或 "—"；sign=True 帶 +/-）。
"""
from __future__ import annotations

import pandas as pd

#: 出場理由原碼 → 白話（原碼見 build_swing_v2.py）
REASON_TEXT = {
    "ma20": "連 3 天收盤跌破 20 日線",
    "stop": "從最高收盤回落 25%",
    "ma100": "收盤跌破 100 日線",
    "rank": "動能掉出前 30%",
    "max_hold": "持有滿 120 天且不再符合進場",
    "delist": "停牌或下市，以最後價格結算",
}

NO_DATA = "長波段新策略的資料還沒產出（每天盤後重算）。"
EMPTY_BUY = "明天沒有要買的（今天沒有新訊號，或 5 檔已滿）。"
EMPTY_BUY_BEAR = "濾網中，明天不買新股——這是正常的，不是故障。"
WOULD_BUY_TITLE = "濾網中、沒買：沒有濾網的話明天會買"
WOULD_BUY_NOTE = "只給你參考今天有哪些股票符合條件，不進模擬單、不算進績效。"
PRICE_NOTE = "價格是含息還原價（除權息後往回調整），會跟看盤軟體的原始價不同。"

#: 參考策略為什麼標不穩（數字來自 app/reports/swing_yearly_reset.md 與 swing_stock_v6.md）
REF_NOTE = {
    "X2": "不穩：2018–24 平均最高，但幾乎全靠 2023 一年（+162%），7 年只贏 0050 3 年；參數稍微改動結果就大變。",
    "L1": "不穩：選股門檻上下調 25% 結果大幅變動；營收用「每月 10 日」當看得到的日子，今天重跑今年時可能用到 10 日之後才公布的營收。",
}

DISCLAIMER = (
    "🟡 **這是規則照跑的模擬單，不是買賣建議。** 每年 1/1 空手 100 萬重新開始，"
    "回測顯示三條策略都沒有穩定贏 0050（見下方回測說明）。真金下單前自己再查一次。"
)

#: 「📖 策略邏輯」展開區（BACKTEST_NOTES["swing"]["logic"]）
LOGIC = (
    "**共同規則**\n"
    "- 母體：上市櫃普通股、上市滿 60 個交易日、每月底取市值前 500 且 20 日平均成交金額 ≥ 3,000 萬，用到下個月。\n"
    "- 成交：收盤後判斷，**隔天開盤**買賣。成本來回約 0.785%（手續費＋證交稅＋滑價）。\n"
    "- 資金：每年 1/1 空手 100 萬重新開始，最多 5 檔，每檔最多 20 萬（不隨淨值放大），沒用到的錢放現金。\n"
    "- 濾網：0050 收盤低於 60 日線 → 隔天不買新股；手上的股票照出場規則走，不會被強迫賣。\n"
    "- 同一天符合的股票比空位多 → 市值大的先買。\n\n"
    "**主策略：三條件 S3＋MA60**（每天收盤掃）\n"
    "- 進場（全部成立）：近 120 日漲幅勝過 0050；20 日線高於 60 日線、且 60 日線比 5 天前高；"
    "收盤站上 20 日線；收盤創 10 日新高；成交量大於前 20 日平均。\n"
    "- 出場：連 3 個交易日收盤低於 20 日線 → 隔天開盤賣。沒有停損、沒有持有天數上限。\n\n"
    "**參考：三條件 S2＋MA60**（每天收盤掃）\n"
    "- 進場：收盤創 20 日新高；成交量 ≥ 前 20 日平均 1.5 倍；ADX(14) > 25 且 +DI > −DI。\n"
    "- 出場：同主策略。\n\n"
    "**參考：L1 成長動能＋MA60**（每月 10 日，遇假日順延）\n"
    "- 進場：近 6 個月漲幅（不算最近 1 個月）排母體前 10%；近 3 個月營收合計比去年同期成長 > 15%；"
    "收盤高於 200 日線、且 200 日線比 20 天前高。\n"
    "- 出場（每天看）：收盤從持有期間最高收盤回落 25%，或跌破 100 日線；"
    "（每月 10 日看）動能掉出前 30%；持有滿 120 天時若不再符合進場就賣，符合就續抱。賣出後 20 個交易日內不再買同一檔。\n"
    "- 已知限制：營收固定當作每月 10 日看得到，實際可能更晚公布。"
)

#: 「📊 回測報告」展開區（BACKTEST_NOTES["swing"]["backtest"]）。數字照抄 app/reports/swing_yearly_reset.md
#: 〈最多 5 檔・每檔上限 100 萬/N〉；報告重產時要一起改。
BACKTEST = (
    "**每年歸零回測**（每年 1/1 空手 100 萬、最多 5 檔、每檔上限 20 萬；資料到 2026-11-27）。"
    "0050 含息只當參考。粗體＝那一年贏 0050。\n\n"
    "| 年 | 0050 | **S3＋MA60（主）** | S2＋MA60 | L1＋MA60 |\n"
    "| :-- | --: | --: | --: | --: |\n"
    "| 2018 | -4.9% | **-3.9%** | -8.4% | -29.2% |\n"
    "| 2019 | +33.5% | +30.5% | +32.0% | +0.3% |\n"
    "| 2020 | +31.1% | +22.4% | **+43.6%** | -1.5% |\n"
    "| 2021 | +21.9% | **+24.0%** | **+36.6%** | **+73.9%** |\n"
    "| 2022 | -21.4% | **-12.5%** | -25.8% | **+11.6%** |\n"
    "| 2023 | +27.5% | **+67.1%** | **+162.3%** | **+59.5%** |\n"
    "| 2024 | +48.6% | +8.9% | -7.2% | +44.3% |\n"
    "| 2018–24 算術平均 | +19.5% | +19.5% | +33.3% | +22.7% |\n"
    "| 2018–24 複利年化 | +17.1% | +17.1% | +23.1% | +17.7% |\n"
    "| 贏 0050 年數 | — | 4 / 7 | 3 / 7 | 3 / 7 |\n"
    "| 最差一年 | -21.4% | -12.5% | -25.8% | -29.2% |\n"
    "| 2025（驗證） | +36.9% | +34.6% | +41.0% | +53.4% |\n"
    "| 2026 到 11/27（驗證） | +43.7% | +99.3% | +45.1% | -13.4% |\n\n"
    "**怎麼讀**：沒有一條穩定贏 0050。主策略 S3＋MA60 長期跟 0050 打平，但最差一年只有 -12.5%，是最不傷的；"
    "S2 平均最高卻幾乎全靠 2023 一年；L1 2018 虧 -29%。S3、S2 最好的一年都是 2023，L1 是 2021；"
    "拿掉各自最好的一年，三條的 2018–24 算術平均都輸 0050（同樣拿掉那一年）。\n\n"
    "**濾網是看過結果才加的**（試過 MA60／MA200，MA60 最好），所以上面的數字偏樂觀。"
    "每天頁面上的「今年」是用同一套程式從今年 1/1 重跑到今天，跟回測同口徑。\n\n"
    "完整報告在「回測報告」分頁〈個股波段：每年歸零比較〉與〈個股波段回測 v6〉。"
)


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x


def fmt_pct(x: float | None) -> str:
    """0.1234 → "+12.3%"；-0.04 → "-4.0%"；0 → "+0.0%"；None／NaN → "—"。"""
    if not _num(x):
        return "—"
    return f"{x * 100:+.1f}%"


def _px(x) -> str:
    return f"{x:.2f}" if _num(x) else "—"


def _amt(x, sign: bool = False) -> str:
    if not _num(x):
        return "—"
    return f"{round(x):+,}" if sign else f"{round(x):,}"


def _txt(x) -> str:
    return "—" if x is None or x == "" else str(x)


def _reason(code) -> str:
    return "—" if code is None else REASON_TEXT.get(code, str(code))


def filter_banner(meta: dict) -> dict | None:
    """meta＝payload["_meta"]。沒有 filter 或 close／ma 缺 → None。
    回傳 {"bear": bool, "close": float, "ma": float, "gap": close/ma−1, "text": str}。"""
    f = (meta or {}).get("filter") or {}
    close, ma = f.get("close_0050"), f.get("ma_0050")
    if not _num(close) or not _num(ma) or ma == 0:
        return None
    bear = f.get("bear")
    if not isinstance(bear, bool):
        bear = close < ma
    gap = close / ma - 1
    n = int(f["ma"]) if _num(f.get("ma")) else 60
    if bear:
        text = f"濾網中：0050 收盤 {close:.2f}，低於 {n} 日線 {ma:.2f}（{fmt_pct(gap)}）。明天不買新股，持股照規則出場。"
    else:
        text = f"濾網通過：0050 收盤 {close:.2f}，不低於 {n} 日線 {ma:.2f}（{fmt_pct(gap)}）。明天照訊號買。"
    return {"bear": bear, "close": close, "ma": ma, "gap": gap, "text": text}


def stale_note(meta: dict, today: str) -> str | None:
    """today＝台北日期 'YYYY-MM-DD'。lag ≥ 4 日曆天 → 警語；否則 None。asof 缺 → None。"""
    from datetime import date
    asof = (meta or {}).get("asof")
    try:
        lag = (date.fromisoformat(str(today)[:10]) - date.fromisoformat(str(asof)[:10])).days
    except (TypeError, ValueError):
        return None
    if lag >= 4:
        return f"⚠️ 資料停在 {asof}，距今 {lag} 天——今天的重算可能沒跑成功，別把這份當最新的看。"
    return None


def _diff(ret, r50) -> str:
    return f"{(ret - r50) * 100:+.1f} 點" if _num(ret) and _num(r50) else "—"


#: 今年 vs 0050 表下方註腳（0050 口徑與 ETF 頁「年初買一萬」相同）
YEAR_NOTE = "0050＝含息、當年第一個交易日開盤買進（同 ETF 頁）；策略也是 1/1 空手、開盤才開始買。"


def year_rows(s: dict) -> list[dict]:
    """欄：期間、策略、0050、差、最大回撤、筆數。"""
    rows = []
    ytd = s.get("ytd") or {}
    asof = s.get("_asof")
    ys = _txt(ytd.get("year"))
    if asof and len(str(asof)) >= 10:
        per = f"{ys} 到 {str(asof)[5:7]}/{str(asof)[8:10]}"
    else:
        per = ys
    prev = s.get("prev_year")
    items = [(per, ytd)]
    if prev:
        items.append((f"{_txt(prev.get('year'))}（全年）", prev))
    for per, d in items:
        n = d.get("n_trades")
        rows.append({"期間": per, "策略": fmt_pct(d.get("ret")), "0050": fmt_pct(d.get("ret_0050")),
                     "差": _diff(d.get("ret"), d.get("ret_0050")), "最大回撤": fmt_pct(d.get("mdd")),
                     "筆數": n if isinstance(n, int) else "—"})
    return rows


def next_open_rows(s: dict) -> tuple[list[dict], list[dict]]:
    """(買, 賣)。"""
    no = s.get("next_open") or {}
    buy = [{"代號": _txt(b.get("ticker")), "名稱": _txt(b.get("name")), "訊號日": _txt(b.get("signal_date")),
            "金額": _amt(b.get("amount"))} for b in (no.get("buy") or [])]
    sell = [{"代號": _txt(b.get("ticker")), "名稱": _txt(b.get("name")), "理由": _reason(b.get("reason"))}
            for b in (no.get("sell") or [])]
    return buy, sell


def would_buy(s: dict, meta: dict) -> list[dict]:
    """濾網中才有內容，否則 []。"""
    if (((meta or {}).get("filter") or {}).get("bear")) is not True:
        return []
    n = (meta or {}).get("N")
    n = n if isinstance(n, int) and n > 0 else 5
    hold = s.get("holdings") or []
    sells = (s.get("next_open") or {}).get("sell") or []
    slots = n - len(hold) + len(sells)
    if slots <= 0:
        return []
    held = {h.get("ticker") for h in hold}
    out = []
    for g in s.get("signals") or []:
        if g.get("ticker") in held:
            continue
        out.append({"代號": _txt(g.get("ticker")), "名稱": _txt(g.get("name"))})
        if len(out) >= slots:
            break
    return out


def _sorted_holdings(s: dict) -> list[dict]:
    return sorted(s.get("holdings") or [], key=lambda h: str(h.get("entry_date") or ""), reverse=True)


def holdings_rows(s: dict) -> list[dict]:
    """欄：代號、名稱、進場日、報酬、出場距離、明天。依進場日新到舊。"""
    rows = []
    for h in _sorted_holdings(s):
        sell = h.get("sell_next_open")
        rows.append({"代號": _txt(h.get("ticker")), "名稱": _txt(h.get("name")), "進場日": _txt(h.get("entry_date")),
                     "報酬": fmt_pct(h.get("ret")), "出場距離": _txt(h.get("watch")),
                     "明天": f"開盤賣（{_reason(sell)}）" if sell else "續抱"})
    return rows


def holdings_detail(s: dict) -> list[str]:
    """每檔一行 caption，順序同 holdings_rows。"""
    out = []
    for h in _sorted_holdings(s):
        days = h.get("held_days")
        days = str(days) if _num(days) else "—"
        out.append(f"{_txt(h.get('ticker'))} {_txt(h.get('name'))}：進場 {_px(h.get('entry_px'))} → 現在 {_px(h.get('close'))}，"
                   f"持有 {days} 天，投入 {_amt(h.get('amount'))} 元")
    return out


def trades_rows(s: dict) -> list[dict]:
    """欄：代號、名稱、進出場、報酬、損益、理由。順序照 JSON。"""
    rows = []
    for t in s.get("trades") or []:
        e, x = t.get("entry_date"), t.get("exit_date")
        span = f"{str(e)[5:]}→{str(x)[5:]}" if e and x else "—"
        rows.append({"代號": _txt(t.get("ticker")), "名稱": _txt(t.get("name")), "進出場": span,
                     "報酬": fmt_pct(t.get("ret")), "損益": _amt(t.get("pnl"), sign=True),
                     "理由": _reason(t.get("reason"))})
    return rows


def _table(st, rows: list[dict]) -> None:
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def _block(st, s: dict, meta: dict, asof, ref: bool) -> None:
    s = dict(s, _asof=asof)
    label = s.get("label") or s.get("key") or "—"
    st.markdown(f"#### {'參考策略' if ref else '主策略'}：{label}")
    if ref and s.get("key") in REF_NOTE:
        st.caption(REF_NOTE[s["key"]])
    _table(st, year_rows(s))
    st.caption(YEAR_NOTE)
    bear = ((meta.get("filter") or {}).get("bear")) is True
    buy, sell = next_open_rows(s)
    st.markdown("**明天開盤要買**")
    if buy:
        _table(st, buy)
    else:
        st.caption(EMPTY_BUY_BEAR if bear else EMPTY_BUY)
    st.markdown("**明天開盤要賣**")
    if sell:
        _table(st, sell)
    else:
        st.caption("明天沒有要賣的")
    wb = would_buy(s, meta)
    if wb:
        st.markdown(f"**{WOULD_BUY_TITLE}**")
        _table(st, wb)
        st.caption(WOULD_BUY_NOTE)
    st.markdown("**目前持股**")
    hr = holdings_rows(s)
    if hr:
        _table(st, hr)
        for line in holdings_detail(s):
            st.caption(line)
        st.caption(PRICE_NOTE)
    else:
        st.caption("目前空手")
    st.caption(f"持股 {len(s.get('holdings') or [])} 檔 · 淨值 {_amt(s.get('nav_now'))} 元 · 現金 {_amt(s.get('cash'))} 元")
    tr = trades_rows(s)
    if ref:
        st.markdown(f"**今年已結算交易（{len(tr)} 筆）**")
        if tr:
            _table(st, tr)
    else:
        with st.expander(f"今年已結算交易（{len(tr)} 筆）"):
            if tr:
                _table(st, tr)
            else:
                st.caption("今年還沒有結算的交易")


def render(st, payload: dict | None, today: str) -> None:
    """畫第 1～5 段（見檔頭）。"""
    strategies = (payload or {}).get("strategies") or []
    if not strategies:
        st.info(NO_DATA)
        return
    meta = payload.get("_meta") or {}
    asof = meta.get("asof")
    main = [s for s in strategies if s.get("role") == "main"]
    refs = [s for s in strategies if s.get("role") == "ref"]
    st.header("長波段")
    note = (main[0].get("scan_note") if main else None) or "—"
    st.caption(f"資料日 {_txt(asof)} · 重算時間 {_txt(meta.get('built_at'))} · {note}")
    fb = filter_banner(meta)
    if fb:
        (st.warning if fb["bear"] else st.success)(fb["text"])
    sn = stale_note(meta, today)
    if sn:
        st.warning(sn)
    for s in main[:1]:
        _block(st, s, meta, asof, False)
    if refs and st.toggle("看參考策略（不穩，只參考）", key="swing_v2_ref"):
        for s in refs:
            _block(st, s, meta, asof, True)
