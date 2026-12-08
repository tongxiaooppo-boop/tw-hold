"""app/live_quote.py：盤中成交價的解析、重試、冷卻、連點、併入日線（框架由 Opus 定，2026-12-08）。"""
from __future__ import annotations

import pandas as pd
import pytest

from app import live_quote as lq

FETCHED = "2026-12-08 13:18:10"
ROW_OK = {"c": "2330", "n": "台積電", "z": "2140.0000", "y": "2140.0000", "d": "20261208", "t": "13:18:05"}
ROW_DASH = {"c": "6111", "n": "光聚晶電", "z": "-", "y": "30.2000", "d": "20261208", "t": "13:18:03"}
ROW_EMPTY = {"tv": "-", "s": "-", "c": "", "z": "-"}          # 查了不存在的市場


class _Resp:
    def __init__(self, payload, status=200):
        self._p, self.status_code = payload, status

    def json(self):
        if isinstance(self._p, Exception):
            raise self._p
        return self._p


def _getter(*steps):
    """依序回應；項目是 Exception 就丟出。回 (get, calls)。"""
    calls, it = [], iter(steps)

    def get(url, **kw):
        calls.append((url, kw))
        s = next(it)
        if isinstance(s, Exception):
            raise s
        return s
    return get, calls


def _now():
    return pd.Timestamp(FETCHED, tz="Asia/Taipei")


def test_網址同時查上市與上櫃():
    assert lq.build_url("2330") == lq.MIS_URL + "?ex_ch=tse_2330.tw|otc_2330.tw&json=1&delay=0"


def test_解析_有成交價():
    q = lq.parse({"msgArray": [ROW_EMPTY, ROW_OK]}, "2330", FETCHED)
    assert (q.status, q.price, q.trade_date, q.trade_time, q.fetched_at) == (
        lq.OK, 2140.0, "2026-12-08", "13:18:05", FETCHED)


def test_解析_成交價是橫線算沒有新成交():
    q = lq.parse({"msgArray": [ROW_DASH, ROW_EMPTY]}, "6111", FETCHED)
    assert (q.status, q.price, q.trade_date, q.trade_time) == (lq.NO_TRADE, None, "2026-12-08", "13:18:03")


@pytest.mark.parametrize("payload", [{}, {"msgArray": []}, {"msgArray": [ROW_EMPTY, ROW_EMPTY]},
                                     {"msgArray": "x"}, {"msgArray": [ROW_OK]}])
def test_解析_查不到這檔(payload):
    assert lq.parse(payload, "9999", FETCHED).status == lq.NOT_FOUND


@pytest.mark.parametrize("z", ["0", "0.0000", "-1", "", "abc", None])
def test_解析_成交價不是正數都算沒有新成交(z):
    assert lq.parse({"msgArray": [dict(ROW_OK, z=z)]}, "2330", FETCHED).status == lq.NO_TRADE


def test_解析_日期時間格式不對給None但不丟例外():
    q = lq.parse({"msgArray": [dict(ROW_OK, d="2026/12/08", t=None)]}, "2330", FETCHED)
    assert (q.status, q.trade_date, q.trade_time) == (lq.OK, None, None)


def test_抓取_一次成功不重試():
    get, calls = _getter(_Resp({"msgArray": [ROW_OK]}))
    slept = []
    q = lq.fetch("2330", get=get, now=_now, sleep=slept.append)
    assert (q.status, q.price, q.fetched_at) == (lq.OK, 2140.0, FETCHED)
    assert len(calls) == 1 and slept == []
    url, kw = calls[0]
    assert url == lq.build_url("2330")
    assert kw == {"headers": {"User-Agent": lq.USER_AGENT}, "timeout": lq.TIMEOUT_S}


def test_抓取_連線被重設直接重打不等待():
    get, calls = _getter(ConnectionResetError("reset"), _Resp({"msgArray": [ROW_OK]}))
    slept = []
    q = lq.fetch("2330", get=get, now=_now, sleep=slept.append)
    assert q.status == lq.OK and len(calls) == 2 and slept == []


def test_抓取_成交價橫線等一下再打():
    get, calls = _getter(_Resp({"msgArray": [dict(ROW_OK, z="-")]}), _Resp({"msgArray": [ROW_OK]}))
    slept = []
    q = lq.fetch("2330", get=get, now=_now, sleep=slept.append)
    assert q.status == lq.OK and len(calls) == 2 and slept == [lq.RETRY_WAIT_S]


def test_抓取_三發都是橫線回沒有新成交且最後一發後不等():
    dash = _Resp({"msgArray": [dict(ROW_OK, z="-")]})
    get, calls = _getter(dash, dash, dash)
    slept = []
    q = lq.fetch("2330", get=get, now=_now, sleep=slept.append)
    assert (q.status, q.trade_time) == (lq.NO_TRADE, "13:18:05")
    assert len(calls) == lq.MAX_ATTEMPTS == 3 and slept == [lq.RETRY_WAIT_S] * 2


def test_抓取_三發都失敗回錯誤並帶原因():
    get, calls = _getter(ConnectionResetError("reset by peer"), _Resp({}, status=503),
                         _Resp(ValueError("bad json")))
    q = lq.fetch("2330", get=get, now=_now, sleep=lambda s: None)
    assert q.status == lq.ERROR and len(calls) == 3
    assert "ValueError" in q.detail and q.price is None and q.fetched_at == FETCHED


def test_抓取_失敗與橫線混在一起回沒有新成交():
    get, _ = _getter(_Resp({"msgArray": [dict(ROW_OK, z="-")]}), ConnectionResetError("x"),
                     ConnectionResetError("y"))
    assert lq.fetch("2330", get=get, now=_now, sleep=lambda s: None).status == lq.NO_TRADE


def test_抓取_查不到立刻回不重試():
    get, calls = _getter(_Resp({"msgArray": [ROW_EMPTY, ROW_EMPTY]}))
    assert lq.fetch("9999", get=get, now=_now, sleep=lambda s: None).status == lq.NOT_FOUND
    assert len(calls) == 1


class _Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _counting_fetcher():
    seen = []

    def f(code):
        seen.append(code)
        return lq.LiveQuote(code, lq.OK, price=float(len(seen)))
    return f, seen


def test_冷卻_同一檔30秒內回上次結果不再打():
    ck = _Clock()
    th = lq.Throttle(clock=ck)
    f, seen = _counting_fetcher()
    a = th.get("2330", f)
    ck.t += 29.9
    b = th.get("2330", f)
    assert seen == ["2330"] and b is a


def test_冷卻_不同檔30秒內回忙碌並告知剩幾秒():
    ck = _Clock()
    th = lq.Throttle(clock=ck)
    f, seen = _counting_fetcher()
    th.get("2330", f)
    ck.t += 10.2
    b = th.get("6111", f)
    assert (b.code, b.status, b.wait_s) == ("6111", lq.BUSY, 20) and seen == ["2330"]
    ck.t += 19.75                                   # 剩 0.05 秒 → 進位成 1
    assert th.get("6111", f).wait_s == 1


def test_冷卻_過了30秒可以再打():
    ck = _Clock()
    th = lq.Throttle(clock=ck)
    f, seen = _counting_fetcher()
    th.get("2330", f)
    ck.t += 30.0
    assert th.get("6111", f).status == lq.OK and seen == ["2330", "6111"]


def test_冷卻_失敗的結果也進冷卻():
    ck = _Clock()
    th = lq.Throttle(clock=ck)
    n = []

    def bad(code):
        n.append(code)
        return lq.LiveQuote(code, lq.ERROR, detail="x")
    th.get("2330", bad)
    ck.t += 5
    assert th.get("2330", bad).status == lq.ERROR and len(n) == 1


def test_連點_五秒內三下才觸發並歸零():
    c, fire = lq.click_step([], 100.0)
    assert (c, fire) == ([100.0], False)
    c, fire = lq.click_step(c, 101.0)
    assert (c, fire) == ([100.0, 101.0], False)
    assert lq.click_step(c, 104.9) == ([], True)


def test_連點_超過五秒的舊點擊丟掉():
    assert lq.click_step([100.0, 101.0], 105.5) == ([101.0, 105.5], False)
    assert lq.click_step([100.0, 101.0], 107.0) == ([107.0], False)
    assert lq.click_step([100.0], 105.0) == ([100.0, 105.0], False)      # 剛好 5 秒仍算


def _px():
    return pd.DataFrame({"date": pd.to_datetime(["2026-12-04", "2026-12-07"]),
                         "close": [2100.0, 2140.0], "volume": [10, 20]})


def _q(day, price=2130.0, status=lq.OK):
    return lq.LiveQuote("2330", status, price=price if status == lq.OK else None, trade_date=day,
                        trade_time="13:18:05", fetched_at=FETCHED)


def test_併入_較新日期加一列且不動原表():
    px = _px()
    out, live = lq.with_live_price(px, _q("2026-12-08"))
    assert live is True and len(out) == 3 and len(px) == 2
    last = out.iloc[-1]
    assert pd.Timestamp(last["date"]) == pd.Timestamp("2026-12-08") and last["close"] == 2130.0
    assert pd.isna(last["volume"]) and out.iloc[1]["close"] == 2140.0


def test_併入_同一天改最後一列():
    px = _px()
    out, live = lq.with_live_price(px, _q("2026-12-07", 2150.0))
    assert live is True and len(out) == 2 and out.iloc[-1]["close"] == 2150.0
    assert px.iloc[-1]["close"] == 2140.0 and out.iloc[-1]["volume"] == 20


@pytest.mark.parametrize("q", [None, _q("2026-12-08", status=lq.NO_TRADE), _q("2026-12-08", status=lq.ERROR),
                               _q("2026-12-08", status=lq.BUSY), _q("2026-12-04"), _q(None)])
def test_併入_不套用的情況原樣回傳(q):
    px = _px()
    out, live = lq.with_live_price(px, q)
    assert live is False and out is px


@pytest.mark.parametrize("px", [None, pd.DataFrame(columns=["date", "close"])])
def test_併入_沒有日線不套用(px):
    out, live = lq.with_live_price(px, _q("2026-12-08"))
    assert live is False and out is px
