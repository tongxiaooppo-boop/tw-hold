"""app.val_inputs.stock_qf／screener.classify.is_financial_cls（批次 3，框架 Opus 2026-12-07）。"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_value import _panel, _synth_quarterly  # noqa: E402

from app import val_inputs
from screener.classify import is_financial_cls


def _fin():
    return _panel(_synth_quarterly("2884"))


def test_stock_qf_金融遮自由現金流():
    qf = val_inputs.stock_qf(_fin(), {"industry_group": "financial"}).sort_values("period_end")
    assert qf["ttm_fcf"].isna().all()
    assert np.isfinite(qf["ttm_ocf"].iloc[-1])


def test_stock_qf_非金融照算():
    fin = _fin()
    a = val_inputs.stock_qf(fin, {"industry_group": "other", "type": "normal"}).sort_values("period_end")
    b = val_inputs.stock_qf(fin, None).sort_values("period_end")
    assert np.isfinite(a["ttm_fcf"].iloc[-1]) and a["ttm_fcf"].iloc[-1] == b["ttm_fcf"].iloc[-1]


def test_is_financial_cls():
    assert is_financial_cls(None) is False
    assert is_financial_cls({"type": "financial"}) is True
    assert is_financial_cls({"industry_group": "financial"}) is True
    assert is_financial_cls({"industry_group": "other", "type": "growth"}) is False
