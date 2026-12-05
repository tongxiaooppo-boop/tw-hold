"""漏記事件偵測器＋手動事件入口。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import selfhost_adjust as sa  # noqa: E402
import selfhost_event_gaps as eg  # noqa: E402
import selfhost_manual_events as me  # noqa: E402

EV_COLS = ["ticker", "market", "date", "type", "prev_close", "ref_price", "factor", "source"]


def _raw(prices, tk="8101", dates=None):
    dates = dates or pd.to_datetime(["2024-08-21", "2024-11-19"])
    return pd.DataFrame({"ticker": tk, "market": "TW", "date": dates, "open": prices, "high": prices,
                         "low": prices, "close": prices, "volume": 1000, "value": 1.0,
                         "chg": [0.0] + [float("nan")] * (len(prices) - 1)}).assign(
        chg=lambda d: [float("nan")] * len(d))


def _ev(rows=()):
    return pd.DataFrame(list(rows), columns=EV_COLS)


def _evrow(tk, d, typ, src="twse_red", f=5.0):
    return (tk, "TW", pd.Timestamp(d), typ, 1.9, 9.5, f, src)


def test_flag_jump_without_event():
    out = eg.find_suspects(_raw([1.90, 10.45]), _ev(), None)
    assert len(out) == 1
    assert abs(out["ratio"].iloc[0] - 5.5) < 1e-9


def test_skip_when_event_present():
    out = eg.find_suspects(_raw([1.90, 10.45]), _ev([_evrow("8101", "2024-11-19", "cap_reduction")]), None)
    assert len(out) == 0


def test_skip_small_limit_move():
    out = eg.find_suspects(_raw([10.0, 8.8]), _ev(), None)
    assert len(out) == 0


def test_near_event_reported():
    out = eg.find_suspects(_raw([1.90, 10.45]), _ev([_evrow("8101", "2024-11-18", "cap_reduction")]), None)
    assert len(out) == 1
    assert out["near_event"].iloc[0] == "cap_reduction@2024-11-18"


def test_shares_ratio():
    sh = pd.DataFrame({"ticker": ["8101", "8101"], "market": "TW",
                       "date": pd.to_datetime(["2024-08-21", "2024-11-19"]),
                       "issued_shares": [100.0, 30.0], "src": "x"})
    out = eg.find_suspects(_raw([1.90, 10.45]), _ev(), sh)
    assert abs(out["shares_ratio"].iloc[0] - 0.3) < 1e-9


def test_merge_manual_drops_when_official_exists(capsys):
    manual = pd.DataFrame([_evrow("8101", "2024-11-19", "cap_reduction", "manual")], columns=EV_COLS)
    merged = me.merge_manual(_ev([_evrow("8101", "2024-11-19", "cap_reduction")]), manual)
    assert len(merged) == 1
    assert merged["source"].iloc[0] == "twse_red"
    assert "官方已補上" in capsys.readouterr().out


def test_adjust_uses_manual():
    manual = pd.DataFrame([_evrow("8101", "2024-11-19", "cap_reduction", "manual")], columns=EV_COLS)
    ev = me.merge_manual(_ev(), manual)
    res = sa.resolve_events(ev)
    raw = _raw([1.90, 10.45])
    adj = sa.adjust(raw[["ticker", "date", "open", "high", "low", "close", "volume"]], res)
    adj = adj.sort_values("date")
    assert abs(adj["close"].iloc[0] - 9.5) < 1e-9
    assert abs(adj["close"].iloc[1] - 10.45) < 1e-9
