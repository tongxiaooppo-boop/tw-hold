"""估值卡「近 5 年 EPS」（使用者 2026-11-21）：每年 4/1 換成去年＋往前 4 年；只顯示不進價格。"""
import pandas as pd
import pytest

from screener import val_card as vc
from app import val_view as vv


def _q(start_year: int, end_year: int, eps: float = 1.0, drop: tuple = ()) -> pd.DataFrame:
    ends = pd.date_range(f"{start_year}-03-31", f"{end_year}-12-31", freq="QE")
    rows = [dict(period_end=d, eps=eps * (d.year - start_year + 1), revenue=100.0) for d in ends
            if (d.year, d.quarter) not in drop]
    return pd.DataFrame(rows)


@pytest.mark.parametrize("asof, last", [("2027-03-31", 2025), ("2027-04-01", 2026), ("2026-11-22", 2025),
                                        ("2026-01-05", 2024)])
def test_4月1日換年(asof, last):
    assert vc.eps_last_year(pd.Timestamp(asof)) == last


def test_五年合計與平均():
    r = vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"))
    assert [y["year"] for y in r["years"]] == [2021, 2022, 2023, 2024, 2025]
    # 2021 是第 3 年 → 每季 3、全年 12；…2025 → 7×4＝28
    assert [y["eps"] for y in r["years"]] == [12.0, 16.0, 20.0, 24.0, 28.0]
    assert r["avg"] == pytest.approx(20.0) and r["n_used"] == 5 and (r["first"], r["last"]) == (2021, 2025)


def test_今年未滿四季不算():
    r = vc.eps_years(_q(2019, 2026, drop=((2026, 4),)), pd.Timestamp("2027-03-31"))
    assert r["last"] == 2025


def test_缺季那年留空_平均只算有值年度():
    r = vc.eps_years(_q(2019, 2025, drop=((2023, 2),)), pd.Timestamp("2026-11-22"))
    assert [y["eps"] for y in r["years"]][2] is None
    assert r["n_used"] == 4 and r["avg"] == pytest.approx((12 + 16 + 24 + 28) / 4)


def test_新股不滿五年():
    r = vc.eps_years(_q(2023, 2025), pd.Timestamp("2026-11-22"))
    assert [y["eps"] for y in r["years"]][:2] == [None, None] and r["n_used"] == 3


def test_沒有任何完整年度回None():
    assert vc.eps_years(_q(2026, 2026), pd.Timestamp("2026-11-22")) is None
    assert vc.eps_years(pd.DataFrame(), pd.Timestamp("2026-11-22")) is None


def _card(ey):
    return dict(ok=True, tier="D", eps=dict(ttm={}, fwd={}), growth=[], eps_years=ey, revision={})


def test_畫面_五年():
    v = vv.card_view(_card(vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"))), "1234 測試", None)
    t = v.eps.years_table
    assert t.kind == "strip" and t.title == "近 5 年 EPS（元）"
    assert t.headers == ("21", "22", "23", "24", "25", "平均")
    assert t.rows == ((vv.fmt_eps(12.0), vv.fmt_eps(16.0), vv.fmt_eps(20.0), vv.fmt_eps(24.0),
                       vv.fmt_eps(28.0), vv.fmt_eps(20.0)),)
    assert all("平均 EPS" not in k[0] for k in v.eps.kv)   # 平均只出現在表的最後一格


def test_畫面_不滿五年標實際年數():
    v = vv.card_view(_card(vc.eps_years(_q(2023, 2025), pd.Timestamp("2026-11-22"))), "1234 測試", None)
    t = v.eps.years_table
    assert t.headers[-1] == "3 年平均" and t.rows[0][0] == vv.fmt_eps(None)


def test_舊卡沒有這欄不出錯():
    card = _card(None)
    del card["eps_years"]
    v = vv.card_view(card, "1234 測試", None)
    assert v.eps.years_table is None and all("平均 EPS" not in k[0] for k in v.eps.kv)


# ── 事件標註＋還原／實際切換（使用者 2026-11-21）──────────────────

@pytest.mark.parametrize("e, label", [
    (dict(type="ex_both", m=1.07), ("配股", "+7%")), (dict(type="ex_rights", m=1.034), ("配股", "+3.4%")),
    (dict(type="cap_reduction", m=0.8), ("減資", "−20%")), (dict(type="par_change", m=4), ("分割", "1拆4")),
    (dict(type="split", m=7), ("分割", "1拆7")), (dict(type="cap_reduction", m=None, pf=0.99), ("現金減資", "不還原")),
    (dict(type="ex_both", m=None), None)])
def test_事件短標(e, label):
    assert vc.event_label(dict(e, date="2024-08-01")) == label


def _with_raw(q, factor=1.1):
    q = q.copy()
    q["eps_raw"] = q["eps"] * factor
    return q


def test_事件落在年度與之後(monkeypatch):
    monkeypatch.setitem(vc.ca.SPLITS, "9999", [
        dict(date="2022-08-01", type="ex_both", m=1.05), dict(date="2022-09-01", type="cap_reduction", m=0.9),
        dict(date="2026-08-04", type="ex_both", m=1.07), dict(date="2027-01-01", type="ex_both", m=1.1),
        dict(date="2015-01-01", type="ex_both", m=1.2)])
    r = vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"), "9999")
    assert [y["event"] for y in r["years"]] == [None, "配股\n+5%\n減資\n−10%", None, None, None]
    assert r["after"] == "26/08 配股+7%"   # asof 之後的 2027 事件不列、窗口前的 2015 不列


def test_實際值與平均():
    r = vc.eps_years(_with_raw(_q(2019, 2026)), pd.Timestamp("2026-11-22"))
    assert [y["eps_raw"] for y in r["years"]] == pytest.approx([13.2, 17.6, 22.0, 26.4, 30.8])
    assert r["avg_raw"] == pytest.approx(22.0)
    assert vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"))["avg_raw"] is None   # 沒 eps_raw 欄


def test_畫面_切換兩張表與註記(monkeypatch):
    monkeypatch.setitem(vc.ca.SPLITS, "9999", [dict(date="2024-08-01", type="ex_both", m=1.1),
                                               dict(date="2026-08-04", type="ex_both", m=1.07)])
    v = vv.card_view(_card(vc.eps_years(_with_raw(_q(2019, 2026)), pd.Timestamp("2026-11-22"), "9999")),
                     "9999 測試", None)
    adj, raw = v.eps.years_table, v.eps.years_table_raw
    assert adj.headers == raw.headers and adj.rows[1] == raw.rows[1] == ("", "", "", "配股\n+10%", "", "")
    assert raw.rows[0][-1] == vv.fmt_eps(22.0) and adj.rows[0][-1] == vv.fmt_eps(20.0)
    assert v.eps.years_note == "舊年度已按現在股數換算（只換算配股、減資、分割）；之後：26/08 配股+7%，已計入"
    assert v.eps.years_note_raw == "當年公布值（同財經網站），配股前後不能直接比；之後：26/08 配股+7%"


def test_現金減資標不還原且在之後清單(monkeypatch):
    monkeypatch.setitem(vc.ca.SPLITS, "9999", [dict(date="2023-10-01", type="cap_reduction", m=None, pf=0.9),
                                               dict(date="2026-09-01", type="cap_reduction", m=None, pf=0.9)])
    r = vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"), "9999")
    assert r["years"][2]["event"] == "現金減資\n不還原" and r["after"] == "26/09 現金減資（不還原）"


def test_沒有事件就沒有第二列與註記():
    v = vv.card_view(_card(vc.eps_years(_with_raw(_q(2019, 2026)), pd.Timestamp("2026-11-22"), "0000")),
                     "0000 測試", None)
    assert len(v.eps.years_table.rows) == 1 and v.eps.years_note is None


def test_沒有原始值不給實際表():
    v = vv.card_view(_card(vc.eps_years(_q(2019, 2026), pd.Timestamp("2026-11-22"))), "1234 測試", None)
    assert v.eps.years_table_raw is None


def test_val_inputs保留原始EPS():
    import inspect
    from app import val_inputs
    src = inspect.getsource(val_inputs.quarterly)
    assert 'q["eps_raw"] = q["eps"]' in src and src.index("eps_raw") < src.index("adjust_eps(q)")


def test_之後只有現金減資_小字不寫已計入(monkeypatch):
    monkeypatch.setitem(vc.ca.SPLITS, "9999", [dict(date="2026-09-01", type="cap_reduction", m=None, pf=0.9)])
    v = vv.card_view(_card(vc.eps_years(_with_raw(_q(2019, 2026)), pd.Timestamp("2026-11-22"), "9999")), "9999 測試", None)
    assert v.eps.years_note == "舊年度已按現在股數換算（只換算配股、減資、分割）；之後：26/09 現金減資（不還原）"


_ASOF = "2026-11-22"


def test_十年_齊全():
    r = vc.eps_years(_q(2014, 2026), _ASOF)
    assert len(r["years"]) == 5 and [y["year"] for y in r["years"]] == [2021, 2022, 2023, 2024, 2025]
    assert r["avg"] == pytest.approx(40.0)
    lg = r["long"]
    assert len(lg["years"]) == 10 and [y["year"] for y in lg["years"]] == list(range(2016, 2026))
    assert lg["n_used"] == 10 and lg["first"] == 2016 and lg["last"] == 2025
    assert lg["avg"] == pytest.approx(30.0)
    assert "long" not in lg and "after" not in lg


def test_十年_更早沒資料就不給():
    r = vc.eps_years(_q(2021, 2025), _ASOF)
    assert r["long"] is None and r["n_used"] == 5


def test_十年_部分年度():
    lg = vc.eps_years(_q(2019, 2025), _ASOF)["long"]
    assert lg["n_used"] == 7
    assert [y["eps"] for y in lg["years"] if y["year"] in (2016, 2017, 2018)] == [None, None, None]
    assert lg["avg"] == pytest.approx(16.0)


def test_十年_畫面表():
    v = vv.card_view(_card(vc.eps_years(_q(2014, 2026), _ASOF)), "1234 測試", None)
    m = v.eps.years_more
    assert m.headers == ("16", "17", "18", "19", "20", "10 年平均")
    assert m.title == "更早 5 年 EPS（元）" and len(m.rows) == 1 and m.rows[0][-1] == vv.fmt_eps(30.0)
    assert v.eps.years_table.headers == ("21", "22", "23", "24", "25", "平均")


def test_十年_畫面表_部分年度():
    v = vv.card_view(_card(vc.eps_years(_q(2019, 2025), _ASOF)), "1234 測試", None)
    assert v.eps.years_more.headers[-1] == "7 年平均"


def test_十年_舊卡沒有long():
    ey = vc.eps_years(_q(2014, 2026), _ASOF)
    del ey["long"]
    v = vv.card_view(_card(ey), "1234 測試", None)
    assert v.eps.years_more is None and v.eps.years_more_raw is None


def test_十年_實際口徑():
    v = vv.card_view(_card(vc.eps_years(_with_raw(_q(2014, 2026)), _ASOF)), "1234 測試", None)
    assert v.eps.years_more_raw is not None and v.eps.years_more_raw.headers == v.eps.years_more.headers
    v2 = vv.card_view(_card(vc.eps_years(_q(2014, 2026), _ASOF)), "1234 測試", None)
    assert v2.eps.years_more_raw is None


def test_十年_更早年度有事件補小字(monkeypatch):
    monkeypatch.setitem(vc.ca.SPLITS, "9999", [dict(date="2017-08-01", type="ex_both", m=1.1)])
    v = vv.card_view(_card(vc.eps_years(_q(2014, 2026), _ASOF, "9999")), "9999 測試", None)
    assert len(v.eps.years_more.rows) == 2
    assert v.eps.years_note == "舊年度已按現在股數換算（只換算配股、減資、分割）"


# ── 年報全年 EPS（eps_year，2026-12-07 v2）──────────────────────────

from reference import corporate_actions as _ca


def _ann(rows):
    """rows: [(period_end, eps_year)] → 含 ticker 的假季表。"""
    return pd.DataFrame([dict(ticker="9998", period_end=pd.Timestamp(p), eps=1.0, eps_year=v) for p, v in rows])


def _ev(monkeypatch, date, m=1.2):
    monkeypatch.setitem(_ca.SPLITS, "9998", [dict(date=date, type="ex_both", m=m)])


def test_adjust_annual_eps_date_rule(monkeypatch):
    q = _ann([("2022-12-31", 6.0), ("2023-12-31", 6.0)])
    _ev(monkeypatch, "2023-08-01")        # 事件日在 2023 年內 → 2023 年報已用新股數；2022 年報（2023/3/31 前）舊 → ÷1.2
    r = _ca.adjust_annual_eps(q)
    assert r["eps_year"].tolist() == pytest.approx([5.0, 6.0])
    _ev(monkeypatch, "2024-02-01")        # 隔年 2 月（法定期限 3/31 前）→ 2023 不動
    assert _ca.adjust_annual_eps(q)["eps_year"].tolist() == pytest.approx([5.0, 6.0])
    _ev(monkeypatch, "2024-07-01")        # 隔年 7 月 → 2023、2022 都 ÷1.2
    assert _ca.adjust_annual_eps(q)["eps_year"].tolist() == pytest.approx([5.0, 5.0])
    assert q["eps_year"].tolist() == [6.0, 6.0]   # 非破壞


def test_adjust_annual_eps_ignores_quarter_eps(monkeypatch):
    rows = [dict(ticker="9998", period_end=pd.Timestamp(p), eps=e, eps_year=ey) for p, e, ey in
            [("2023-03-31", 1.0, None), ("2023-06-30", 1.0, None), ("2023-09-30", 1.0, None),
             ("2023-12-31", -4 / 3, 2 / 1.2)]]
    q = pd.DataFrame(rows)
    _ev(monkeypatch, "2024-02-01")
    r = _ca.adjust_annual_eps(q)
    assert r["eps_year"].iloc[3] == pytest.approx(2 / 1.2)
    assert r["eps"].tolist() == q["eps"].tolist()
    assert r["eps_year"].iloc[:3].isna().all()


def test_adjust_annual_eps_window_looks_at_implied_shares(monkeypatch):
    """年底後、法定期限內的事件：年報用新或舊股數都有，看年報隱含股數對 Q3 隱含股數（2026-12-07 實測後加）。"""
    def mk(annual):
        return pd.DataFrame([dict(ticker="9998", period_end=pd.Timestamp(p), eps=1.0, eps_raw=1.0,
                                  ni_parent=100.0, eps_year=(annual if p.endswith("12-31") else None))
                             for p in ("2023-03-31", "2023-06-30", "2023-09-30", "2023-12-31")])
    monkeypatch.setitem(_ca.SPLITS, "9998", [dict(date="2024-02-01", type="cap_reduction", m=0.5)])
    ev = _ca._events("9998")
    assert len(ev) == 1 and ev[0][1] == pytest.approx(0.5)
    # 年報 4.0＝400÷100 股（跟各季同股數）→ 舊 → ÷0.5
    assert _ca.adjust_annual_eps(mk(4.0))["eps_year"].iloc[3] == pytest.approx(8.0)
    # 年報 8.0＝400÷50 股（已用減資後股數）→ 新 → 不動
    assert _ca.adjust_annual_eps(mk(8.0))["eps_year"].iloc[3] == pytest.approx(8.0)
    # 少一季淨利 → 判不了 → 當新
    q = mk(4.0); q.loc[0, "ni_parent"] = None
    assert _ca.adjust_annual_eps(q)["eps_year"].iloc[3] == pytest.approx(4.0)


def test_adjust_annual_eps_noop(monkeypatch):
    q = _ann([("2022-12-31", 6.0)])
    _ev(monkeypatch, "2024-07-01")
    nocol = q.drop(columns="eps_year")
    pd.testing.assert_frame_equal(_ca.adjust_annual_eps(nocol), nocol)
    monkeypatch.setitem(_ca.SPLITS, "9998", [])
    pd.testing.assert_frame_equal(_ca.adjust_annual_eps(q), q)


def test_successor_panel_cut_unchanged_by_eps_year(monkeypatch):
    from app import val_inputs
    from reference import successors
    monkeypatch.setitem(successors.SUCCESSORS, "7777",
                        successors.Successor(old="6666", ratio=2.0, switch="2025-01-01", note="t"))

    def mk(tk, rows, with_year):
        d = pd.DataFrame([dict(ticker=tk, period_end=pd.Timestamp(p), eps=e) for p, e, _ in rows])
        if with_year:
            d["eps_year"] = [y for _, _, y in rows]
            d["eps_year_raw"] = [y for _, _, y in rows]
        return d

    old_rows = [("2023-12-31", 4.0, 8.0), ("2024-12-31", 4.0, 8.0)]
    new_rows = [("2024-12-31", float("nan"), 3.0), ("2025-03-31", 1.0, None), ("2025-06-30", 1.0, None)]
    out = {}
    for flag in (False, True):
        monkeypatch.setattr(val_inputs, "quarterly", lambda *a, _o=mk("6666", old_rows, flag): _o)
        bundle = type("B", (), {"read": lambda self, n, c: pd.DataFrame({"x": [1]})})()
        out[flag] = val_inputs._successor_reader(bundle, "7777").quarterly_panel(mk("7777", new_rows, flag))
    assert out[False]["period_end"].tolist() == out[True]["period_end"].tolist()
    assert out[False]["ticker"].tolist() == out[True]["ticker"].tolist()
    old = out[True][out[True]["period_end"] == pd.Timestamp("2023-12-31")].iloc[0]
    assert old["eps_year"] == pytest.approx(4.0) and old["eps_year_raw"] == pytest.approx(4.0) and old["eps"] == pytest.approx(2.0)


def _qa(annual: dict, eps=1.0, raw_annual=None):
    """每年四季 eps＝1（四季加總 4）；Q4 列放 eps_year（annual: {年: 值}）。"""
    q = _q(2019, 2026, eps=0.0)
    q["eps"] = eps
    q["eps_year"] = [annual.get(d.year) if d.month == 12 else None for d in q["period_end"]]
    if raw_annual is not None:
        q["eps_year_raw"] = [raw_annual.get(d.year) if d.month == 12 else None for d in q["period_end"]]
    return q


def test_eps_block_prefers_annual():
    q = _qa({2022: 87.07}, eps=93.93 / 4)
    y = {r["year"]: r for r in vc.eps_years(q, pd.Timestamp(_ASOF))["years"]}
    assert y[2022]["eps"] == pytest.approx(87.07) and y[2022]["basis"] == "annual"


def test_eps_block_falls_back_to_sum():
    q = _qa({2022: 87.07})
    q = q[~((q["period_end"].dt.year == 2023) & (q["period_end"].dt.quarter == 2))]   # 2023 缺季且無年報值
    y = {r["year"]: r for r in vc.eps_years(q, pd.Timestamp(_ASOF))["years"]}
    assert y[2021]["eps"] == pytest.approx(4.0) and y[2021]["basis"] == "sum"
    assert y[2023]["eps"] is None and y[2023]["basis"] is None


def test_eps_block_annual_without_four_quarters():
    q = _qa({2023: 7.5})
    q = q[~((q["period_end"].dt.year == 2023) & (q["period_end"].dt.quarter < 4))]
    y = {r["year"]: r for r in vc.eps_years(q, pd.Timestamp(_ASOF))["years"]}
    assert y[2023]["eps"] == pytest.approx(7.5) and y[2023]["basis"] == "annual"


def test_eps_block_no_column_same_as_before():
    r = vc.eps_years(_q(2019, 2026), pd.Timestamp(_ASOF))
    assert [y["eps"] for y in r["years"]] == [12.0, 16.0, 20.0, 24.0, 28.0]
    assert all(y["basis"] == "sum" for y in r["years"]) and r["avg"] == pytest.approx(20.0)
    assert all(set(y) == {"year", "eps", "eps_raw", "event", "basis"} for y in r["years"])


def test_eps_block_raw_basis_independent():
    q = _with_raw(_qa({2022: 87.07}, eps=2.0), factor=1.5)
    y = {r["year"]: r for r in vc.eps_years(q, pd.Timestamp(_ASOF))["years"]}
    assert y[2022]["eps"] == pytest.approx(87.07) and y[2022]["eps_raw"] == pytest.approx(12.0)   # 無 eps_year_raw → 四季加總
    q2 = _with_raw(_qa({2022: 87.07}, eps=2.0, raw_annual={2022: 90.0}), factor=1.5)
    y2 = {r["year"]: r for r in vc.eps_years(q2, pd.Timestamp(_ASOF))["years"]}
    assert y2[2022]["eps_raw"] == pytest.approx(90.0) and y2[2022]["eps"] == pytest.approx(87.07)


def test_quarterly_keeps_eps_year_raw():
    from app import val_inputs
    inc = pd.DataFrame(dict(ticker=["9997"] * 2, period_end=pd.to_datetime(["2023-09-30", "2023-12-31"]),
                            eps=[1.0, 2.0], eps_year=[None, 5.0]))
    q = val_inputs.quarterly(inc, pd.DataFrame(), pd.DataFrame())
    assert "eps_year_raw" in q.columns
    assert q["eps_year_raw"].dropna().tolist() == [5.0] and q["eps_year"].dropna().tolist() == [5.0]
