"""長波段分頁 v2 顯示與推薦回顧新線（框架：Opus 2026-11-29；實作：Sonnet）。

測試名稱與預期值由 Opus 定，Sonnet 實作測試內容、移除 skip；不准改名、不准刪、不准改預期值。
假資料用 `_payload()` 組（照 build_swing_v2.py 的 JSON 格式），不要讀真的 data/derived/swing_v2.json。
"""
from __future__ import annotations

from contextlib import contextmanager

import pandas as pd
import pytest

from app import swing_v2_view as V
from reference import history as H


def _holding(ticker, name="名", entry_date="2026-09-15", sell=None, ret=0.05):
    return {"ticker": ticker, "name": name, "entry_date": entry_date, "entry_px": 100.0, "close": 105.0,
            "ret": ret, "held_days": 40, "amount": 200000, "watch": "距 20 日線 3.0%", "sell_next_open": sell}


def _payload(bear=True, holdings=None, buys=None, sells=None, signals=None):
    """組一份最小 swing_v2.json：_meta（asof 2026-11-27、N=5、filter ma=60 close=92.4 ma=105.19 bear）＋
    strategies 三條（X3 main、X2 ref、L1 ref），X3 的 holdings／next_open／signals 用參數，其餘空。"""
    def strat(key, role, label, note, full):
        return {"key": key, "label": label, "role": role, "scan_note": note,
                "ytd": {"year": 2026, "ret": 0.9932, "ret_0050": 0.437, "mdd": -0.12, "n_trades": 35, "nav": []},
                "prev_year": {"year": 2025, "ret": 0.346, "ret_0050": 0.369, "mdd": -0.1, "n_trades": 30},
                "nav_now": 1993200, "cash": 800000,
                "holdings": (holdings or []) if full else [],
                "next_open": {"buy": (buys or []) if full else [], "sell": (sells or []) if full else []},
                "signals": (signals or []) if full else [], "trades": []}
    return {"_meta": {"asof": "2026-11-27", "built_at": "2026-11-28T08:00:00+08:00", "capital": 1000000, "N": 5,
                      "filter": {"ma": 60, "close_0050": 92.4 if bear else 110.0, "ma_0050": 105.19 if bear else 100.0,
                                 "bear": bear}},
            "strategies": [strat("X3", "main", "三條件 S3＋MA60", "每天收盤掃", True),
                           strat("X2", "ref", "三條件 S2＋MA60", "每天收盤掃", False),
                           strat("L1", "ref", "L1 成長動能＋MA60", "每月 10 日", False)]}


class FakeSt:
    def __init__(self, toggle=False):
        self.out: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self._toggle = toggle

    def _rec(self, kind, *a, **kw):
        txt = " ".join(str(x) for x in a)
        self.calls.append((kind, txt))
        self.out.append(txt)

    def info(self, *a, **kw): self._rec("info", *a)
    def warning(self, *a, **kw): self._rec("warning", *a)
    def success(self, *a, **kw): self._rec("success", *a)
    def caption(self, *a, **kw): self._rec("caption", *a)
    def markdown(self, *a, **kw): self._rec("markdown", *a)
    def subheader(self, *a, **kw): self._rec("subheader", *a)
    def header(self, *a, **kw): self._rec("header", *a)

    def dataframe(self, df, **kw):
        assert isinstance(df, pd.DataFrame)
        assert len(df.columns) <= 6
        self._rec("dataframe", df.to_string())

    def toggle(self, label, **kw):
        self._rec("toggle", label)
        return self._toggle

    @contextmanager
    def expander(self, label, **kw):
        self._rec("expander", label)
        yield

    @property
    def text(self):
        return "\n".join(self.out)


def _sig(*ts):
    return [{"ticker": t, "name": f"n{t}", "taken": False} for t in ts]


# ---- 格式 ----
def test_fmt_pct():
    """0.1234→"+12.3%"；-0.04→"-4.0%"；0→"+0.0%"；None→"—"；float('nan')→"—"。"""
    assert V.fmt_pct(0.1234) == "+12.3%"
    assert V.fmt_pct(-0.04) == "-4.0%"
    assert V.fmt_pct(0) == "+0.0%"
    assert V.fmt_pct(None) == "—"
    assert V.fmt_pct(float("nan")) == "—"


def test_filter_banner_bear():
    """close 92.4、ma 105.19 → bear True，gap≈-0.1216，text 以「濾網中：0050 收盤 92.40，低於 60 日線 105.19（-12.2%）」開頭。"""
    b = V.filter_banner(_payload()["_meta"])
    assert b["bear"] is True
    assert b["gap"] == pytest.approx(-0.1216, abs=1e-4)
    assert b["text"].startswith("濾網中：0050 收盤 92.40，低於 60 日線 105.19（-12.2%）")


def test_filter_banner_pass_and_missing():
    """close 110、ma 100、bear False → text 以「濾網通過：」開頭、含「（+10.0%）」；
    close 100、ma 100、bear False → bear False、text 含「不低於 60 日線」；
    meta 沒有 filter → None；filter 的 close 為 None → None。"""
    b = V.filter_banner(_payload(bear=False)["_meta"])
    assert b["text"].startswith("濾網通過：") and "（+10.0%）" in b["text"]
    meta = {"filter": {"ma": 60, "close_0050": 100.0, "ma_0050": 100.0, "bear": False}}
    b = V.filter_banner(meta)
    assert b["bear"] is False and "不低於 60 日線" in b["text"]
    assert V.filter_banner({"asof": "2026-11-27"}) is None
    assert V.filter_banner({"filter": {"ma": 60, "close_0050": None, "ma_0050": 100.0, "bear": False}}) is None


def test_stale_note():
    """asof 2026-11-27：today 2026-11-30（3 天）→ None；today 2026-12-01（4 天）→ 含「距今 4 天」；meta 沒 asof → None。"""
    meta = {"asof": "2026-11-27"}
    assert V.stale_note(meta, "2026-11-30") is None
    assert "距今 4 天" in V.stale_note(meta, "2026-12-01")
    assert V.stale_note({}, "2026-12-01") is None


# ---- 表格 ----
def test_year_rows_with_and_without_prev():
    """ytd ret 0.9932、ret_0050 0.437、mdd -0.12、n 35，_asof 2026-11-27 → 第一列期間「2026 到 11/27」、策略「+99.3%」、0050「+43.7%」、差「+55.6 點」；
    prev_year 有 → 兩列、第二列期間「2025（全年）」；prev_year None → 一列。"""
    s = dict(_payload()["strategies"][0], _asof="2026-11-27")
    rows = V.year_rows(s)
    assert len(rows) == 2
    r = rows[0]
    assert r["期間"] == "2026 到 11/27" and r["策略"] == "+99.3%" and r["0050"] == "+43.7%" and r["差"] == "+55.6 點"
    assert r["最大回撤"] == "-12.0%" and r["筆數"] == 35
    assert rows[1]["期間"] == "2025（全年）"
    s["prev_year"] = None
    assert len(V.year_rows(s)) == 1


def test_next_open_rows_reason_text():
    """buy 1 檔 amount 200000 → 金額「200,000」；sell reason 'ma20' → 理由「連 3 天收盤跌破 20 日線」；未知原碼 'xyz' → 「xyz」。"""
    s = _payload(buys=[{"ticker": "2385", "name": "群光", "signal_date": "2026-11-27", "amount": 200000}],
                 sells=[{"ticker": "1477", "name": "聚陽", "reason": "ma20"},
                        {"ticker": "2412", "name": "中華電", "reason": "xyz"}])["strategies"][0]
    buy, sell = V.next_open_rows(s)
    assert buy[0]["金額"] == "200,000"
    assert sell[0]["理由"] == "連 3 天收盤跌破 20 日線"
    assert sell[1]["理由"] == "xyz"


def test_would_buy_only_when_bear():
    """bear、持股 1 檔（2412）、sell 0、signals [2412, 2385, 1477] → 空位 4，回傳 [2385, 1477]（跳過持有的 2412）；
    同資料 bear False → []；持股 5 檔、sell 1 → 空位 1，只取 1 檔。"""
    p = _payload(holdings=[_holding("2412")], signals=_sig("2412", "2385", "1477"))
    out = V.would_buy(p["strategies"][0], p["_meta"])
    assert [r["代號"] for r in out] == ["2385", "1477"]
    p2 = _payload(bear=False, holdings=[_holding("2412")], signals=_sig("2412", "2385", "1477"))
    assert V.would_buy(p2["strategies"][0], p2["_meta"]) == []
    hs = [_holding(str(1100 + i)) for i in range(5)]
    p3 = _payload(holdings=hs, sells=[{"ticker": "1100", "name": "x", "reason": "ma20"}],
                  signals=_sig("2385", "1477", "2412"))
    assert len(V.would_buy(p3["strategies"][0], p3["_meta"])) == 1


def test_holdings_rows_sell_flag_and_order():
    """兩檔：A 進場 2026-09-15 無 sell、B 進場 2026-10-01 sell 'ma20' → 順序 [B, A]；B 明天「開盤賣（連 3 天收盤跌破 20 日線）」、A「續抱」；
    欄名正好是 [代號, 名稱, 進場日, 報酬, 出場距離, 明天]。"""
    s = _payload(holdings=[_holding("1111", "A", "2026-09-15"),
                           _holding("2222", "B", "2026-10-01", sell="ma20")])["strategies"][0]
    rows = V.holdings_rows(s)
    assert [r["名稱"] for r in rows] == ["B", "A"]
    assert rows[0]["明天"] == "開盤賣（連 3 天收盤跌破 20 日線）" and rows[1]["明天"] == "續抱"
    assert list(rows[0].keys()) == ["代號", "名稱", "進場日", "報酬", "出場距離", "明天"]
    assert V.holdings_detail(s)[0].startswith("2222 B：進場 100.00 → 現在 105.00，持有 40 天，投入 200,000 元")


def test_trades_rows_format():
    """entry 2026-03-02、exit 2026-04-10、ret 0.0821、pnl 16420、reason 'ma20' → 進出場「03-02→04-10」、報酬「+8.2%」、損益「+16,420」；
    pnl -2000 → 「-2,000」。"""
    t = {"ticker": "2385", "name": "群光", "entry_date": "2026-03-02", "exit_date": "2026-04-10",
         "ret": 0.0821, "pnl": 16420, "reason": "ma20"}
    rows = V.trades_rows({"trades": [t, dict(t, pnl=-2000)]})
    assert rows[0]["進出場"] == "03-02→04-10" and rows[0]["報酬"] == "+8.2%" and rows[0]["損益"] == "+16,420"
    assert rows[0]["理由"] == "連 3 天收盤跌破 20 日線"
    assert rows[1]["損益"] == "-2,000"


def test_reason_text_covers_all_codes():
    """REASON_TEXT 的 key 正好是 {'ma20','stop','ma100','rank','max_hold','delist'}。"""
    assert set(V.REASON_TEXT) == {"ma20", "stop", "ma100", "rank", "max_hold", "delist"}


# ---- render（假 st 物件記錄呼叫）----
def test_render_none_payload_shows_info():
    """payload None → 只呼叫一次 st.info(NO_DATA)，不丟例外。"""
    st = FakeSt()
    V.render(st, None, "2026-11-28")
    assert st.calls == [("info", V.NO_DATA)]


def test_render_bear_empty_buy_message():
    """bear、X3 買空、持股 0、signals [2385] → 輸出含 EMPTY_BUY_BEAR、含 WOULD_BUY_TITLE；
    bear、買空、signals [] → 含 EMPTY_BUY_BEAR、不含 WOULD_BUY_TITLE；
    不 bear、買空、signals [2385] → 含 EMPTY_BUY、不含 WOULD_BUY_TITLE。"""
    st = FakeSt()
    V.render(st, _payload(signals=_sig("2385")), "2026-11-28")
    assert V.EMPTY_BUY_BEAR in st.text and V.WOULD_BUY_TITLE in st.text
    st = FakeSt()
    V.render(st, _payload(signals=[]), "2026-11-28")
    assert V.EMPTY_BUY_BEAR in st.text and V.WOULD_BUY_TITLE not in st.text
    st = FakeSt()
    V.render(st, _payload(bear=False, signals=_sig("2385")), "2026-11-28")
    assert V.EMPTY_BUY in st.text and V.EMPTY_BUY_BEAR not in st.text and V.WOULD_BUY_TITLE not in st.text


def test_render_ref_strategies_behind_toggle():
    """假 st 的 toggle 回 False → 輸出不含「參考策略：」；回 True → 含「參考策略：三條件 S2＋MA60」「參考策略：L1 成長動能＋MA60」與兩條 REF_NOTE 文字。"""
    st = FakeSt(toggle=False)
    V.render(st, _payload(), "2026-11-28")
    assert "參考策略：" not in st.text
    st = FakeSt(toggle=True)
    V.render(st, _payload(), "2026-11-28")
    assert "參考策略：三條件 S2＋MA60" in st.text and "參考策略：L1 成長動能＋MA60" in st.text
    assert V.REF_NOTE["X2"] in st.text and V.REF_NOTE["L1"] in st.text


def test_render_tolerates_missing_keys():
    """三種都不丟例外，且輸出含「—」：
    ① strategies 只有 {"key":"X3","role":"main","label":"三條件 S3＋MA60"}（其餘 key 全缺）、_meta 只有 asof；
    ② ytd、next_open、holdings 為 None；
    ③ holdings 一筆只有 ticker（entry_px、close、ret、amount、held_days 全缺）——holdings_rows 與 holdings_detail 都要跑到。"""
    st = FakeSt(toggle=True)
    V.render(st, {"_meta": {"asof": "2026-11-27"},
                  "strategies": [{"key": "X3", "role": "main", "label": "三條件 S3＋MA60"}]}, "2026-11-28")
    assert "—" in st.text
    p = _payload()
    for s in p["strategies"]:
        s["ytd"] = s["next_open"] = s["holdings"] = None
    st = FakeSt(toggle=True)
    V.render(st, p, "2026-11-28")
    assert "—" in st.text
    p = _payload(holdings=[{"ticker": "2412"}])
    st = FakeSt(toggle=True)
    V.render(st, p, "2026-11-28")
    assert "—" in st.text
    s = p["strategies"][0]
    assert V.holdings_rows(s)[0]["報酬"] == "—"
    assert "進場 — → 現在 —" in V.holdings_detail(s)[0]


# ---- 推薦回顧 long_v2 ----
def test_long_v2_line_rows_and_order():
    """X3：buy [2385]、holdings [2412 無 sell, 1477 sell 'ma20'] → candidates 依序 2385 明天開盤買、1477 明天開盤賣（連 3 天收盤跌破 20 日線）、2412 持有；
    n=3；asof 2026-11-27；status ok；bear True → note 為「濾網中（0050 低於 60 日線），不買新股」。"""
    p = _payload(holdings=[_holding("2412"), _holding("1477", sell="ma20")],
                 buys=[{"ticker": "2385", "name": "群光", "signal_date": "2026-11-27", "amount": 200000}])
    asof, ln = H.long_v2_line(p, "live")
    assert asof == "2026-11-27" and ln["status"] == "ok" and ln["n"] == 3
    assert [(c["t"], c["act"]) for c in ln["candidates"]] == [
        ("2385", "明天開盤買"), ("1477", "明天開盤賣（連 3 天收盤跌破 20 日線）"), ("2412", "持有")]
    assert ln["note"] == "濾網中（0050 低於 60 日線），不買新股"
    assert ln["nav"] == 1993200 and ln["ytd"] == 0.9932


def test_long_v2_line_empty_and_no_main():
    """X3 全空、bear False → n=0、note ""；strategies 沒有 role main → ValueError。"""
    _, ln = H.long_v2_line(_payload(bear=False), "live")
    assert ln["n"] == 0 and ln["note"] == ""
    p = _payload()
    for s in p["strategies"]:
        s["role"] = "ref"
    with pytest.raises(ValueError):
        H.long_v2_line(p, "live")


def test_long_v2_reason_table_in_sync():
    """reference.history._REASON == app.swing_v2_view.REASON_TEXT。"""
    assert H._REASON == V.REASON_TEXT


def test_long_v2_add_and_view(tmp_path):
    """add_line(asof, "long_v2", line, out_dir=tmp_path) 後 load_view("long_v2", 2026-11-27, hist_dir=tmp_path, window=3)
    最後一天 state 'ok'、n=3、c[0]['act']=='明天開盤買'；label＝LINES['long_v2']。"""
    p = _payload(holdings=[_holding("2412"), _holding("1477", sell="ma20")],
                 buys=[{"ticker": "2385", "name": "群光", "signal_date": "2026-11-27", "amount": 200000}])
    asof, ln = H.long_v2_line(p, "live")
    H.add_line(asof, "long_v2", ln, out_dir=tmp_path)
    v = H.load_view("long_v2", pd.Timestamp("2026-11-27"), hist_dir=tmp_path, window=3)
    last = v["days"][-1]
    assert last["state"] == "ok" and last["n"] == 3 and last["c"][0]["act"] == "明天開盤買"
    assert v["label"] == H.LINES["long_v2"]
