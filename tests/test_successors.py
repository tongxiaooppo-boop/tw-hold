"""reference/successors.py 測試（框架 Opus 2026-11-29；Sonnet 填本體，不得改名或刪除）。

預期值：
- test_splice_prepends_old_before_first_new：old 2025Q1..2026Q2、new 2026Q2..2026Q3
  → 2025Q1..2026Q3 共 7 季；2026Q2 用 new 的值；ticker 全部是新代號。
- test_splice_no_gap_fill：new 有 2026Q1、2026Q3（缺 2026Q2），old 有 2026Q2 → 2026Q2 不補（只接 new 第一筆之前）。
- test_splice_new_empty_takes_all_old：new 空 → old 全部、ticker 換新代號。
- test_splice_ratio_scales_per_share_only：ratio=2 → 接上的 eps 減半、revenue 不變；new 列不變。
- test_splice_keeps_suffix：old ticker "5371.TWO" → 接上的列 "3718.TWO"。
- test_splice_month_strings：key＝"YYYY-MM" 字串可比較，輸出仍是字串。
- test_apply_panel_keeps_old_rows：前身 5371 的原列筆數不變。
- test_apply_panel_untouched_without_old：表裡沒有 5371 → 結果與輸入等值。
- test_predecessor_lookup：predecessor("3718.TWO").old == "5371"；predecessor("2330") is None。
- test_load_quarterly_3718_real（真資料，本機 data/upstream 沒有就 skip）：
  load_quarterly(live=True) 的 3718 最近 4 季＝2025Q4..2026Q3、eps 合計 0.04（0.51−0.30−0.20+0.03）。
- test_holdco_pending_before_deadline：2881、q 最新 2026Q2、asof 2026-11-29 → warn「財報未到」，
  why＝"2026Q3 財報法定期限 11/30，目前用到 2026Q2"。
- test_holdco_pending_after_deadline：同上 asof 2026-12-02 → why＝"2026Q3 財報已過法定期限 11/30 還沒進來，目前用到 2026Q2"。
- test_holdco_pending_none：2881 已有 2026Q3 → None；非金控 2801 → None；asof 2026-11-10（一般期限 11/14 前）→ None。
"""
import pytest


def test_splice_prepends_old_before_first_new():
    raise NotImplementedError


def test_splice_no_gap_fill():
    raise NotImplementedError


def test_splice_new_empty_takes_all_old():
    raise NotImplementedError


def test_splice_ratio_scales_per_share_only():
    raise NotImplementedError


def test_splice_keeps_suffix():
    raise NotImplementedError


def test_splice_month_strings():
    raise NotImplementedError


def test_apply_panel_keeps_old_rows():
    raise NotImplementedError


def test_apply_panel_untouched_without_old():
    raise NotImplementedError


def test_predecessor_lookup():
    raise NotImplementedError


def test_load_quarterly_3718_real():
    raise NotImplementedError


def test_holdco_pending_before_deadline():
    raise NotImplementedError


def test_holdco_pending_after_deadline():
    raise NotImplementedError


def test_holdco_pending_none():
    raise NotImplementedError
