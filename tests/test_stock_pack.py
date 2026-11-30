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


_BRIEF_HEADS = ["## 資料截止", "## 價格與雷達估值", "## 估值材料（雷達模型的一種意見，不是目標價起點）", "## EPS 與倍數", "## 營收（近 13 個月）",
                "## 獲利品質（近四季）", "## 雷達體檢", "## 籌碼（近 20 交易日）", "## 市場（近 1 個月）", "## 讀法"]


@pytest.fixture(scope="module")
def pack2317():
    return sp.build_pack("2317", now=NOW, rule_version="abc1234")


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_sections_and_size(pack2317):
    b = pack2317.files["brief.md"].decode("utf-8")
    pos = [b.index(h) for h in _BRIEF_HEADS]
    assert pos == sorted(pos) and b.count("\n## ") == 10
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


@pytest.mark.skipif(not HAS_BUNDLE, reason="本機沒有 bundle")
def test_brief_partial_none_1810(pack1810):
    b = pack1810.files["brief.md"].decode("utf-8")
    line = next(l for l in b.splitlines() if l.startswith("價位："))
    assert "停損參考 12.9" in line and "缺 price_levels" not in b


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
