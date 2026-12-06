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
    out = eg.find_suspects(_raw([1.90, 10.45]), _ev([_evrow("8101", "2024-11-20", "cap_reduction")]), None)
    assert len(out) == 1
    assert out["near_event"].iloc[0] == "cap_reduction@2024-11-20"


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


def test_event_inside_halt_window_not_flagged():
    raw = _raw([4.18, 8.36])
    out = eg.find_suspects(raw, _ev([_evrow("8101", "2024-10-05", "cap_reduction", f=2.0)]), None)
    assert len(out) == 0


def test_unrelated_event_in_window_still_flagged():
    raw = _raw([37.0, 26.75])
    out = eg.find_suspects(raw, _ev([_evrow("8101", "2024-10-05", "ex_div", f=0.986)]), None)
    assert len(out) == 1


def test_ignore_list_applied(tmp_path, monkeypatch):
    _raw([1.90, 10.45]).to_parquet(tmp_path / "raw_prices.parquet")
    _ev().to_parquet(tmp_path / "corp_actions.parquet")
    ig = tmp_path / "ignore.csv"
    ig.write_text("ticker,date,reason\n8101,2024-11-19,test\n", encoding="utf-8")
    monkeypatch.setattr(eg, "IGNORE", ig)
    monkeypatch.setattr(eg, "load_manual", lambda *a, **k: _ev())
    assert eg.main(["--in-dir", str(tmp_path)]) == 0
    out = pd.read_csv(tmp_path / "event_gap_suspects.csv", encoding="utf-8-sig")
    assert len(out) == 0


# ---- 除權息接縫／事件未結案閘門 ----
def _seam_raw(extra=None):
    d = pd.to_datetime(["2024-06-03", "2024-06-04", "2024-06-05"])
    df = pd.DataFrame({"ticker": "2330", "market": "TW", "date": d, "open": [100.0, 100.0, 95.0],
                       "high": [100.0, 100.0, 95.0], "low": [100.0, 100.0, 95.0], "close": [100.0, 100.0, 95.0],
                       "volume": 1000, "value": 1.0, "chg": float("nan")})
    if extra is not None:
        df = pd.concat([df, extra], ignore_index=True)
    return df


def _seam_ev(pc=98.0, d="2024-06-05", typ="ex_div", src="twse_ex", tk="2330"):
    return _ev([(tk, "TW", pd.Timestamp(d), typ, pc, 95.0, 0.97, src)])


def test_除權息接縫_日期錯抓到():
    out = eg.div_seam_suspects(_seam_raw(), _seam_ev(98.0))
    assert len(out) == 1
    assert abs(out["mismatch"].iloc[0] - (100 / 98 - 1)) < 1e-9


def test_除權息接縫_前收相符放行():
    assert len(eg.div_seam_suspects(_seam_raw(), _seam_ev(100.0))) == 0


def test_除權息接縫_停牌缺口放行():
    # 2330 事件前一交易日 06-04 沒有列；另一檔讓日曆多出 06-04
    raw = _seam_raw().drop(index=1)
    other = pd.DataFrame({"ticker": "1101", "market": "TW", "date": pd.to_datetime(["2024-06-04"]),
                          "open": 50.0, "high": 50.0, "low": 50.0, "close": 50.0, "volume": 1000, "value": 1.0,
                          "chg": float("nan")})
    raw = pd.concat([raw, other], ignore_index=True)
    assert len(eg.div_seam_suspects(raw, _seam_ev(90.0))) == 0


def test_除權息接縫_未生效事件不驗():
    other = pd.DataFrame({"ticker": "1101", "market": "TW", "date": pd.to_datetime(["2024-06-06", "2024-06-07"]),
                          "open": 50.0, "high": 50.0, "low": 50.0, "close": 50.0, "volume": 1000, "value": 1.0,
                          "chg": float("nan")})
    raw = _seam_raw(other)
    assert len(eg.div_seam_suspects(raw, _seam_ev(98.0, d="2024-06-06"))) == 0


def test_除權息接縫_非官方來源與減資不管():
    assert len(eg.div_seam_suspects(_seam_raw(), _seam_ev(98.0, src="fm_split"))) == 0
    assert len(eg.div_seam_suspects(_seam_raw(), _seam_ev(98.0, typ="cap_reduction", src="twse_red"))) == 0


def _gate_dir(tmp_path, monkeypatch, ignore=None, ev=None):
    _seam_raw().to_parquet(tmp_path / "raw_prices.parquet")
    (ev if ev is not None else _seam_ev(98.0)).to_parquet(tmp_path / "corp_actions.parquet")
    ig = tmp_path / "ignore.csv"
    ig.write_text("ticker,date,reason\n" + (ignore or ""), encoding="utf-8")
    monkeypatch.setattr(eg, "IGNORE", ig)
    monkeypatch.setattr(eg, "load_manual", lambda *a, **k: _ev())
    return str(tmp_path)


def test_block_有未結案回1(tmp_path, monkeypatch):
    d = _gate_dir(tmp_path, monkeypatch)
    assert eg.main(["--in-dir", d, "--block"]) == 1
    assert len(pd.read_csv(tmp_path / "event_div_seam.csv", encoding="utf-8-sig")) == 1


def test_不帶block只警告回0(tmp_path, monkeypatch):
    d = _gate_dir(tmp_path, monkeypatch)
    assert eg.main(["--in-dir", d]) == 0


def test_block_忽略清單放行(tmp_path, monkeypatch):
    d = _gate_dir(tmp_path, monkeypatch, ignore="2330,2024-06-05,核實\n")
    assert eg.main(["--in-dir", d, "--block"]) == 0


def test_疑似錯日進閘門(tmp_path, monkeypatch):
    ev = _ev([("2330", "TW", pd.Timestamp("2024-06-03"), "ex_div", 100.0, 95.0, 0.97, "twse_ex"),
              ("2330", "TW", pd.Timestamp("2024-06-06"), "ex_div", 100.0, 95.0, 0.97, "twse_ex")])
    d = _gate_dir(tmp_path, monkeypatch, ev=ev)
    assert eg.main(["--in-dir", d, "--block"]) == 1
    assert len(pd.read_csv(tmp_path / "event_date_shift.csv", encoding="utf-8-sig")) == 1
