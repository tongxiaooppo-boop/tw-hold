"""A2：release_put 的 plan_recover／put 順序／workflow 改用 put。"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import release_put as rp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _a(name, state="uploaded", size=10, ago=timedelta(minutes=5)):
    return {"name": name, "state": state, "size": size,
            "created_at": (NOW - ago).isoformat().replace("+00:00", "Z")}


def test_plan_recover_缺正式名改名():
    old = _a("a.parquet.__tmp-1-1-10", ago=timedelta(hours=3))
    new = _a("a.parquet.__tmp-2-1-10", ago=timedelta(hours=2))
    new["created_at"] = (NOW - timedelta(hours=2)).isoformat()
    plan = rp.plan_recover([old, new], NOW)
    assert plan == [("rename", "a.parquet.__tmp-2-1-10", "a.parquet"),
                    ("delete", "a.parquet.__tmp-1-1-10", "")]


def test_plan_recover_正式名在只刪舊暫名():
    plan = rp.plan_recover([
        _a("a.parquet", size=5),
        _a("a.parquet.__tmp-1-1-10", ago=timedelta(hours=2)),
        _a("a.parquet.__tmp-2-1-10", ago=timedelta(minutes=5)),
    ], NOW)
    assert plan == [("delete", "a.parquet.__tmp-1-1-10", "")]


def test_plan_recover_未完成上傳不改名():
    plan = rp.plan_recover([_a("a.parquet.__tmp-1-1-10", state="starter")], NOW)
    assert not [p for p in plan if p[0] == "rename"]


def test_plan_recover_大小不符不改名():
    plan = rp.plan_recover([_a("a.parquet.__tmp-1-1-10", size=9)], NOW)
    assert not [p for p in plan if p[0] == "rename"]


class FakeGh:
    """模擬 gh；記錄動作序列。"""

    def __init__(self, local_size, remote_tmp_size=None, delete_rc=0, delete_err="",
                 upload_rc=0, patch_rc=0, old_exists=True):
        self.local_size = local_size
        self.remote_tmp_size = local_size if remote_tmp_size is None else remote_tmp_size
        self.delete_rc, self.delete_err = delete_rc, delete_err
        self.upload_rc, self.patch_rc = upload_rc, patch_rc
        self.old_exists = old_exists
        self.cmds: list[list[str]] = []
        self.actions: list[str] = []
        self.tmp_name = None
        self.renamed = False
        self.uploaded = False

    def _assets(self):
        out = []
        if self.old_exists:
            out.append({"id": 1, "name": "a.parquet", "size": 3})
        if self.uploaded and not self.renamed:
            out.append({"id": 2, "name": self.tmp_name, "size": self.remote_tmp_size})
        if self.renamed:
            out.append({"id": 2, "name": "a.parquet", "size": self.remote_tmp_size})
        return out

    def __call__(self, cmd, capture_output=True, text=True, **kw):
        self.cmds.append(cmd)
        R = lambda rc=0, out="", err="": SimpleNamespace(returncode=rc, stdout=out, stderr=err)  # noqa: E731
        if cmd[1:3] == ["release", "upload"]:
            self.actions.append("upload")
            self.tmp_name = Path(cmd[4]).name
            if self.upload_rc == 0 or self.upload_rc == "remote_ok":
                self.uploaded = True
            return R(0 if self.upload_rc == 0 else 1)
        if cmd[1] == "api" and "-X" not in cmd:
            if "releases/tags" in cmd[2]:
                self.actions.append("list")
                return R(0, json.dumps({"assets": self._assets()}))
            self.actions.append("get")
            return R(0, json.dumps({"name": "a.parquet" if self.renamed else self.tmp_name}))
        if cmd[3] == "DELETE" or cmd[2] == "DELETE":
            self.actions.append("delete")
            if self.delete_rc == 0:
                self.old_exists = False
                if "assets/2" in cmd[-1]:
                    self.uploaded = False
            return R(self.delete_rc, "", self.delete_err)
        if "PATCH" in cmd:
            self.actions.append("rename")
            if self.patch_rc == "remote_ok":
                self.renamed = True
                return R(1)
            if self.patch_rc == 0:
                self.renamed = True
            return R(self.patch_rc)
        raise AssertionError(cmd)


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("GH_REPO", "o/data")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/code")
    monkeypatch.setenv("GITHUB_RUN_ID", "9")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setattr(rp, "_sleep", lambda s: None)
    f = tmp_path / "a.parquet"
    f.write_bytes(b"x" * 10)
    return f


def test_put_大小不符不刪舊檔(env):
    gh = FakeGh(10, remote_tmp_size=7)
    with pytest.raises((rp.PutError, SystemExit)):
        rp.put("t", env, None, run=gh)
    old_deletes = [c for c in gh.cmds if "DELETE" in c and c[-1].endswith("assets/1")]
    assert not old_deletes
    assert gh.actions.count("upload") == 1


def test_put_順序(env):
    gh = FakeGh(10)
    rp.put("t", env, None, run=gh)
    assert gh.actions == ["upload", "list", "delete", "rename"]
    for c in gh.cmds:
        joined = " ".join(c)
        assert "o/code" not in joined
        assert "o/data" in joined
    assert gh.tmp_name == "a.parquet.__tmp-9-1-10"


def test_put_刪舊404當完成(env):
    gh = FakeGh(10, delete_rc=1, delete_err="gh: Not Found (HTTP 404)")
    rp.put("t", env, None, run=gh)
    assert gh.actions == ["upload", "list", "delete", "rename"]


def test_put_上傳回失敗但遠端已成功(env):
    gh = FakeGh(10, upload_rc="remote_ok")
    rp.put("t", env, None, run=gh)
    assert gh.actions.count("upload") == 1
    assert gh.actions[-1] == "rename"


def test_put_改名回失敗但遠端已成功(env):
    gh = FakeGh(10, patch_rc="remote_ok")
    rp.put("t", env, None, run=gh)
    assert gh.actions.count("rename") == 1
    assert gh.actions[-1] == "get"


def _steps(path):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / path).read_text(encoding="utf-8"))
    out = []
    for job in wf["jobs"].values():
        out += job.get("steps", [])
    return out


def _one(path, name):
    hit = [s for s in _steps(path) if s.get("name") == name]
    assert len(hit) == 1, name
    assert hit[0].get("run")
    return hit[0]


def test_兩支workflow改用put():
    oa = _one("openapi_daily.yml", "上傳累積檔")["run"]
    dp = _one("selfhost_datapack.yml", "發佈（zip → 還原紀錄 → manifest 最後）")["run"]
    for run in (oa, dp):
        assert not re.search(r"upload.*--clobber", run)
    for item in ("openapi_fetch_log.jsonl", "$f", "openapi_notrade.parquet", "openapi_inst.parquet",
                 "openapi_events.parquet", "openapi_events_meta.json", "openapi_forecast.jsonl"):
        assert re.search(r"release_put\.py put openapi-daily \S*" + re.escape(item), oa), item
    order = ["data_pack_selfhost.zip", "stock_list_named.csv", "adjust_log.csv",
             "raw_prices_merged.parquet", "merge_manifest.json", "source_stamp.txt"]
    pos = []
    for item in order:
        m = re.search(r"release_put\.py put datapack-selfhost \S*" + re.escape(item), dp)
        assert m, item
        pos.append(m.start())
    assert pos == sorted(pos)
    fb_line = [l for l in dp.splitlines() if "source_stamp.txt" in l and "release_put" in l]
    assert fb_line and 'FB" = "0"' in fb_line[0]
    assert "release_put.py recover openapi-daily" in _one("openapi_daily.yml", "下載累積檔")["run"]
    stamp = _one("selfhost_datapack.yml", "來源有沒有變（六個來源檔的更新時間）")["run"]
    assert "release_put.py recover datapack-selfhost" in stamp
    assert "selfhost_freshness.py --manifest" in stamp and "gh release create datapack-selfhost" in stamp


def _all_runs():
    out = []
    for f in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for s in _steps(f.name):
            if s.get("run"):
                out.append((f.name, s["run"]))
    return out


def test_全部workflow上傳不用clobber():
    for name, run in _all_runs():
        flat = run.replace("\\n", " ")
        assert not re.search(r"release upload[^\n]*--clobber", flat), name
    runs = dict()
    for name, run in _all_runs():
        runs.setdefault(name, []).append(run)
    assert any("recover derived-latest" in r for r in runs["rebuild.yml"])
    coll = [r for r in runs["selfhost_collect.yml"] if "_assets.txt" in r and "recover selfhost-data" in r]
    assert coll
    assert coll[0].index("recover selfhost-data") < coll[0].index("> data/selfhost/_assets.txt")


def test_與tw_swing逐字相同():
    other = ROOT.parent / "tw-swing" / "scripts" / "release_put.py"
    if not other.exists():
        pytest.skip("tw-swing 不在")
    mine = (ROOT / "scripts" / "release_put.py").read_text(encoding="utf-8")
    assert mine == other.read_text(encoding="utf-8")
