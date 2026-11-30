"""D15/D16/D17：公司行為事件閘門（corp_actions_checks）與減資空回應保護。全部不碰網路。"""
from __future__ import annotations

import json
import sys

import pandas as pd

sys.path.insert(0, "scripts")
import selfhost_events as se  # noqa: E402
import selfhost_gate as g  # noqa: E402

COLS = se.COLS


def _row(ticker="2330", date="2024-06-13", typ="ex_div", prev=100.0, ref=98.0, source="twse_ex", factor=None):
    return {"ticker": ticker, "market": "TW", "date": pd.Timestamp(date), "type": typ, "prev_close": prev,
            "ref_price": ref, "factor": ref / prev if factor is None else factor, "source": source, "detail": "{}"}


def _df(rows):
    return pd.DataFrame(rows, columns=COLS)


def _three():
    return _df([_row("2330", "2024-06-13"), _row("2317", "2024-07-01", prev=50.0, ref=49.0),
                _row("2412", "2024-07-02", prev=120.0, ref=118.0)])


def _has(msgs, code):
    return any(m.startswith(code) for m in msgs)


def test_ca_clean_passes():
    d = _three()
    assert g.corp_actions_checks(d, d.copy()) == ([], [])


def test_ca_missing_column():
    d = _three().drop(columns=["factor"])
    errs, _ = g.corp_actions_checks(d, None)
    assert len(errs) == 1 and "factor" in errs[0]


def test_ca_new_bad_factor_blocks():
    base = _three()
    for bad in (0.0, float("inf"), 100.0):
        live = pd.concat([base, _df([_row("1101", "2024-08-01", prev=None, ref=None, factor=bad)])], ignore_index=True)
        errs, _ = g.corp_actions_checks(live, base)
        assert _has(errs, "E2"), bad


def test_ca_new_bad_ticker_or_type_blocks():
    base = _three()
    for kw in ({"ticker": "12345"}, {"typ": "foo"}):
        live = pd.concat([base, _df([_row(date="2024-08-01", **kw)])], ignore_index=True)
        errs, _ = g.corp_actions_checks(live, base)
        assert _has(errs, "E2"), kw
    live = pd.concat([base, _df([_row("1101", "2024-08-01", typ="ex_other:x")])], ignore_index=True)
    errs, warns = g.corp_actions_checks(live, base)
    assert errs == [] and _has(warns, "W4")


def test_ca_formula_mismatch_blocks():
    base = _three()
    live = pd.concat([base, _df([_row("1101", "2024-08-01", prev=100.0, ref=90.0, factor=0.95)])], ignore_index=True)
    errs, _ = g.corp_actions_checks(live, base)
    assert _has(errs, "E3")


def test_ca_old_bad_row_only_warns():
    d = _three()
    d.loc[0, "factor"] = 0.0
    errs, warns = g.corp_actions_checks(d, d.copy())
    assert errs == [] and _has(warns, "W3")


def _changed(n):
    base = _df([_row(f"{1000 + i}", "2024-06-13") for i in range(n)])
    live = base.copy()
    live["factor"] = 0.97
    live["ref_price"] = 97.0
    return live, base


def test_ca_few_changes_warn():
    live, base = _changed(3)
    errs, warns = g.corp_actions_checks(live, base)
    assert errs == [] and _has(warns, "W1")


def test_ca_mass_change_blocks():
    live, base = _changed(21)
    errs, _ = g.corp_actions_checks(live, base)
    assert _has(errs, "E4")


def test_ca_lost_keys():
    live = _three()
    extra = lambda src: _df([_row(f"{1100 + i}", "2023-01-05", source=src) for i in range(6)])  # noqa: E731
    errs, _ = g.corp_actions_checks(live, pd.concat([live, extra("twse_ex")], ignore_index=True))
    assert _has(errs, "E5")
    errs, warns = g.corp_actions_checks(live, pd.concat([live, extra("fm_reduction")], ignore_index=True))
    assert errs == [] and not _has(warns, "W2")


def test_ca_duplicate_key_blocks():
    d = _three()
    live = pd.concat([d, d.iloc[[0]]], ignore_index=True)
    errs, _ = g.corp_actions_checks(live, d)
    assert _has(errs, "E6")


def test_ca_base_none():
    errs, _ = g.corp_actions_checks(_three(), None)
    assert errs == []


def test_gate_main_blocks_bad_corp_actions(tmp_path):
    base_d, live_d = tmp_path / "base", tmp_path / "live"
    base_d.mkdir()
    live_d.mkdir()
    base = _three()
    base.to_parquet(base_d / "corp_actions.parquet", index=False)
    live = pd.concat([base, _df([_row("1101", "2024-08-01", prev=None, ref=None, factor=0.0)])], ignore_index=True)
    live.to_parquet(live_d / "corp_actions.parquet", index=False)
    st = tmp_path / "st.json"
    assert g.main(["--base", str(base_d), "--live", str(live_d), "--status", str(st)]) == 1
    assert json.loads(st.read_text(encoding="utf-8"))["gate_ok"] is False


def _patch_events(monkeypatch, tmp_path):
    monkeypatch.setattr(se, "SH", tmp_path)
    monkeypatch.setattr(se, "FM_RED", tmp_path / "ev_fm_reduction.parquet")
    monkeypatch.setattr(se, "FM_RED_DONE", tmp_path / "ev_fm_reduction_done.json")
    monkeypatch.setattr(se, "OUT", tmp_path / "corp_actions.parquet")
    monkeypatch.setattr(se, "_fm", lambda *a, **k: [])
    monkeypatch.setattr(se.time, "sleep", lambda *_: None)


def test_fm_reduction_empty_keeps_old(monkeypatch, tmp_path):
    _patch_events(monkeypatch, tmp_path)
    _df([_row("2330", "2022-01-10", typ="cap_reduction", source="fm_reduction")]).to_parquet(se.FM_RED, index=False)
    se.FM_RED_DONE.write_text(json.dumps({"2330": "2026-10-05"}))
    se.fetch_fm_reduction(["2330"])
    assert len(pd.read_parquet(se.FM_RED)) == 1
    assert json.loads(se.FM_RED_DONE.read_text())["2330"] == "2026-10-05"


def test_fm_reduction_empty_keeps_out_only(monkeypatch, tmp_path):
    _patch_events(monkeypatch, tmp_path)
    ev = _row("2330", "2022-01-10", typ="cap_reduction", source="fm_reduction")
    _df([ev]).to_parquet(se.OUT, index=False)
    se.fetch_fm_reduction(["2330"])
    assert "2330" not in json.loads(se.FM_RED_DONE.read_text())
    out = se.build()
    assert ((out["ticker"] == "2330") & (out["source"] == "fm_reduction")).sum() == 1
