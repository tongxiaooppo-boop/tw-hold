"""screener/buffett.py 股神認證純函式。"""
import pandas as pd

from screener import buffett as bf

END = 2025
YRS = list(range(END - 9, END + 1))


def _mk(ticker="9999", ni_q=30.0, eq=400.0, rev_q=100.0, gp_q=40.0, eps_q=1.0,
        liab=300.0, assets=1000.0, ocf=150.0, capex=-30.0, ni_override=None, eps_override=None):
    """10 年＋前一年年底資產負債。單季淨利 ni_q → 年淨利 4×ni_q；ROE＝4ni_q/eq。"""
    inc, bal, cf = [], [], []
    for y in YRS:
        for m in ("03-31", "06-30", "09-30", "12-31"):
            ni = (ni_override or {}).get(y, ni_q)
            ep = (eps_override or {}).get(y, eps_q)
            inc.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-{m}"), eps=ep, equity_parent=ni,
                            net_income=ni, gross_profit=gp_q, revenue=rev_q))
    for y in [YRS[0] - 1] + YRS:
        bal.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-12-31"), equity_parent=eq, equity=eq,
                        total_liabilities=liab, total_assets=assets))
        cf.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-12-31"), ocf=ocf, capex=capex))
    return pd.DataFrame(inc), pd.DataFrame(bal), pd.DataFrame(cf)


def _rows(fin=False, **kw):
    a = bf.annual_table(*_mk(**kw), END)
    return bf.checks(a, fin)


def _ok(rows, item):
    return next(r["ok"] for r in rows if r["項目"].startswith(item))


def test_good_company_certified():
    rows = _rows(eps_override={y: 1.0 + 0.1 * i for i, y in enumerate(YRS)})
    assert len(rows) == 8
    assert bf.verdict(rows) == {"passed": 8, "total": 8, "certified": True}


def test_roe_from_avg_equity():
    a = bf.annual_table(*_mk(ni_q=30.0, eq=400.0), END)
    assert abs(a["roe"].iloc[0] - 0.30) < 1e-9          # 120 / 400


def test_flat_eps_fails_growth():
    rows = _rows()                                       # EPS 每年一樣 → 沒長大
    assert _ok(rows, "獲利有長大") is False
    assert bf.verdict(rows)["certified"] is False


def test_one_bad_roe_year_fails_min():
    rows = _rows(ni_override={2020: 5.0})                # 2020 ROE 5%
    assert _ok(rows, "ROE 每一年") is False
    assert "2020" in next(r["現值"] for r in rows if r["項目"] == "ROE 每一年")


def test_loss_year_listed():
    rows = _rows(eps_override={2019: -0.5})
    assert _ok(rows, "10 年都沒虧損") is False


def test_capex_heavy_fails():
    rows = _rows(capex=-100.0)                           # 100 / 120 > 50%
    assert _ok(rows, "資本支出") is False


def test_financial_only_four_checks():
    rows = _rows(fin=True, liab=900.0, gp_q=0.0, ni_q=12.0, eps_override={y: 1.0 + 0.1 * i for i, y in enumerate(YRS)})
    assert len(rows) == 4                                # 金融：不看毛利、負債比、現金流、資本支出
    assert bf.verdict(rows)["certified"] is True         # ROE 12%：過金融門檻 10%


def test_missing_quarter_means_insufficient():
    inc, bal, cf = _mk()
    inc = inc[inc["period_end"] != pd.Timestamp("2018-06-30")]
    a = bf.annual_table(inc, bal, cf, END)
    assert len(a) == 9
    rows = bf.checks(a, False)
    assert rows == [] and bf.verdict(rows) == {"passed": 0, "total": 0, "certified": False}


def test_nan_net_income_not_zero():
    inc, bal, cf = _mk()
    inc.loc[inc["period_end"] == pd.Timestamp("2018-03-31"), ["equity_parent", "net_income"]] = None
    a = bf.annual_table(inc, bal, cf, END)
    assert pd.isna(a.loc[a["y"] == 2018, "ni"]).all()    # 缺一季＝整年缺，不能當 0
    assert _ok(bf.checks(a, False), "ROE 每一年") is None


def test_end_year_majority():
    inc = pd.concat([_mk()[0], _mk(ticker="7777")[0]])
    extra = pd.DataFrame([dict(ticker="8888", period_end=pd.Timestamp("2026-12-31"), eps=1.0)])
    assert bf.end_year(pd.concat([inc, extra])) == 2025  # 2026 只有 1/3 檔有年報 → 不算


def test_zero_equity_roe_missing_not_inf():
    a = bf.annual_table(*_mk(eq=0.0), END)
    assert a["roe"].isna().all()
    assert _ok(bf.checks(a, False), "ROE 10 年平均") is None


def test_duplicate_quarter_not_counted_as_full():
    inc, bal, cf = _mk()
    inc = inc[inc["period_end"] != pd.Timestamp("2018-06-30")]
    dup = inc[inc["period_end"] == pd.Timestamp("2018-03-31")]
    a = bf.annual_table(pd.concat([inc, dup]), pd.concat([bal, bal]), cf, END)
    assert len(a) == 9 and bf.checks(a, False) == []


def test_eps_missing_is_none_not_loss():
    inc, bal, cf = _mk()
    inc.loc[inc["period_end"] == pd.Timestamp("2019-03-31"), "eps"] = None
    rows = bf.checks(bf.annual_table(inc, bal, cf, END), False)
    assert _ok(rows, "10 年都沒虧損") is None and _ok(rows, "獲利有長大") is None
