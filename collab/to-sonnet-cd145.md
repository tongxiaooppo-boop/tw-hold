【tw-hold】D:\g\claude\tw-hold — 任務書 C-D1／C-D4／C-D5 卡片標示（v2026-12-06，Opus 定框架）

## 規則
- 直接在 `D:\g\claude\tw-hold`（branch main）工作；禁 stash／reset／checkout；只 `git add` 你改的檔；**不 push**。
- 介面、常數名與值、欄位名、字串常數照下面寫，不准改；覺得框架有問題就停下回報（最多停 2 次）。
- 暫存檔只放 `D:\g\claude\tw-hold\collab\tmp_cd145\`，結束前刪掉。不上網。
- python 一律 `PYTHONIOENCODING=utf-8`。

## 要讀的檔案（只准讀這些）
- `screener/val_card.py`：1–120（文件頭）、`nonop_rows`（約 201–213）、`build_card` 全部（找所有 `return`／組回傳 dict 的地方，約 230–300）、`bvps_live`（約 529–542）
- `reference/share_basis.py`：139–178（`common_shares`，回傳 `(shares, src)`，src ∈ capital／treasury／official／listed／reverse／''）
- `app/val_view.py`：1–60、95–110、111–371
- `app/stock_pack.py`：1010–1080
- `tests/test_val2_p4.py`（照它的 card dict／fixture 寫法造測試資料）

## 背景（使用者 12/6 定案）
- C-D1：業外不從 EPS 剔除，卡片標「業外占稅前」。口徑跟 AI 數據包 brief 一致：單季（稅前−營益）÷稅前，稅前 ≤0 的季不算，|占比| ≥30% 示警。
- C-D4：1409、1718、2207、2905 這類財報沒有毛利／營業利益科目，接受不推估，卡片標「報表無毛利科目」。
- C-D5：每股淨值用的股數可能是舊一季股本（3252 期後增股沒進來），只標基準日，不改算法。

## 1. `screener/val_card.py`（新增，不改既有函式行為）
```python
NONOP_HIGH = 0.30          # |業外÷稅前| ≥ 這個 → 示警（與 app/stock_pack.py brief 同門檻）
NONOP_LOOKBACK = 4         # 示警看最近幾季
NO_GROSS_MIN_Q = 4         # 判定「報表無毛利科目」至少要幾季有營收

def nonop_flag(rows: list[dict]) -> dict | None:
    """rows＝nonop_rows() 輸出（舊→新）。取最後 NONOP_LOOKBACK 列，有效列＝pretax 非 None 且 > 0、share 非 None。
    沒有有效列 → None。回傳 {"q": 最後一個有效列的 q, "share": 該列 share,
    "high_q": [有效列中 abs(share) >= NONOP_HIGH 的 q，舊→新]}。"""

def no_gross_item(q: pd.DataFrame, financial: bool) -> bool:
    """financial → False。用 _quarters(q)，取 revenue 有值的最近 8 季；少於 NO_GROSS_MIN_Q 季 → False；
    這些季 gross_profit 全部 NaN → True，否則 False。"""

def bvps_basis(q: pd.DataFrame, ticker: str = "", basic: dict | None = None, *, exch=None, upto=None) -> dict | None:
    """跟 bvps_live 同一套挑 latest（最新 equity_parent > 0 的季）與 sb.common_shares(..., live=True, eps_min=EPS_MIN, exch=exch, upto=upto)。
    沒有 latest 或 shares 為 None → None。
    回傳 {"src": src, "date": "YYYY-MM-DD"}：src 為 capital／treasury／reverse → latest period_end；
    official／listed → (basic or {}).get("asof")，缺或 NaT → date None。"""
```
`build_card` 回傳 dict **每一條 return 路徑**都加三個 key（文件頭「回傳欄位」段補一行 `2026-12-06 新增：nonop_flag、no_gross、bvps_basis`）：
- `nonop_flag`：非金融 → `nonop_flag(nonop_rows(q, financial))`；金融或 D 層早退 → None
- `no_gross`：`no_gross_item(q, financial)`；cls None 早退 → False
- `bvps_basis`：route=="PB" 或 tier=="C" → `bvps_basis(q, ticker, basic, exch=exch, upto=asof)`（參數跟同一路徑呼叫 bvps_live 的一樣）；其餘 None

## 2. `app/val_view.py`
新增字串常數（照抄）：
```python
NONOP_LABEL = "業外占稅前"
NO_GROSS_SHORT = "報表無毛利科目"
NO_GROSS_PLAIN = "財報只列收入與費用總額，沒有毛利、營業利益科目（多為控股或多角化集團），毛利率、業外占比與月營收試算都算不出。"
BASIS_SRC = {"capital": "{q} 財報股本", "treasury": "{q} 股本扣庫藏股", "reverse": "{q} 淨利÷EPS 反推",
             "official": "官方發行股數 {md}", "listed": "上市股數 {md}"}

def basis_text(b: dict | None) -> str | None:
    """bvps_basis → "2026Q3 財報股本"／"官方發行股數 12/06"；q＝date 轉 "YYYYQn"，md＝"MM/DD"。
    b None、src 不在表 → None；date None → 去掉日期部分（"官方發行股數"）。"""
```
- `card_view` 的 EPS 卡 kv：在「前瞻 4 季 EPS」列之後加一列（金融 `card.get("type")=="financial"` 不加）：
  - `card.get("no_gross")` → `(NONOP_LABEL, NO_GROSS_SHORT, "—")`
  - 否則 `card.get("nonop_flag")` 有值 → 副標 `f"最新季 {f['q']}"`，有 high_q 再接 `f"；⚠ {'、'.join(f['high_q'])} ≥30%，EPS 可能來自業外"`；值 `fmt_pct(f["share"], False)`
  - 兩者都沒有 → 不加列
- 價格卡：`base_text` 有值且 `card.get("route")=="PB"` 且 `basis_text(card.get("bvps_basis"))` 有值 → base_text 尾端加 `f"（股數：{basis_text}）"`。tier C 的 `c_tier` 那行同樣尾端加。
- `detail_tables`：「可信度」列之後加 `("股數基準", basis_text)`（有值才加）；`no_gross` → 加 `("報表格式", NO_GROSS_SHORT + "：" + NO_GROSS_PLAIN)`。
- 舊卡沒有這三個 key 一律 `.get()`，不准 KeyError。

## 3. `app/stock_pack.py` brief
- 非金融且 `val_card.no_gross_item(qf, False)` 為 True：「毛利率」列內容改成 `"報表無毛利科目"`；「近 8 季業外占稅前」列改成 `"報表無毛利科目（沒有營業利益，算不出業外）"`。其他股票輸出一字不變。

## 4. 測試 `tests/test_card_labels_cd.py`（新檔，名稱照寫）
1. `test_nonop_flag_列出高占比季` rows 4 列 share [0.05, 0.35, -0.40, 0.10]、pretax 皆 >0 → high_q＝第 2、3 列 q，share 0.10，q＝第 4 列
2. `test_nonop_flag_稅前虧損季不算` 第 4 列 pretax −5 → q＝第 3 列
3. `test_nonop_flag_全無效回None` → None
4. `test_no_gross_item_判定` 8 季有營收、gross 全 NaN → True；financial=True → False；其中一季有 gross → False；只有 3 季營收 → False
5. `test_bvps_basis_日期來源` monkeypatch `sb.common_shares`：回 (1e9,"capital") → date＝最新季末；回 (1e9,"official")、basic asof 2026-12-06 → "2026-12-06"；回 (None,"") → None
6. `test_basis_text` capital 2026-09-30 → "2026Q3 財報股本"；official 2026-12-06 → "官方發行股數 12/06"；None → None
7. `test_card_view_業外列` nonop_flag={"q":"2026Q3","share":0.35,"high_q":["2026Q3"]} → kv 第 3 列標題 NONOP_LABEL、值 "35.0%"（以 fmt_pct 實際輸出為準）、副標含 "⚠ 2026Q3"
8. `test_card_view_無毛利列` no_gross=True → kv 第 3 列 (NONOP_LABEL, NO_GROSS_SHORT, "—")；detail_tables 有「報表格式」
9. `test_card_view_PB股數基準` route PB、bvps_basis capital 2026-09-30 → base_text 結尾 "（股數：2026Q3 財報股本）"
10. `test_card_view_舊卡無新欄位` 沒有三個 key 的卡 → 不報錯、kv 只有 2 列

## PROOF_CMD（全部要過）
```
cd D:/g/claude/tw-hold
PYTHONIOENCODING=utf-8 python -m pytest tests/test_card_labels_cd.py -q          # 預期 10 passed
PYTHONIOENCODING=utf-8 python collab/proof_cd145.py                               # 預期最後一行 PROOF OK
PYTHONIOENCODING=utf-8 python -m pytest -q -x -p no:cacheprovider tests/test_val2_card.py tests/test_val2_p4.py tests/test_val2_bvps_shares.py tests/test_stock_pack.py tests/test_consistency.py -k "not 畫面不含舊名詞"   # 退出碼 0
```
（全套由 Opus 跑。）

## 回報：寫 `collab/from-sonnet-cd145.md`，欄位固定
- 完成項（條列）
- commit（hash＋一行訊息；一個 commit 即可，訊息開頭「估值卡：業外占稅前／報表無毛利科目／股數基準日（C-D1／C-D4／C-D5）」，結尾加 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`）
- PROOF 三條的輸出數字
- 需要決定的事（沒有寫「無」）
不貼程式碼。
