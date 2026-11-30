"""AI 分析師報告下載區測試（任務書 v1 2026-11-30）。"""
from __future__ import annotations

import sys
from datetime import datetime

from app import ai_kit_view, stock_pack


def test_kit_files_exist():
    for key, (_, fn) in ai_kit_view.KIT_FILES.items():
        assert (ai_kit_view.KIT_DIR / fn).is_file()
        assert ai_kit_view.read_kit(key).strip()


def test_skill_split():
    a = ai_kit_view.read_kit("skill_a")
    b = ai_kit_view.read_kit("skill_b")
    assert "## 6." in a and "report.json" not in a
    assert "report.json" in b and "## 7." in b


def test_shared_block_identical():
    def blk(t):
        i = t.index("<!-- 共用規則開始")
        j = t.index("<!-- 共用規則結束 -->") + len("<!-- 共用規則結束 -->")
        return t[i:j]
    assert blk(ai_kit_view.read_kit("skill_a")) == blk(ai_kit_view.read_kit("skill_b"))


def test_no_rating_words():
    for k in ("skill_a", "skill_b", "guide"):
        t = ai_kit_view.read_kit(k)
        for w in ("買進（", "中立（", "減碼（", "評等門檻"):
            assert w not in t, (k, w)


def test_guide_mentions_all():
    g = ai_kit_view.read_kit("guide")
    for w in ("下載 A", "下載 B", "技能 A", "技能 B"):
        assert w in g


def test_brief_name_format():
    now = datetime(2026, 11, 30, 12, 0, tzinfo=stock_pack.TPE)
    z = stock_pack.zip_name("2317", now)
    assert stock_pack.brief_name("2317", "20261130") == "2317_20261130_brief.md"
    assert z[:-len(".zip")] == stock_pack.brief_name("2317", "20261130")[:-len("_brief.md")]
    assert stock_pack.brief_name("2317").endswith("_brief.md")


def test_view_no_heavy_import():
    import app.ai_kit_view  # noqa: F401
    assert "app.streamlit_app" not in sys.modules
