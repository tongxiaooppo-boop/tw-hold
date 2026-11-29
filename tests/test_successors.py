"""reference/successors.py 測試（框架 Opus 2026-11-29；Sonnet 填本體，不得改名或刪除）。

預期值：
- test_splice_drops_shell_rows：new 有 2025Q3、2025Q4（eps NaN、只有權益）與 2026Q3（eps 0.03），old 有 2024Q1..2026Q2
  → 2024Q1..2026Q3，2025Q3/Q4 是前身的值，新代號空殼列不在。
- test_splice_prepends_old_before_first_new：old 2025Q1..2026Q2、new 2026Q2..2026Q3
  → 2025Q1..2026Q3 共 7 季；2026Q2 用 new 的值；ticker 全部是新代號。
- test_splice_no_gap_fill：new 有 2026Q1、2026Q3（缺 2026Q2），old 有 2026Q2 → 2026Q2 不補（只接 new 第一筆之前）。
- test_splice_new_empty_takes_all_old：new 空 → old 全部、ticker 換新代號。
- test_splice_ratio_scales_per_share_only：ratio=2 → 接上的 eps 減半、revenue 不變；new 列不變。
- test_splice_keeps_suffix：old ticker "5371.TWO" → 接上的列 "3718.TWO"。
- test_splice_month_strings：key＝"YYYY-MM" 字串可比較，輸出仍是字串。
- test_apply_panel_keeps_old_rows：前身 5371 的原列筆數不變。
- test_apply_panel_untouched_without_old：表裡沒有 5371 → 結果與輸入等值。
- test_predecessor_lookup：predecessor("3718.TWO").old == "5371"；predecessor("2330") is None。
- test_load_quarterly_3718_real（真資料，本機 data/upstream 沒有就 skip）：
  load_quarterly(live=True) 的 3718 最近 4 季＝2025Q4..2026Q3、eps 合計 0.04（0.51−0.30−0.20+0.03）。
- test_holdco_pending_before_deadline：2881、q 最新 2026Q2、asof 2026-11-29 → warn「財報未到」，
  why＝"2026Q3 財報法定期限 11/30，目前用到 2026Q2"。
- test_holdco_pending_after_deadline：同上 asof 2026-12-02 → why＝"2026Q3 財報已過法定期限 11/30 還沒進來，目前用到 2026Q2"。
- test_holdco_pending_none：2881 已有 2026Q3 → None；非金控 2801 → None；asof 2026-11-10（一般期限 11/14 前）→ None。
"""
import pandas as pd
import pytest

from reference import successors as sc


def _q(ticker, periods, eps0=1.0, rev=100.0):
    return pd.DataFrame({"ticker": ticker, "period_end": pd.to_datetime(periods),
                         "eps": [eps0 + i for i in range(len(periods))],
                         "revenue": rev})


OLD_P = ["2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30"]
NEW_P = ["2026-06-30", "2026-09-30"]


def test_splice_prepends_old_before_first_new():
    old, new = _q("5371", OLD_P), _q("3718", NEW_P, eps0=50.0)
    out = sc.splice(new, old, "period_end", ("eps",), 1.0, "3718")
    assert len(out) == 7
    assert list(out["period_end"]) == list(pd.to_datetime(OLD_P + ["2026-09-30"]))
    assert (out["ticker"] == "3718").all()
    assert out.loc[out["period_end"] == "2026-06-30", "eps"].iloc[0] == 50.0
    assert list(out.index) == list(range(7))


def test_splice_drops_shell_rows():
    old = _q("5371", pd.period_range("2024Q1", "2026Q2", freq="Q").end_time.normalize())
    new = pd.DataFrame({"ticker": "3718", "period_end": pd.to_datetime(["2025-09-30", "2025-12-31", "2026-09-30"]),
                        "eps": [float("nan"), float("nan"), 0.03], "equity_parent": 5.0})
    out = sc.splice(new, old, "period_end", ("eps",), 1.0, "3718")
    assert list(out["period_end"]) == list(pd.period_range("2024Q1", "2026Q2", freq="Q").end_time.normalize())         + [pd.Timestamp("2026-09-30")]
    assert len(out) == 11 and (out["ticker"] == "3718").all()
    q34 = out[out["period_end"].isin(pd.to_datetime(["2025-09-30", "2025-12-31"]))]
    assert q34["eps"].notna().all() and q34["revenue"].notna().all()
    assert out["eps"].iloc[-1] == 0.03


def test_splice_no_gap_fill():
    old = _q("5371", ["2026-03-31", "2026-06-30"])
    new = _q("3718", ["2026-03-31", "2026-09-30"])
    out = sc.splice(new, old, "period_end", ("eps",), 1.0, "3718")
    assert list(out["period_end"]) == list(pd.to_datetime(["2026-03-31", "2026-09-30"]))


def test_splice_new_empty_takes_all_old():
    old = _q("5371", OLD_P)
    out = sc.splice(_q("3718", []), old, "period_end", ("eps",), 1.0, "3718")
    assert len(out) == 6
    assert (out["ticker"] == "3718").all()


def test_splice_ratio_scales_per_share_only():
    old, new = _q("5371", OLD_P, eps0=4.0, rev=100.0), _q("3718", NEW_P, eps0=9.0)
    out = sc.splice(new, old, "period_end", ("eps",), 2.0, "3718")
    first = out.iloc[0]
    assert first["eps"] == 2.0 and first["revenue"] == 100.0
    assert list(out["eps"].iloc[-2:]) == [9.0, 10.0]


def test_splice_keeps_suffix():
    old, new = _q("5371.TWO", OLD_P), _q("3718.TWO", NEW_P)
    out = sc.splice(new, old, "period_end", ("eps",), 1.0, "3718")
    assert (out["ticker"] == "3718.TWO").all()


def test_splice_month_strings():
    old = pd.DataFrame({"ticker": "5371", "month": ["2026-05", "2026-06", "2026-07"], "revenue": 1.0})
    new = pd.DataFrame({"ticker": "3718", "month": ["2026-07", "2026-08"], "revenue": 2.0})
    out = sc.splice(new, old, "month", (), 1.0, "3718")
    assert list(out["month"]) == ["2026-05", "2026-06", "2026-07", "2026-08"]
    assert all(isinstance(m, str) for m in out["month"])


def test_apply_panel_keeps_old_rows():
    df = pd.concat([_q("5371", OLD_P), _q("3718", NEW_P), _q("2330", NEW_P)], ignore_index=True)
    out = sc.apply_panel(df, "period_end", ("eps",))
    assert (out["ticker"] == "5371").sum() == 6
    assert (out["ticker"] == "3718").sum() == 7
    assert (out["ticker"] == "2330").sum() == 2


def test_apply_panel_untouched_without_old():
    df = pd.concat([_q("3718", NEW_P), _q("2330", NEW_P)], ignore_index=True)
    out = sc.apply_panel(df, "period_end", ("eps",))
    pd.testing.assert_frame_equal(out, df)


def test_predecessor_lookup():
    assert sc.predecessor("3718.TWO").old == "5371"
    assert sc.predecessor("2330") is None


def test_load_quarterly_3718_real():
    from reference import loader
    try:
        q = loader.load_quarterly(live=True)
    except (OSError, FileNotFoundError, ValueError, KeyError):
        pytest.skip("本機 data/upstream 讀不到 income／balance／cashflow")
    q = q[q["ticker"].astype(str).str.split(".").str[0] == "3718"].sort_values("period_end")
    if q.empty:
        pytest.skip("本機沒有 3718 財報")
    last4 = q.tail(4)
    assert [str(p) for p in last4["period_end"].dt.to_period("Q")] == ["2025Q4", "2026Q1", "2026Q2", "2026Q3"]
    assert last4["eps"].sum() == pytest.approx(0.04, abs=1e-6)


def _fq(*periods):
    return pd.DataFrame({"ticker": "2881", "period_end": pd.to_datetime(list(periods)), "eps": 1.0})


Q2 = ("2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30")


def test_holdco_pending_before_deadline():
    from screener import detect as dt
    c = dt.holdco_pending("2881", _fq(*Q2), pd.Timestamp("2026-11-29"))
    assert c is not None and c.level == "warn" and c.name == "財報未到" and c.group == "data"
    assert c.why == "2026Q3 財報法定期限 11/30，目前用到 2026Q2"


def test_holdco_pending_after_deadline():
    from screener import detect as dt
    c = dt.holdco_pending("2881", _fq(*Q2), pd.Timestamp("2026-12-02"))
    assert c is not None
    assert c.why == "2026Q3 財報已過法定期限 11/30 還沒進來，目前用到 2026Q2"


def test_holdco_pending_none():
    from screener import detect as dt
    assert dt.holdco_pending("2881", _fq(*Q2, "2026-09-30"), pd.Timestamp("2026-11-29")) is None
    q = _fq(*Q2).assign(ticker="2801")
    assert dt.holdco_pending("2801", q, pd.Timestamp("2026-11-29")) is None
    assert dt.holdco_pending("2881", _fq(*Q2), pd.Timestamp("2026-11-10")) is None


def test_splice_keeps_shell_rows_after_cutoff():
    """Opus 驗收補：截止點之後只有資產負債表的季（eps NaN）照留。"""
    from reference import successors as sc
    q = lambda *a: [pd.Timestamp(x) for x in a]
    new = pd.DataFrame({"ticker": "3718", "period_end": q("2025-09-30", "2026-09-30", "2026-12-31"),
                        "eps": [float("nan"), 0.03, float("nan")], "equity": [1.0, 2.0, 3.0]})
    old = pd.DataFrame({"ticker": "5371", "period_end": q("2025-09-30", "2026-06-30"),
                        "eps": [0.24, -0.2], "equity": [9.0, 9.0]})
    out = sc.splice(new, old, "period_end", ("eps",), 1.0, "3718")
    assert [str(x.date()) for x in out["period_end"]] == ["2025-09-30", "2026-06-30", "2026-09-30", "2026-12-31"]
    assert out["eps"].iloc[0] == 0.24 and out["equity"].iloc[-1] == 3.0
