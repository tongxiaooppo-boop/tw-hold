"""階段 B 共用完整度檢查（completeness.py）。兩 repo 測試內容相同，只有 import 那行不同。"""
from pathlib import Path

import pandas as pd
import pytest

from reference import completeness as cp

ROOT = Path(__file__).resolve().parents[1]


def test_count_drop_triggers_and_message():
    fs = cp.count_vs_prev("月營收", 812, 1950)
    assert len(fs) == 1 and fs[0].check == "count_drop" and fs[0].level == "red"
    assert "812" in fs[0].detail and "1,950" in fs[0].detail and "58%" in fs[0].detail


def test_count_ok_or_no_baseline():
    assert cp.count_vs_prev("x", 1600, 1950) == []          # 少 18% < 20%
    assert cp.count_vs_prev("x", 0, None) == []
    assert cp.count_vs_prev("x", 0, 3) == []                 # 基準太小不判
    assert cp.count_vs_prev("x", 0, 5)[0].check == "count_drop"


def test_groups_whole_group_missing():
    fs = cp.groups_vs_prev("月營收", {"上市": 1000}, {"上市": 1000, "上市／KY": 58, "上櫃／KY": 3})
    assert [f.detail for f in fs] == ["上市／KY 本次 0 家，上一期 58 家（門檻 90%）"]


def test_groups_ratio_boundary():
    assert cp.groups_vs_prev("x", {"a": 90}, {"a": 100}) == []     # 剛好 90% 不算
    assert len(cp.groups_vs_prev("x", {"a": 89}, {"a": 100})) == 1


def test_field_coverage_and_missing_column():
    df = pd.DataFrame({"revenue": [1, None, None, None], "eps": [1, 2, 3, 4]})
    fs = cp.field_coverage("財報", df, ["revenue", "eps", "roe"])
    assert [f.detail for f in fs] == ["欄位 revenue 有值 25%（門檻 50%）", "缺欄位 roe"]
    assert cp.field_coverage("財報", df.iloc[0:0], ["revenue"]) == []


def test_field_regressions_counts_only_old_value_lost():
    old = pd.DataFrame({"ticker": ["2330", "2317", "1101"], "ni": [1.0, 2.0, None]})
    new = pd.DataFrame({"ticker": ["2330", "2317", "1101", "9999"], "ni": [None, 2.5, None, None]})
    fs = cp.field_regressions("財報快線", old, new, "ticker", ["ni", "absent"])
    assert [f.detail for f in fs] == ["欄位 ni 有 1 檔舊值被蓋成空白（例 2330）"]
    assert cp.field_regressions("財報快線", None, new, "ticker", ["ni"]) == []


def test_date_gaps_lists_first_five():
    exp = pd.bdate_range("2026-12-01", "2026-12-10")       # 8 個平日
    fs = cp.date_gaps("三大法人", ["2026-12-01", "2026-12-10"], exp)
    assert fs[0].detail == ("缺 6 天：2026-12-02、2026-12-03、2026-12-04、2026-12-07、2026-12-08…等")
    assert cp.date_gaps("三大法人", exp, exp) == []


def test_staleness_trading_days_and_calendar_days():
    exp = pd.bdate_range("2026-12-01", "2026-12-07")       # 12/1–12/4、12/7
    fs = cp.staleness("籌碼", "2026-12-02", "2026-12-07", max_lag=1, expected=exp)
    assert fs[0].detail == "截止 2026-12-02，落後 3 個交易日（容許 1）" and fs[0].level == "block"
    assert cp.staleness("籌碼", "2026-12-04", "2026-12-07", max_lag=1, expected=exp) == []
    assert cp.staleness("籌碼", "2026-12-04", "2026-12-07", max_lag=2)[0].detail.endswith("落後 3 天（容許 2）")
    assert cp.staleness("籌碼", None, "2026-12-07", max_lag=1)[0].detail == "讀不到截止日"


def test_guarded_turns_exception_into_finding():
    def boom():
        raise KeyError("period")
    fs = cp.guarded("健康檢查", boom)
    assert fs[0].check == "crash" and fs[0].level == "red" and "KeyError" in fs[0].detail
    assert cp.guarded("x", lambda: []) == []


def test_failed_helper():
    fs = cp.failed("月營收 TPEX", "抓取失敗：HTTP 503")
    assert fs[0].check == "fail" and fs[0].level == "red" and fs[0].detail == "抓取失敗：HTTP 503"


def test_ledger_skipped_outside_ci(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPLETENESS_FLAG", str(tmp_path / "flag"))
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("COMPLETENESS_LEDGER_LOCAL", raising=False)
    cp.report(cp.failed("x", "y"), ledger=tmp_path / "ledger.csv")
    assert not (tmp_path / "ledger.csv").exists() and (tmp_path / "flag").exists()
    monkeypatch.setenv("COMPLETENESS_LEDGER_LOCAL", "1")
    cp.report(cp.failed("x", "y"), ledger=tmp_path / "ledger.csv")
    assert (tmp_path / "ledger.csv").exists()


def test_bad_level_rejected():
    with pytest.raises(ValueError):
        cp.count_vs_prev("x", 0, 100, level="yellow")


def test_counts_state_roundtrip(tmp_path):
    p = tmp_path / "s" / "counts.json"
    assert cp.load_counts(p) == {}
    cp.save_counts(p, {"上櫃": 800, "上市": 1000})
    assert cp.load_counts(p) == {"上市": 1000, "上櫃": 800}
    p.write_text("{壞", encoding="utf-8")
    assert cp.load_counts(p) == {}


def test_report_ledger_flag_summary_and_finish(tmp_path, monkeypatch, capsys):
    flag, summ = tmp_path / "flag", tmp_path / "summary.md"
    monkeypatch.setenv("COMPLETENESS_FLAG", str(flag))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summ))
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cp.finish() == 0
    w = cp.count_vs_prev("集保", 0, 100, level="warn")
    cp.report(w, ledger=tmp_path / "ledger.csv", now=pd.Timestamp("2026-12-07 16:43:05"))
    assert not flag.exists()                                   # warn 不標紅
    cp.report(cp.count_vs_prev("月營收", 0, 100), ledger=tmp_path / "ledger.csv",
              now=pd.Timestamp("2026-12-07 16:44:00"))
    led = pd.read_csv(tmp_path / "ledger.csv", dtype=str)
    assert list(led.columns) == cp.LEDGER_COLUMNS and len(led) == 2
    assert led.iloc[1].tolist()[:5] == ["2026-12-07 16:44:00", "42", "月營收", "count_drop", "red"]
    out = capsys.readouterr().out
    assert "::warning::【集保】" in out and "::error::【月營收】" in out
    assert "| 月營收 | count_drop | red |" in summ.read_text(encoding="utf-8")
    assert cp.finish() == 1


def test_report_empty_does_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPLETENESS_FLAG", str(tmp_path / "flag"))
    cp.report([], ledger=tmp_path / "ledger.csv")
    assert not (tmp_path / "flag").exists() and not (tmp_path / "ledger.csv").exists()


def test_與tw_swing逐字相同():
    other = ROOT.parent / "tw-swing" / "src" / "twswing" / "data" / "completeness.py"
    if not other.exists():
        pytest.skip("tw-swing 不在")
    mine = (ROOT / "reference" / "completeness.py").read_text(encoding="utf-8")
    assert mine == other.read_text(encoding="utf-8")
