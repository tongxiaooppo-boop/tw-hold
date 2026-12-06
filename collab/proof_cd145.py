"""C-D1／C-D4／C-D5 驗收：用本機 bundle 真實資料組卡，檢查卡片字（Opus 2026-12-06）。"""
import json
import os
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
sys.path[:0] = ["app", "."]
import pandas as pd  # noqa: E402
import bundle_data as bd  # noqa: E402
import val_inputs  # noqa: E402
import val_view as vv  # noqa: E402
from screener import val_card  # noqa: E402

CLS = {x["ticker"]: x for x in json.loads(Path("data/derived/stock_class.json").read_text(encoding="utf-8"))["stocks"]}
ASOF = pd.Timestamp("2026-12-06")
fails = []


def view(code):
    inp = val_inputs.card_inputs(code, ASOF, CLS.get(code), bundle=bd)
    card = val_card.build_card(**inp)
    return card, vv.card_view(card, code, None)


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


for code in ("1409", "1718", "2207", "2905"):          # C-D4
    card, cv = view(code)
    check(card.get("no_gross") is True, f"{code} no_gross True")
    if cv.eps:
        check((vv.NONOP_LABEL, vv.NO_GROSS_SHORT, "—") in cv.eps.kv, f"{code} EPS 卡有報表無毛利科目列")

card, cv = view("2330")                                   # C-D1
row = next((r for r in cv.eps.kv if r[0] == vv.NONOP_LABEL), None)
check(row is not None and "2026Q3" in row[1] and "⚠" not in row[1], f"2330 業外列 {row}")
check(card.get("bvps_basis") is None, "2330 PE 路線不給 bvps_basis")

card, cv = view("2884")                                   # C-D5 PB
check(card.get("nonop_flag") is None, "2884 金融不給 nonop_flag")
check(not any(r[0] == vv.NONOP_LABEL for r in cv.eps.kv), "2884 EPS 卡沒有業外列")
check(cv.price.base_text is not None and "（股數：" in cv.price.base_text, f"2884 base_text {cv.price.base_text}")

card, cv = view("3252")                                   # C-D5 C 層
check(card.get("bvps_basis") is not None, f"3252 bvps_basis {card.get('bvps_basis')}")
check(any("（股數：" in x for x in cv.price.extra), f"3252 extra {cv.price.extra}")

import stock_pack  # noqa: E402
brief = stock_pack.build_brief(stock_pack.build_pack("1409", news_fetch=False).files)
check("報表無毛利科目" in str(brief), "1409 brief 有報表無毛利科目")

print("PROOF OK" if not fails else f"PROOF FAIL {len(fails)}")
