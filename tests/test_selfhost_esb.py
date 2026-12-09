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


@pytest.fixture
def payload():
    return json.loads(FX.read_text(encoding="utf-8"))


def test_parse_實際回應(payload):
    """now=LATE → OK；380 列；date 全 2026-12-09；snap_time 全 "140006"；有成交（volume>0）341 檔；
    1260 列 avg 30.83、high 31.0、low 30.7、last 30.7、prev_avg 30.48、volume 7000。"""
    ...


def test_parse_沒成交價格是NaN不是0(payload):
    """2255（官方全 "0"）：avg／high／low／last 皆 NaN、volume 0、prev_avg 10.98；
    3117（整列空白、volume "-"）：價格全 NaN、volume 0。整張表 PRICE_COLS 沒有任何 0。"""
    ...


def test_parse_Average不會取成PreviousAveragePrice(payload):
    """把 1260 的 PreviousAveragePrice 改 99.99 → avg 仍是 30.83。"""
    ...


def test_parse_今天盤中太早(payload):
    """now=2026-12-09 17:59 → (None, TOO_EARLY)；now=2026-12-10 09:00（回應是前一天）→ OK（休市日／隔天早上照收，日期取回應的）。"""
    ...


def test_parse_多個日期或缺鍵拒收(payload):
    """第一列 Date 改 1151208 → (None, ERROR)；刪掉第一列的 Average 鍵 → (None, ERROR)；None／[] → (None, ERROR)。"""
    ...


def test_parse_檔數不足拒收(payload):
    """只留前 100 列 → (None, ERROR)。"""
    ...


def test_parse_合理性不符只清價格不丟列(payload):
    """把 1260 的 Average 改 99（> Highest 31）→ OK、仍 380 列、1260 的 avg／high／low／last 為 NaN、volume 仍 7000。"""
    ...


def test_price_volume_roc轉換():
    """_price："30.5"→30.5；"0"、"0.00"、""、"-"、None→NaN。_volume："1,234"→1234；"-"、""→0；"x"→ValueError。
    _roc_date："1151209"→date(2026,12,9)；"115129"→ValueError。"""
    ...


def test_import_tsd_只取emerging_無成交是NaN(tmp_path):
    """tmp 建 data/universe/daily/2026-12-04.csv（表頭照 TSD：key,date,stock_id,name,market,open,high,low,close,volume,
    amount,change,limit,shares,transactions,price_basis,last_price），放 twse 1 列、emerging 2 列（1260 有成交 close 30.02、
    1293 price_basis "無成交" volume 0）→ 2 列；1260 avg 30.02、last 29.45；1293 價格全 NaN；src 全 tw-stock-data。
    目錄不存在 → FileNotFoundError。"""
    ...


def test_merge_rows_official蓋TSD且計數(capsys):
    """TSD 2 列＋official 同主鍵 2 列（1 列 avg 不同）→ 全 official、回 1、stdout 有 ::warning::。"""
    ...


def test_merge_rows_official之間snap_time大的勝():
    """同主鍵兩列 official，snap_time "140006" 與 "150010" → 留 150010（不管 old／new 順序）。"""
    ...


def test_compare_NaN對NaN算相符():
    ...


def test_write_價格是0或負不寫(tmp_path):
    ...


def test_write_讀回型別一致(tmp_path, payload):
    ...


def test_main_收集併入(tmp_path, monkeypatch, payload, capsys):
    """now=LATE → 回 0、檔案 380 列、stdout 有「資料日期 2026-12-09」「快照 14:00:06」「有成交 341」。"""
    ...


def test_main_太早回1不寫(tmp_path, monkeypatch, payload):
    ...


def test_main_import_tsd只補缺的主鍵(tmp_path, monkeypatch):
    ...
