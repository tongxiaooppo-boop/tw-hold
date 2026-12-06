"""資料完整度檢查（階段 B「靜默缺資料」共用框架，2026-12-06 Opus）。

⚠️ 本檔在兩個 repo **逐字相同**：tw-swing `src/twswing/data/completeness.py`、
tw-hold `reference/completeness.py`。改一邊要同步另一邊，並更新 FRAMEWORK_VERSION。

## 解決什麼
抓取「成功」但內容少了一部分（家數縮水、某一類整類缺、日期中斷、新值把舊值蓋成空白、
健康檢查自己崩潰），exit 0、沒人知道。這裡只放**純函式**：給數字或表，回 `Finding` 清單；
不打網路、不讀寫 repo 資料（台帳與標紅記號除外，見 `report`）。

## 三種嚴重度（呼叫端依資料重要性選）
- ``block``：不能寫入／發佈。呼叫端看到就不寫、exit 1（例：發佈前資料集落後）。
- ``red``：照常寫（有總比沒有好），但這次 run 最後要標紅。`report` 會寫標紅記號檔，
  workflow 最後一步 `python -m <本模組> --finish` 看到記號就 exit 1。
- ``warn``：只出 ``::warning::``，run 仍綠（例：官方無法回補的缺週，只能揭露）。

使用者偏好自癒、不要通知（2026-09 定）：所以這裡不發任何通知，只讓 run 顏色與台帳說真話。

## 用法樣板
    from twswing.data import completeness as cp          # tw-hold：from reference import completeness as cp
    fs = cp.guarded("月營收", lambda: [
        *cp.count_vs_prev("月營收", n_now, n_prev, level="red"),
        *cp.groups_vs_prev("月營收", now_by_cat, prev_by_cat, level="red"),
    ])
    cp.report(fs, ledger=LEDGER_PATH)                      # 印 annotation、寫 step summary、寫台帳、寫標紅記號
    if cp.has_block(fs):
        return 1                                           # 不寫
"""
from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Mapping

import pandas as pd

FRAMEWORK_VERSION = "2026-12-06"
LEVELS = ("block", "red", "warn")

#: 標紅記號檔：`report` 遇到 block／red 就寫；`--finish` 看到就 exit 1。放工作區，不 commit。
#: 用環境變數 COMPLETENESS_FLAG 可改路徑（測試用）。
DEFAULT_FLAG = ".completeness_red"

LEDGER_COLUMNS = ["ts", "run_id", "dataset", "check", "level", "detail"]


@dataclass(frozen=True)
class Finding:
    dataset: str   # 中文資料集名，例「月營收」「財報快線」
    check: str     # count_drop / group_drop / field_coverage / field_regression / date_gap / stale / crash / fail
    level: str     # block / red / warn
    detail: str    # 一句白話，含數字

    def annotation(self) -> str:
        tag = "warning" if self.level == "warn" else "error"
        return f"::{tag}::【{self.dataset}】{self.detail}"


def _mk(dataset: str, check: str, level: str, detail: str) -> Finding:
    if level not in LEVELS:
        raise ValueError(f"level 只能是 {LEVELS}，收到 {level!r}")
    return Finding(dataset, check, level, detail)


# ── 檢查函式：一律回 list[Finding]（沒問題＝空清單），方便用 * 串接 ──────────────────

def count_vs_prev(dataset: str, n_now: int, n_prev: int | None, *,
                  max_drop: float = 0.2, min_prev: int = 5, level: str = "red") -> list[Finding]:
    """總數比上一期（或同一期上一份快照）。

    - n_prev 為 None 或 < min_prev → 不判（沒有可比的基準）。
    - n_now < n_prev × (1 − max_drop) → 一條 count_drop。
    detail 例：「本次 812 筆，上一期 1,950 筆，少 58%（門檻 20%）」。"""
    if n_prev is None or n_prev < min_prev:
        return []
    if n_now < n_prev * (1 - max_drop):
        drop = 1 - n_now / n_prev
        return [_mk(dataset, "count_drop", level,
                    f"本次 {n_now:,} 筆，上一期 {n_prev:,} 筆，少 {drop:.0%}（門檻 {max_drop:.0%}）")]
    return []


def groups_vs_prev(dataset: str, now: Mapping[str, int], prev: Mapping[str, int], *,
                   ratio: float = 0.9, min_prev: int = 5, level: str = "red") -> list[Finding]:
    """分格家數比上一期（市場別、證券種類、KY 類別…）。整類消失也抓得到。

    只看 prev 裡 ≥ min_prev 的格；now.get(g, 0) < prev[g] × ratio → 一條 group_drop。
    now 裡新出現的格不判。格名照原樣印。結果依格名排序（輸出穩定）。
    detail 例：「上市／KY 本次 0 家，上一期 58 家（門檻 90%）」。"""
    out = []
    for g in sorted(prev, key=str):
        p = prev[g]
        if p < min_prev:
            continue
        n = int(now.get(g, 0))
        if n < p * ratio:
            out.append(_mk(dataset, "group_drop", level,
                           f"{g} 本次 {n:,} 家，上一期 {p:,} 家（門檻 {ratio:.0%}）"))
    return out


def field_coverage(dataset: str, df: pd.DataFrame, fields: Iterable[str], *,
                   min_ratio: float = 0.5, level: str = "red") -> list[Finding]:
    """關鍵欄位非空比例。缺欄＝一條（比例當 0）；空表不判（交給 count_vs_prev）。

    detail 例：「欄位 revenue 有值 31%（門檻 50%）」「缺欄位 eps」。"""
    if df is None or len(df) == 0:
        return []
    out = []
    for f in fields:
        if f not in df.columns:
            out.append(_mk(dataset, "field_coverage", level, f"缺欄位 {f}"))
            continue
        r = float(df[f].notna().mean())
        if r < min_ratio:
            out.append(_mk(dataset, "field_coverage", level,
                           f"欄位 {f} 有值 {r:.0%}（門檻 {min_ratio:.0%}）"))
    return out


def field_regressions(dataset: str, old: pd.DataFrame | None, new: pd.DataFrame,
                      key: str | list[str], fields: Iterable[str], *,
                      max_rows: int = 0, level: str = "red") -> list[Finding]:
    """新值把舊值蓋成空白：同 key 的列，舊表該欄有值、新表 NaN 的列數 > max_rows → 每欄一條。

    只比兩邊都有的 key；任一表缺該欄就跳過該欄。key 重複時各取最後一列。
    detail 例：「欄位 net_income 有 12 檔舊值被蓋成空白（例 2330、2317、1101）」。"""
    if old is None or len(old) == 0 or len(new) == 0:
        return []
    keys = [key] if isinstance(key, str) else list(key)
    o = old.drop_duplicates(keys, keep="last").set_index(keys)
    n = new.drop_duplicates(keys, keep="last").set_index(keys)
    common = o.index.intersection(n.index)
    out = []
    for f in fields:
        if f not in o.columns or f not in n.columns:
            continue
        bad = o.loc[common, f].notna() & n.loc[common, f].isna()
        k = int(bad.sum())
        if k > max_rows:
            ex = "、".join(str(i if not isinstance(i, tuple) else i[0]) for i in bad[bad].index[:3])
            out.append(_mk(dataset, "field_regression", level,
                           f"欄位 {f} 有 {k} 檔舊值被蓋成空白（例 {ex}）"))
    return out


def date_gaps(dataset: str, have: Iterable, expected: Iterable, *,
              level: str = "red", show: int = 5) -> list[Finding]:
    """預期日期（交易日、週別…）中缺了哪些。expected 由呼叫端決定範圍與日曆。

    日期一律轉成 normalize 後的 Timestamp 比對。缺 0 天 → []；否則一條 date_gap。
    detail 例：「缺 3 天：2026-12-01、2026-12-02、2026-12-03」（超過 show 個加「…等」）。"""
    h = {pd.Timestamp(d).normalize() for d in have}
    miss = sorted({pd.Timestamp(d).normalize() for d in expected} - h)
    if not miss:
        return []
    s = "、".join(f"{d:%Y-%m-%d}" for d in miss[:show]) + ("…等" if len(miss) > show else "")
    return [_mk(dataset, "date_gap", level, f"缺 {len(miss)} 天：{s}")]


def staleness(dataset: str, asof, reference, *, max_lag: int,
              expected: Iterable | None = None, level: str = "block") -> list[Finding]:
    """資料截止日落後。

    - expected 為 None：落後＝(reference − asof) 日曆天數。
    - expected 給交易日清單：落後＝expected 中 asof < d ≤ reference 的天數（交易日）。
    - asof 為 None／NaT → 一條（「讀不到截止日」）。
    落後 > max_lag → 一條 stale。detail 例：「截止 2026-12-02，落後 3 個交易日（容許 1）」。"""
    if asof is None or pd.isna(asof):
        return [_mk(dataset, "stale", level, "讀不到截止日")]
    a = pd.Timestamp(asof).normalize()
    r = pd.Timestamp(reference).normalize()
    if expected is None:
        lag, unit = (r - a).days, "天"
    else:
        lag = sum(1 for d in expected if a < pd.Timestamp(d).normalize() <= r)
        unit = "個交易日"
    if lag > max_lag:
        return [_mk(dataset, "stale", level, f"截止 {a:%Y-%m-%d}，落後 {lag} {unit}（容許 {max_lag}）")]
    return []


def failed(dataset: str, detail: str, *, level: str = "red") -> list[Finding]:
    """直接記一條失敗（抓取失敗、步驟非零退出…等沒有數字可比的情況），check＝fail。"""
    return [_mk(dataset, "fail", level, detail)]


def guarded(dataset: str, fn: Callable[[], list[Finding]], *, level: str = "red") -> list[Finding]:
    """執行檢查；檢查本身丟例外 → 一條 crash（例外＝失敗，不准默默當成通過）。"""
    try:
        return list(fn())
    except Exception as e:  # noqa: BLE001
        return [_mk(dataset, "crash", level, f"檢查程式自己出錯：{type(e).__name__}: {e}")]


# ── 上一期家數的狀態檔（沒有現成「上一期」可讀的 collector 用）──────────────────────

def load_counts(path: Path) -> dict[str, int]:
    """讀 {格名: 家數} JSON；檔案不存在或壞掉 → {}（第一次跑不判）。"""
    try:
        return {str(k): int(v) for k, v in json.loads(Path(path).read_text(encoding="utf-8")).items()}
    except (FileNotFoundError, ValueError, AttributeError):
        return {}


def save_counts(path: Path, counts: Mapping[str, int]) -> None:
    """寫 {格名: 家數}（排序、縮排 1、UTF-8）。呼叫端只在**沒有 block／red**時才存，
    否則壞的一次會變成下一次的基準。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({str(k): int(v) for k, v in sorted(counts.items(), key=lambda kv: str(kv[0]))},
                            ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ── 輸出 ───────────────────────────────────────────────────────────────────────

def has_block(fs: Iterable[Finding]) -> bool:
    return any(f.level == "block" for f in fs)


def has_red(fs: Iterable[Finding]) -> bool:
    """block 或 red。"""
    return any(f.level in ("block", "red") for f in fs)


def _flag_path() -> Path:
    return Path(os.environ.get("COMPLETENESS_FLAG", DEFAULT_FLAG))


def report(fs: Iterable[Finding], *, ledger: Path | None = None,
           now: pd.Timestamp | None = None) -> list[Finding]:
    """把檢查結果交代清楚，回傳原清單。

    1. 每條印 annotation（warn → ::warning::，其餘 ::error::）。
    2. 有 GITHUB_STEP_SUMMARY 就附一張表（資料集／檢查／嚴重度／說明）。
    3. ledger 有給、且在 CI（GITHUB_ACTIONS=true）或 COMPLETENESS_LEDGER_LOCAL=1 → 每條 append
       一列 CSV（LEDGER_COLUMNS；檔案不存在先寫表頭；UTF-8）。本機試跑不寫，免得弄髒資料目錄。
       ts＝台北時間到秒（now 可注入），run_id＝環境變數 GITHUB_RUN_ID，沒有就空字串。
       台帳放在該資料自己的目錄（例 data/revenue_mops/_quality.csv），讓 workflow 原有的 git add 帶上。
    4. 有 block／red → 寫標紅記號檔（內容＝每條 annotation 一行，append）。
    空清單：什麼都不做（不印、不建檔）。"""
    fs = list(fs)
    if not fs:
        return fs
    for f in fs:
        print(f.annotation())
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as fh:
            fh.write("\n| 資料集 | 檢查 | 嚴重度 | 說明 |\n|---|---|---|---|\n")
            for f in fs:
                fh.write(f"| {f.dataset} | {f.check} | {f.level} | {f.detail} |\n")
    in_ci = (os.environ.get("GITHUB_ACTIONS") == "true"
             or os.environ.get("COMPLETENESS_LEDGER_LOCAL") == "1")
    if ledger is not None and in_ci:
        ts = (now if now is not None else pd.Timestamp.now(tz="Asia/Taipei").tz_localize(None)).floor("s")
        p = Path(ledger)
        p.parent.mkdir(parents=True, exist_ok=True)
        new = not p.exists()
        with open(p, "a", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            if new:
                w.writerow(LEDGER_COLUMNS)
            for f in fs:
                w.writerow([f"{ts:%Y-%m-%d %H:%M:%S}", os.environ.get("GITHUB_RUN_ID", ""),
                            f.dataset, f.check, f.level, f.detail])
    if has_red(fs):
        with open(_flag_path(), "a", encoding="utf-8") as fh:
            for f in fs:
                if f.level in ("block", "red"):
                    fh.write(f.annotation() + "\n")
    return fs


def finish() -> int:
    """workflow 最後一步（`if: always()`）：有標紅記號 → 印出內容、exit 1；沒有 → 0。"""
    p = _flag_path()
    if not p.exists():
        print("完整度檢查：無標紅項目")
        return 0
    print("完整度檢查：本次有資料不完整（已照常寫入／產出，但 run 標紅）：")
    print(p.read_text(encoding="utf-8"), end="")
    return 1


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--finish"]:
        raise SystemExit(finish())
    print("用法：python -m <本模組> --finish")
    raise SystemExit(2)
