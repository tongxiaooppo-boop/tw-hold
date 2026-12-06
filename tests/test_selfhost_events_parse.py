"""T-072/T-073：事件日期容錯、停止買賣日保留。"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import selfhost_events as se  # noqa: E402

FIELDS = ["恢復買賣日期", "股票代號", "停止買賣前收盤價格", "恢復買賣參考價", "減資原因"]


def _tbl(rows, fields=FIELDS):
    return {"fields": fields, "data": rows}


def test_日期壞一列不中斷():
    t = _tbl([["115/01/13", "2330", "100", "50", "x"],
              ["115年13月99日", "2317", "100", "50", "x"],
              ["115/01/14", "2454", "100", "50", "x"]])
    problems: list = []
    out = se._parse_action_table(t, "twse_par", "par_change", "TW", ("恢復買賣參考價",), problems)
    assert len(out) == 2
    assert any("日期無法解析 1 列" in p for p in problems)


def test_roc_or_none_格式():
    assert se._roc_or_none("115/01/13") == pd.Timestamp(2026, 1, 13)
    assert se._roc_or_none("1150113") == pd.Timestamp(2026, 1, 13)
    assert se._roc_or_none("115年1月13日") == pd.Timestamp(2026, 1, 13)
    assert se._roc_or_none("abc") is None
    assert se._roc_or_none("") is None


def test_detail有halt_date():
    f = FIELDS + ["停止買賣日期"]
    t = _tbl([["115/03/10", "2330", "100", "50", "x", "115/03/02"]], f)
    out = se._parse_action_table(t, "twse_par", "par_change", "TW", ("恢復買賣參考價",))
    assert json.loads(out[0]["detail"])["halt_date"] == "2026-03-02"


def test_沒有停牌欄不報錯():
    t = _tbl([["115/03/10", "2330", "100", "50", "x"]])
    out = se._parse_action_table(t, "twse_par", "par_change", "TW", ("恢復買賣參考價",))
    assert len(out) == 1
    assert "halt_date" not in json.loads(out[0]["detail"])
