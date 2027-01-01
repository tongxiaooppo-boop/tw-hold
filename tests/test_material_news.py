"""reference/material_news.py＋scripts/collect_material_news.py 的測試（不連網，fetch 一律注入假的）。"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from reference import material_news as mn  # noqa: E402
import collect_material_news as cmn  # noqa: E402

TWSE_ROW = {"出表日期": "1151201", "發言日期": "1151130", "發言時間": "91022", "公司代號": "4977", "公司名稱": "眾達-KY",
            "主旨 ": "代子公司…\r\n董事會決議…", "符合條款": "第14款", "事實發生日": "1151130", "說明": "內文"}
TPEX_ROW = {"Date": "1151130", "發言日期": "1151129", "發言時間": "70004", "SecuritiesCompanyCode": "3489", "CompanyName": "長耀地產",
            "主旨": "公告本公司名稱…", "符合條款": "第53款", "事實發生日": "1151103", "說明": "內文"}


def _df(rows):
    return pd.DataFrame(rows, columns=mn.COLS)


def test_roc_to_iso():
    assert mn.roc_to_iso("1151130") == "2026-11-30"
    assert mn.roc_to_iso("991231") == "2010-12-31"
    assert mn.roc_to_iso("1150231") is None
    assert mn.roc_to_iso(None) is None


def test_hms():
    assert mn.hms("91022") == "09:10:22"
    assert mn.hms("101052") == "10:10:52"


def test_norm_subject():
    assert mn.norm_subject("a\r\nb  c ") == "a b c"


def test_parse_twse_trailing_space_key():
    d = mn.parse_twse([TWSE_ROW])
    r = d.iloc[0]
    assert r["subject"] == "代子公司… 董事會決議…" and r["market"] == "twse" and r["stock_id"] == "4977"
    assert r["date"] == "2026-11-30" and r["time"] == "09:10:22" and r["fact_date"] == "2026-11-30"
    assert r["source"] == "twse_openapi" and r["clause"] == "第14款"


def test_parse_tpex():
    r = mn.parse_tpex([TPEX_ROW]).iloc[0]
    assert r["stock_id"] == "3489" and r["market"] == "tpex" and r["date"] == "2026-11-29" and r["time"] == "07:00:04"
    assert r["source"] == "tpex_openapi"


def test_read_tsd_filters_market_and_since(tmp_path):
    (tmp_path / "2026.csv").write_text(
        "date,time,stock_id,name,market,serial,subject\n"
        "2026-01-01,00:03:13,4116,明基醫,otc,1,公告A\n"
        "2026-01-02,08:00:00,2330,台積電,sii,1,公告B\n"
        "2026-01-02,08:00:00,9999,興櫃,rotc,1,公告C\n"
        "2026-01-02,08:00:00,8888,公開,pub,1,公告D\n"
        "2025-01-01,08:00:00,1101,台泥,sii,1,公告E\n", encoding="utf-8")
    d = mn.read_tsd(tmp_path, "2025-12-01")
    assert len(d) == 2 and set(d["market"]) == {"twse", "tpex"}
    assert d["clause"].isna().all() and (d["source"] == "tsd").all()


def test_merge_dedup_prefers_openapi():
    a = _df([["2026-11-30", "09:10:22", "4977", "眾達", "twse", "代子公司 董事會", None, None, "tsd"]])
    b = _df([["2026-11-30", "09:10:22", "4977", "眾達", "twse", "代子公司  董事會", "第14款", "2026-11-30", "twse_openapi"]])
    m = mn.merge(a, [b], "2026-12-01")
    assert len(m) == 1 and m.iloc[0]["source"] == "twse_openapi" and m.iloc[0]["clause"] == "第14款"


def test_merge_prunes_old():
    d = _df([["2025-11-30", "09:00:00", "1101", "台泥", "twse", "舊", None, None, "tsd"],
             ["2025-12-01", "09:00:00", "1101", "台泥", "twse", "新", None, None, "tsd"]])
    m = mn.merge(None, [d], "2026-12-01")
    assert list(m["date"]) == ["2025-12-01"]


def test_cli_require_existing_no_file(tmp_path):
    out = tmp_path / "m.parquet"
    assert cmn.main(["--out", str(out), "--require-existing", "--today", "2026-12-01"]) == 1
    assert not out.exists()


def test_cli_both_fetch_fail(tmp_path, monkeypatch):
    out = tmp_path / "m.parquet"
    _df([["2026-11-30", "09:00:00", "1101", "台泥", "twse", "舊", None, None, "tsd"]]).to_parquet(out, index=False)
    before = out.read_bytes()

    def boom(url, *a, **k):
        raise OSError("斷線")
    monkeypatch.setattr(mn, "fetch_json", boom)
    assert cmn.main(["--out", str(out), "--today", "2026-12-01"]) == 1
    assert out.read_bytes() == before


def test_cli_one_fetch_fail_still_writes(tmp_path, monkeypatch):
    out = tmp_path / "m.parquet"
    _df([["2026-11-30", "09:00:00", "1101", "台泥", "twse", "舊", None, None, "tsd"]]).to_parquet(out, index=False)

    def fake(url, *a, **k):
        if url == mn.TWSE_URL:
            raise OSError("斷線")
        return [TPEX_ROW]
    monkeypatch.setattr(mn, "fetch_json", fake)
    gho = tmp_path / "gho"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gho))
    assert cmn.main(["--out", str(out), "--today", "2026-12-01"]) == 0
    assert len(pd.read_parquet(out)) == 2
    assert gho.read_text(encoding="utf-8") == "failed=TWSE\n"          # 存檔上傳完才由 workflow 變紅


def test_missing_days_16點後才算昨天():
    from datetime import datetime
    have = _df([[d, "09:00:00", "1101", "台泥", m, "x", None, None, "t"]
                for d, m in (("2026-12-31", "twse"), ("2026-12-30", "twse"), ("2026-12-30", "tpex"))])
    assert mn.missing_days(have, datetime(2027, 1, 1, 16, 23), lookback=2) == ["2026-12-31 tpex"]
    assert mn.missing_days(have, datetime(2027, 1, 1, 9, 53), lookback=1) == []                      # 上櫃還沒換日，不報 12/31
    assert mn.missing_days(have.iloc[0:0], datetime(2026, 12, 28, 23, 43), lookback=1) == ["2026-12-27 tpex", "2026-12-27 twse"]   # 週日也查


def test_只有_material_news_yml_寫重大訊息():
    wf = ROOT / ".github" / "workflows"
    w = [p.name for p in wf.glob("*.yml") if "collect_material_news.py" in p.read_text(encoding="utf-8")]
    assert w == ["material_news.yml"]
    y = (wf / "material_news.yml").read_text(encoding="utf-8")
    assert "--require-existing" in y and "group: material-news" in y and "source:" in y
