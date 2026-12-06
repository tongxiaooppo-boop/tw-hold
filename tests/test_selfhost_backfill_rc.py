"""selfhost_backfill：子步驟失敗要反映在退出碼（T-094）。"""
from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

sys.path.insert(0, "scripts")
import selfhost_backfill as sb  # noqa: E402


def _run(monkeypatch, tmp_path, argv, rcs):
    monkeypatch.setattr(sb, "LOG", tmp_path / "backfill.log")
    monkeypatch.setattr(sb, "STEPS", {"raw": ["x", "a"], "events": ["x", "b"]})
    monkeypatch.setattr(sb, "LANES", {"twse": {"raw-TW": ["x", "c"]}, "tpex": {"raw-TWO": ["x", "d"]}})
    it = iter(rcs)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=next(it)))
    monkeypatch.setattr(sys, "argv", ["selfhost_backfill.py", *argv])
    return sb.main()


def test_backfill_any_failure_returns_1(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, [], [0, 3]) == 1
    assert "失敗步驟：events(exit 3)" in (tmp_path / "backfill.log").read_text(encoding="utf-8")


def test_backfill_all_ok_returns_0(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, [], [0, 0]) == 0


def test_backfill_no_step_matched_returns_2(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, ["--lane", "twse", "--only", "raw"], []) == 2
