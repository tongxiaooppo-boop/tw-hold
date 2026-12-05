import pandas as pd

from reference import revenue_merge as rm


def _mops(tmp_path, rows):
    pd.DataFrame(rows).to_parquet(tmp_path / "2026-10.parquet")


def test_mops_months_過濾未來與無效值(tmp_path):
    _mops(tmp_path, dict(code=["1101", "1102", "1103", "1104"], period=["2026-10"] * 4,
                         revenue=[10.0, 20.0, 0.0, float("nan")],
                         first_seen_at=pd.to_datetime(["2026-11-02", "2026-11-09", "2026-11-02", "2026-11-02"])))
    out = rm.mops_months(tmp_path, pd.Timestamp("2026-11-03"))
    assert out.ticker.tolist() == ["1101"]
    assert len(rm.mops_months(tmp_path)) == 2   # asof=None 不過濾日期，仍排除 0／NaN


def test_mops_months_目錄不存在回空表(tmp_path):
    out = rm.mops_months(tmp_path / "無")
    assert out.empty and list(out.columns) == rm.MOPS_COLS


def _long():
    return pd.DataFrame(dict(ticker=["2402"], month=["2026-09"], revenue=[110.0],
                             announced=pd.to_datetime(["2026-10-05"])))


def test_fill_missing_months_長表優先():
    mops = pd.DataFrame(dict(ticker=["2402"], month=["2026-09"], revenue=[999.0],
                             first_seen_at=pd.to_datetime(["2026-10-06 01:00"])))
    out, n = rm.fill_missing_months(_long(), mops)
    assert n == 0 and out.revenue.tolist() == [110.0]


def test_fill_missing_months_補缺月與announced():
    mops = pd.DataFrame(dict(ticker=["2402"], month=["2026-10"], revenue=[120.0],
                             first_seen_at=pd.to_datetime(["2026-11-03 04:30"])))
    long = _long()
    out, n = rm.fill_missing_months(long, mops)
    assert n == 1 and out.month.tolist() == ["2026-09", "2026-10"]
    assert out.announced.iloc[-1] == pd.Timestamp("2026-11-03")
    assert (out.dtypes == long.dtypes).all() and list(out.columns) == list(long.columns)


def test_bundle_data_revenue_補mops缺月(tmp_path, monkeypatch):
    from app import bundle_data as bd
    _mops(tmp_path, dict(code=["2402"], period=["2026-10"], revenue=[120.0],
                         first_seen_at=pd.to_datetime(["2026-11-03 04:30"])))
    monkeypatch.setattr(rm, "MOPS_DIR_DEFAULT", tmp_path)
    monkeypatch.setattr(bd, "_read", lambda *a, **k: _long())
    out = bd.revenue("2402")
    assert out.revenue.tolist() == [110.0, 120.0]
    assert out.month.iloc[-1] == pd.Timestamp("2026-10-01")


def _mops_nov(tmp_path):
    return pd.DataFrame(dict(code=["6844"], period=["2026-11"], revenue=[400000000.0],
                             revenue_prev_month=[315494000.0], revenue_last_year=[309982000.0],
                             first_seen_at=pd.to_datetime(["2026-12-02"])))


def test_mops_corrections_只用最新一期(tmp_path):
    pd.DataFrame(dict(code=["1101"], period=["2026-10"], revenue=[5.0], revenue_prev_month=[1.0],
                      revenue_last_year=[2.0], first_seen_at=pd.to_datetime(["2026-11-02"]))
                 ).to_parquet(tmp_path / "2026-10.parquet")
    _mops_nov(tmp_path).to_parquet(tmp_path / "2026-11.parquet")
    (tmp_path / "runs.csv").write_text("x\n")
    out = rm.mops_corrections(tmp_path)
    got = {(t, m): v for t, m, v in zip(out.ticker, out.month, out.revenue)}
    assert got == {("6844", "2026-10"): 315494000, ("6844", "2025-11"): 309982000}


def test_mops_corrections_asof過濾(tmp_path):
    _mops_nov(tmp_path).to_parquet(tmp_path / "2026-11.parquet")
    assert rm.mops_corrections(tmp_path, pd.Timestamp("2026-12-01")).empty


def test_apply_corrections_只改既有鍵():
    long = pd.DataFrame(dict(ticker=["6844", "6844"], month=["2025-11", "2026-10"],
                             revenue=[280827000.0, 315494000.0],
                             announced=pd.to_datetime(["2025-12-05", "2026-11-05"])))
    corr = pd.DataFrame(dict(ticker=["6844"] * 3, month=["2025-11", "2026-10", "2025-12"],
                             revenue=[309982000.0, 315494000.0, 1.0]))
    out, ch = rm.apply_corrections(long, corr)
    assert ch == [dict(ticker="6844", month="2025-11", old=280827000.0, new=309982000.0)]
    assert len(out) == 2 and out.revenue.tolist() == [309982000.0, 315494000.0]
    assert (out.dtypes == long.dtypes).all() and list(out.columns) == list(long.columns)


def test_apply_corrections_容差內不改():
    long = pd.DataFrame(dict(ticker=["1101"], month=["2026-10"], revenue=[1000.0]))
    corr = pd.DataFrame(dict(ticker=["1101"], month=["2026-10"], revenue=[1000.5]))
    out, ch = rm.apply_corrections(long, corr)
    assert ch == [] and out.revenue.tolist() == [1000.0]
