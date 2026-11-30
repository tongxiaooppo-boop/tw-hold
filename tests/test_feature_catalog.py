"""功能說明分頁：內容資料跟實際 NAV／鬧鐘／workflow 一致。"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import feature_catalog as fc  # noqa: E402
from app import feature_view as fv  # noqa: E402

WF = ROOT / ".github" / "workflows"


def _nav() -> list[str]:
    src = (ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    m = re.search(r"^NAV = \[n for n in (\[.*?\])\s*\n\s*if ", src, re.S | re.M)
    names = re.findall(r'"([^"]+)"', m.group(1))
    on = re.search(r"^REVENUE_PAGE_ON = (True|False)", src, re.M).group(1) == "True"
    return [n for n in names if on or n != "月營收"]


def _schedule() -> dict[str, set[str]]:
    js = (ROOT / "cloudflare" / "schedule.js").read_text(encoding="utf-8")
    body = js[js.index("export const SCHEDULE"):]
    body = body[:body.index("];")]
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    out: dict[str, set[str]] = {}
    for line in body.splitlines():
        m = re.search(r'workflow:\s*"([^"]+)".*?times:\s*\[([^\]]*)\]', line)
        if m:
            out.setdefault(m.group(1), set()).update(re.findall(r"\d\d:\d\d", m.group(2)))
    return out


def test_每個分頁都有說明():
    assert _nav() == [p["page"] for p in fc.PAGES]


def test_鬧鐘時間與schedule_js一致():
    jobs = {j["workflow"].split("/", 1)[1]: set(j["times"]) for j in fc.JOBS if j["trigger"] == "鬧鐘"}
    assert jobs == _schedule()


def test_有cron的workflow都列在JOBS():
    listed = {j["workflow"] for j in fc.JOBS}
    for f in sorted(WF.glob("*.yml")):
        if re.search(r"^\s*-\s*cron:", f.read_text(encoding="utf-8"), re.M):
            assert f"tw-hold/{f.name}" in listed, f.name


def test_引用的workflow檔存在():
    refs = [w for p in fc.PAGES for w in p["workflows"]] + [j["workflow"] for j in fc.JOBS]
    swing = ROOT.parent / "tw-swing" / ".github" / "workflows"
    for w in refs:
        repo, name = w.split("/", 1)
        if repo == "tw-hold":
            assert (WF / name).exists(), w
        elif repo == "tw-swing" and swing.is_dir():
            assert (swing / name).exists(), w


def test_trigger值合法():
    for j in fc.JOBS:
        assert j["trigger"] in fv.TRIGGER_ORDER, j
        if j["trigger"] != "鬧鐘":
            assert j["times"] == [], j


def test_jobs_rows排序():
    rows = fv.jobs_rows(fc.JOBS)
    assert len(rows) == len(fc.JOBS)
    assert list(rows[0]) == ["做什麼", "時間（台北）", "觸發方式", "程式"]
    texts = [fv.TRIGGER_TEXT[t] for t in fv.TRIGGER_ORDER]
    idx = [texts.index(r["觸發方式"]) for r in rows]
    assert idx == sorted(idx)
    alarm = [j["what"] for j in fc.JOBS if j["trigger"] == "鬧鐘"]
    assert [r["做什麼"] for r in rows[:len(alarm)]] == alarm


def test_page_card_html跳脫():
    h = fv.page_card_html({"page": "x", "summary": "<b>hi</b>", "items": ["<i>"], "update": "u", "workflows": []})
    assert "&lt;b&gt;" in h and "<b>hi" not in h and "&lt;i&gt;" in h
