"""市值退路：面額×股數，拿不到就留空（不再股本÷10）。"""
import numpy as np
import pandas as pd
import pytest

import build_factors as bf
from reference import share_basis as sb
from screener import screen as sc

ASOF = pd.Timestamp("2026-11-02")
T = "XXXX"


def _q():
    return pd.DataFrame({
        "ticker": [T], "period_end": [pd.Timestamp("2026-06-30")],
        "disclosure_date": [pd.Timestamp("2026-07-01")],
        "capital_stock": [1e8], "capital_net": [1e8],
        "eps": [1.0], "ttm_fcf": [100.0], "gross_margin": [30.0], "rev_yoy": [0.1],
        "total_assets": [5000.0], "equity_parent": [2000.0], "debt_ratio": [0.3], "roe": [0.1],
        "f_score": [7], "normalized_eps": [1.0], "total_liabilities": [500.0],
        "ttm_op_income": [100.0], "cash": [200.0]})


def _divf():
    return pd.DataFrame({"ticker": [T], "last_cash_dividend": [1.0], "div_years": [10],
                         "div_cut_5y": [False], "earnings_div_ratio": [1.0], "payout_ratio_ttm": [0.5]})


PRICES = pd.DataFrame({"ticker": [T], "close": [10.0]})


def test_par_today_known():
    assert sb.par_today_known({"par_value": 1.0}) == 1.0
    assert sb.par_today_known({}) is None
    assert sb.par_today_known(None) is None
    assert sb.par_today_known({"paid_in_capital": 1e9, "issued_shares": 4e8}) == pytest.approx(2.5)


def test_沒給退路股數留空():
    out = sc.screen_deposit(_q(), _divf(), prices=PRICES, asof=ASOF)
    assert np.isnan(out["market_cap"].iloc[0])
    out = sc.screen_value(_q(), prices=PRICES, asof=ASOF)
    assert np.isnan(out["market_cap"].iloc[0])


def test_退路用面額():
    fb = pd.Series({T: 1e8})
    out = sc.screen_deposit(_q(), _divf(), prices=PRICES, asof=ASOF, fallback_shares=fb)
    assert out["market_cap"].iloc[0] == pytest.approx(1e9)
    out = sc.screen_value(_q(), prices=PRICES, asof=ASOF, fallback_shares=fb)
    assert out["market_cap"].iloc[0] == pytest.approx(1e9)


def test_fallback_shares_缺company_basic(tmp_path):
    out = bf._fallback_shares(_q(), basic_path=tmp_path / "nope.parquet")
    assert isinstance(out, pd.Series) and out.empty
