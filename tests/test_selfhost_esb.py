"""D02 興櫃 selfhost_esb 驗收（Opus 定 2026-12-09：測試名與預期值不准改；`...` 的部分由實作者填）。
固定資料：tests/fixtures/esb/esb_20261209_1400.json＝2026-12-09 15:05 官方原始回應（Date 1151209、Time 140006、380 檔）。
不准連網：一律 monkeypatch `_get_json`。now 一律明確傳入。"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import selfhost_esb as S  # noqa: E402

FX = Path(__file__).parent / "fixtures" / "esb" / "esb_20261209_1400.json"
LATE = datetime(2026, 12, 9, 19, 0, tzinfo=S.TZ)      # 晚於 READY

NAN = float("nan")
TSD_HEADER = "key,date,stock_id,name,market,open,high,low,close,volume,amount,change,limit,shares,transactions,price_basis,last_price"


def _row(ticker, avg=30.0, volume=100, src=S.SRC_OFFICIAL, snap="140006", day="2026-12-04"):
    return dict(date=day, ticker=ticker, name="x", prev_avg=NAN, high=avg, low=avg, avg=avg, last=avg,
                volume=volume, snap_time=snap, src=src)


def _frame(*rows):
    return S._typed(pd.DataFrame(list(rows)))


def _find(payload, code):
    return next(r for r in payload if r["SecuritiesCompanyCode"] == code)


def _write_tsd(root, day="2026-12-04", rows=()):
    path = root / "data" / "universe" / "daily" / f"{day}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([TSD_HEADER, *rows]) + "\n", encoding="utf-8")


def _emerging(code, close, last, volume, basis, day="2026-12-04"):
    return f"{day}_{code},{day},{code},n{code},emerging,,{close},{close},{close},{volume},0,0,,,,{basis},{last}"


@pytest.fixture
def payload():
    return json.loads(FX.read_text(encoding="utf-8"))


def test_parse_實際回應(payload):
    """now=LATE → OK；380 列；date 全 2026-12-09；snap_time 全 "140006"；有成交（volume>0）341 檔；
    1260 列 avg 30.83、high 31.0、low 30.7、last 30.7、prev_avg 30.48、volume 7000。"""
    df, st = S.parse(payload, LATE)
    assert st == S.OK and len(df) == 380
    assert (df.date == pd.Timestamp("2026-12-09")).all() and (df.snap_time == "140006").all()
    assert int((df.volume > 0).sum()) == 341
    r = df.loc[df.ticker == "1260"].iloc[0]
    assert (r.avg, r.high, r.low, r["last"], r.prev_avg, r.volume) == (30.83, 31.0, 30.7, 30.7, 30.48, 7000)
    assert (df.src == S.SRC_OFFICIAL).all() and list(df.columns) == S.COLS


def test_parse_沒成交價格是NaN不是0(payload):
    """2255（官方全 "0"）：avg／high／low／last 皆 NaN、volume 0、prev_avg 10.98；
    3117（整列空白、volume "-"）：價格全 NaN、volume 0。整張表 PRICE_COLS 沒有任何 0。"""
    df, st = S.parse(payload, LATE)
    r = df.loc[df.ticker == "2255"].iloc[0]
    assert r[["avg", "high", "low", "last"]].isna().all() and r.volume == 0 and r.prev_avg == 10.98
    r = df.loc[df.ticker == "3117"].iloc[0]
    assert r[S.PRICE_COLS].isna().all() and r.volume == 0
    assert not (df[S.PRICE_COLS] == 0).any().any()


def test_parse_Average不會取成PreviousAveragePrice(payload):
    """把 1260 的 PreviousAveragePrice 改 99.99 → avg 仍是 30.83。"""
    _find(payload, "1260")["PreviousAveragePrice"] = "99.99"
    df, st = S.parse(payload, LATE)
    r = df.loc[df.ticker == "1260"].iloc[0]
    assert st == S.OK and r.avg == 30.83 and r.prev_avg == 99.99


def test_parse_今天盤中太早(payload):
    """now=2026-12-09 17:59 → (None, TOO_EARLY)；now=2026-12-10 09:00（回應是前一天）→ OK（休市日／隔天早上照收，日期取回應的）。"""
    assert S.parse(payload, datetime(2026, 12, 9, 17, 59, tzinfo=S.TZ)) == (None, S.TOO_EARLY)
    df, st = S.parse(payload, datetime(2026, 12, 10, 9, 0, tzinfo=S.TZ))
    assert st == S.OK and (df.date == pd.Timestamp("2026-12-09")).all()


def test_parse_多個日期或缺鍵拒收(payload):
    """第一列 Date 改 1151208 → (None, ERROR)；刪掉第一列的 Average 鍵 → (None, ERROR)；None／[] → (None, ERROR)。"""
    payload[0]["Date"] = "1151208"
    assert S.parse(payload, LATE) == (None, S.ERROR)
    payload[0]["Date"] = "1151209"
    del payload[0]["Average"]
    assert S.parse(payload, LATE) == (None, S.ERROR)
    assert S.parse(None, LATE) == (None, S.ERROR)
    assert S.parse([], LATE) == (None, S.ERROR)


def test_parse_檔數不足拒收(payload):
    """只留前 100 列 → (None, ERROR)。"""
    assert S.parse(payload[:100], LATE) == (None, S.ERROR)


def test_parse_合理性不符只清價格不丟列(payload):
    """把 1260 的 Average 改 99（> Highest 31）→ OK、仍 380 列、1260 的 avg／high／low／last 為 NaN、volume 仍 7000。"""
    _find(payload, "1260")["Average"] = "99"
    df, st = S.parse(payload, LATE)
    r = df.loc[df.ticker == "1260"].iloc[0]
    assert st == S.OK and len(df) == 380
    assert r[["avg", "high", "low", "last"]].isna().all() and r.volume == 7000


def test_price_volume_roc轉換():
    """_price："30.5"→30.5；"0"、"0.00"、""、"-"、None→NaN。_volume："1,234"→1234；"-"、""→0；"x"→ValueError。
    _roc_date："1151209"→date(2026,12,9)；"115129"→ValueError。"""
    assert S._price("30.5") == 30.5
    for v in ("0", "0.00", "", "-", None):
        assert pd.isna(S._price(v))
    assert S._volume("1,234") == 1234 and S._volume("-") == 0 and S._volume("") == 0
    with pytest.raises(ValueError):
        S._volume("x")
    assert S._roc_date("1151209") == date(2026, 12, 9)
    with pytest.raises(ValueError):
        S._roc_date("115129")


def test_import_tsd_只取emerging_無成交是NaN(tmp_path):
    """tmp 建 data/universe/daily/2026-12-04.csv（表頭照 TSD：key,date,stock_id,name,market,open,high,low,close,volume,
    amount,change,limit,shares,transactions,price_basis,last_price），放 twse 1 列、emerging 2 列（1260 有成交 close 30.02、
    1293 price_basis "無成交" volume 0）→ 2 列；1260 avg 30.02、last 29.45；1293 價格全 NaN；src 全 tw-stock-data。
    目錄不存在 → FileNotFoundError。"""
    root = tmp_path / "tsd"
    twse_row = "2026-12-04_2330,2026-12-04,2330,台積電,twse,1000,1010,990,1000,5000,0,0,,,,實際,1000"
    _write_tsd(root, rows=[twse_row, _emerging("1260", "30.02", "29.45", 6026, "均價/額推算"),
                           _emerging("1293", "", "", 0, "無成交")])
    df = S.import_tsd(root)
    assert len(df) == 2 and (df.src == S.SRC_TSD).all()
    a = df.loc[df.ticker == "1260"].iloc[0]
    assert a.avg == 30.02 and a["last"] == 29.45
    assert df.loc[df.ticker == "1293", S.PRICE_COLS].isna().all(axis=None)
    with pytest.raises(FileNotFoundError):
        S.import_tsd(tmp_path / "nothing")


def test_merge_rows_official蓋TSD且計數(capsys):
    """TSD 2 列＋official 同主鍵 2 列（1 列 avg 不同）→ 全 official、回 1、stdout 有 ::warning::。"""
    old = _frame(_row("1260", 30.0, src=S.SRC_TSD, snap=""), _row("1293", 50.0, src=S.SRC_TSD, snap=""))
    new = _frame(_row("1260", 30.0), _row("1293", 51.0))
    out, n = S.merge_rows(old, new)
    assert len(out) == 2 and (out.src == S.SRC_OFFICIAL).all() and n == 1
    assert "::warning::" in capsys.readouterr().out


def test_merge_rows_official之間snap_time大的勝():
    """同主鍵兩列 official，snap_time "140006" 與 "150010" → 留 150010（不管 old／new 順序）。"""
    early, late = _row("1260", 30.0, snap="140006"), _row("1260", 31.0, snap="150010")
    for old, new in ((early, late), (late, early)):
        out, _ = S.merge_rows(_frame(old), _frame(new))
        assert len(out) == 1 and out.iloc[0].snap_time == "150010" and out.iloc[0].avg == 31.0


def test_compare_NaN對NaN算相符():
    a = _frame(_row("1260", NAN, volume=0), _row("1293", 30.0))
    b = _frame(_row("1260", NAN, volume=0), _row("1293", 30.004), _row("1500", 10.0))
    res = S.compare(a, b)
    assert len(res) == 1 and res.iloc[0].rows == 2 and res.iloc[0].only_a == 0 and res.iloc[0].only_b == 1
    assert res.iloc[0].ratio == 1.0
    c = _frame(_row("1260", NAN, volume=0), _row("1293", 31.0))
    assert S.compare(a, c).iloc[0].ratio == 0.75
    assert S.compare(a, _frame(_row("1260", 1.0, day="2026-12-05"))).empty


def test_write_價格是0或負不寫(tmp_path):
    out = tmp_path / "esb.parquet"
    with pytest.raises(ValueError):
        S.write(_frame(_row("1260", 0.0)), out)
    with pytest.raises(ValueError):
        S.write(_frame(_row("1260", -1.0)), out)
    assert not out.exists()
    S.write(_frame(_row("1260", NAN, volume=0)), out)
    assert out.exists()


def test_write_讀回型別一致(tmp_path, payload):
    df, _ = S.parse(payload, LATE)
    out = tmp_path / "sub" / "esb.parquet"
    S.write(df, out)
    back = S._read(out)
    assert len(back) == 380 and (back.dtypes == S._typed(df).dtypes).all()
    assert back.avg.isna().sum() == df.avg.isna().sum() and not back.snap_time.isna().any()


def test_main_收集併入(tmp_path, monkeypatch, payload, capsys):
    """now=LATE → 回 0、檔案 380 列、stdout 有「資料日期 2026-12-09」「快照 14:00:06」「有成交 341」。"""
    out = tmp_path / "esb.parquet"
    monkeypatch.setattr(S, "OUT", out)
    monkeypatch.setattr(S, "_get_json", lambda *a, **k: payload)
    assert S.main([], now=LATE) == 0
    assert len(S._read(out)) == 380
    text = capsys.readouterr().out
    assert "資料日期 2026-12-09" in text and "快照 14:00:06" in text and "有成交 341" in text


def test_main_太早回1不寫(tmp_path, monkeypatch, payload):
    out = tmp_path / "esb.parquet"
    monkeypatch.setattr(S, "OUT", out)
    monkeypatch.setattr(S, "_get_json", lambda *a, **k: payload)
    assert S.main([], now=datetime(2026, 12, 9, 17, 59, tzinfo=S.TZ)) == 1
    assert not out.exists()


def test_main_import_tsd只補缺的主鍵(tmp_path, monkeypatch):
    out = tmp_path / "out" / "esb.parquet"
    monkeypatch.setattr(S, "OUT", out)
    S.write(_frame(_row("1260", 40.0)), out)
    root = tmp_path / "tsd"
    _write_tsd(root, rows=[_emerging("1260", "30.00", "30.00", 100, "均價/額推算"),
                           _emerging("1293", "50.00", "50.00", 10, "均價/額推算")])
    assert S.main(["--import-tsd", str(root)]) == 0
    back = S._read(out).set_index("ticker")
    assert back.loc["1260", "avg"] == 40.0 and back.loc["1260", "src"] == S.SRC_OFFICIAL
    assert back.loc["1293", "avg"] == 50.0 and back.loc["1293", "src"] == S.SRC_TSD
