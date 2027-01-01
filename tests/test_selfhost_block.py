"""C-D2：鉅額交易抓取／合併／扣減（全部假資料，不打網路）。"""
import sys
from pathlib import Path

import pandas as pd
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
import selfhost_block as sb  # noqa: E402
from selfhost_to_datapack import subtract_block  # noqa: E402

D1, D2, D0 = pd.Timestamp("2026-10-08"), pd.Timestamp("2026-10-09"), pd.Timestamp("2026-10-07")


def _blk(rows):
    return pd.DataFrame(rows, columns=["date", "ticker", "market", "block_volume"]).astype({"block_volume": "int64"})


def _st(rows):
    return pd.DataFrame(rows, columns=["date", "market", "status", "rows"]).astype({"rows": "int64"})


def test_parse_twse_新格式加總與總計():
    js = {"stat": "OK", "fields": ["證券代號", "證券名稱", "交易別", "成交股數"],
          "data": [["2330", "台積電", "配對", "1,000"], ["2330", "台積電", "逐筆", "500"], ["總計", "", "", "1,500"]]}
    df = sb.parse_twse(js, D1)
    assert len(df) == 1 and df.iloc[0]["ticker"] == "2330" and df.iloc[0]["block_volume"] == 1500
    assert df.iloc[0]["market"] == "TW"


def test_parse_twse_舊格式交割期別():
    js = {"stat": "OK", "fields": ["證券代號", "證券名稱", "交割期別", "成交股數", "成交價"],
          "data": [["1101", "台泥", "普通", "2,000", "30"]]}
    df = sb.parse_twse(js, D1)
    assert df.iloc[0]["block_volume"] == 2000


def test_parse_twse_無資料():
    assert sb.parse_twse({"stat": "很抱歉，沒有符合條件的資料!"}, D1).empty


def test_parse_twse_其他錯誤raise():
    with pytest.raises(ValueError):
        sb.parse_twse({"stat": "查詢過於頻繁"}, D1)


def test_parse_tpex_代號去空白():
    js = {"tables": [{"totalCount": 2, "fields": ["代號", "名稱", "成交股數"],
                      "data": [["3709  ", "鑫聯", "2,500,000"], ["3709", "鑫聯", "3,500,000"]]}]}
    df = sb.parse_tpex(js, D1)
    assert len(df) == 1 and df.iloc[0]["ticker"] == "3709" and df.iloc[0]["block_volume"] == 6_000_000
    assert df.iloc[0]["market"] == "TWO"


def test_merge_當天全集覆蓋():
    old = _blk([[D0, "A0", "TW", 1], [D1, "A", "TW", 5]])
    ost = _st([[D0, "TW", "ok", 1], [D1, "TW", "ok", 1]])
    res = {D1: {"TW": ("ok", _blk([[D1, "B", "TW", 7]]))}}
    blk, st = sb.merge(old, ost, res)
    assert sorted(blk[blk["date"] == D1]["ticker"]) == ["B"]
    assert (blk["date"] == D0).sum() == 1


def test_merge_單邊失敗保留舊列():
    old = _blk([[D1, "A", "TW", 5], [D1, "C", "TWO", 3]])
    ost = _st([[D1, "TW", "ok", 1], [D1, "TWO", "ok", 1]])
    res = {D1: {"TW": ("fail", _blk([])), "TWO": ("ok", _blk([[D1, "D", "TWO", 9]]))}}
    blk, st = sb.merge(old, ost, res)
    assert list(blk[blk["market"] == "TW"]["ticker"]) == ["A"]
    assert list(blk[blk["market"] == "TWO"]["ticker"]) == ["D"]
    s = st.set_index("market")["status"].to_dict()
    assert s == {"TW": "ok", "TWO": "ok"}


def _px(vol, mk="TWO", tk="3709"):
    return pd.DataFrame({"ticker": [tk], "date": [D1], "market": [mk], "volume": [float(vol)]})


def test_subtract_block_扣減與夾零():
    blk = _blk([[D1, "3709", "TWO", 6_000_000]])
    out, stats = subtract_block(_px(6_263_225), blk, None, "abc")
    assert out["volume"].iloc[0] == 263_225 and stats["applied"] and stats["rows"] == 1 and stats["clipped"] == 0
    assert stats["sha256"] == "abc"
    out, stats = subtract_block(_px(5_000_000), blk, None)
    assert out["volume"].iloc[0] == 0 and stats["clipped"] == 1


def test_subtract_block_分市場():
    blk = _blk([[D1, "3709", "TW", 6_000_000]])
    out, stats = subtract_block(_px(6_263_225, mk="TWO"), blk, None)
    assert out["volume"].iloc[0] == 6_263_225 and stats["rows"] == 0


def test_subtract_block_無檔不扣():
    px = _px(100)
    out, stats = subtract_block(px, None, None)
    assert stats == {"applied": False} and out["volume"].iloc[0] == 100


def test_subtract_block_列出待補日():
    px = pd.DataFrame({"ticker": ["2330"] * 3, "date": [D0, D1, D2], "market": ["TW"] * 3, "volume": [1.0, 2.0, 3.0]})
    st = _st([[D0, "TW", "ok", 1], [D1, "TW", "empty", 0], [D2, "TW", "fail", 0]])
    _, stats = subtract_block(px, _blk([]), st)
    assert stats["fail_dates"]["TW"] == ["2026-10-09"]
    assert stats["coverage"]["TW"] == ["2026-10-07", "2026-10-08"]
    _, stats = subtract_block(px, _blk([]), None)
    assert stats["fail_dates"] is None


def test_workflow_鉅額步驟():
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / "selfhost_datapack.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["build"]["steps"]
    names = [s.get("name", "") for s in steps]
    ib = next(i for i, n in enumerate(names) if n.startswith("鉅額交易"))
    ist = next(i for i, n in enumerate(names) if n.startswith("來源有沒有變"))
    assert ib < ist and steps[ib]["continue-on-error"] is True
    run = steps[ib]["run"]
    assert "set +e" in run and 'exit "$rc"' in run
    assert run.rindex("GITHUB_OUTPUT") < run.rindex('exit "$rc"')
    assert "block_changed" in steps[ist]["run"]
    same = next(s for s in steps if s.get("id") == "same")
    assert "block_changed" in same["run"]
    zipstep = next(s for s in steps if s.get("name") == "產 zip")
    assert "--block " in zipstep["run"]
    pub = next(s for s in steps if s.get("name", "").startswith("發佈"))
    assert "block_trades" in pub["run"] and "block_status" in pub["run"]


def test_subtract_block_早版量不扣():
    """16:08 抓的量本來就不含鉅額：manifest 列出的 (市場, 日) 不扣，其他日子照扣。"""
    blk = _blk([[D1, "3709", "TWO", 6_000_000]])
    out, stats = subtract_block(_px(263_225), blk, None, None, [f"TWO {D1.date()}"])
    assert out["volume"].iloc[0] == 263_225 and stats["rows"] == 0 and stats["prelim_not_subtracted"] == 1
    out, stats = subtract_block(_px(6_263_225), blk, None, None, [f"TW {D1.date()}", f"TWO {D2.date()}"])
    assert out["volume"].iloc[0] == 263_225 and stats["rows"] == 1 and stats["prelim_not_subtracted"] == 0
