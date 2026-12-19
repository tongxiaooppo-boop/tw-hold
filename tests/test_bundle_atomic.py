"""A1：fetch_bundle 驗證失敗時正式目錄不動；download_verified 不符保留舊檔。"""
from __future__ import annotations

import hashlib
import io
import json
import os

import pandas as pd
import pytest

import fetch_bundle as fb


def _pq(cols: list[str], val: int = 1) -> bytes:
    buf = io.BytesIO()
    pd.DataFrame({c: [val] for c in cols}).to_parquet(buf)
    return buf.getvalue()


def _setup(monkeypatch, tmp_path, *, bad_sha=None, bad_cols=None, extra_rel=None):
    up = tmp_path / "data" / "upstream"
    monkeypatch.setattr(fb, "UPSTREAM", up)
    monkeypatch.setattr(fb, "_read_pat", lambda: "fake-pat")
    files = {
        "fundamentals/income.parquet": ["ticker", "eps"],
        "prices_adj.parquet": ["ticker", "close"],
    }
    contents, meta_files = {}, {}
    for rel, cols in files.items():
        data = _pq(cols, 2)
        contents[rel] = data
        meta_files[rel] = {"sha256": hashlib.sha256(data).hexdigest(),
                           "columns": list(cols)}
    if bad_sha:
        meta_files[bad_sha]["sha256"] = "0" * 64
    if bad_cols:
        meta_files[bad_cols]["columns"] = ["ticker", "nope"]
    if extra_rel:
        contents[extra_rel] = b"x"
        meta_files[extra_rel] = {"sha256": hashlib.sha256(b"x").hexdigest(), "columns": []}
    meta = {"schema_version": fb.SCHEMA_VERSION, "trading_date": "2026-12-04",
            "files": meta_files}
    meta_raw = json.dumps(meta).encode()
    assets = [{"name": "_meta.json", "url": "u/_meta.json"}]
    by_url = {"u/_meta.json": meta_raw}
    for rel in contents:
        base = rel.rsplit("/", 1)[-1]
        assets.append({"name": base, "url": "u/" + base})
        by_url["u/" + base] = contents[rel]
    downloaded = []

    def fake_api(url, pat, accept=""):
        downloaded.append(url)
        return by_url[url]

    monkeypatch.setattr(fb, "_api", fake_api)
    monkeypatch.setattr(fb, "_release_assets", lambda pat: assets)
    return up, contents, downloaded


def _seed_old(up, contents):
    old = {}
    for rel in list(contents) + ["_meta.json"]:
        p = up / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"OLD-" + rel.encode())
        os.utime(p, (1_000_000, 1_000_000))
        old[rel] = (p.read_bytes(), p.stat().st_mtime)
    return old


def _assert_untouched(up, old):
    for rel, (b, mt) in old.items():
        assert (up / rel).read_bytes() == b, rel
        assert (up / rel).stat().st_mtime == mt, rel
    assert not list(up.parent.glob("_upstream_staging_*"))


def test_一檔雜湊壞正式目錄不動(monkeypatch, tmp_path):
    up, contents, downloaded = _setup(monkeypatch, tmp_path, bad_sha="prices_adj.parquet")
    old = _seed_old(up, contents)
    with pytest.raises(fb.BundleError, match="prices_adj.parquet"):
        fb.fetch()
    assert "u/prices_adj.parquet" in downloaded
    _assert_untouched(up, old)


def test_全部通過才換上且meta最後(monkeypatch, tmp_path):
    up, contents, downloaded = _setup(monkeypatch, tmp_path)
    _seed_old(up, contents)
    calls = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda s, d: (calls.append(str(d)), real(s, d))[1])
    r = fb.fetch()
    assert "u/income.parquet" in downloaded and "u/prices_adj.parquet" in downloaded
    for rel, data in contents.items():
        assert (up / rel).read_bytes() == data
    assert calls[-1].replace("\\", "/").endswith("upstream/_meta.json")
    assert sorted(r["files"]) == sorted(contents)
    assert not list(up.parent.glob("_upstream_staging_*"))


def test_download_verified_不符保留舊檔(monkeypatch, tmp_path):
    monkeypatch.setattr(fb, "_api", lambda url, pat, accept="": b"new-bytes")
    dest = tmp_path / "d" / "a.parquet"
    dest.parent.mkdir()
    dest.write_bytes(b"old")
    assert fb.download_verified("u", "p", dest, "0" * 64) is False
    assert dest.read_bytes() == b"old"
    assert not list(dest.parent.glob("*.part"))
    ok = hashlib.sha256(b"new-bytes").hexdigest()
    assert fb.download_verified("u", "p", dest, ok) is True
    assert dest.read_bytes() == b"new-bytes"
    assert not list(dest.parent.glob("*.part"))


def test_欄位不符正式目錄不動(monkeypatch, tmp_path):
    up, contents, downloaded = _setup(monkeypatch, tmp_path, bad_cols="fundamentals/income.parquet")
    old = _seed_old(up, contents)
    with pytest.raises(fb.BundleError, match="income.parquet"):
        fb.fetch()
    assert "u/income.parquet" in downloaded
    _assert_untouched(up, old)


def test_meta路徑越界拒絕(monkeypatch, tmp_path):
    up, contents, downloaded = _setup(monkeypatch, tmp_path, extra_rel="../x.parquet")
    with pytest.raises(fb.BundleError, match="x.parquet"):
        fb.fetch()
    assert not (tmp_path / "data" / "x.parquet").exists()
    assert not list(tmp_path.rglob("x.parquet"))


def _swap_then(monkeypatch, errors):
    """fetch 依序丟 errors，丟完回成功；回傳（呼叫次數, 等待秒數）兩個清單。"""
    calls, waits = [], []
    queue = list(errors)

    def fake_fetch(check_only=False):
        calls.append(check_only)
        if queue:
            raise queue.pop(0)
        return {"ok": True}

    monkeypatch.setattr(fb, "fetch", fake_fetch)
    monkeypatch.setattr(fb.time, "sleep", waits.append)
    return calls, waits


def test_撞上換檔重抓後成功(monkeypatch):
    calls, waits = _swap_then(monkeypatch, [fb.BundleSwapping("404"), fb.BundleSwapping("sha")])
    assert fb.fetch_with_retry() == {"ok": True}
    assert len(calls) == 3 and waits == [fb.SWAP_WAIT_SEC] * 2


def test_換檔重試用完仍報錯(monkeypatch):
    calls, _ = _swap_then(monkeypatch, [fb.BundleSwapping("x")] * 99)
    with pytest.raises(fb.BundleSwapping):
        fb.fetch_with_retry()
    assert len(calls) == fb.SWAP_RETRIES + 1


def test_其他錯誤不重試(monkeypatch):
    calls, waits = _swap_then(monkeypatch, [fb.BundleError("schema")])
    with pytest.raises(fb.BundleError):
        fb.fetch_with_retry()
    assert len(calls) == 1 and waits == []


def test_雜湊不符算換檔(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path, bad_sha="prices_adj.parquet")
    with pytest.raises(fb.BundleSwapping):
        fb.fetch()


@pytest.mark.parametrize("url, code, swapping", [
    ("https://api.github.com/repos/o/r/releases/assets/885233319", 404, True),
    ("https://api.github.com/repos/o/r/releases/tags/data-latest", 404, False),
    ("https://api.github.com/repos/o/r/releases/assets/885233319", 401, False),
])
def test_只有資產404算換檔(monkeypatch, url, code, swapping):
    def boom(req, timeout=0):
        raise fb.urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(b"Not Found"))

    monkeypatch.setattr(fb.urllib.request, "urlopen", boom)
    with pytest.raises(fb.BundleError) as e:
        fb._api(url, "pat")
    assert isinstance(e.value, fb.BundleSwapping) is swapping
