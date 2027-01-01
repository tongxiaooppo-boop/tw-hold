"""每日收集重大訊息（上市＋上櫃 OpenAPI）→ data/derived/material_news.parquet。規格：collab/to-sonnet-news.md §3。"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from reference import material_news as mn  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(_REPO / "data" / "derived" / "material_news.parquet"))
    ap.add_argument("--seed-tsd", default=None)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--require-existing", action="store_true")
    ap.add_argument("--today", default=None)
    a = ap.parse_args(argv)
    out = Path(a.out)
    now = datetime.now(timezone(timedelta(hours=8)))
    today = a.today or now.strftime("%Y-%m-%d")

    if a.require_existing and not out.exists():
        print(f"::error::--require-existing：{out} 不存在，不寫檔")
        return 1
    old = pd.read_parquet(out) if out.exists() else None

    new: list[pd.DataFrame] = []
    failed: list[str] = []
    n = {"twse": 0, "tpex": 0, "tsd": 0}
    if not a.no_fetch:
        ok = 0
        for key, label, url, parse in (("twse", "TWSE", mn.TWSE_URL, mn.parse_twse),
                                       ("tpex", "TPEx", mn.TPEX_URL, mn.parse_tpex)):
            try:
                d = parse(mn.fetch_json(url))
                new.append(d)
                n[key] = len(d)
                ok += 1
            except Exception as e:  # noqa: BLE001
                print(f"::warning::{label}抓取失敗：{e}")
                failed.append(label)
        if ok == 0:
            print("::error::上市、上櫃都抓取失敗，不寫檔")
            return 1
    if a.seed_tsd:
        since = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=mn.KEEP_DAYS)).strftime("%Y-%m-%d")
        d = mn.read_tsd(Path(a.seed_tsd), since)
        new.append(d)
        n["tsd"] = len(d)

    res = mn.merge(old, new, today)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    res.to_parquet(part, index=False)
    part.replace(out)
    before = 0 if old is None else len(old)
    lo, hi = (res["date"].min(), res["date"].max()) if len(res) else ("-", "-")
    print(f"material_news: 總 {len(res)} 列 ({lo}~{hi})；本次 twse={n['twse']} tpex={n['tpex']} tsd={n['tsd']}；新增 {len(res) - before}")
    if not a.no_fetch and (gap := mn.missing_days(res, now)):
        print(f"::warning::重大訊息缺日（靠每週 TSD 補）：{'、'.join(gap)}")
    if failed and os.environ.get("GITHUB_OUTPUT"):      # 成功的市場照樣存檔上傳，最後才讓 job 變紅
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"failed={'、'.join(failed)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
