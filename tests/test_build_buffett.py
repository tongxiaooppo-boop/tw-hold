"""build_buffett.py：3 檔假資料（全過／資本支出過高／只有 5 年）。"""
import json

import pandas as pd

import build_buffett as bb

END = 2025
YRS = list(range(END - 9, END + 1))


def _mk(ticker, years=YRS, eps_fn=lambda i: 1.0 + 0.1 * i, capex=-30.0):
    inc, bal, cf = [], [], []
    for i, y in enumerate(years):
        for m in ("03-31", "06-30", "09-30", "12-31"):
            inc.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-{m}"), eps=eps_fn(i),
                            equity_parent=30.0, net_income=30.0, gross_profit=40.0, revenue=100.0))
    for y in [years[0] - 1] + list(years):
        bal.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-12-31"), equity_parent=400.0,
                        equity=400.0, total_liabilities=300.0, total_assets=1000.0))
        cf.append(dict(ticker=ticker, period_end=pd.Timestamp(f"{y}-12-31"), ocf=150.0, capex=capex))
    return pd.DataFrame(inc), pd.DataFrame(bal), pd.DataFrame(cf)


def _setup(tmp_path, monkeypatch, with_dec=True):
    up, de = tmp_path / "up", tmp_path / "derived"
    up.mkdir()
    de.mkdir()
    parts = [_mk("1111.TW"), _mk("2222.TW", capex=-200.0), _mk("3333.TW", years=YRS[-5:])]
    inc, bal, cf = (pd.concat(x, ignore_index=True) for x in zip(*parts))
    if not with_dec:
        inc = inc[inc["period_end"].dt.strftime("%m-%d") != "12-31"]
    inc.to_parquet(up / "income.parquet")
    bal.to_parquet(up / "balance.parquet")
    cf.to_parquet(up / "cashflow.parquet")
    pd.DataFrame([dict(ticker=t, stock_name=n, industry="電子零組件業")
                  for t, n in (("1111.TW", "甲"), ("2222.TW", "乙"), ("3333.TW", "丙"))]).to_parquet(up / "universe.parquet")
    (de / "stock_class.json").write_text(json.dumps({"stocks": []}), encoding="utf-8")
    monkeypatch.setattr(bb, "UPSTREAM", up)
    monkeypatch.setattr(bb, "DERIVED", de)
    monkeypatch.setattr(bb, "_make_bundle", lambda: object())
    monkeypatch.setattr(bb, "_card_prices", lambda code, asof, cls_by, bundle: dict(
        price=90.0, px_date="2026-12-05", cheap=80.0, fair=100.0, dear=120.0, group="一般", why=""))
    import app.val_inputs as vi
    monkeypatch.setattr(vi, "ensure_multiples", lambda: None)
    return de


def test_build_三檔(tmp_path, monkeypatch):
    de = _setup(tmp_path, monkeypatch)
    assert bb.main(["--asof", "2026-12-05"]) == 0
    chk = json.loads((de / "buffett_checks.json").read_text(encoding="utf-8"))
    assert len(chk["stocks"]) == 3
    assert sum(1 for s in chk["stocks"].values() if s["certified"]) == 1
    assert chk["stocks"]["1111"]["certified"] is True
    assert chk["stocks"]["2222"]["certified"] is False
    assert chk["stocks"]["3333"]["total"] == 0 and chk["stocks"]["3333"]["rows"] == []
    assert "built_at" not in chk and "asof" not in chk
    lst = json.loads((de / "buffett_list.json").read_text(encoding="utf-8"))
    assert len(lst["rows"]) == 1 and lst["certified_n"] == 1
    assert lst["rows"][0]["ticker"] == "1111"
    assert abs(lst["rows"][0]["gap"] - (-0.1)) < 1e-9


def test_build_輸出穩定(tmp_path, monkeypatch):
    de = _setup(tmp_path, monkeypatch)
    assert bb.main([]) == 0
    first = (de / "buffett_checks.json").read_bytes()
    assert bb.main([]) == 0
    assert (de / "buffett_checks.json").read_bytes() == first


def test_build_沒有年度資料不覆寫(tmp_path, monkeypatch):
    de = _setup(tmp_path, monkeypatch, with_dec=False)
    (de / "buffett_checks.json").write_text("OLD", encoding="utf-8")
    assert bb.main([]) == 1
    assert (de / "buffett_checks.json").read_text(encoding="utf-8") == "OLD"
