"""app／build_*／fetch_bundle／reference／screener／scripts 不得用主機時區取「今天」
（GitHub runner 是 UTC，台灣 00:00–07:59 會算成昨天）。用 reference.tpe_time；
真的要主機時間的行尾加 `# tz-ok: 理由`。"""
import re
from datetime import datetime as _real_dt
from datetime import timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PAT = re.compile(r"date\.today\(\)|datetime\.(now|today)\(\)|Timestamp\.(now|today)\(\)")
OK = re.compile(r"tz=|ZoneInfo|timezone\.utc|TAIPEI|# tz-ok")


def _files():
    for d in ("app", "reference", "screener", "scripts"):
        yield from (ROOT / d).rglob("*.py")
    for pat in ("build_*.py", "fetch_bundle.py"):
        yield from ROOT.glob(pat)


def test_沒有主機時間的今天():
    bad = []
    for p in _files():
        for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if PAT.search(ln) and not OK.search(ln):
                bad.append(f"{p.relative_to(ROOT)}:{i}: {ln.strip()[:80]}")
    assert not bad, "\n".join(bad)


def test_tpe_time_跨日(monkeypatch):
    from reference import tpe_time

    class FakeDT(_real_dt):
        @classmethod
        def now(cls, tz=None):
            return _real_dt(2026, 12, 6, 23, 30, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(tpe_time, "datetime", FakeDT)
    assert tpe_time.taipei_date() == pd.Timestamp("2026-12-07").date()
    assert tpe_time.taipei_today() == pd.Timestamp("2026-12-07")
    assert tpe_time.taipei_now() == pd.Timestamp("2026-12-07 07:30")
