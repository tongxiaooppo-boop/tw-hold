"""個股查詢：已下市股票要標明、不給估值（bundle_data.listing_status / delisted_note）。"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import bundle_data as bd  # noqa: E402


def _universe(tmp_path, monkeypatch, df):
    p = tmp_path / "universe.parquet"
    df.to_parquet(p)
    monkeypatch.setattr(bd, "_dest", lambda name: p)


def test_listing_status_已下市與上市中(tmp_path, monkeypatch):
    _universe(tmp_path, monkeypatch, pd.DataFrame({
        "ticker": ["5371", "2330"], "stock_name": ["中光電", "台積電"],
        "listed": [False, True],
        "last_close_date": pd.to_datetime(["2026-08-21", "2026-12-04"])}))
    s = bd.listing_status("5371")
    assert s["listed"] is False and s["name"] == "中光電"
    assert s["last_close_date"] == pd.Timestamp("2026-08-21")
    assert bd.listing_status("2330")["listed"] is True


def test_listing_status_查不到或舊schema回None(tmp_path, monkeypatch):
    _universe(tmp_path, monkeypatch, pd.DataFrame({"ticker": ["2330"], "stock_name": ["台積電"]}))
    assert bd.listing_status("2330") is None      # 舊 schema 沒有 listed 欄
    assert bd.listing_status("9999") is None      # 名冊沒這檔
    monkeypatch.setattr(bd, "_dest", lambda name: tmp_path / "nope.parquet")
    assert bd.listing_status("2330") is None      # 缺檔


def test_delisted_note_只有明確下市才出字():
    assert bd.delisted_note("2330", None) == ""
    assert bd.delisted_note("2330", {"listed": True, "last_close_date": pd.NaT, "name": "台積電"}) == ""
    note = bd.delisted_note("5371", {"listed": False, "name": "中光電",
                                     "last_close_date": pd.Timestamp("2026-08-21")})
    assert "5371 中光電 已下市" in note and "2026-08-21" in note
    assert "已下市。" in bd.delisted_note("5371", {"listed": False, "name": "", "last_close_date": pd.NaT})
