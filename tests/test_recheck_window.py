"""K8 舊日重驗窗口與更正列數。"""
from datetime import date, timedelta

import numpy as np
import pandas as pd

from reference.recheck_window import _window_for_slot, count_changed, recheck_window


def test_重驗窗口_長度與不碰近期():
    d = date(2026, 12, 6)
    for i in range(400):
        today = d + timedelta(days=i)
        s, e = recheck_window(today)
        assert (e - s).days == 13
        assert e <= today - timedelta(days=15)


def _d0():
    d = date(2026, 1, 1)
    while (d.toordinal() // 7) % 26 != 0:
        d += timedelta(days=1)
    return d


def test_重驗窗口_一輪日曆上首尾相接():
    d0 = _d0()
    wins = [recheck_window(d0 + timedelta(days=7 * i)) for i in range(26)]
    for (s1, e1), (s2, e2) in zip(wins, wins[1:]):
        assert e2 == s1 - timedelta(days=1)
    assert (wins[0][1] - wins[-1][0]).days + 1 == 364
    covered = set()
    for s, e in wins:
        days = {s + timedelta(days=i) for i in range((e - s).days + 1)}
        assert not (covered & days)
        covered |= days
    assert len(covered) == 364


def test_重驗窗口_k25最舊553天():
    today = _d0() + timedelta(days=7 * 25)
    assert (today.toordinal() // 7) % 26 == 25
    s, _ = recheck_window(today)
    assert s == today - timedelta(days=553)


def test_重驗窗口_同週同段():
    base = (date(2026, 12, 7).toordinal() // 7) * 7        # 該週第一天（ordinal）
    wins = {recheck_window(date.fromordinal(base + i))[0] - timedelta(days=i) for i in range(7)}
    ks = {(date.fromordinal(base + i).toordinal() // 7) % 26 for i in range(7)}
    assert len(ks) == 1 and wins


def test_重驗窗口_slot公式():
    assert _window_for_slot(date(2026, 12, 7), 0, 14, 15) == (date(2026, 11, 9), date(2026, 11, 22))
    assert _window_for_slot(date(2026, 12, 7), 1, 14, 15) == (date(2026, 10, 19), date(2026, 11, 1))


def test_count_changed_只算同鍵值變():
    old = pd.DataFrame({"k": ["a", "b"], "close": [1.0, 2.0]})
    new = pd.DataFrame({"k": ["a", "b", "c"], "close": [1.5, 2.0, 9.0]})
    assert count_changed(old, new, ["k"], ["close"]) == 1


def test_count_changed_NaN相同():
    old = pd.DataFrame({"k": ["a"], "volume": [np.nan]})
    new = pd.DataFrame({"k": ["a"], "volume": [np.nan]})
    assert count_changed(old, new, ["k"], ["volume"]) == 0
