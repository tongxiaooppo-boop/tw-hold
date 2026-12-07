"""workflow 防呆（CW1，2026-12-06）：失敗保底 artifact、抓取步驟 step timeout、job timeout、run 區塊 bash 語法。"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows"

# 公開 repo 的 artifact 任何登入者可下載：只有路徑本來就進公開 git 的 revenue_watch 可以另存 artifact
ARTIFACT_WFS = ["revenue_watch.yml"]
# 本批 6 支（含 global_macro，只補 job timeout）
ALL_WFS = ["revenue_watch.yml", "selfhost_collect.yml", "openapi_daily.yml", "pcf_retry.yml", "global_macro.yml"]
TIMEOUT_STEPS = {
    "openapi_daily.yml": ["selfhost_openapi_daily.py"],
    "revenue_watch.yml": ["revenue_mops_collect.py"],
    "selfhost_collect.yml": [
        "selfhost_raw_prices.py", "selfhost_chips.py", "selfhost_stophalt.py",
        "selfhost_events.py --official ", "selfhost_events.py --official-act", "selfhost_forecast_snapshot.py",
    ],
}


def _load(name):
    return yaml.safe_load((WF / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", ARTIFACT_WFS)
def test_失敗保底_artifact(name):
    for job in _load(name)["jobs"].values():
        last = job["steps"][-1]
        if not str(last.get("uses", "")).startswith("actions/upload-artifact@"):
            continue
        assert "failure()" in last["if"]
        assert last["with"]["retention-days"] == 7
        return
    pytest.fail(f"{name} 沒有以 upload-artifact 結尾的 job")


@pytest.mark.parametrize("name", list(TIMEOUT_STEPS))
def test_抓取步驟有timeout(name):
    found = set()
    for job in _load(name)["jobs"].values():
        for step in job["steps"]:
            run = step.get("run", "")
            for key in TIMEOUT_STEPS[name]:
                if key in run:
                    found.add(key)
                    assert "timeout-minutes" in step, f"{name} {key} 缺 step timeout"
                    assert step["timeout-minutes"] < job["timeout-minutes"]
    assert found == set(TIMEOUT_STEPS[name])


@pytest.mark.parametrize("name", ["pcf_retry.yml", "global_macro.yml"])
def test_job_timeout(name):
    for jname, job in _load(name)["jobs"].items():
        assert "timeout-minutes" in job, f"{name} job {jname} 缺 timeout-minutes"


def test_run區塊bash語法(tmp_path):
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("找不到 bash")
    n = 0
    for name in sorted(p.name for p in WF.glob("*.yml")):   # T-113：全部 workflow（2026-12-07）
        for jname, job in _load(name)["jobs"].items():
            for i, step in enumerate(job["steps"]):
                run = step.get("run")
                if not run:
                    continue
                f = tmp_path / f"{name}_{jname}_{i}.sh"
                f.write_text(re.sub(r"\$\{\{.*?\}\}", "X", run), encoding="utf-8", newline="\n")
                r = subprocess.run([bash, "-n", str(f)], capture_output=True, text=True)
                assert r.returncode == 0, f"{name} {jname} step{i}: {r.stderr}"
                n += 1
    assert n > 0


# 白名單理由：revenue_watch 另存的路徑（data/revenue_mops、data/derived/value_rank.json）本來就 commit 進公開 repo
PUBLIC_ARTIFACT_OK = {"revenue_watch.yml"}


def test_公開repo不另存私有資料():
    bad = []
    for f in sorted(WF.glob("*.yml")):
        t = f.read_text(encoding="utf-8")
        if ("vars.DATA_REPO" in t or "refdata_sync.py" in t) and "upload-artifact" in t and f.name not in PUBLIC_ARTIFACT_OK:
            bad.append(f.name)
    assert not bad, f"公開 repo 的 artifact 會外流私有資料：{bad}"


def test_事件閘門擋發佈():
    steps = _load("selfhost_datapack.yml")["jobs"]
    steps = next(iter(steps.values()))["steps"]
    gi = next(i for i, s in enumerate(steps) if "selfhost_event_gaps.py" in s.get("run", ""))
    pi = next(i for i, s in enumerate(steps) if "發佈" in s.get("name", "") and i > gi)
    gate = steps[gi]
    assert "--block" in gate["run"]
    assert "continue-on-error" not in gate
    for s in steps[gi:pi + 1]:
        assert "always()" not in str(s.get("if", "")), f"{s.get('name')} 的 if 含 always()，閘門紅了仍會跑"
    stall = next(s for s in steps if "停滯紅燈" in s.get("name", ""))
    assert "always()" in stall["if"]


def _idx(steps, pred):
    return next(i for i, st in enumerate(steps) if pred(st))


def test_停止買賣每日快照接線():
    steps = _load("openapi_daily.yml")["jobs"]["collect"]["steps"]
    si = _idx(steps, lambda st: "selfhost_stophalt.py --out data/selfhost/openapi_stophalt.parquet" in st.get("run", ""))
    ui = _idx(steps, lambda st: st.get("name") == "上傳累積檔")
    assert steps[si]["continue-on-error"] is True
    assert si < ui
    assert "openapi_stophalt.parquet" in steps[_idx(steps, lambda st: st.get("name") == "下載累積檔")]["run"]
    pi = _idx(steps, lambda st: st.get("name") == "上傳停止買賣快照")
    assert "openapi_stophalt.parquet" in steps[pi]["run"]
    assert "stophalt_changed" in steps[pi]["if"] and "!cancelled()" in steps[pi]["if"]
    assert pi > ui
    sc = _load("selfhost_collect.yml")["jobs"]["collect"]["steps"]
    run = sc[_idx(sc, lambda st: "selfhost_stophalt.py" in st.get("run", ""))]["run"]
    assert "--merge-from" in run and "exit $rc" in run
    plain = [ln for ln in run.splitlines() if "selfhost_stophalt.py" in ln and "--merge-from" not in ln]
    assert plain and run.index("--merge-from") < run.index(plain[0])


def test_舊日重驗接線():
    steps = _load("selfhost_collect.yml")["jobs"]["collect"]["steps"]
    ri = _idx(steps, lambda st: "recheck_window" in st.get("run", ""))
    st = steps[ri]
    assert st["run"].count("--force") == 2
    assert st["continue-on-error"] is True
    assert "steps.guard.outputs.run == 'true'" in st["if"]
    assert ri < _idx(steps, lambda s2: "閘門" in s2.get("name", ""))



def test_rebuild有休市日曆步驟():
    steps = _load("rebuild.yml")["jobs"]
    steps = next(j for j in steps.values() if any("git add data/derived/" in s.get("run", "") for s in j["steps"]))["steps"]
    ci = _idx(steps, lambda st: "reference.trading_calendar" in st.get("run", ""))
    gi = _idx(steps, lambda st: "git add data/derived/" in st.get("run", ""))
    assert steps[ci]["continue-on-error"] is True
    assert ci < gi
