"""zip 閘門：倒退、縮水、錨點最新收盤≠官方未還原收盤，都要擋。"""
from __future__ import annotations

import sys
import zipfile

import pandas as pd

sys.path.insert(0, "scripts")
import selfhost_zip_gate as zg  # noqa: E402


def _stock_list(n=2000, named=None, sectors=None):
    named = n if named is None else named
    sectors = n if sectors is None else sectors
    rows = ["ticker,code,name,market,sector"]
    for i in range(n):
        rows.append(f"{1000 + i}.TW,{1000 + i},{'名' if i < named else ''},上市,{'電子' if i < sectors else ''}")
    return "\n".join(rows) + "\n"


def _zip(path, last_close=100.0, last_day="2026-10-07", codes=(("0050", "TW"), ("2330", "TW"), ("6488", "TWO")),
         stock_list=None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("data/stock_list.csv", _stock_list() if stock_list is None else stock_list)
        for c, mk in codes:
            z.writestr(f"data/{c}.{mk}.csv", f"Date,Open,High,Low,Close,Volume\n2026-10-06,1,1,1,99,1\n{last_day},1,1,1,{last_close},1\n")
            z.writestr(f"data/institutional/{c}_inst.csv", "ticker,date,total_net\nx,2026-10-07,1\n")
            z.writestr(f"data/margin/{c}_margin.csv", "ticker,date,margin_balance\nx,2026-10-07,1\n")


RAW = pd.DataFrame({"ticker": ["0050", "2330", "6488"], "date": pd.to_datetime(["2026-10-07"] * 3), "close": [100.0] * 3})
MAN = {"complete_day": "2026-10-07"}


def test_正常通過(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    errs, stats = zg.check(p, MAN, RAW, {"complete_day": "2026-10-06", "zip": {"price_files": 3}})
    assert errs == [] and stats["price_files"] == 3


def test_完整日倒退要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    errs, _ = zg.check(p, MAN, RAW, {"complete_day": "2026-10-08"})
    assert any("倒退" in e for e in errs)


def test_錨點最新收盤不等於官方未還原收盤要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p, last_close=95.0)                     # 例：當日事件因子被乘到最新一列
    errs, _ = zg.check(p, MAN, RAW, None)
    assert sum("官方未還原收盤" in e for e in errs) == 3


def test_檔數縮水與錨點缺檔要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p, codes=(("0050", "TW"), ("2330", "TW")))
    errs, _ = zg.check(p, MAN, RAW, {"complete_day": "2026-10-07", "zip": {"price_files": 100}})
    assert any("縮水" in e for e in errs) and any("6488" in e for e in errs)


def test_manifest有中間缺日要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    errs, _ = zg.check(p, {**MAN, "gaps": {"raw_prices.TW": ["2026-10-06"]}}, RAW, None)
    assert any("中間缺日" in e for e in errs)


def test_法人融資最後日不等於完整日要擋(tmp_path):
    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as z:
        for c, mk in (("0050", "TW"), ("2330", "TW"), ("6488", "TWO")):
            z.writestr(f"data/{c}.{mk}.csv", "Date,Open,High,Low,Close,Volume\n2026-10-07,1,1,1,100.0,1\n")
            z.writestr(f"data/institutional/{c}_inst.csv", "ticker,date,total_net\nx,2026-10-05,1\n")
            z.writestr(f"data/margin/{c}_margin.csv", "ticker,date,margin_balance\nx,2026-10-07,1\n")
    errs, _ = zg.check(p, MAN, RAW, None)
    assert any("inst 錨點最後日" in e for e in errs) and not any("margin 錨點" in e for e in errs)


def test_法人融資錨點檔全找不到不可靜默通過(tmp_path):
    p = tmp_path / "a.zip"
    with zipfile.ZipFile(p, "w") as z:
        for c, mk in (("0050", "TW"), ("2330", "TW"), ("6488", "TWO")):
            z.writestr(f"data/{c}.{mk}.csv", "Date,Open,High,Low,Close,Volume\n2026-10-07,1,1,1,100.0,1\n")
        z.writestr("data/institutional/9999_inst.csv", "ticker,date,total_net\nx,2026-10-07,1\n")
        z.writestr("data/margin/9999_margin.csv", "ticker,date,margin_balance\nx,2026-10-07,1\n")
    errs, _ = zg.check(p, MAN, RAW, None)
    assert sum("錨點檔都找不到" in e for e in errs) == 2


def test_通過時manifest寫入published_at(tmp_path):
    import json
    import re
    z, m, r = tmp_path / "a.zip", tmp_path / "m.json", tmp_path / "raw.parquet"
    _zip(z)
    m.write_text(json.dumps(MAN), encoding="utf-8")
    RAW.to_parquet(r)
    assert zg.main(["--zip", str(z), "--manifest", str(m), "--raw", str(r)]) == 0
    out = json.loads(m.read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", out["published_at"])


def test_stock_list產業別空掉要擋_打斷閉環(tmp_path):
    """PAT 到期 → bundle 拿不到 → sector 全空 → tw-swing 全宇宙零候選：閘門要在發佈前擋下。"""
    p = tmp_path / "a.zip"
    _zip(p, stock_list=_stock_list(n=2000, sectors=0))
    errs, stats = zg.check(p, MAN, RAW, None)
    assert any("產業別" in e for e in errs) and stats["stock_list_sector"] == 0


def test_stock_list名稱縮水相對已發佈要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p, stock_list=_stock_list(n=2000, named=1950, sectors=1950))
    pub = {"complete_day": "2026-10-06", "zip": {"price_files": 3, "stock_list_named": 2100, "stock_list_sector": 2100}}
    errs, _ = zg.check(p, MAN, RAW, pub)
    assert any("縮水" in e and "名稱" in e for e in errs)


def test_zip缺stock_list要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    with zipfile.ZipFile(p) as zin, zipfile.ZipFile(tmp_path / "b.zip", "w") as zout:
        for n in zin.namelist():
            if n != "data/stock_list.csv":
                zout.writestr(n, zin.read(n))
    errs, _ = zg.check(tmp_path / "b.zip", MAN, RAW, None)
    assert any("stock_list" in e for e in errs)


def test_完整日列數相對已發佈縮水超過10pct要擋(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    man = {**MAN, "cday_rows": {"raw_prices.TWO": 400, "raw_prices.TW": 1090}}
    pub = {"complete_day": "2026-10-06", "cday_rows": {"raw_prices.TWO": 870, "raw_prices.TW": 1092}}
    errs, _ = zg.check(p, man, RAW, pub)
    assert any("半邊殘缺" in e and "raw_prices.TWO" in e for e in errs)
    assert not any("raw_prices.TW " in e for e in errs)


def test_列數縮水容許依表_法人10pct_日線5pct(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    man = {**MAN, "cday_rows": {"inst.TWO": 755, "raw_prices.TWO": 800}}
    pub = {"complete_day": "2026-10-06", "cday_rows": {"inst.TWO": 808, "raw_prices.TWO": 862}}   # 都約 -7%
    errs, _ = zg.check(p, man, RAW, pub)
    assert any("raw_prices.TWO" in e for e in errs) and not any("inst.TWO" in e for e in errs)


def test_merge重抓確認過的鍵不比縮水(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    man = {**MAN, "cday_rows": {"inst.TW": 916}, "rows_confirmed": ["inst.TW"]}
    pub = {"complete_day": "2026-10-06", "cday_rows": {"inst.TW": 1039}}
    errs, _ = zg.check(p, man, RAW, pub)
    assert not any("inst.TW" in e for e in errs)


def test_補位未分類不算有產業別_來源全斷時閘門仍要擋(tmp_path):
    """universe 與 carry 都拿不到 → 近期交易個股全被補成『未分類（新上市）』；不能讓補位標籤蒙混過下限。"""
    rows = ["ticker,code,name,market,sector"]
    for i in range(2000):
        rows.append(f"{1000 + i}.TW,{1000 + i},名,上市,{zg.UNCLASSIFIED}")
    p = tmp_path / "a.zip"
    _zip(p, stock_list=chr(10).join(rows) + chr(10))
    errs, stats = zg.check(p, MAN, RAW, None)
    assert stats["stock_list_sector"] == 0
    assert any("產業別" in e for e in errs) and any("補位" in e for e in errs)


def _zip_with_prices(path, n_tw_etf=0, n_tw=6, n_inst=3):
    """在標準 zip 之外加日線／法人檔，讓分格與檔數可控。"""
    _zip(path)
    with zipfile.ZipFile(path, "a") as z:
        for i in range(n_tw_etf):
            z.writestr(f"data/00{900 + i}.TW.csv", "Date,Close\n2026-10-07,1\n")
        for i in range(n_tw):
            z.writestr(f"data/{3000 + i}.TW.csv", "Date,Close\n2026-10-07,1\n")
        for i in range(n_inst):
            z.writestr(f"data/institutional/x{i}_inst.csv", "ticker,date,total_net\nx,2026-10-07,1\n")


def test_zip_group_etf_missing_blocks(tmp_path):
    p = tmp_path / "a.zip"
    _zip_with_prices(p, n_tw_etf=0)
    pub = {"complete_day": "2026-10-06", "zip": {"price_files_by_group": {"TW／ETF": 10, "TW／股票": 8}}}
    errs, stats = zg.check(p, MAN, RAW, pub)
    assert any("TW／ETF" in e for e in errs)
    assert stats["price_files_by_group"].get("TW／ETF", 0) == 1   # 基底 zip 的錨點 0050 本身是 ETF


def test_zip_group_first_time_no_judge(tmp_path):
    p = tmp_path / "a.zip"
    _zip_with_prices(p)
    errs, stats = zg.check(p, MAN, RAW, {"complete_day": "2026-10-06", "zip": {"price_files": 3}})
    assert not any("日線" in e and "TW／" in e for e in errs)
    assert "price_files_by_group" in stats and stats["price_files_by_group"]["TW／股票"] == 7


def test_zip_inst_files_drop_blocks(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    errs, stats = zg.check(p, MAN, RAW, {"complete_day": "2026-10-06", "zip": {"inst_files": 100}})
    assert stats["inst_files"] == 3 and any("inst_files" in e for e in errs)


def test_zip_cday_key_vanished_blocks(tmp_path):
    p = tmp_path / "a.zip"
    _zip(p)
    man = {**MAN, "cday_rows": {"raw_prices.TW": 1000}}
    pub = {"complete_day": "2026-10-06", "cday_rows": {"raw_prices.TW": 1000, "margin.TWO": 700}}
    errs, _ = zg.check(p, man, RAW, pub)
    assert any("margin.TWO" in e and "分格消失" in e for e in errs)
