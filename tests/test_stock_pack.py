"""app/stock_pack.py 的測試（框架 Opus 2026-11-30；實作者不得改測試名稱與預期值，可補測試）。"""
from __future__ import annotations

import io
import json
import os
import time
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from app import stock_pack as sp

REPO = Path(__file__).resolve().parents[1]
HAS_BUNDLE = (REPO / "data" / "upstream" / "prices_adj.parquet").exists()
NOW = datetime(2026, 11, 30, 18, 0, tzinfo=sp.TPE)


def test_industry_index_copied():
    assert len(sp.INDUSTRY_INDEX) == 32
    assert sp.INDUSTRY_INDEX[("twse", "其他電子業")] == "其他電子類指數"
    assert all(m == "twse" for m, _ in sp.INDUSTRY_INDEX)


def test_to_zip_deterministic():
    files = {"b/x.csv": b"1", "a.json": "中".encode("utf-8")}
    z1 = sp.to_zip(files)
    time.sleep(1.1)
    z2 = sp.to_zip(dict(reversed(list(files.items()))))
    assert z1 == z2
    with zipfile.ZipFile(io.BytesIO(z1)) as z:
        assert z.namelist() == ["a.json", "b/x.csv"]
        assert z.read("a.json").decode("utf-8") == "中"


def test_zip_name():
    assert sp.zip_name("2317", NOW) == "2317_20261130.zip"


def test_ensure_derived_refresh(tmp_path):
    calls = []

    def fake(url, dest):
        calls.append(url.rsplit("/", 1)[1])
        Path(dest).write_bytes(b"x")

    got = sp.ensure_derived(tmp_path, fetch=fake)
    assert sorted(calls) == sorted(sp.DERIVED_PARQUETS) and all(got.values())
    calls.clear()
    sp.ensure_derived(tmp_path, fetch=fake)            # 剛抓過 → 不重抓
    assert calls == []
    old = time.time() - (sp.REFRESH_HOURS * 3600 + 60)
    os.utime(tmp_path / "factors_value.parquet", (old, old))
    sp.ensure_derived(tmp_path, fetch=fake)            # 過期 → 只重抓那一檔
    assert calls == ["factors_value.parquet"]


def test_ensure_derived_keeps_old_on_failure(tmp_path):
    p = tmp_path / "factors_value.parquet"
    p.write_bytes(b"old")
    old = time.time() - (sp.REFRESH_HOURS * 3600 + 60)
    os.utime(p, (old, old))

    def boom(url, dest):
        Path(dest).write_bytes(b"half")
        raise OSError("斷線")

    got = sp.ensure_derived(tmp_path, fetch=boom)
    assert p.read_bytes() == b"old" and got["factors_value.parquet"] is True
    assert not list(tmp_path.glob("*.part"))


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_build_pack_layout():
    r = sp.build_pack("2317", now=NOW, rule_version="abc1234")
    assert set(r.files) >= {"manifest.json", "README.md", "basis/prices_adj.csv", "analysis/checklist.json"}
    assert not any(k.startswith(("raw/", "ours/")) for k in r.files)
    assert not any(Path(k).name in sp.SKIP_V2 for k in r.files)
    m = json.loads(r.files["manifest.json"].decode("utf-8"))
    assert m == r.manifest
    assert m["pack_version"] == "v1.5" and m["ticker"] == "2317"
    assert m["generated_at_taipei"] == "2026-11-30 18:00:00 (台北)"
    assert m["industry_index"] == {"market": "twse", "name": "其他電子類指數"}
    cl = json.loads(r.files["analysis/checklist.json"].decode("utf-8"))
    assert cl["rule_version"] == "tw-hold git abc1234"


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_build_pack_unknown_ticker_no_crash():
    r = sp.build_pack("0000", now=NOW)
    assert "manifest.json" in r.files and r.missing


def test_stale_price_boundary():
    assert sp.stale_price("2026-11-26", NOW) is None                      # 4 天：不算落後
    assert sp.stale_price("2026-11-25", NOW) == {
        "item": "upstream_bundle", "last_price_date": "2026-11-25", "note": "本股最後交易日距今超過 4 天"}
    assert sp.stale_price(None, NOW) == {
        "item": "upstream_bundle", "last_price_date": None, "note": "本股沒有價格資料"}


def test_readme_stale_sentence():
    assert sp.README_STALE_OLD != sp.README_STALE_NEW


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_build_pack_readme_uses_new_stale_rule():
    r = sp.build_pack("2317", now=NOW)
    txt = r.files["README.md"].decode("utf-8")
    assert sp.README_STALE_NEW in txt and sp.README_STALE_OLD not in txt


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_build_pack_no_streamlit_import():
    import subprocess
    import sys
    code = ("import sys; sys.path[:0]=[r'%s', r'%s']; from app import stock_pack as sp; "
            "sp.build_pack('2317'); print('streamlit' in sys.modules)") % (REPO, REPO / "app")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8",
                         cwd=str(REPO), timeout=300)
    assert out.returncode == 0, out.stderr[-500:]
    assert out.stdout.strip().splitlines()[-1] == "False"


def _mh(n, **cols):
    months = [str(p) for p in pd.period_range("2019-01", periods=n, freq="M")]
    d = pd.DataFrame({"month": months})
    for k, v in cols.items():
        d[k] = v
    return d


def test_multiples_summary_basic():
    d = _mh(60, pe=[float(i) for i in range(1, 61)], valid_pe=True)
    r = sp.multiples_summary(d)
    assert r["pe"]["p50"] == 30.5 and r["pe"]["n"] == 60
    assert r["start_month"] == "2019-01" and r["end_month"] == "2023-12" and r["window_months"] == 60


def test_multiples_summary_window_and_validity():
    pe = [1000.0] * 12 + [float(i) for i in range(1, 61)]
    valid = [True] * 72
    for i in range(12, 17):
        valid[i] = False
    d = _mh(72, pe=pe, valid_pe=valid)
    r = sp.multiples_summary(d)
    assert r["pe"]["n"] == 55
    assert r["pe"]["p75"] < 1000


def test_multiples_summary_min_n():
    d = _mh(60, pb=[1.0 + i for i in range(60)], valid_pb=[i < 5 for i in range(60)])
    r = sp.multiples_summary(d)
    assert r["pb"]["p50"] is None and r["pb"]["n"] == 5


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_build_pack_v13_layout():
    r = sp.build_pack("2317", now=NOW)
    assert "basis/macro_global.csv" not in r.files
    assert "analysis/multiples_hist.csv" in r.files and "analysis/multiples_summary.json" in r.files
    assert "analysis/multiples_hist.json" not in r.files

    def nrows(k):
        return len(pd.read_csv(io.BytesIO(r.files[k])))
    for k, lim in (("basis/chips.csv", 250), ("basis/per.csv", 250), ("basis/prices_adj.csv", 250), ("basis/margin.csv", 120), ("basis/revenue.csv", 60)):
        assert k in r.files and nrows(k) <= lim, k
    assert "ticker" not in pd.read_csv(io.BytesIO(r.files["analysis/multiples_hist.csv"])).columns


_BRIEF_HEADS = ["## 資料截止", "## 基本資料", "## 價格與雷達估值", "## 雷達三價算法（照抄，不是目標價）", "## EPS 與倍數", "## 營收（近 13 個月）",
                "## 獲利品質（近四季）", "## 獲利來源與現金流（近 8 季）", "## 雷達體檢", "## 籌碼（近 20 交易日）", "## 市場（近 1 個月）", "## 股利與除權息", "## 重大訊息（近 90 天，官方公告主旨）",
                "## 同業（官方產業別市值前 5，機械挑選，不代表真正競品）", "## 接下來的公布時程（法定期限）", "## 讀法"]


@pytest.fixture(scope="module")
def pack2317():
    return sp.build_pack("2317", now=NOW, rule_version="abc1234")


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_sections_and_size(pack2317):
    b = pack2317.files["brief.md"].decode("utf-8")
    pos = [b.index(h) for h in _BRIEF_HEADS]
    assert pos == sorted(pos) and b.count("\n## ") == 17
    assert len(b) <= sp.BRIEF_MAX_CHARS
    assert "本摘要是股市雷達規則產出，不是官方資料，也不是投資建議。" in b
    assert any(f["file"] == "brief.md" and f["source"] == "build_brief" for f in pack2317.manifest["files"])


def _brief_and_vc(files):
    b = files["brief.md"].decode("utf-8")
    vc = json.loads(files["analysis/val_card.json"].decode("utf-8"))["data"]
    return b, vc


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_base_uses_radar_fair_2317(pack2317):
    b, vc = _brief_and_vc(pack2317.files)
    assert f"雷達合理價（中）：{vc['fwd_prices']['fair']:.1f}" in b
    assert "評等門檻" not in b and "機械基準" not in b and "起點：" not in b
    ln = [l for l in b.splitlines() if l.startswith("雷達倍數：便宜 ")]
    assert len(ln) == 1 and "／合理 " in ln[0] and "／偏貴 " in ln[0]
    fp = vc["fwd_prices"]
    assert (f"雷達三價（主路徑，價格梯用這組）：便宜 {fp['cheap']:.1f}／合理 {fp['fair']:.1f}／偏貴 {fp['dear']:.1f}") in b


@pytest.fixture(scope="module")
def pack1810():
    return sp.build_pack("1810", now=NOW, rule_version="abc1234")


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_base_pb_route_1810(pack1810):
    b, vc = _brief_and_vc(pack1810.files)
    assert f"雷達合理價（中）：{vc['prices']['fair']:.1f}" in b
    algo = next(l for l in b.splitlines() if l.startswith("算法："))
    assert "淨值" in algo and "每股淨值" in algo
    assert "前瞻：未計算" in b


def test_brief_no_price_levels_line():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "pretax_income": 100, "op_income": 60}])
    assert not any(l.startswith("價位：") for l in b.splitlines())


def test_brief_pe_labels():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "pretax_income": 100, "op_income": 60}])
    assert "pe（價格÷近四季 EPS）：" in b
    assert "pe_fwd（價格÷近 3 季實際＋進行中 1 季估計 EPS，仍是近四季口徑）：" in b


def test_brief_news_risk_overflow():
    rows = [[f"2026-11-{d:02d}", "09:00:00", f"例行公告{d}", None, None, "tsd"] for d in range(20, 5, -1)]   # 15 則最新
    rows += [["2026-11-04", "09:00:00", "例行A", None, None, "tsd"],
             ["2026-11-03", "09:00:00", "決議發行可轉換公司債", None, None, "tsd"],
             ["2026-11-02", "09:00:00", "例行B", None, None, "tsd"],
             ["2026-11-01", "09:00:00", "例行C", None, None, "tsd"],
             ["2026-10-31", "09:00:00", "例行D", None, None, "tsd"]]
    assert len(rows) == 20
    b = _brief_news(rows, {"from": "2025-12-01", "to": "2026-11-30"})
    sec = b.split("## 重大訊息")[1].split("## 同業")[0]
    assert "較早的排雷相關" in sec
    assert sec.index("較早的排雷相關") < sec.index("決議發行可轉換公司債")
    assert "其餘 4 則未含排雷關鍵字" in sec


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_eps_unstable_flag(pack1810, pack2317):
    assert "⚠ EPS 不穩" in pack1810.files["brief.md"].decode("utf-8")
    assert "⚠ EPS 不穩" not in pack2317.files["brief.md"].decode("utf-8")


def test_brief_missing_files():
    b = sp.build_brief({})
    assert all(h in b for h in _BRIEF_HEADS) and "無資料" in b


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_json_compact_and_rounded(pack2317):
    import re
    js = [k for k in pack2317.files if k.startswith("analysis/") and k.endswith(".json")]
    assert js
    for k in js:
        assert '"\n ' not in pack2317.files[k].decode("utf-8"), k
    txt = pack2317.files["basis/prices_adj.csv"].decode("utf-8")
    for tok in re.findall(r"\d+\.(\d+)", txt):
        assert len(tok) <= 4


# ---------------- brief v3（合成輸入，不需要 bundle）----------------
def _v3_files(market="twse", industry="其他電子業", rev_month="2026-10", fin_q="2026-09-30", per_rows=None, qf_rows=None, extra=None):
    mf = {"ticker": "5493", "pack_version": "v1.5", "generated_at_taipei": "2026-11-30 18:00:00 (台北)",
          "data_cutoff": {"prices": "2026-11-27", "revenue_month": rev_month, "financials_quarter": fin_q},
          "company": {"name": "三聯", "market": market, "industry": industry, "market_cap_yuan": 3093199387.0, "mktcap_rank": 900, "listed_date": "2001-01-01"}}
    files = {"manifest.json": json.dumps(mf, ensure_ascii=False).encode("utf-8")}
    if per_rows is not None:
        files["basis/per.csv"] = pd.DataFrame(per_rows, columns=["date", "per", "pbr", "dividend_yield"]).to_csv(index=False).encode("utf-8")
    if qf_rows is not None:
        files["basis/qf.csv"] = pd.DataFrame(qf_rows, columns=["period_end", "eps", "revenue", "gross_profit", "op_income"]).to_csv(index=False).encode("utf-8")
    for k, v in (extra or {}).items():
        files[k] = v.to_csv(index=False).encode("utf-8")
    return files


def test_brief_v3_basic_info():
    b = sp.build_brief(_v3_files(market="tpex"))
    assert "市場別：上櫃" in b and "Yahoo 代號：5493.TWO" in b and "股市雷達摘要（brief v5）" in b
    b2 = sp.build_brief(_v3_files(market="twse"))
    assert "市場別：上市" in b2 and "Yahoo 代號：5493.TW" in b2 and "市值：31 億元（市值排名 900）" in b2


def test_brief_v3_current_multiples():
    b = sp.build_brief(_v3_files(per_rows=[["2026-11-26", 12.0, 1.5, 3.9], ["2026-11-27", 12.33, 1.61, 3.81]]))
    assert "本益比 12.33" in b and "淨值比 1.61" in b and "殖利率 3.81%（2026-11-27）" in b


def test_brief_v3_quarterly_margins():
    q = [["2026-03-31", 1.0, 1000, 128, 50], ["2026-06-30", 1.0, 0, 10, 5]]
    b = sp.build_brief(_v3_files(qf_rows=q))
    gl = next(l for l in b.splitlines() if l.startswith("近 8 季單季毛利率："))
    assert "2026Q1 12.8%" in gl and "2026Q2 —" in gl
    ol = next(l for l in b.splitlines() if l.startswith("近 8 季單季營益率："))
    assert "2026Q1 5.0%" in ol


def test_brief_v3_margins_financial_na():
    q = [["2026-03-31", 1.0, 1000, 128, 50]]
    b = sp.build_brief(_v3_files(industry="金融保險業", qf_rows=q))
    assert "近 8 季單季毛利率：不適用（金融業）" in b and "近 8 季單季營益率：不適用（金融業）" in b


def test_brief_v3_dividend_section():
    d = pd.DataFrame({"year": [2024, 2025], "cash": [2.5, 3.0], "ex_date": ["2024-07-10", "2025-07-15"]})
    b = sp.build_brief(_v3_files(extra={"basis/dividend_recent.csv": d}))
    line = next(l for l in b.splitlines() if l.startswith("近年現金股利："))
    assert line.index("2025 3 元（除息 2025-07-15）") < line.index("2024 2.5 元（除息 2024-07-10）")


def test_brief_v3_peers_section():
    p = pd.DataFrame([
        {"ticker": 5493, "name": "三聯", "is_target": True, "per": 12.33, "pbr": 1.61, "dividend_yield": 3.81, "rev_month": "2026-10", "rev_yoy_pct": 48.2, "gross_margin_pct": 13.86, "gross_margin_quarter": "2026-09-30"},
        {"ticker": 2317, "name": "鴻海", "is_target": False, "per": 13.25, "pbr": 1.56, "dividend_yield": 3.27, "rev_month": "2026-10", "rev_yoy_pct": 45.73, "gross_margin_pct": 6.02, "gross_margin_quarter": "2026-09-30"},
        {"ticker": 2330, "name": "台積電", "is_target": False, "per": None, "pbr": 5.0, "dividend_yield": 1.0, "rev_month": None, "rev_yoy_pct": None, "gross_margin_pct": None, "gross_margin_quarter": None}])
    b = sp.build_brief(_v3_files(extra={"basis/peers.csv": p}))
    assert "鴻海(2317)：本益比 13.25／淨值比 1.56／殖利率 3.27%／營收年增 45.73%（2026-10）／毛利率 6.02%（2026-09-30）" in b
    assert "台積電(2330)：本益比 —" in b
    assert "三聯(5493)" not in b


def test_brief_v3_schedule():
    b = sp.build_brief(_v3_files(rev_month="2026-10", fin_q="2026-09-30"))
    assert "2026-11 營收，期限 2026-12-10" in b and "年報，期限 2027-03-31" in b
    b2 = sp.build_brief(_v3_files(fin_q="2026-12-31"))
    assert "Q1，期限 2027-05-15" in b2
    b3 = sp.build_brief(_v3_files(industry="金融保險業", fin_q="2026-06-30"))
    assert "Q3，期限依金融業法定期限" in b3


def test_brief_v3_missing_new_files():
    b = sp.build_brief(_v3_files())
    assert "近年現金股利：無資料（缺 dividend_recent.csv）" in b
    assert "同業：無資料（缺 peers.csv）" in b


# ---------------- brief v4（獲利來源與現金流）----------------
def _v4(rows, **kw):
    return sp.build_brief(_v3_files(extra={"basis/qf.csv": pd.DataFrame(rows)}, **kw))


def _line(b, head):
    return next(l for l in b.splitlines() if l.startswith(head))


def test_brief_v4_nonop_share():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "pretax_income": 100, "op_income": 60},
             {"period_end": "2026-06-30", "eps": 1.0, "pretax_income": 0, "op_income": 5}])
    ln = _line(b, "近 8 季業外占稅前：")
    assert "40.0%" in ln and "2026Q2 —" in ln
    assert "⚠ 業外占比高：2026Q1" in b


def test_brief_v4_parent_share():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "net_income": 100, "ni_parent": 50}])
    assert "50.0%" in _line(b, "近 8 季歸母占合併淨利：") and "⚠ 歸母占比低於 80% 的季：2026Q1" in b
    b2 = _v4([{"period_end": "2026-03-31", "eps": 1.0, "net_income": 100, "ni_parent": 90}])
    assert "⚠ 歸母占比低於 80% 的季" not in b2


def test_brief_v4_shares():
    b = _v4([{"period_end": "2026-06-30", "eps": 2.24, "ni_parent": 97984000, "capital_stock": 436892000},
             {"period_end": "2026-09-30", "eps": 0.01, "ni_parent": 1000000, "capital_stock": 436892000}])
    assert "股本 4.37 億元" in b and "加權股數約 0.4374 億股" in b


def test_brief_v4_capital_change_flag():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "capital_stock": 400000000},
             {"period_end": "2026-06-30", "eps": 1.0, "capital_stock": 440000000}])
    assert "⚠ 近 8 季股本變動：4.00→4.40 億元" in b


def test_brief_v4_cashflow():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "ocf_net": 182437000, "capex": -71964000},
             {"period_end": "2026-06-30", "eps": 1.0, "ocf_net": None, "ocf": 182437000, "capex": -71964000}])
    assert "2026Q1 1.8" in _line(b, "近 8 季單季營業現金流（億元）：")
    assert "2026Q1 1.1" in _line(b, "近 8 季單季自由現金流（億元）：")
    assert "2026Q2 1.8" in _line(b, "近 8 季單季營業現金流（億元）：")


def test_brief_v4_financial_na():
    b = _v4([{"period_end": "2026-03-31", "eps": 1.0, "pretax_income": 100, "op_income": 60, "net_income": 100,
              "ni_parent": 90, "ocf_net": 1e8, "capex": -1e7}], industry="金融保險業")
    assert "近 8 季業外占稅前：不適用（金融業）" in b
    assert "近 8 季單季營業現金流（億元）：不適用（金融業）" in b and "近 8 季單季自由現金流（億元）：不適用（金融業）" in b
    assert "90.0%" in _line(b, "近 8 季歸母占合併淨利：")


# ---------------- 重大訊息（news.csv／brief 段）----------------
def _news_pq(path, rows):
    cols = ["date", "time", "stock_id", "name", "market", "subject", "clause", "fact_date", "source"]
    pd.DataFrame(rows, columns=cols).to_parquet(path, index=False)


def _nrow(date, sid="2317", subj="公告", time_="09:00:00"):
    return [date, time_, sid, "x", "twse", subj, None, None, "tsd"]


def _news_pack(tmp_path, rows):
    _news_pq(tmp_path / "material_news.parquet", rows)
    return sp.build_pack("2317", paths=sp.PackPaths(derived_parquet=tmp_path), now=NOW)


def test_pack_news_csv_and_coverage(tmp_path):
    r = _news_pack(tmp_path, [_nrow("2026-11-20", subj="新"), _nrow("2026-11-01", subj="舊"),
                              _nrow("2025-10-26", subj="四百天前"), _nrow("2026-11-25", sid="2330")])
    d = pd.read_csv(io.BytesIO(r.files["basis/news.csv"]))
    assert len(d) == 2 and list(d["subject"]) == ["新", "舊"]
    assert r.manifest["news_coverage"] == {"from": "2025-10-26", "to": "2026-11-25"}


def test_pack_news_zero_rows_not_missing(tmp_path):
    r = _news_pack(tmp_path, [_nrow("2026-11-25", sid="2330")])
    d = pd.read_csv(io.BytesIO(r.files["basis/news.csv"]))
    assert len(d) == 0 and "basis/news.csv" not in r.missing


def _brief_news(rows, cov):
    mf = {"ticker": "2317", "pack_version": "v1.5", "generated_at_taipei": "2026-11-30 18:00:00 (台北)",
          "news_coverage": cov}
    files = {"manifest.json": json.dumps(mf, ensure_ascii=False).encode("utf-8"),
             "basis/news.csv": pd.DataFrame(rows, columns=["date", "time", "subject", "clause", "fact_date", "source"]).to_csv(index=False).encode("utf-8")}
    return sp.build_brief(files)


def test_brief_news_section():
    rows = [[f"2026-11-{d:02d}", "09:00:00", f"主旨{d}", None, None, "tsd"] for d in range(1, 21)]
    rows += [["2026-10-20", "09:00:00", "召開法人說明會", None, None, "tsd"], ["2026-09-10", "09:00:00", "法人說明會" + "長" * 100, None, None, "tsd"]]
    b = _brief_news(rows, {"from": "2025-12-01", "to": "2026-11-30"})
    sec = b.split("## 重大訊息")[1].split("## 同業")[0]
    items = [l for l in sec.splitlines() if l.startswith("- ")]
    assert len(items) == 15 and items[0].startswith("- 2026-11-20 主旨20")
    assert "近 1 年法說會：2 場（最近 2026-10-20）" in sec
    assert "近 90 天 22 則" in sec and "涵蓋不足" not in sec
    rows2 = [["2026-11-20", "09:00:00", "法人說明會" + "長" * 100, None, None, "tsd"]]
    sec2 = _brief_news(rows2, {"from": "2025-12-01", "to": "2026-11-30"}).split("## 重大訊息")[1]
    assert "…" in sec2 and "長" * 100 not in sec2


def test_brief_news_short_coverage():
    b = _brief_news([["2026-11-20", "09:00:00", "x", None, None, "tsd"]], {"from": "2026-11-01", "to": "2026-11-30"})
    assert "涵蓋不足 90 天" in b


def test_brief_news_missing():
    b = sp.build_brief(_v3_files())
    assert "缺 material_news" in b


# ---------------- brief v5（Google News 標題／年度 FCF）----------------
def _rss(items):
    body = "".join(f"<item><title>{t}</title><link>http://x/{i}</link><pubDate>{d}</pubDate><source>{s}</source></item>"
                   for i, (t, d, s) in enumerate(items))
    return f"<rss><channel>{body}</channel></rss>".encode("utf-8")


def test_gnews_parse_basic():
    items = [("鴻海大漲 - 經濟日報", "Thu, 20 Nov 2026 02:00:00 GMT", "經濟日報"),
             ("重複標題 - 工商時報", "Wed, 19 Nov 2026 02:00:00 GMT", "工商時報"),
             ("重複標題 - 工商時報", "Tue, 18 Nov 2026 02:00:00 GMT", "工商時報"),
             ("太舊的新聞 - 聯合報", "Fri, 30 Oct 2026 02:00:00 GMT", "聯合報")]   # 31 天前
    df, meta = sp.fetch_gnews("2317", "鴻海", now=NOW, opener=lambda u, t: _rss(items))
    assert list(df.columns) == ["date", "title", "source", "link"]
    assert list(df["title"]) == ["鴻海大漲", "重複標題"] and list(df["date"]) == ["2026-11-20", "2026-11-19"]
    assert meta["status"] == "ok" and meta["n"] == 2 and "2317" in meta["query"]


def test_gnews_fail_no_raise():
    def boom(u, t):
        raise TimeoutError("x")
    df, meta = sp.fetch_gnews("2317", "鴻海", now=NOW, opener=boom)
    assert df is None and meta["status"] == "未取得" and meta["reason"] == "TimeoutError"


def test_pack_gnews_disabled_by_default():
    r = sp.build_pack("2317", now=NOW)
    assert "basis/gnews.csv" not in r.files and r.manifest["gnews"]["status"].startswith("未抓")
    assert "新聞：未取得" in r.files["brief.md"].decode("utf-8")


def test_pack_gnews_injected():
    df = pd.DataFrame([["2026-11-20", "鴻海大漲", "經濟日報", "http://x/1"]], columns=["date", "title", "source", "link"])
    meta = {"status": "ok", "query": "鴻海 2317 when:30d", "fetched_at": "2026-11-30T18:00", "n": 1}
    r = sp.build_pack("2317", now=NOW, news_fetch=lambda c, n, now: (df, meta))
    assert "basis/gnews.csv" in r.files
    b = r.files["brief.md"].decode("utf-8")
    sec = b.split("## 新聞標題")[1].split("## 同業")[0]
    assert "- 2026-11-20｜鴻海大漲｜經濟日報" in sec and "http" not in sec


def test_brief_annual_fcf():
    rows = [{"period_end": "2023-12-31", "eps": 1.0, "ttm_fcf": 1.2e9},
            {"period_end": "2024-12-31", "eps": 1.0, "ttm_fcf": -4.5e8},
            {"period_end": "2025-12-31", "eps": 1.0, "ttm_fcf": 8e8}]
    ln = _line(_v4(rows), "近 3 年年度自由現金流（億元）：")
    assert "2023 12.0" in ln and "2024 -4.5" in ln and "2025 8.0" in ln and "⚠ 未滿 3 年皆為正" in ln
    rows[1]["ttm_fcf"] = 4.5e8
    assert "；3 年皆為正" in _line(_v4(rows), "近 3 年年度自由現金流（億元）：")


def test_brief_annual_fcf_financial():
    b = _v4([{"period_end": "2025-12-31", "eps": 1.0, "ttm_fcf": 1e9}], industry="金融保險業")
    assert "近 3 年年度自由現金流（億元）：不適用（金融業）" in b
