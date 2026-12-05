"""產 `data/derived/buffett_checks.json`（逐股 10 年檢核）與 `buffett_list.json`（認證名單＋價格）。
任務書 2026-12-05 v2。檢核規則全在 screener/buffett.py；本檔只做 IO。

checks 檔不放時間戳、輸出穩定（沒變就不產生新 commit）；list 檔每天變價格。
用法：python build_buffett.py [--asof YYYY-MM-DD] [--limit N]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

REPO = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "app"))

UPSTREAM = REPO / "data" / "upstream" / "fundamentals"
DERIVED = REPO / "data" / "derived"


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) or f in (float("inf"), float("-inf")) else f


def _card_prices(code, asof, cls_by, bundle):
    """建估值卡取價格；失敗回 None。"""
    from app import val_inputs
    from screener import val_card, value_rank as vr
    kw = val_inputs.card_inputs(code, asof, cls_by.get(code), DERIVED, bundle)
    if "missing" in kw:
        return None
    card = val_card.build_card(**kw)
    prices = card.get("prices") or {}
    # 分類同估值排行（value_rank.category）：高成長／循環的合理價用近期 EPS，距合理價會看起來很便宜
    group, why = vr.category((cls_by.get(code) or {}).get("type"), vr.eps_ratio(kw["qf"]),
                             vr.revenue_growth(kw["qf"]))
    return dict(price=_num(card.get("price")), px_date=card.get("px_date"),
                cheap=_num(prices.get("cheap")), fair=_num(prices.get("fair")),
                dear=_num(prices.get("dear")), group=group, why=why)


def _make_bundle():
    from scripts.val2_dryrun_cards import LocalBundle
    return LocalBundle()


def main(argv: list[str] | None = None) -> int:
    from screener import buffett
    from app.checklist import is_finance

    ap = argparse.ArgumentParser(description="產 data/derived/buffett_checks.json、buffett_list.json")
    ap.add_argument("--asof", default=None)
    ap.add_argument("--limit", type=int, default=None, help="只算前 N 檔（本機試跑，寫 *.limit.json）")
    args = ap.parse_args(argv)

    now = _dt.datetime.now(ZoneInfo("Asia/Taipei"))
    asof_s = args.asof or now.date().isoformat()
    asof = pd.Timestamp(asof_s)

    try:
        income = pd.read_parquet(UPSTREAM / "income.parquet")
        uni = pd.read_parquet(UPSTREAM / "universe.parquet")
        balance = pd.read_parquet(UPSTREAM / "balance.parquet")
        cashflow = pd.read_parquet(UPSTREAM / "cashflow.parquet")
    except Exception as exc:  # noqa: BLE001
        print(f"錯誤：讀不到基本面資料（{type(exc).__name__}: {exc}），中止且不覆寫舊 JSON。", file=sys.stderr)
        return 1
    end = buffett.end_year(income)
    if end is None:
        print("錯誤：算不出最新完整年度（income 沒有 12-31 季資料），中止且不覆寫舊 JSON。", file=sys.stderr)
        return 1

    inc_g = {k: g for k, g in income.groupby("ticker")}
    bal_g = {k: g for k, g in balance.groupby("ticker")}
    cf_g = {k: g for k, g in cashflow.groupby("ticker")}
    empty_i, empty_b, empty_c = income.iloc[0:0], balance.iloc[0:0], cashflow.iloc[0:0]

    recs = []
    for r in uni.to_dict("records"):
        t = str(r["ticker"])
        recs.append((t.split(".")[0], t, r))
    recs.sort(key=lambda x: x[0])
    if args.limit:
        recs = recs[: args.limit]

    stocks: dict[str, dict] = {}
    certified: list[tuple[str, dict]] = []
    insufficient = 0
    for code, t, r in recs:
        industry = r.get("industry")
        fin = bool(is_finance(industry))
        a = buffett.annual_table(inc_g.get(t, empty_i), bal_g.get(t, empty_b), cf_g.get(t, empty_c), end)
        rows = buffett.checks(a, fin)
        v = buffett.verdict(rows)
        if not rows:
            insufficient += 1
        stocks[code] = dict(name=r.get("stock_name"), industry=industry, fin=fin,
                            passed=v["passed"], total=v["total"], certified=v["certified"], rows=rows)
        if v["certified"]:
            certified.append((code, stocks[code]))

    checks_doc = {"end_year": end, "years": buffett.YEARS, "thresholds": buffett.THRESHOLDS,
                  "stocks": dict(sorted(stocks.items()))}

    # 認證名單＋價格
    cls_by = {}
    try:
        cls_by = {str(c.get("ticker")): c for c in
                  json.load(open(DERIVED / "stock_class.json", encoding="utf-8"))["stocks"]}
    except Exception as exc:  # noqa: BLE001
        print(f"警告：讀不到 stock_class.json（{exc}），價格欄可能缺。", file=sys.stderr)
    bundle = None
    fails = 0
    list_rows = []
    if certified:
        try:
            from app import val_inputs
            val_inputs.ensure_multiples()
            bundle = _make_bundle()
        except Exception as exc:  # noqa: BLE001
            print(f"警告：估值資料載入失敗（{type(exc).__name__}: {exc}），價格欄全 null。", file=sys.stderr)
    for code, s in certified:
        p = None
        if bundle is not None:
            try:
                p = _card_prices(code, asof, cls_by, bundle)
            except Exception as exc:  # noqa: BLE001
                print(f"{code} 建卡失敗：{type(exc).__name__}: {exc}", file=sys.stderr)
        if p is None:
            fails += 1
            p = dict(price=None, px_date=None, cheap=None, fair=None, dear=None, group=None, why=None)
        gap = (p["price"] / p["fair"] - 1) if p["price"] is not None and p["fair"] not in (None, 0) else None
        list_rows.append(dict(ticker=code, name=s["name"], industry=s["industry"], fin=s["fin"], gap=gap, **p))
    list_rows.sort(key=lambda x: (x["gap"] is None, x["gap"] if x["gap"] is not None else 0, x["ticker"]))
    list_doc = {"asof": asof_s, "built_at": now.replace(microsecond=0).isoformat(), "end_year": end,
                "certified_n": len(certified), "rows": list_rows}

    DERIVED.mkdir(parents=True, exist_ok=True)
    sfx = ".limit.json" if args.limit else ".json"
    (DERIVED / f"buffett_checks{sfx}").write_text(
        json.dumps(checks_doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    (DERIVED / f"buffett_list{sfx}").write_text(
        json.dumps(list_doc, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"已寫 buffett_checks.json：股票 {len(stocks)}、資料不足 {insufficient}、認證 {len(certified)}；"
          f"buffett_list.json：{len(certified)} 檔，建卡失敗 {fails}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
