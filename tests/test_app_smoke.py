"""版型 B + 深色主題改版後的煙霧測試——app 從真的 data/derived/*.json 渲染不炸。

個股查詢分頁不輸入代號就 return，不會打 bundle 網路。
"""

from __future__ import annotations

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

REPO_APP = "app/streamlit_app.py"
_REV_ON = "REVENUE_PAGE_ON = True" in (Path(__file__).resolve().parents[1] / REPO_APP).read_text(encoding="utf-8")


def _run():
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.run()
    return at


def test_app_不丟例外():
    at = _run()
    assert not at.exception


def test_三清單分頁都有標題():
    # 改成 session_state 導覽後只渲染選中分頁——逐頁切過去確認標題都在。
    # 預設分頁是「總經導航」（NAV[0]），三清單要切過去才看得到。
    at = _run()
    for label, want in [("價值", "價值清單"), ("定存", "定存清單"), ("長波段", "長波段")]:
        at.radio(key="_nav").set_value(label).run()
        assert want in " ".join(h.value for h in at.header)


def test_多軌體檢分頁_不輸入代號不炸():
    at = _run()
    at.radio(key="_nav").set_value("多軌體檢").run()
    assert not at.exception
    assert "多軌體檢" in " ".join(h.value for h in at.subheader)


def test_主動式ETF分頁_渲染不炸():
    at = _run()
    at.radio(key="_nav").set_value("主動式 ETF").run()
    assert not at.exception
    assert "主動式 ETF 每日動向" in " ".join(h.value for h in at.header)
    # 基金代號都要出現（有訊號或「等隔天」都算）。00406A 是 2026-10-20 才加的：
    # _index.json 還沒有它（第一次快照前）時不要求，有了就一定要渲染。
    blob = " ".join(m.value for m in at.markdown)
    for code in ("00981A", "00403A", "00991A", "00982A", "00992A"):
        assert code in blob
    import json
    idx = Path(REPO_APP).resolve().parent.parent / "data" / "pcf" / "_index.json"
    if idx.exists() and "00406A" in json.loads(idx.read_text(encoding="utf-8")).get("funds", {}):
        assert "00406A" in blob


def test_多軌體檢_帶代號_四個分頁都渲染不炸():
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_nav"] = "多軌體檢"
    at.session_state["_stock_code"] = "2330"
    at.run()
    assert not at.exception
    # 至少要渲染出一張檢核清單（thc-cl HTML）或明確的 info，不能整頁掛
    assert any("thc-cl-row" in m.value for m in at.markdown) or \
        any("因子表" in i.value or "資料" in i.value for i in at.info)


def test_兩頁共用代號且可頁內切換():
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.session_state["_stock_code"] = "2330"
    at.session_state["_nav"] = "個股查詢"
    at.run()
    assert not at.exception
    # 頁尾「切到另一頁」是真的 st.button，按下去＝表頭 radio 切分頁、代號不變
    at.button(key="_ft_goto").click().run()
    assert at.session_state["_nav"] == "多軌體檢"
    assert at.session_state["_stock_code"] == "2330"
    assert "多軌體檢" in " ".join(h.value for h in at.subheader)


def test_切頁保留代號():
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.session_state["_nav"] = "個股查詢"
    at.session_state["_stock_code"] = "2454"
    at.run()
    assert at.session_state["_code_mirror"] == "2454"         # 非 widget 鏡像有寫入
    # 模擬 Streamlit 切頁把 widget key 清掉，只剩鏡像
    at.session_state["_stock_code"] = ""
    at.query_params["goto"] = "多軌體檢"
    at.run()
    assert at.session_state["_stock_code"] == "2454"          # 從鏡像補回


def test_代號連結指向個股查詢():
    at = _run()
    at.radio(key="_nav").set_value("價值").run()          # 預設分頁「總經導航」沒有代號卡片
    md = " ".join(m.value for m in at.markdown)
    assert 'href="?code=' in md and 'target="_self"' in md


def test_query_param_code_切到個股查詢():
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.query_params["code"] = "2330"
    at.run()
    assert not at.exception
    assert at.session_state["_nav"] == "個股查詢"
    assert at.session_state["_stock_code"] == "2330"
    assert "code" not in at.query_params  # 用完就清，不然被鎖在該分頁


def test_卡片HTML有進到頁面():
    at = _run()
    md = " ".join(m.value for m in at.markdown)
    # 版型 B 的 class 應該出現在 st.markdown 注入的 HTML 裡
    assert "thc-card" in md and "thc-hero" in md


def test_族群動向資金排序_舊schema缺欄位不炸():
    # 2026-09-15 Streamlit Cloud 上線當天真的炸過：industry_rotation.json 還沒
    # 被新版 build_lists.py 重新產出前，rows 完全沒有 net_1m/net_1w 這兩個 key
    # （不是 None，是 KeyError），直接 r["net_1m"] 會把整頁炸掉。
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    old_schema_rows = [
        {"industry": "A", "n": 5, "ret_1w": 0.01, "ret_1m": 0.05, "headwind": False},
        {"industry": "B", "n": 4, "ret_1w": -0.02, "ret_1m": -0.03, "headwind": False},
    ]
    ranked = app._industry_rank_by_money(old_schema_rows)
    assert {r["industry"] for r in ranked} == {"A", "B"}

    mixed_rows = old_schema_rows + [
        {"industry": "C", "n": 6, "ret_1w": 0.0, "ret_1m": 0.0, "headwind": False,
         "net_1w": 10.0, "net_1m": 50.0},
    ]
    ranked = app._industry_rank_by_money(mixed_rows)
    assert ranked[0]["industry"] == "C"  # 有資金資料的排前面


def test_card_b_html_單張():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    row = {"ticker": "9911", "name": "櫻花", "close": 81.7, "verdict": "推薦",
           "safety_score": 0.585, "cur_yield": 0.0554, "yield_floor": 0.05,
           "est_buy_price": 85.41, "div_years": 12.0, "ret3y_incl": 0.15,
           "fill_rate": None, "buy_note": "支撐位（82.8）已在買點之上 → 等回檔",
           "industry": "其他", "buy_low": None, "buy_high": None}
    out = app._card_b_html(row, "deposit")
    assert "9911" in out and "櫻花" in out and "5.5%" in out
    assert "thc-good" in out and "定存買價" in out


def test_短線分頁_切過去不炸():
    # 來源網路可達與否都要「不丟例外」：拉不到 → st.error，拉得到 → 卡片。
    at = AppTest.from_file(REPO_APP, default_timeout=40)
    at.session_state["_nav"] = "短線"
    at.run()
    assert not at.exception
    assert "短線清單（tw-swing）" in " ".join(h.value for h in at.header)
    txt = " ".join([m.value for m in at.markdown]
                   + [e.value for e in at.error] + [i.value for i in at.info])
    assert ("thc-card" in txt) or ("拉不到" in txt) or ("無訊號" in txt)


def test_short_b_html_單張():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    c = {"ticker": "6672.TW", "name": "騰輝電子-KY", "pool_label": "一號池 · 核心",
         "signal": "領先股回檔進場", "signal_date": "2026-09-07", "entry": 299.5,
         "stop": 250.29, "risk_pct": 0.164, "position_pct": 0.03, "rs_rank": 0.966,
         "vol_ratio": 3.07, "note": "回測 MA50 帶量彈"}
    out = app._short_b_html(c)
    assert "6672.TW" in out and "?code=6672" in out       # 連結去掉 .TW 後綴
    assert "騰輝電子-KY" in out and "領先股回檔進場" in out
    assert "thc-card" in out


def test_active_chip_與_evidence():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    buy = {"kind": "consensus_buy", "net_shares": 1803000, "issuer_count": 2,
           "consensus": 3, "consensus_strong": True}
    assert "認養" in app._active_chip(buy) and "×3" in app._active_chip(buy)
    sup, opp = app._active_evidence(buy)
    assert "淨買超" in sup and "+1,803 張" in sup and opp == ""
    sell = {"kind": "sell", "net_shares": -500000, "issuer_count": 1, "consensus": 0}
    s2, o2 = app._active_evidence(sell)
    assert s2 == "" and "淨賣超" in o2 and "500 張" in o2
    assert app._active_chip(None) == "" and app._active_chip({"kind": "neutral"}) == ""


def test_active_flags_過期回空():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    # _active_flags 讀 data/derived/active_etf_flags.json；schema 壞 → {}
    d = app._load("active_etf_flags.json")
    assert d is not None                       # rebuild 產物在 repo 裡
    # 不論其新舊，函式不能炸、回傳 dict
    assert isinstance(app._active_flags(), dict)


def test_verdict_cat_定存內嵌數字歸類():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    assert app._verdict_cat("觀望（現價殖利率 4.4% < 門檻 5.0%）") == "觀望"
    assert app._verdict_cat("推薦") == "推薦"
    assert app._verdict_cat("資料不足（EPS 基準存疑）") == "資料不足"


def test_旗標文案跟著實際跨幾個交易日走():
    """2026-09-11 迴歸：某檔基金漏抓一天時它的差分跨 2 個交易日，文案不能寫死
    「近一日」（旗標的 span_days 由 build_active_etf_flags 算）。"""
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    one = {"kind": "buy", "net_shares": 30000, "issuer_count": 1, "consensus": 0,
           "span_days": 1}
    two = {**one, "span_days": 2}
    assert "近一日淨買超" in app._active_evidence(one)[0]
    assert "近 2 個交易日淨買超" in app._active_evidence(two)[0]
    # 舊格式（沒有 span_days）→ 退回「近一日」，不炸
    assert "近一日" in app._active_evidence({k: v for k, v in one.items()
                                            if k != "span_days"})[0]


def test_複製給AI_比率換算成百分比且不吐python_repr():
    """這份是要貼給別的 AI 讀的：0.27 必須寫成 +27%（不然 AI 分不出 27% / 0.27%），
    條件表 / 支持反對要展開成條列，不能是 Python repr（2026-09-11 修）。"""
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    rows = [{"ticker": "1560", "name": "中砂", "c_eps_yoy": True,
             "revenue_yoy": 0.2656, "dist_50ma": 0.0575, "close": 733.0,
             "conditions": [{"項": "ROE > 15%", "狀態": "成立"}],
             "support": ["季 EPS YoY +92%"], "oppose": []}]
    out = app._copy_for_ai("長波段候選池", {"trading_date": "2026-09-10"}, rows)
    assert "最新月營收年增: 26.6%" in out and "距 50MA: 5.8%" in out
    assert "{'" not in out and "[{" not in out        # 沒有 Python repr
    assert "      - 項 ROE > 15%　狀態 成立" in out
    assert "c_eps_yoy" not in out                     # 跟條件表重複 → 不印
    assert out.splitlines()[3] == "- 1560 中砂"        # 沒 verdict 就不留空的「｜」


def test_複製給AI_有verdict時保留():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    out = app._copy_for_ai("價值清單", {"trading_date": "2026-09-10"},
                           [{"ticker": "2330", "name": "台積電", "verdict": "觀望（無安全邊際）",
                             "roe": 0.3}])
    assert "- 2330 台積電｜觀望（無安全邊際）" in out and "ROE: 30.0%" in out



def test_短線分頁_第四個名單_有json才出現():
    # data/derived/short_scan.json 由 CI 產出；本機沒有就整區不出現（舊部署照舊）。
    import json
    from pathlib import Path
    has = Path("data/derived/short_scan.json").exists()
    at = AppTest.from_file(REPO_APP, default_timeout=40)
    at.session_state["_nav"] = "短線"
    at.run()
    assert not at.exception
    subs = " ".join(h.value for h in at.subheader)
    assert ("條件掃描" in subs) == has
    if has:
        n = len(json.loads(Path("data/derived/short_scan.json").read_text(encoding="utf-8"))["stocks"])
        assert f"（tw-hold 自己掃，{n} 檔）" in subs
        assert "不同來源、不同判準" in " ".join(w.value for w in at.warning)


def test_short_scan_card_單張():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as sa
    html = sa._short_scan_card({"ticker": "1301", "name": "台塑", "close": 50.5, "good": ["a", "b"],
                                "pending": ["x"], "risk": ["短線過熱"],
                                "checks": [{"項目": "融資餘額 10 日未增加", "現值": "100 張 · 10 日 -5.0%"}]})
    assert "1301" in html and "2 項成立" in html and "融資券：100 張" in html and "短線過熱" in html
    assert "verdict" not in html


def test_總經導航_外資空單與三大法人卡出現_TXO已移除():
    # 本機 data/reference/*.parquet 在才驗內容；沒有就只驗不炸、且不再有 TXO 量比卡。
    from pathlib import Path
    at = _run()
    assert not at.exception
    blob = " ".join(m.value for m in at.markdown)
    assert "未平倉比" not in blob and "Put/Call" not in blob
    if Path("data/reference/foreign_futures.parquet").exists():
        assert "外資淨空單" in blob
    if Path("data/reference/inst_flow.parquet").exists():
        assert "三大法人買賣超" in blob


@pytest.mark.skipif(not _REV_ON, reason="月營收入口暫時關閉（2026-11-02）")
def test_月營收分頁_四個檢視都不炸():
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_nav"] = "月營收"
    at.run()
    assert not at.exception
    p = Path(REPO_APP).resolve().parent.parent / "data" / "derived" / "revenue_watch.json"
    if not p.exists():
        assert "還沒有月營收資料" in " ".join(i.value for i in at.info)
        return
    for view in ["公布清單", "營收成長", "估值價差", "持有提示"]:
        at.session_state["_rev_view"] = view
        at.run()
        assert not at.exception, view


@pytest.mark.skipif(not _REV_ON, reason="月營收入口暫時關閉（2026-11-02）")
def test_月營收分頁_循環股開關與條件都不炸():
    p = Path(REPO_APP).resolve().parent.parent / "data" / "derived" / "revenue_watch.json"
    if not p.exists():
        pytest.skip("沒有 revenue_watch.json")
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_nav"] = "月營收"
    at.session_state["_rev_view"] = "估值價差"
    at.session_state["_rev_cyc"] = True
    at.session_state["_rev_basis"] = "成長價"
    at.run()
    assert not at.exception
    at.session_state["_rev_view"] = "營收成長"
    for cond in ["全部", "連續年增 ≥3 個月", "創歷史新高"]:
        at.session_state["_rev_cond"] = cond
        at.run()
        assert not at.exception, cond


@pytest.mark.skipif(not _REV_ON, reason="月營收入口暫時關閉（2026-11-02）")
def test_月營收持有提示_代號篩選與開關不炸():
    p = Path(REPO_APP).resolve().parent.parent / "data" / "derived" / "revenue_watch.json"
    if not p.exists():
        pytest.skip("沒有 revenue_watch.json")
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_nav"] = "月營收"
    at.session_state["_rev_view"] = "持有提示"
    at.session_state["_rev_hold_cyc"] = True
    at.run()
    assert not at.exception
    at.session_state["_rev_hold_codes"] = "2330, 2454 9999"
    at.run()
    assert not at.exception


@pytest.mark.skipif(not _REV_ON, reason="月營收入口暫時關閉（2026-11-02）")
def test_月營收代號連到個股查詢():
    p = Path(REPO_APP).resolve().parent.parent / "data" / "derived" / "revenue_watch.json"
    if not p.exists():
        pytest.skip("沒有 revenue_watch.json")
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_nav"] = "月營收"
    at.session_state["_rev_view"] = "估值價差"
    at.run()
    assert not at.exception
    html = "".join(m.value for m in at.markdown)
    assert 'href="?code=' in html and "&lt;a" not in html


def test_估值排行獨立分頁():
    """2026-11-20：合理價以下排行從價值頁拆出，夾在定存與個股查詢之間。"""
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    vis = list(app.NAV)
    i = vis.index("估值排行")
    assert vis[i - 1] == "定存" and vis[i + 1] in ("月營收", "個股查詢")
    at = _run()
    at.radio(key="_nav").set_value("估值排行").run()
    assert not at.exception
    assert any("合理價以下排行" in h.value for h in at.header)
    at.radio(key="_nav").set_value("價值").run()
    assert not any("合理價以下排行" in h.value for h in at.header)


def test_value_rank_section_舊JSON無新欄():
    """value_rank.json 沒有 rev_progress、列沒有 rev_* 欄 → 估值排行頁不炸。"""
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    old = {"asof": "2026-11-19", "below_fair_n": 1, "groups": {"一般": [
        {"ticker": "2330", "name": "台積電", "price": 100.0, "cheap": 80.0, "fair": 120.0,
         "gap": -0.16, "rev3m_yoy": 0.1, "rev_month": "2026-10", "rev_flag": "", "lag": ""}]}}
    app._value_rank_section(old)


def test_growth_rank_section_無growth鍵():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    app._growth_rank_section({"asof": "2026-11-19"})
    app._growth_rank_section(None)


def test_growth_rank_section_有資料():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    app._growth_rank_section({"growth": {"month": "2026-10", "published": 1, "total": 1,
        "provisional": True, "excluded_construction": 0, "rows": [
            {"ticker": "2330", "name": "台積電", "rev_m_yoy": 0.3, "rev_mom": -0.05, "mom_warn": True}]}})


def test_回測報告分頁():
    """2026-11-28：回測報告分頁——研究報告兩份在上、各分頁回測在下，原分頁不變。"""
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    from app import report_view
    assert app.NAV[-2:] == ["回測報告", "功能說明"]
    for _, fname, _ in report_view.REPORTS:
        assert (report_view.REPORT_DIR / fname).exists(), fname
    labels = [l for l, _ in report_view.app_backtests(app.BACKTEST_NOTES)]
    assert labels and set(labels) <= {"短線", "長波段", "價值", "定存"}
    at = _run()
    at.radio(key="_nav").set_value("回測報告").run()
    assert not at.exception
    # 2026-11-29：研究報告外層改開關（裡面的細節節要用展開區，展開區不能巢狀）
    toggles = [t.label for t in at.toggle if t.label.startswith("看全文：")]
    assert toggles[0].endswith("找策略（每段大跌一份預算）") and "帳戶回測" in toggles[1]
    assert len(toggles) == len(report_view.REPORTS)
    assert len(at.expander) == len(labels)   # 關著時只有各分頁回測的展開區
    # ETF 三份：重點在上、標記後每節收合；打開報告③不炸、細節節變展開區
    for _, fname, _ in report_view.REPORTS[:3]:
        top, secs = report_view.fold_report(report_view.read_report(fname))
        assert "#### 重點" in top and secs and all(h for h, _ in secs), fname
        assert "依行情怎麼選" in top
    at.toggle(key="rp_open_etf_addon_3_weights").set_value(True).run()
    assert not at.exception
    heads = [e.label for e in at.expander]
    assert "真實歷史分段" in heads and "完整結論" in heads
    # 2026-11-28 下午：每份研究報告都有重點卡，卡片 HTML 有進頁面
    assert {f for _, f, _ in report_view.REPORTS} <= set(report_view.CARDS)
    html = " ".join(m.value for m in at.markdown)
    assert "rp-verdict" in html and html.count("rp-card") == len(report_view.REPORTS)
    # 2026-11-28 晚：個股波段 v6——md 裡兩個圖表標記都有資料、切段後兩張圖
    parts = report_view.split_report(report_view.read_report("swing_stock_v6.md"))
    keys = [v for k, v in parts if k == "chart"]
    assert keys == ["nav", "oos"] and set(keys) <= set(report_view.read_charts("swing_stock_v6.md"))
    assert "chart:" not in html


def test_buffett_block_沒檔不炸(monkeypatch):
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    monkeypatch.setattr(app, "_load", lambda name: None)
    app._buffett_block("2330")


def test_buffett_block_缺欄不炸(monkeypatch):
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    data = {"stocks": {"2330": {"rows": [{"組": "賺錢能力", "項目": "ROE", "門檻": None, "現值": None, "ok": None},
                                         {"項目": "x", "ok": True}, {"ok": False}], "fin": True}}}
    monkeypatch.setattr(app, "_load", lambda name: data)
    app._buffett_block("2330")
    app._buffett_block("9999")


def test_buffett_rank_section_空資料不炸():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    app._buffett_rank_section(None)
    app._buffett_rank_section({"rows": []})


def test_buffett_rank_section_缺欄不炸():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    app._buffett_rank_section({"rows": [{"ticker": "2330", "name": "台積電", "price": None, "fair": None},
                                        {"ticker": "2395"}]})


def test_代號連結帶來源分頁():
    from urllib.parse import quote
    at = _run()
    at.radio(key="_nav").set_value("價值").run()
    md = " ".join(m.value for m in at.markdown)
    assert 'href="?code=' in md and "from=" + quote("價值") in md


def test_個股頁回上一頁按鈕():
    at = _run()
    at.session_state["_nav"] = "個股查詢"
    at.session_state["_stock_from"] = "估值排行"
    at.session_state["_stock_code"] = "2330"
    at.run()
    btn = [b for b in at.button if b.key == "_stock_back"]
    assert btn and btn[0].label == "← 回估值排行"
    at.button(key="_stock_back").click().run()
    assert at.session_state["_nav"] == "估值排行"
    assert "_stock_from" not in at.session_state


def test_個股頁沒有來源就沒有返回按鈕():
    at = _run()
    at.session_state["_nav"] = "個股查詢"
    at.session_state["_stock_code"] = "2330"
    at.run()
    assert not [b for b in at.button if b.key == "_stock_back"]


def test_代號連結沒有分頁資訊時不帶來源():
    import sys
    sys.path.insert(0, "app")
    import streamlit_app as app
    assert app._code_href("2330") == "?code=2330"


@pytest.mark.parametrize("frm", ["估值排行", "主動式 ETF"])
def test_連結帶來源進站後能返回(frm):
    """整條路：?code=&from= 進站 → 個股頁有返回鈕、兩個參數清掉 → 按返回回到來源分頁，再 rerun 不被導回個股頁。"""
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.query_params["code"] = "2330"
    at.query_params["from"] = frm
    at.run()
    assert not at.exception
    assert at.session_state["_nav"] == "個股查詢" and at.session_state["_stock_from"] == frm
    assert "code" not in at.query_params and "from" not in at.query_params
    assert at.button(key="_stock_back").label == f"← 回{frm}"
    at.button(key="_stock_back").click().run()
    assert at.session_state["_nav"] == frm and "_stock_from" not in at.session_state
    at.run()
    assert at.session_state["_nav"] == frm


@pytest.mark.parametrize("frm", ["不存在的分頁", "個股查詢", ""])
def test_連結來源不合法就沒有返回鈕(frm):
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.query_params["code"] = "2330"
    if frm:
        at.query_params["from"] = frm
    at.run()
    assert at.session_state["_nav"] == "個股查詢" and "_stock_from" not in at.session_state
    assert "from" not in at.query_params
    assert not [b for b in at.button if b.key == "_stock_back"]


def test_手動離開個股頁就清掉來源():
    at = AppTest.from_file(REPO_APP, default_timeout=30)
    at.query_params["code"] = "2330"
    at.query_params["from"] = "價值"
    at.run()
    at.radio(key="_nav").set_value("定存").run()
    assert "_stock_from" not in at.session_state


# ── 個股頁：現價連點 3 次更新盤中成交價（2026-12-08）──────────────────

def _live_page(monkeypatch, status, price=2345.5):
    """個股頁 2330；fetch 換成假的（不連網）並計數。回 (at, calls, next_day)。"""
    import re
    import pandas as pd
    import streamlit as st
    from app import live_quote as lq
    st.cache_resource.clear()
    calls = []

    def fake_fetch(code, **kw):
        calls.append(code)
        ok = status == lq.OK
        return lq.LiveQuote(code, status, price=price if ok else None, trade_date=nxt, trade_time="10:15:00",
                            fetched_at="2026-12-08 10:16:00")
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_stock_code"] = "2330"
    at.session_state["_nav"] = "個股查詢"
    at.run()
    assert not at.exception
    m = re.search(r"現價 (\d{4})/(\d{2})/(\d{2})", " ".join(c.value for c in at.caption))
    nxt = (pd.Timestamp("-".join(m.groups())) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    monkeypatch.setattr(lq, "fetch", fake_fetch)
    return at, calls


def test_個股頁_現價是按鈕():
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_stock_code"] = "2330"
    at.session_state["_nav"] = "個股查詢"
    at.run()
    assert not at.exception
    assert [b for b in at.button if b.key == "_px_live_btn"]


def test_個股頁_連點三次才抓(monkeypatch):
    from app import live_quote as lq
    at, calls = _live_page(monkeypatch, lq.OK)
    at.button(key="_px_live_btn").click().run()
    at.button(key="_px_live_btn").click().run()
    assert calls == [] and not at.exception
    at.button(key="_px_live_btn").click().run()
    assert calls == ["2330"] and not at.exception
    text = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])
    assert "盤中成交價" in text and "已手動更新一次盤中成交價（10:15）" in text


def test_個股頁_沒有成交價維持收盤(monkeypatch):
    from app import live_quote as lq
    at, calls = _live_page(monkeypatch, lq.NO_TRADE)
    for _ in range(3):
        at.button(key="_px_live_btn").click().run()
    assert calls == ["2330"] and not at.exception
    text = " ".join([m.value for m in at.markdown] + [c.value for c in at.caption])
    assert "尚無新成交" in text and "盤中成交價（" not in text


def test_多軌體檢頁_現價不是按鈕():
    at = AppTest.from_file(REPO_APP, default_timeout=60)
    at.session_state["_stock_code"] = "2330"
    at.session_state["_nav"] = "多軌體檢"
    at.run()
    assert not at.exception
    assert not [b for b in at.button if b.key == "_px_live_btn"]
