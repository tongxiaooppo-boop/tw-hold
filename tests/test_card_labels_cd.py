"""C-D1／C-D4／C-D5 卡片標示（任務書 collab/to-sonnet-cd145.md）。"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import val_view as vv                      # noqa: E402
from reference import share_basis as sb    # noqa: E402
from screener import val_card as vc        # noqa: E402
from test_val2_card import Q, RH, card, _events  # noqa: E402,F401


def _rows(shares, pretaxes=(100, 100, 100, 100)):
    return [dict(q=f"2026Q{i + 1}", nonop=None, pretax=p, share=s) for i, (s, p) in enumerate(zip(shares, pretaxes))]


def test_nonop_flag_列出高占比季():
    rows = _rows([0.05, 0.35, -0.40, 0.10])
    f = vc.nonop_flag(rows)
    assert f["high_q"] == [rows[1]["q"], rows[2]["q"]]
    assert f["share"] == 0.10 and f["q"] == rows[3]["q"]


def test_nonop_flag_稅前虧損季不算():
    rows = _rows([0.05, 0.35, -0.40, 0.10], (100, 100, 100, -5))
    f = vc.nonop_flag(rows)
    assert f["q"] == rows[2]["q"]


def test_nonop_flag_全無效回None():
    assert vc.nonop_flag(_rows([None] * 4, (-1, -1, 0, None))) is None
    assert vc.nonop_flag([]) is None


def test_no_gross_item_判定():
    q = Q(n=12)
    q["gross_profit"] = np.nan
    assert vc.no_gross_item(q, False) is True
    assert vc.no_gross_item(q, True) is False
    q2 = q.copy()
    q2.loc[q2.index[-1], "gross_profit"] = 300.0
    assert vc.no_gross_item(q2, False) is False
    q3 = q.tail(3).copy()
    assert vc.no_gross_item(q3, False) is False


def test_bvps_basis_日期來源(monkeypatch):
    q = Q()
    latest = pd.to_datetime(q["period_end"]).max().strftime("%Y-%m-%d")
    monkeypatch.setattr(sb, "common_shares", lambda *a, **k: (1e9, "capital"))
    assert vc.bvps_basis(q, "9999", None) == dict(src="capital", date=latest)
    monkeypatch.setattr(sb, "common_shares", lambda *a, **k: (1e9, "official"))
    assert vc.bvps_basis(q, "9999", {"asof": pd.Timestamp("2026-12-06")}) == dict(src="official", date="2026-12-06")
    assert vc.bvps_basis(q, "9999", {}) == dict(src="official", date=None)
    monkeypatch.setattr(sb, "common_shares", lambda *a, **k: (None, ""))
    assert vc.bvps_basis(q, "9999", None) is None


def test_basis_text():
    assert vv.basis_text(dict(src="capital", date="2026-09-30")) == "2026Q3 財報股本"
    assert vv.basis_text(dict(src="official", date="2026-12-06")) == "官方發行股數 12/06"
    assert vv.basis_text(dict(src="official", date=None)) == "官方發行股數"
    assert vv.basis_text(None) is None
    assert vv.basis_text(dict(src="x", date="2026-09-30")) is None


def _A():
    return card(rh=RH(3.0, 3.1, 3.2))


def test_card_view_業外列():
    c = _A()
    c["nonop_flag"] = dict(q="2026Q3", share=0.35, high_q=["2026Q3"])
    c["no_gross"] = False
    kv = vv.card_view(c, "9999 測試", None).eps.kv
    assert kv[2][0] == vv.NONOP_LABEL and kv[2][2] == "35.0%" and "⚠ 2026Q3" in kv[2][1]


def test_card_view_無毛利列():
    c = _A()
    c["no_gross"] = True
    cv = vv.card_view(c, "9999 測試", None)
    assert cv.eps.kv[2] == (vv.NONOP_LABEL, vv.NO_GROSS_SHORT, "—")
    rows = vv.detail_tables(c)[0].rows
    assert any(r[0] == "報表格式" for r in rows)


def test_card_view_PB股數基準():
    c = _A()
    c["route"] = "PB"
    c["bvps_basis"] = dict(src="capital", date="2026-09-30")
    cv = vv.card_view(c, "9999 測試", None)
    assert cv.price.base_text.endswith("（股數：2026Q3 財報股本）")
    assert ("股數基準", "2026Q3 財報股本") in vv.detail_tables(c)[0].rows


def test_card_view_舊卡無新欄位():
    c = _A()
    for k in ("nonop_flag", "no_gross", "bvps_basis"):
        c.pop(k)
    cv = vv.card_view(c, "9999 測試", None)
    assert len(cv.eps.kv) == 2
    vv.detail_tables(c)
