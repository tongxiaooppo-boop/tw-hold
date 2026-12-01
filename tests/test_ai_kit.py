"""AI 分析師報告下載區測試（任務書 v1 2026-11-30）。"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

from app import ai_kit_view, stock_pack


def test_kit_files_exist():
    for key, (_, fn) in ai_kit_view.KIT_FILES.items():
        assert (ai_kit_view.KIT_DIR / fn).is_file()
        assert ai_kit_view.read_kit(key).strip()


def test_skill_matches_ai6_source():
    src = Path("D:/g/ai6/SKILL_ai6_lite.md")
    if not src.exists():
        pytest.skip("本機沒有 ai6 原檔")
    assert src.read_bytes() == (ai_kit_view.KIT_DIR / "skill_ai6.md").read_bytes()


def test_skill_core_rules():
    t = ai_kit_view.read_kit("skill")
    for w in ("偏多", "證據不足", "不給買入價", "15 次"):
        assert w in t, w


def test_no_old_terms():
    for k in ("skill", "guide"):
        t = ai_kit_view.read_kit(k)
        for w in ("最高買價", "失效價", "技能 A", "技能 B", "下載 A", "下載 B"):
            assert w not in t, (k, w)


def test_brief_name_format():
    now = datetime(2026, 11, 30, 12, 0, tzinfo=stock_pack.TPE)
    z = stock_pack.zip_name("2317", now)
    assert stock_pack.brief_name("2317", "20261130") == "2317_20261130_brief.md"
    assert z[:-len(".zip")] == stock_pack.brief_name("2317", "20261130")[:-len("_brief.md")]
    assert stock_pack.brief_name("2317").endswith("_brief.md")


def test_view_no_heavy_import():
    import app.ai_kit_view  # noqa: F401
    assert "app.streamlit_app" not in sys.modules
