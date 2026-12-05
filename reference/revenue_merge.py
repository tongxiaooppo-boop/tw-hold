"""月營收長表（OpenAPI）＋MOPS 當晚收集的補缺月（全 tw-hold 共用）。

規則：長表已有的 (ticker, month) 以長表為準，MOPS 只補缺的；只收 first_seen_at 日期 ≤ asof；
revenue 缺值或 ≤0 不收；目錄／檔不存在或讀檔失敗 → 不中斷。
MOPS 最新一期的上月／去年同月值會更正長表既有月份（mops_corrections／apply_corrections）。
"""
from __future__ import annotations

from pathlib import Path

import re

import pandas as pd

MOPS_COLS = ["ticker", "month", "revenue", "first_seen_at"]


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"ticker": pd.Series(dtype="str"), "month": pd.Series(dtype="str"),
                         "revenue": pd.Series(dtype="float64"),
                         "first_seen_at": pd.Series(dtype="datetime64[ns]")})


def mops_months(mops_dir: Path, asof: pd.Timestamp | None = None) -> pd.DataFrame:
    """讀 mops_dir 全部 *.parquet → [ticker(裸代號), month "YYYY-MM", revenue, first_seen_at(tz-naive)]。"""
    mops_dir = Path(mops_dir)
    files = sorted(mops_dir.glob("*.parquet")) if mops_dir.is_dir() else []
    parts = []
    for f in files:
        try:
            d = pd.read_parquet(f, columns=["code", "period", "revenue", "first_seen_at"])
        except Exception:
            continue
        parts.append(pd.DataFrame({
            "ticker": d["code"].astype(str),
            "month": d["period"].astype(str),
            "revenue": pd.to_numeric(d["revenue"], errors="coerce").astype("float64"),
            "first_seen_at": pd.to_datetime(d["first_seen_at"], errors="coerce", utc=False)}))
    if not parts:
        return _empty()
    out = pd.concat(parts, ignore_index=True)
    seen = out["first_seen_at"]
    if getattr(seen.dt, "tz", None) is not None:
        seen = seen.dt.tz_localize(None)
    out["first_seen_at"] = seen.astype("datetime64[ns]")
    out = out[out["first_seen_at"].notna() & out["revenue"].notna() & (out["revenue"] > 0)]
    if asof is not None:
        out = out[out["first_seen_at"].dt.normalize() <= pd.Timestamp(asof).normalize()]
    out = (out.sort_values(["first_seen_at", "ticker", "month"], kind="stable")
              .drop_duplicates(["ticker", "month"], keep="first"))
    return out.sort_values(["ticker", "month"]).reset_index(drop=True)[MOPS_COLS]


def fill_missing_months(long: pd.DataFrame, mops: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """只加長表沒有的 (ticker, month)；announced＝first_seen_at 當天；欄位／dtype 同 long。"""
    if mops is None or mops.empty:
        return long, 0
    have = pd.MultiIndex.from_frame(long[["ticker", "month"]].astype(str)) if len(long) else \
        pd.MultiIndex.from_arrays([[], []])
    key = pd.MultiIndex.from_frame(mops[["ticker", "month"]].astype(str))
    add = mops[~key.isin(have)]
    if add.empty:
        return long, 0
    new = pd.DataFrame({"ticker": add["ticker"].astype(str).values,
                        "month": add["month"].astype(str).values,
                        "revenue": add["revenue"].astype("float64").values})
    if "announced" in long.columns:
        new["announced"] = add["first_seen_at"].dt.normalize().values
    new = new.reindex(columns=list(long.columns))
    for c in long.columns:
        try:
            new[c] = new[c].astype(long[c].dtype)
        except Exception:
            pass
    out = pd.concat([long, new], ignore_index=True)
    out = out.sort_values(["ticker", "month"], kind="stable").reset_index(drop=True)
    return out, len(new)
MOPS_DIR_DEFAULT = Path(__file__).resolve().parents[1] / "data" / "revenue_mops"


_PERIOD_RE = re.compile(r"^\d{4}-\d{2}\.parquet$")


def mops_corrections(mops_dir: Path, asof: pd.Timestamp | None = None) -> pd.DataFrame:
    """只讀 period 最新的 MOPS 檔 → [ticker(裸代號), month "YYYY-MM", revenue]。
    每列最多兩筆：(code, period−1 月, revenue_prev_month)、(code, period−12 月, revenue_last_year)。
    asof 非 None 時只收 first_seen_at 日期 ≤ asof；值缺／≤0／非有限數不收；讀不到 → 空表。"""
    cols = ["ticker", "month", "revenue"]
    empty = pd.DataFrame({"ticker": pd.Series(dtype="str"), "month": pd.Series(dtype="str"),
                          "revenue": pd.Series(dtype="float64")})
    mops_dir = Path(mops_dir)
    if not mops_dir.is_dir():
        return empty
    files = sorted(f for f in mops_dir.iterdir() if _PERIOD_RE.match(f.name))
    if not files:
        return empty
    try:
        d = pd.read_parquet(files[-1])
    except Exception:
        return empty
    if "code" not in d.columns or "period" not in d.columns:
        return empty
    if asof is not None:
        if "first_seen_at" not in d.columns:
            return empty
        seen = pd.to_datetime(d["first_seen_at"], errors="coerce")
        if getattr(seen.dt, "tz", None) is not None:
            seen = seen.dt.tz_localize(None)
        d = d[seen.dt.normalize() <= pd.Timestamp(asof).normalize()]
    rows = []
    for r in d.to_dict("records"):
        try:
            per = pd.Period(str(r["period"]), "M")
        except Exception:
            continue
        for col, shift in (("revenue_prev_month", 1), ("revenue_last_year", 12)):
            v = pd.to_numeric(r.get(col), errors="coerce")
            if pd.isna(v) or not (v > 0) or v == float("inf"):
                continue
            rows.append({"ticker": str(r["code"]), "month": str(per - shift), "revenue": float(v)})
    if not rows:
        return empty
    return pd.DataFrame(rows, columns=cols).drop_duplicates(["ticker", "month"], keep="last").reset_index(drop=True)


def apply_corrections(long: pd.DataFrame, corr: pd.DataFrame,
                      tol: float = 0.001) -> tuple[pd.DataFrame, list[dict]]:
    """只改 long 裡已存在的 (ticker, month)，且 |舊−新| > |新|×tol 才改 revenue；不新增列。"""
    if corr is None or corr.empty or long.empty:
        return long, []
    new_map = {(str(t), str(m)): float(v) for t, m, v in zip(corr["ticker"], corr["month"], corr["revenue"])}
    out = long.copy()
    changes = []
    idx = []
    vals = []
    for i, (t, m, old) in enumerate(zip(out["ticker"].astype(str), out["month"].astype(str), out["revenue"])):
        new = new_map.get((t, m))
        if new is None or pd.isna(old):
            continue
        if abs(old - new) > abs(new) * tol:
            changes.append({"ticker": t, "month": m, "old": float(old), "new": new})
            idx.append(i)
            vals.append(new)
    if idx:
        col = out.columns.get_loc("revenue")
        out.iloc[idx, col] = pd.Series(vals).astype(out["revenue"].dtype).values
    return out, changes
