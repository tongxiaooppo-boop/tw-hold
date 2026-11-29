"""長波段 v2 測試（框架：Opus 2026-11-29 定測試名稱與預期；實作：Sonnet 填內容）。

全部用 tmp_path 小型假資料（3～6 檔、300～400 個交易日），不讀 data/ 真檔、不連網。
每個測試的預期寫在 docstring，實作不准改預期；做不到就停下回報。
"""
import pytest

pytestmark = pytest.mark.skip(reason="Sonnet 實作後移除這行")


def test_keep_open_same_nav_and_trades():
    """同一份資料、同一策略：keep_open=True 與 False 的 nav 逐值相同；
    False 的 trades ＝ True 的 trades ＋ reason='end' 的那幾筆；True 的 open_positions 代號＝False 的 'end' 代號。"""


def test_keep_open_pending_orders():
    """最後一天出現買訊號且有空位 → keep_open=True 的 pending_buys 有該檔 (ticker, amount, signal_date＝最後一天)；
    最後一天觸發出場 → pending_sells 有 {ticker: reason}。"""


def test_last_rank_ignores_market_filter():
    """0050 收盤 < MA60 的最後一天：last_allowed 為 False、pending_buys 為空，但 last_rank 仍列出訊號股。"""


def test_fixed_slot_amount_cap():
    """fixed_slot=True、capital=1e6、N=5：任何一筆買進 amount ≤ 200000（淨值漲過 1e6 也一樣）。"""


def test_panel_has_volume_and_mcap():
    """features.Panel 由含 volume 的長表建立：volume 寬表存在；mcap＝raw_close×shares。長表少 volume 欄 → KeyError。"""


def test_load_prices_long_columns_and_ref(tmp_path):
    """live.load_prices_long 吃假的 prices_adj／raw_prices／shares／universe：
    欄位＝date, ticker, market, open, high, low, close, raw_open, raw_high, raw_low, raw_close, ref, value, shares, volume；
    ref＝raw close − chg；5 碼代號（例 00631L）被濾掉。"""


def test_load_prices_long_common_cutoff(tmp_path):
    """raw_prices 比 prices_adj 少最後 1 天 → 長表最大日＝raw 最大日；info['adj_last'] 比 info['asof'] 晚一天。"""


def test_load_prices_long_shares_ffill_and_fallback(tmp_path):
    """shares 只到第 10 天 → 之後各天沿用第 10 天的股數；完全沒有 shares 紀錄的代號用 universe.listed_shares。"""


def test_load_prices_long_missing_file(tmp_path):
    """raw_prices.parquet 不存在 → raise live.MissingInput，訊息含檔名。"""


def test_revenue_live_period_month(tmp_path):
    """load_revenue_live：month 轉成 Period('M')；同 (ticker, month) 兩筆取最後一筆；industry 來自 universe。"""


def test_watch_text_ext():
    """ExtStrategy.watch：收盤在 20MA 之上 → '站上 20 日線'；連 2 天在下 → 文字含 '第 2 天'。"""


def test_watch_text_l1():
    """L1GrowthMomentum.watch：文字含 high_close×0.75 的值（2 位小數）與 '100 日線'。"""


def test_keep_open_rejects_entry_delay():
    """keep_open=True 且 entry_delay=1 → ValueError。"""


def test_ext_streak_uses_traded_days():
    """某股中間停牌 2 天（該日無收盤）：streak 只算有成交的日子——停牌前連 1 天、復牌後再 1 天 → streak＝2，不是 4；停牌日 streak 為 NaN。"""


def test_live_cutoff_includes_0050(tmp_path):
    """0050 最後日比 adj／raw 早 1 天 → info['asof']＝0050 最後日，長表沒有更晚的列。"""


def test_build_payload_schema(tmp_path):
    """build_swing_v2.build() 吃 tmp_path 假資料：strategies 依 REGISTRY 順序 X3、X2、L1；
    每個策略有 ytd/prev_year/nav_now/cash/holdings/next_open/signals/trades/scan_note；_meta.filter 有 ma/close_0050/ma_0050/bear。"""


def test_main_missing_input_keeps_old_json(tmp_path, monkeypatch):
    """OUT 先寫一份舊 JSON；輸入缺檔 → main() 回 0，OUT 內容不變。"""
