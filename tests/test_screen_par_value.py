"""面額≠10：價值／定存的市值與股數改用 universe 掛牌市值（T-019）。"""
import pandas as pd
import pytest

from screener import screen as sc

ASOF = pd.Timestamp("2026-11-02")
T = "2327"


def _q(fcf):
    return pd.DataFrame({
        "ticker": [T], "period_end": [pd.Timestamp("2026-06-30")],
        "disclosure_date": [pd.Timestamp("2026-07-01")],
        "capital_stock": [1000.0], "capital_net": [1000.0],
        "eps": [1.0], "ttm_fcf": [fcf], "gross_margin": [30.0], "rev_yoy": [0.1],
        "total_assets": [5000.0], "equity_parent": [2000.0], "debt_ratio": [0.3],
        "roe": [0.1], "f_score": [7], "normalized_eps": [1.0],
        "total_liabilities": [500.0], "ttm_op_income": [100.0], "cash": [200.0]})


def _divf():
    return pd.DataFrame({"ticker": [T], "last_cash_dividend": [1.0], "div_years": [10],
                         "div_cut_5y": [False], "earnings_div_ratio": [1.0],
                         "payout_ratio_ttm": [0.5]})


PRICES = pd.DataFrame({"ticker": [T], "close": [10.0]})


def test_value_uses_universe_market_cap():
    out = sc.screen_value(_q(100.0), prices=PRICES, asof=ASOF,
                          market_cap=pd.Series({T: 4000.0}))
    assert out["market_cap"].iloc[0] == pytest.approx(4000.0)
    assert out["fcf_yield"].iloc[0] == pytest.approx(0.025)


def test_value_fallback_without_market_cap():
    out = sc.screen_value(_q(100.0), prices=PRICES, asof=ASOF, fallback_shares=pd.Series({T: 100.0}))
    assert out["market_cap"].iloc[0] == pytest.approx(1000.0)
    assert out["fcf_yield"].iloc[0] == pytest.approx(0.1)


def test_value_fallback_when_ticker_missing():
    out = sc.screen_value(_q(100.0), prices=PRICES, asof=ASOF,
                          market_cap=pd.Series({"9999": 4000.0}), fallback_shares=pd.Series({T: 100.0}))
    assert out["market_cap"].iloc[0] == pytest.approx(1000.0)


def test_deposit_fcf_cover_uses_market_cap_shares():
    out = sc.screen_deposit(_q(400.0), _divf(), prices=PRICES, asof=ASOF,
                            market_cap=pd.Series({T: 4000.0}))
    assert out["fcf_cover"].iloc[0] == pytest.approx(1.0)   # 股數 400


def test_deposit_fcf_cover_fallback():
    out = sc.screen_deposit(_q(400.0), _divf(), prices=PRICES, asof=ASOF, fallback_shares=pd.Series({T: 100.0}))
    assert out["fcf_cover"].iloc[0] == pytest.approx(4.0)   # 股數 100
