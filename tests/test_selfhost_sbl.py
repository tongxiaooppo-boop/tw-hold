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


# ---- 解析 ----
def test_parse_twse_實際回應_列數與台積電(twse):
    """預期：狀態 OK；1,313 列；market 全 TW；2330 列＝s_prev 19000, s_sell 0, s_buy 11000, s_ret 8000, s_balance 0,
    s_limit 6483092516, sbl_prev 17665514, sbl_sell 51000, sbl_return 0, sbl_adj 0, sbl_balance 17716514,
    sbl_limit 460116, note "X"；006208 在表內（sbl_balance 14144000）；沒有 2887I、910322、合計列。"""
    ...


def test_parse_tpex_實際回應_列數與006201(tpex):
    """預期：狀態 OK；936 列；market 全 TWO；006201 列 s_balance 6000、sbl_balance 557000、sbl_limit 9005、note ""。"""
    ...


def test_parse_twse_非交易日回NO_DATA():
    """stat="很抱歉，沒有符合條件的資料!"（其他鍵缺）→ (None, NO_DATA)，不印 warning。"""
    ...


def test_parse_tpex_非交易日回NO_DATA(tpex):
    """tables=[] → (None, NO_DATA)；tables[0].data=[] → (None, NO_DATA)。"""
    ...


def test_parse_twse_欄名改版拒收(twse):
    """fields[12] 改成 "餘額" → (None, ERROR)。"""
    ...


def test_parse_twse_groups位置不對拒收(twse):
    """groups 的融券 span 改 5 → (None, ERROR)；刪掉 groups 鍵 → (None, ERROR)。"""
    ...


def test_parse_日期不符拒收(twse, tpex):
    """傳 day=2026-12-03 解析 12-04 的回應 → 兩邊都 (None, ERROR)。"""
    ...


def test_parse_恆等式不符超過BAD_MAX整張拒收(twse):
    """把前 20 列的當日餘額（欄 12）各加 1000 → (None, ERROR)（20/1313 > 1%）。"""
    ...


def test_parse_恆等式少數不符只丟那幾列(twse):
    """只改 2330 那列欄 12 加 1000 → OK、1,312 列、沒有 2330。"""
    ...


def test_parse_列數不足拒收(twse):
    """data 只留前 100 列 → (None, ERROR)。"""
    ...


def test_num_千分位與空值():
    """"1,234"→1234；""、"-"、"--"、None→0；" 5 "→5；"abc" raise ValueError。"""
    ...


# ---- 抓取流程（monkeypatch _get_json；sleep 也要 patch 成不等）----
def test_fetch_day_今天太早不發請求(monkeypatch):
    """now=2026-12-04 21:00（台北）抓 12-04 → (None, TOO_EARLY)，_get_json 呼叫 0 次；抓 12-05 同樣 TOO_EARLY。"""
    ...


def test_fetch_day_兩邊OK合併(monkeypatch, twse, tpex):
    """now=2026-12-05 09:00 抓 12-04 → OK、2,249 列（1313＋936）、KEY 不重複。"""
    ...


def test_fetch_day_一邊NO_DATA一邊OK算ERROR(monkeypatch, tpex):
    """上市回 stat 非 OK、上櫃回正常 → (None, ERROR)。"""
    ...


def test_latest_ready_day():
    """22:44 → 前一天；22:45 → 當天。"""
    ...


# ---- TSD 匯入／合併／比對 ----
def test_import_tsd_讀兩市場_丟恆等式不符(tmp_path):
    """tmp 建 data/universe/sbl/2026-12-04.csv（3 列，其中 1 列恆等式不符）與 otcsbl/2026-12-04.csv（2 列）
    → 4 列、src 全 tw-stock-data、market 各自正確；HIST_START 之前的檔案不讀。兩個目錄都沒有 → FileNotFoundError。"""
    ...


def test_merge_rows_official蓋TSD且計數值不同的筆數(capsys):
    """同 D09：TSD 2 列＋official 同主鍵 2 列（1 列數值不同）→ 2 列、全 official、回傳 1、stdout 有 ::warning::。"""
    ...


def test_merge_rows_TSD不蓋official():
    ...


def test_compare_官方與自己完全相符(twse, tpex):
    """fetch 結果與自己 compare → 每個 market 一列，ratio 1.0、only_a=only_b=0。無共同日 → 空表。"""
    ...


# ---- 寫檔與 CLI ----
def test_write_主鍵重複或負餘額不寫(tmp_path):
    ...


def test_write_讀回型別一致(tmp_path, twse, tpex):
    """寫入 fetch 結果再 _read → dtypes 與 _typed 相同、列數相同、note 無 NaN。"""
    ...


def test_main_date_併入(tmp_path, monkeypatch, twse, tpex, capsys):
    """--date 2026-12-04（now=12-05 09:00）→ 回 0、檔案 2,249 列、stdout 有「上市 1,313 檔」與「上櫃 936 檔」。"""
    ...


def test_main_date_非交易日不寫回0(tmp_path, monkeypatch):
    ...


def test_main_backfill_一天失敗回1_其他照寫(tmp_path, monkeypatch, twse, tpex):
    """區間 3 天：OK、NO_DATA、ERROR → 回 1、檔案有 OK 那天、stdout 列出失敗日期。"""
    ...


def test_main_import_tsd只補缺的主鍵(tmp_path, monkeypatch):
    """檔案已有 official 列，TSD 同主鍵不同值 → 匯入後仍是 official 值；TSD 多的主鍵有加進來。"""
    ...
