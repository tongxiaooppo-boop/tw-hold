"""Release 資產「先傳新暫名、核對大小、再刪舊、改名」——取代 `gh release upload --clobber`（先刪再傳）。
tw-hold／tw-swing 兩份相同，改一邊要同步。

用法：
    python scripts/release_put.py put <tag> <檔案路徑> [--name 資產名]
    python scripts/release_put.py recover <tag>

目標 repo＝環境變數 `GH_REPO`，沒有才用 `GITHUB_REPOSITORY`。
暫名＝`<資產名>.__tmp-<GITHUB_RUN_ID>-<GITHUB_RUN_ATTEMPT>-<本機檔位元組數>`（本機無前兩個變數時 `local-<epoch秒>`）。
保證範圍：新暫名資產通過大小核對前不刪舊；刪舊後到改名完成前可能缺正式名，由 `recover` 把**新**資產接回。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP_MARK = ".__tmp-"
_TMP_RE = re.compile(r"^(?P<base>.+)\.__tmp-.*-(?P<size>\d+)$")
STALE = timedelta(hours=1)
RETRIES = 3
_sleep = time.sleep


class PutError(RuntimeError):
    pass


def _repo() -> str:
    repo = os.environ.get("GH_REPO") or os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        raise PutError("沒有 GH_REPO／GITHUB_REPOSITORY，無法決定目標 repo")
    return repo


def _tmp_name(name: str, size: int) -> str:
    rid = os.environ.get("GITHUB_RUN_ID")
    att = os.environ.get("GITHUB_RUN_ATTEMPT")
    mid = f"{rid}-{att}" if rid and att else f"local-{int(time.time())}"
    return f"{name}{TMP_MARK}{mid}-{size}"


def _parse_time(v) -> datetime:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(v).replace("Z", "+00:00"))


def plan_recover(assets: list[dict], now: datetime) -> list[tuple[str, str, str]]:
    """回傳 [(動作 'rename'/'delete', 來源名, 目標名)]，rename 一定排在 delete 前。"""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    names = {a["name"] for a in assets}
    groups: dict[str, list[dict]] = {}
    for a in assets:
        m = _TMP_RE.match(a["name"])
        if m and TMP_MARK in a["name"]:
            groups.setdefault(m.group("base"), []).append(a)
    renames: list[tuple[str, str, str]] = []
    deletes: list[tuple[str, str, str]] = []
    for base, tmps in sorted(groups.items()):
        keep = None
        if base not in names:
            ok = []
            for a in tmps:
                embedded = int(_TMP_RE.match(a["name"]).group("size"))
                try:
                    size = int(a.get("size"))
                except (TypeError, ValueError):
                    continue
                if a.get("state") == "uploaded" and size == embedded:
                    ok.append(a)
            if ok:
                keep = max(ok, key=lambda a: _parse_time(a["created_at"]))
                renames.append(("rename", keep["name"], base))
        for a in sorted(tmps, key=lambda a: a["name"]):
            if keep is not None and a["name"] == keep["name"]:
                continue
            if _parse_time(a["created_at"]) < now - STALE:
                deletes.append(("delete", a["name"], ""))
    return renames + deletes


def _gh(run, args: list[str]):
    return run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def _list_assets(run, repo: str, tag: str) -> list[dict] | None:
    r = _gh(run, ["api", f"repos/{repo}/releases/tags/{tag}"])
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout).get("assets", [])
    except (ValueError, AttributeError, TypeError):
        return None


def _retry(fn, what: str):
    last = None
    for i in range(RETRIES):
        try:
            res = fn()
            if res:
                return res
        except PutError:
            raise
        last = what
        if i < RETRIES - 1:
            _sleep(10 * (i + 1))
    raise PutError(f"{what} 失敗（已重試 {RETRIES} 次）")


def _find(assets: list[dict] | None, name: str) -> dict | None:
    for a in assets or []:
        if a.get("name") == name:
            return a
    return None


def _delete_asset(run, repo: str, asset_id) -> bool:
    r = _gh(run, ["api", "-X", "DELETE", f"repos/{repo}/releases/assets/{asset_id}"])
    if r.returncode == 0:
        return True
    return "404" in (r.stderr or "") + (r.stdout or "")   # 已不在＝當完成


def _rename_asset(run, repo: str, asset_id, name: str) -> bool:
    r = _gh(run, ["api", "-X", "PATCH", f"repos/{repo}/releases/assets/{asset_id}", "-f", f"name={name}"])
    if r.returncode == 0:
        return True
    g = _gh(run, ["api", f"repos/{repo}/releases/assets/{asset_id}"])   # 遠端可能已成功
    if g.returncode == 0:
        try:
            return json.loads(g.stdout).get("name") == name
        except ValueError:
            return False
    return False


def put(tag: str, path, name: str | None = None, run=subprocess.run) -> None:
    path = Path(path)
    name = name or path.name
    repo = _repo()
    size = path.stat().st_size
    tmp_name = _tmp_name(name, size)

    work = Path(tempfile.mkdtemp(prefix="_release_put_", dir=path.resolve().parent))
    try:
        tmp_file = work / tmp_name
        shutil.copyfile(path, tmp_file)

        def _upload():
            r = _gh(run, ["release", "upload", tag, str(tmp_file), "--repo", repo])
            if r.returncode == 0:
                return True
            a = _find(_list_assets(run, repo, tag), tmp_name)   # 失敗但遠端可能已成功
            return bool(a and int(a.get("size", -1)) == size)

        _retry(_upload, f"上傳 {tmp_name}")

        def _verify():
            assets = _list_assets(run, repo, tag)
            return assets if assets is not None and _find(assets, tmp_name) else None

        assets = _retry(_verify, f"查詢暫名資產 {tmp_name}")
        tmp = _find(assets, tmp_name)
        if int(tmp.get("size", -1)) != size:
            _delete_asset(run, repo, tmp["id"])
            raise PutError(f"{tmp_name} 大小不符（遠端 {tmp.get('size')} ≠ 本機 {size}）；舊資產未動")

        old = _find(assets, name)
        if old is not None:
            _retry(lambda: _delete_asset(run, repo, old["id"]), f"刪除舊資產 {name}")
        _retry(lambda: _rename_asset(run, repo, tmp["id"], name), f"改名 {tmp_name} → {name}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def recover(tag: str, run=subprocess.run, now: datetime | None = None) -> None:
    repo = _repo()
    assets = _list_assets(run, repo, tag)
    if assets is None:
        raise PutError(f"無法列出 {tag} 的資產")
    now = now or datetime.now(timezone.utc)
    by_name = {a["name"]: a for a in assets}
    for action, src, dst in plan_recover(assets, now):
        aid = by_name[src]["id"]
        if action == "rename":
            print(f"::warning::{dst} 缺正式名，把新暫名資產 {src} 接回")
            if not _rename_asset(run, repo, aid, dst):
                raise PutError(f"改名 {src} → {dst} 失敗；不清理其他暫名")
        else:
            if not _delete_asset(run, repo, aid):
                print(f"::warning::刪除過期暫名 {src} 失敗")
            else:
                print(f"刪除過期暫名 {src}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("put")
    p.add_argument("tag")
    p.add_argument("path")
    p.add_argument("--name")
    r = sub.add_parser("recover")
    r.add_argument("tag")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "put":
            put(args.tag, args.path, args.name)
        else:
            recover(args.tag)
    except PutError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
