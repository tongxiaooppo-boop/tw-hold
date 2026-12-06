"""官方休市日曆共用模組（K30）。"""
from __future__ import annotations

import json
from datetime import date

from reference import trading_calendar as tc

ROWS = [
    {"Name": "國慶日", "Date": "1151009", "Weekday": "五"},
    {"Name": "農曆春節前最後交易日", "Date": "1150211", "Weekday": "三"},
    {"Name": "國曆新年開始交易日", "Date": "1150102", "Weekday": "五"},
]


def test_closed_dates_與guard相同():
    c = tc.closed_dates(ROWS)
    assert c == {date(2026, 10, 9)}


def test_save_closed_只增不減(tmp_path):
    p = tmp_path / "c.json"
    assert tc.save_closed({date(2026, 10, 9)}, p) == 1
    assert tc.save_closed({date(2027, 1, 1)}, p) == 2
    assert tc.save_closed(set(), p) == 2
    assert json.loads(p.read_text(encoding="utf-8"))["closed"] == ["2026-10-09", "2027-01-01"]
    assert tc.load_closed(p) == {date(2026, 10, 9), date(2027, 1, 1)}


def test_load_closed_壞檔回空(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("not json", encoding="utf-8")
    assert tc.load_closed(p) == set()
    assert tc.load_closed(tmp_path / "none.json") == set()


def test_main_抓不到exit0(monkeypatch, tmp_path):
    p = tmp_path / "c.json"
    monkeypatch.setattr(tc, "CAL_FILE", p)
    monkeypatch.setattr(tc, "fetch_closed", lambda: None)
    assert tc.main() == 0
    assert not p.exists()
