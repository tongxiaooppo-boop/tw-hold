"""長波段分頁 v2 顯示與推薦回顧新線（框架：Opus 2026-11-29；實作：Sonnet）。

測試名稱與預期值由 Opus 定，Sonnet 實作測試內容、移除 skip；不准改名、不准刪、不准改預期值。
假資料用 `_payload()` 組（照 build_swing_v2.py 的 JSON 格式），不要讀真的 data/derived/swing_v2.json。
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.skip(reason="框架：待 Sonnet 實作")


def _payload(bear=True, holdings=None, buys=None, sells=None, signals=None):
    """組一份最小 swing_v2.json：_meta（asof 2026-11-27、N=5、filter ma=60 close=92.4 ma=105.19 bear）＋
    strategies 三條（X3 main、X2 ref、L1 ref），X3 的 holdings／next_open／signals 用參數，其餘空。"""
    raise NotImplementedError


# ---- 格式 ----
def test_fmt_pct():
    """0.1234→"+12.3%"；-0.04→"-4.0%"；0→"+0.0%"；None→"—"；float('nan')→"—"。"""


def test_filter_banner_bear():
    """close 92.4、ma 105.19 → bear True，gap≈-0.1216，text 以「濾網中：0050 收盤 92.40，低於 60 日線 105.19（-12.2%）」開頭。"""


def test_filter_banner_pass_and_missing():
    """close 110、ma 100、bear False → text 以「濾網通過：」開頭、含「（+10.0%）」；
    close 100、ma 100、bear False → bear False、text 含「不低於 60 日線」；
    meta 沒有 filter → None；filter 的 close 為 None → None。"""


def test_stale_note():
    """asof 2026-11-27：today 2026-11-30（3 天）→ None；today 2026-12-01（4 天）→ 含「距今 4 天」；meta 沒 asof → None。"""


# ---- 表格 ----
def test_year_rows_with_and_without_prev():
    """ytd ret 0.9932、ret_0050 0.437、mdd -0.12、n 35，_asof 2026-11-27 → 第一列期間「2026 到 11/27」、策略「+99.3%」、0050「+43.7%」、差「+55.6 點」；
    prev_year 有 → 兩列、第二列期間「2025（全年）」；prev_year None → 一列。"""


def test_next_open_rows_reason_text():
    """buy 1 檔 amount 200000 → 金額「200,000」；sell reason 'ma20' → 理由「連 3 天收盤跌破 20 日線」；未知原碼 'xyz' → 「xyz」。"""


def test_would_buy_only_when_bear():
    """bear、持股 1 檔（2412）、sell 0、signals [2412, 2385, 1477] → 空位 4，回傳 [2385, 1477]（跳過持有的 2412）；
    同資料 bear False → []；持股 5 檔、sell 1 → 空位 1，只取 1 檔。"""


def test_holdings_rows_sell_flag_and_order():
    """兩檔：A 進場 2026-09-15 無 sell、B 進場 2026-10-01 sell 'ma20' → 順序 [B, A]；B 明天「開盤賣（連 3 天收盤跌破 20 日線）」、A「續抱」；
    欄名正好是 [代號, 名稱, 進場日, 報酬, 出場距離, 明天]。"""


def test_trades_rows_format():
    """entry 2026-03-02、exit 2026-04-10、ret 0.0821、pnl 16420、reason 'ma20' → 進出場「03-02→04-10」、報酬「+8.2%」、損益「+16,420」；
    pnl -2000 → 「-2,000」。"""


def test_reason_text_covers_all_codes():
    """REASON_TEXT 的 key 正好是 {'ma20','stop','ma100','rank','max_hold','delist'}。"""


# ---- render（假 st 物件記錄呼叫）----
def test_render_none_payload_shows_info():
    """payload None → 只呼叫一次 st.info(NO_DATA)，不丟例外。"""


def test_render_bear_empty_buy_message():
    """bear、X3 買空、持股 0、signals [2385] → 輸出含 EMPTY_BUY_BEAR、含 WOULD_BUY_TITLE；
    bear、買空、signals [] → 含 EMPTY_BUY_BEAR、不含 WOULD_BUY_TITLE；
    不 bear、買空、signals [2385] → 含 EMPTY_BUY、不含 WOULD_BUY_TITLE。"""


def test_render_ref_strategies_behind_toggle():
    """假 st 的 toggle 回 False → 輸出不含「參考策略：」；回 True → 含「參考策略：三條件 S2＋MA60」「參考策略：L1 成長動能＋MA60」與兩條 REF_NOTE 文字。"""


def test_render_tolerates_missing_keys():
    """三種都不丟例外，且輸出含「—」：
    ① strategies 只有 {"key":"X3","role":"main","label":"三條件 S3＋MA60"}（其餘 key 全缺）、_meta 只有 asof；
    ② ytd、next_open、holdings 為 None；
    ③ holdings 一筆只有 ticker（entry_px、close、ret、amount、held_days 全缺）——holdings_rows 與 holdings_detail 都要跑到。"""


# ---- 推薦回顧 long_v2 ----
def test_long_v2_line_rows_and_order():
    """X3：buy [2385]、holdings [2412 無 sell, 1477 sell 'ma20'] → candidates 依序 2385 明天開盤買、1477 明天開盤賣（連 3 天收盤跌破 20 日線）、2412 持有；
    n=3；asof 2026-11-27；status ok；bear True → note 為「濾網中（0050 低於 60 日線），不買新股」。"""


def test_long_v2_line_empty_and_no_main():
    """X3 全空、bear False → n=0、note ""；strategies 沒有 role main → ValueError。"""


def test_long_v2_reason_table_in_sync():
    """reference.history._REASON == app.swing_v2_view.REASON_TEXT。"""


def test_long_v2_add_and_view(tmp_path):
    """add_line(asof, "long_v2", line, out_dir=tmp_path) 後 load_view("long_v2", 2026-11-27, hist_dir=tmp_path, window=3)
    最後一天 state 'ok'、n=3、c[0]['act']=='明天開盤買'；label＝LINES['long_v2']。"""
