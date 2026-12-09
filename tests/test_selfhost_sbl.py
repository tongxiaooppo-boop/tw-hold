"""D08 借券 selfhost_sbl 驗收（Opus 定 2026-12-09：測試名與預期值不准改；`...` 的部分由實作者填）。
固定資料：tests/fixtures/sbl/{twse,tpex}_20261204.json＝2026-12-04 官方原始回應（Opus 實抓）。
不准連網：所有 fetch 一律 monkeypatch `_get_json`。"""
import json
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import selfhost_sbl as S  # noqa: E402

FX = Path(__file__).parent / "fixtures" / "sbl"
DAY = date(2026, 12, 4)


def _load(name):
    return json.loads((FX / name).read_text(encoding="utf-8"))


@pytest.fixture
def twse():
    return _load("twse_20261204.json")


@pytest.fixture
def tpex():
    return _load("tpex_20261204.json")

NOW = datetime(2026, 12, 5, 9, 0, tzinfo=S.TZ)
NODATA_TWSE = {"stat": "很抱歉，沒有符合條件的資料!"}
NODATA_TPEX = {"date": "20261203", "tables": [], "stat": "ok"}


def _bump(row, idx=12, n=1000):
    row[idx] = f"{int(row[idx].replace(',', '')) + n:,}"


def _fake_get(monkeypatch, responder):
    """responder(url) -> payload；回傳呼叫計數 list。sleep 一律 0。"""
    calls = []
    monkeypatch.setattr(S, "SLEEP_SEC", 0)

    def fake(url, retries=3):
        calls.append(url)
        return responder(url)
    monkeypatch.setattr(S, "_get_json", fake)
    return calls


def _by_market(twse, tpex):
    return lambda url: twse if "twse.com.tw" in url else tpex


def _row(ticker, market="TW", day="2026-12-04", src=S.SRC_OFFICIAL, bal=100, note=""):
    return dict(date=day, ticker=ticker, market=market, s_prev=0, s_sell=0, s_buy=0, s_ret=0, s_balance=0, s_limit=0,
                sbl_prev=bal, sbl_sell=0, sbl_return=0, sbl_adj=0, sbl_balance=bal, sbl_limit=10, note=note, src=src)


def _frame(*rows):
    return S._typed(pd.DataFrame(list(rows)))


def _tsd_csv(path, rows):
    """rows: (stock_id, sbl_prev, sbl_balance) → 依 TSD 欄名寫檔。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["date,stock_id,s_prev,s_sell,s_buy,s_ret,s_balance,s_limit,sbl_prev,sbl_sell,sbl_return,sbl_adj,sbl_balance,sbl_limit,note"]
    for sid, prev, bal in rows:
        lines.append(f"{path.stem},{sid},0,0,0,0,0,1000,{prev},0,0,0,{bal},5,")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _fetched(twse, tpex):
    t, _ = S.parse_twse(twse, DAY)
    o, _ = S.parse_tpex(tpex, DAY)
    return pd.concat([t, o], ignore_index=True)


# ---- 解析 ----
def test_parse_twse_實際回應_列數與台積電(twse):
    """預期：狀態 OK；1,313 列；market 全 TW；2330 列＝s_prev 19000, s_sell 0, s_buy 11000, s_ret 8000, s_balance 0,
    s_limit 6483092516, sbl_prev 17665514, sbl_sell 51000, sbl_return 0, sbl_adj 0, sbl_balance 17716514,
    sbl_limit 460116, note "X"；006208 在表內（sbl_balance 14144000）；沒有 2887I、910322、合計列。"""
    df, st = S.parse_twse(twse, DAY)
    assert st == S.OK and len(df) == 1313 and (df.market == "TW").all()
    r = df.loc[df.ticker == "2330"].iloc[0]
    expected = dict(s_prev=19000, s_sell=0, s_buy=11000, s_ret=8000, s_balance=0, s_limit=6483092516,
                    sbl_prev=17665514, sbl_sell=51000, sbl_return=0, sbl_adj=0, sbl_balance=17716514, sbl_limit=460116)
    for k, v in expected.items():
        assert r[k] == v, k
    assert r.note == "X"
    assert df.loc[df.ticker == "006208", "sbl_balance"].iloc[0] == 14144000
    assert not df.ticker.isin(["2887I", "910322"]).any() and not (df.ticker == "").any()
    assert not df.ticker.str.contains("合計").any()


def test_parse_tpex_實際回應_列數與006201(tpex):
    """預期：狀態 OK；936 列；market 全 TWO；006201 列 s_balance 6000、sbl_balance 557000、sbl_limit 9005、note ""。"""
    df, st = S.parse_tpex(tpex, DAY)
    assert st == S.OK and len(df) == 936 and (df.market == "TWO").all()
    r = df.loc[df.ticker == "006201"].iloc[0]
    assert r.s_balance == 6000 and r.sbl_balance == 557000 and r.sbl_limit == 9005 and r.note == ""


def test_parse_twse_非交易日回NO_DATA(capsys):
    """stat="很抱歉，沒有符合條件的資料!"（其他鍵缺）→ (None, NO_DATA)，不印 warning。"""
    assert S.parse_twse({"stat": "很抱歉，沒有符合條件的資料!"}, DAY) == (None, S.NO_DATA)
    # 2026-12-09 實測週六（12-06）的真實回應：stat OK、data 空、groups 空
    sat = {"stat": "OK", "date": "20261206", "fields": S.FIELDS_TWSE, "data": [], "groups": []}
    assert S.parse_twse(sat, date(2026, 12, 6)) == (None, S.NO_DATA)
    assert capsys.readouterr().out == ""


def test_parse_tpex_非交易日回NO_DATA(tpex):
    """tables=[] → (None, NO_DATA)；tables[0].data=[] → (None, NO_DATA)。"""
    assert S.parse_tpex({"date": "20261204", "tables": [], "stat": "ok"}, DAY) == (None, S.NO_DATA)
    tpex["tables"][0]["data"] = []
    assert S.parse_tpex(tpex, DAY) == (None, S.NO_DATA)


def test_parse_twse_欄名改版拒收(twse):
    """fields[12] 改成 "餘額" → (None, ERROR)。"""
    twse["fields"][12] = "餘額"
    assert S.parse_twse(twse, DAY) == (None, S.ERROR)


def test_parse_twse_groups位置不對拒收(twse):
    """groups 的融券 span 改 5 → (None, ERROR)；刪掉 groups 鍵 → (None, ERROR)。"""
    twse["groups"][1]["span"] = 5
    assert S.parse_twse(twse, DAY) == (None, S.ERROR)
    del twse["groups"]
    assert S.parse_twse(twse, DAY) == (None, S.ERROR)


def test_parse_日期不符拒收(twse, tpex):
    """傳 day=2026-12-03 解析 12-04 的回應 → 兩邊都 (None, ERROR)。"""
    other = date(2026, 12, 3)
    assert S.parse_twse(twse, other) == (None, S.ERROR)
    assert S.parse_tpex(tpex, other) == (None, S.ERROR)


def test_parse_恆等式不符超過BAD_MAX整張拒收(twse):
    """把前 20 列的當日餘額（欄 12）各加 1000 → (None, ERROR)（20/1313 > 1%）。"""
    for row in twse["data"][:20]:
        _bump(row)
    assert S.parse_twse(twse, DAY) == (None, S.ERROR)


def test_parse_恆等式少數不符只丟那幾列(twse):
    """只改 2330 那列欄 12 加 1000 → OK、1,312 列、沒有 2330。"""
    row = next(r for r in twse["data"] if r[0].strip() == "2330")
    _bump(row)
    df, st = S.parse_twse(twse, DAY)
    assert st == S.OK and len(df) == 1312 and not (df.ticker == "2330").any()


def test_parse_列數不足拒收(twse):
    """data 只留前 100 列 → (None, ERROR)。"""
    twse["data"] = twse["data"][:100]
    assert S.parse_twse(twse, DAY) == (None, S.ERROR)


def test_num_千分位與空值():
    """"1,234"→1234；""、"-"、"--"、None→0；" 5 "→5；"abc" raise ValueError。"""
    assert S._num("1,234") == 1234
    for v in ("", "-", "--", None):
        assert S._num(v) == 0
    assert S._num(" 5 ") == 5
    with pytest.raises(ValueError):
        S._num("abc")


# ---- 抓取流程（monkeypatch _get_json；sleep 也要 patch 成不等）----
def test_fetch_day_今天太早不發請求(monkeypatch):
    """now=2026-12-04 21:00（台北）抓 12-04 → (None, TOO_EARLY)，_get_json 呼叫 0 次；抓 12-05 同樣 TOO_EARLY。"""
    calls = _fake_get(monkeypatch, lambda url: None)
    now = datetime(2026, 12, 4, 21, 0, tzinfo=S.TZ)
    assert S.fetch_day(date(2026, 12, 4), now) == (None, S.TOO_EARLY)
    assert S.fetch_day(date(2026, 12, 5), now) == (None, S.TOO_EARLY)
    assert len(calls) == 0


def test_fetch_day_兩邊OK合併(monkeypatch, twse, tpex):
    """now=2026-12-05 09:00 抓 12-04 → OK、2,249 列（1313＋936）、KEY 不重複。"""
    _fake_get(monkeypatch, _by_market(twse, tpex))
    df, st = S.fetch_day(DAY, NOW)
    assert st == S.OK and len(df) == 1313 + 936 == 2249
    assert not df.duplicated(S.KEY).any()


def test_fetch_day_一邊NO_DATA一邊OK算ERROR(monkeypatch, tpex):
    """上市回 stat 非 OK、上櫃回正常 → (None, ERROR)。"""
    _fake_get(monkeypatch, _by_market(NODATA_TWSE, tpex))
    assert S.fetch_day(DAY, NOW) == (None, S.ERROR)


def test_latest_ready_day():
    """22:44 → 前一天；22:45 → 當天。"""
    tz = S.TZ
    assert S.latest_ready_day(datetime(2026, 12, 4, 22, 44, tzinfo=tz)) == date(2026, 12, 3)
    assert S.latest_ready_day(datetime(2026, 12, 4, 22, 45, tzinfo=tz)) == date(2026, 12, 4)


# ---- TSD 匯入／合併／比對 ----
def test_import_tsd_讀兩市場_丟恆等式不符(tmp_path):
    """tmp 建 data/universe/sbl/2026-12-04.csv（3 列，其中 1 列恆等式不符）與 otcsbl/2026-12-04.csv（2 列）
    → 4 列、src 全 tw-stock-data、market 各自正確；HIST_START 之前的檔案不讀。兩個目錄都沒有 → FileNotFoundError。"""
    d = tmp_path / "data" / "universe"
    _tsd_csv(d / "sbl" / "2026-12-04.csv", [("2330", 100, 100), ("2317", 50, 50), ("2454", 10, 99)])   # 2454 不符
    _tsd_csv(d / "otcsbl" / "2026-12-04.csv", [("6488", 5, 5), ("3293", 7, 7)])
    _tsd_csv(d / "sbl" / "2014-12-31.csv", [("1101", 1, 1)])                                           # HIST_START 之前
    df = S.import_tsd(tmp_path)
    assert len(df) == 4 and (df.src == S.SRC_TSD).all()
    assert set(df.loc[df.market == "TW", "ticker"]) == {"2330", "2317"}
    assert set(df.loc[df.market == "TWO", "ticker"]) == {"6488", "3293"}
    assert not (df.ticker == "1101").any()
    with pytest.raises(FileNotFoundError):
        S.import_tsd(tmp_path / "nothing")


def test_merge_rows_official蓋TSD且計數值不同的筆數(capsys):
    """同 D09：TSD 2 列＋official 同主鍵 2 列（1 列數值不同）→ 2 列、全 official、回傳 1、stdout 有 ::warning::。"""
    old = _frame(_row("2330", src=S.SRC_TSD, bal=100), _row("2317", src=S.SRC_TSD, bal=50))
    new = _frame(_row("2330", bal=100), _row("2317", bal=51))
    out, n = S.merge_rows(old, new)
    assert len(out) == 2 and (out.src == S.SRC_OFFICIAL).all() and n == 1
    assert "::warning::" in capsys.readouterr().out


def test_merge_rows_TSD不蓋official():
    old = _frame(_row("2330", bal=100))
    new = _frame(_row("2330", src=S.SRC_TSD, bal=999))
    out, n = S.merge_rows(old, new)
    assert len(out) == 1 and out.iloc[0].src == S.SRC_OFFICIAL and out.iloc[0].sbl_balance == 100 and n == 0


def test_compare_官方與自己完全相符(twse, tpex):
    """fetch 結果與自己 compare → 每個 market 一列，ratio 1.0、only_a=only_b=0。無共同日 → 空表。"""
    df = _fetched(twse, tpex)
    res = S.compare(df, df)
    assert len(res) == 2 and set(res.market) == {"TW", "TWO"}
    assert (res.ratio == 1.0).all() and (res.only_a == 0).all() and (res.only_b == 0).all()
    assert sorted(res.rows) == [936, 1313]
    shifted = df.assign(date=df.date + pd.Timedelta(days=1))
    empty = S.compare(df, shifted)
    assert empty.empty and list(empty.columns) == ["date", "market", "rows", "only_a", "only_b", "ratio"]


# ---- 寫檔與 CLI ----
def test_write_主鍵重複或負餘額不寫(tmp_path):
    out = tmp_path / "sub" / "sbl.parquet"
    with pytest.raises(ValueError):
        S.write(_frame(_row("2330"), _row("2330")), out)
    neg = _row("2330", bal=-5)
    with pytest.raises(ValueError):
        S.write(_frame(neg), out)
    assert not out.exists()
    S.write(_frame(_row("2330")), out)
    assert out.exists()


def test_write_讀回型別一致(tmp_path, twse, tpex):
    """寫入 fetch 結果再 _read → dtypes 與 _typed 相同、列數相同、note 無 NaN。"""
    df = _fetched(twse, tpex)
    out = tmp_path / "sbl.parquet"
    S.write(df, out)
    back = S._read(out)
    assert len(back) == len(df) == 2249
    assert (back.dtypes == S._typed(df).dtypes).all()
    assert not back.note.isna().any()


def test_main_date_併入(tmp_path, monkeypatch, twse, tpex, capsys):
    """--date 2026-12-04（now=12-05 09:00）→ 回 0、檔案 2,249 列、stdout 有「上市 1,313 檔」與「上櫃 936 檔」。"""
    out = tmp_path / "sbl.parquet"
    monkeypatch.setattr(S, "OUT", out)
    _fake_get(monkeypatch, _by_market(twse, tpex))
    assert S.main(["--date", "2026-12-04"], now=NOW) == 0
    assert len(S._read(out)) == 2249
    text = capsys.readouterr().out
    assert "上市 1,313 檔" in text and "上櫃 936 檔" in text


def test_main_date_非交易日不寫回0(tmp_path, monkeypatch):
    out = tmp_path / "sbl.parquet"
    monkeypatch.setattr(S, "OUT", out)
    _fake_get(monkeypatch, _by_market(NODATA_TWSE, NODATA_TPEX))
    assert S.main(["--date", "2026-12-05"], now=datetime(2026, 12, 6, 9, 0, tzinfo=S.TZ)) == 0
    assert not out.exists()


def test_main_backfill_一天失敗回1_其他照寫(tmp_path, monkeypatch, twse, tpex, capsys):
    """區間 3 天：OK、NO_DATA、ERROR → 回 1、檔案有 OK 那天、stdout 列出失敗日期。"""
    out = tmp_path / "sbl.parquet"
    monkeypatch.setattr(S, "OUT", out)

    def responder(url):
        if "20261203" in url or "2026/12/03" in url:
            return NODATA_TWSE if "twse" in url else NODATA_TPEX
        if "20261204" in url or "2026/12/04" in url:
            return None
        ymd = "20261202"
        return {**twse, "date": ymd} if "twse" in url else {**tpex, "date": ymd}
    _fake_get(monkeypatch, responder)
    assert S.main(["--backfill", "2026-12-02", "2026-12-04"], now=NOW) == 1
    back = S._read(out)
    assert len(back) == 2249 and set(back.date) == {pd.Timestamp("2026-12-02")}
    assert "2026-12-04" in capsys.readouterr().out


def test_main_import_tsd只補缺的主鍵(tmp_path, monkeypatch):
    """檔案已有 official 列，TSD 同主鍵不同值 → 匯入後仍是 official 值；TSD 多的主鍵有加進來。"""
    out = tmp_path / "out" / "sbl.parquet"
    monkeypatch.setattr(S, "OUT", out)
    S.write(_frame(_row("2330", bal=100)), out)
    root = tmp_path / "tsd"
    _tsd_csv(root / "data" / "universe" / "sbl" / "2026-12-04.csv", [("2330", 777, 777), ("2317", 50, 50)])
    assert S.main(["--import-tsd", str(root)], now=NOW) == 0
    back = S._read(out).set_index("ticker")
    assert back.loc["2330", "sbl_balance"] == 100 and back.loc["2330", "src"] == S.SRC_OFFICIAL
    assert back.loc["2317", "sbl_balance"] == 50 and back.loc["2317", "src"] == S.SRC_TSD
