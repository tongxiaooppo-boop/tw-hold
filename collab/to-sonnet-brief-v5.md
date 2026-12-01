【tw-hold】任務書：brief v5＝新聞標題（C6）＋年度自由現金流（B5）
版本：2026-12-01 v1（Opus）　工作目錄：`D:\g\claude\tw-hold`（直接在主目錄做，不開 worktree）

## 要讀的檔案（只准讀這些）
- `app/stock_pack.py`：1–140（常數、PackPaths、ensure_derived 的 urllib 寫法）、159–200（_readme、build_pack 開頭）、500–545（news() 的 put／safe／missing 寫法）、725–760（manifest 組裝）、763–830（build_brief 開頭的 helper）、1002–1098（「獲利來源與現金流」段，照抄風格）、1181–1265（重大訊息段與「讀法」段）
- `tests/test_stock_pack.py`：1–30、320–438（_v3_files／_v4／_news_pack 樣板）
- `app/streamlit_app.py`：2665–2680（build_pack 呼叫處）
- `D:\g\claude\ai talk\tools\export_pack.py`（全檔，很短）

## 規格（定案，照做）
### A. C6 新聞標題：產包當下即時抓 Google News RSS
1. `stock_pack.py` 新增 `fetch_gnews(code: str, name: str, *, now: datetime, timeout: float = 5.0, opener=None) -> tuple[pd.DataFrame | None, dict]`：
   - URL：`https://news.google.com/rss/search?q=<urlencode("{name} {code} when:30d")>&hl=zh-TW&gl=TW&ceid=TW:zh-Hant`；User-Agent 用 `Mozilla/5.0`。
   - 逾時 5 秒、**不重試**；任何例外 → 回 `(None, {"status": "未取得", "reason": "<例外類名>", "query": q})`，不丟例外。
   - 用 `xml.etree.ElementTree` 解析 `channel/item`：`title`、`link`、`pubDate`（RFC 822，`email.utils.parsedate_to_datetime`，轉台北時間日期）、`source`（文字）。
   - title 尾端若是 `" - " + source`，去掉那段。
   - 只留近 30 天（以 now 台北日期往回 30 天，含當天）、依日期新到舊、同標題去重、最多 15 則。
   - 回傳 DataFrame 欄位依序 `date,title,source,link`；meta `{"status": "ok", "query": q, "fetched_at": <台北時間 ISO 到分>, "n": 列數}`。0 則也算 ok（n=0）。
   - `opener` 是可注入的函式 `opener(url, timeout) -> bytes`（測試用）；None 時用 `urllib.request`。
2. `build_pack` 加 keyword 參數 `news_fetch=None`。**None＝不抓**（測試預設不連網），manifest 記 `gnews = {"status": "未抓（本次產包未啟用）"}`，不產檔。
   有給時呼叫 `news_fetch(code, name, now=now)`：成功（status ok）→ `put("basis/gnews.csv", ...)`（照 news() 的 put 寫法，來源寫「Google News RSS（產包當下即時抓，近 30 天，最多 15 則）」）；失敗 → 不產檔、`missing("basis/gnews.csv", "未取得：<reason>")`。manifest 頂層加 `gnews` 欄位＝meta。
3. 呼叫端改成傳 `news_fetch=stock_pack.fetch_gnews`：`app/streamlit_app.py:2674` 與 `ai talk/tools/export_pack.py`。
4. `build_brief`：在「重大訊息」段後面、「同業」段前面加一段
   `## 新聞標題（Google News，近 30 天，產包當下抓）`
   - manifest `gnews.status` 不是 ok → 一行 `新聞：未取得（<reason 或 status>）`
   - ok 且 0 則 → `近 30 天 Google News 無相關新聞（查詢：<query>）`
   - ok 有列 → 首行 `抓取時間 <fetched_at>；查詢「<query>」；共 N 則`，接著每則 `- <date>｜<title>｜<source>`（title 超過 60 字截斷加 …；**brief 不放連結**，連結留在 gnews.csv）
   - 段末一行：`（只有標題，可能混入同名或無關新聞；要用請自行搜尋內文確認）`
5. `_readme` 第 7 點「本包不含網路新抓資料」改成：除 `basis/gnews.csv`（產包當下抓的 Google News 標題）外，本包不含網路新抓資料；basis 清單加 `gnews`。「讀法」段的來源對照加「新聞標題＝gnews」。brief 標題 `brief v4` → `brief v5`（測試若寫死 v4 一起改）。

### B. B5 近 3 年年度自由現金流
在「獲利來源與現金流（近 8 季）」段最後（單季自由現金流那行之後）加一行，用 `row(...)` 包：
- 標籤：`近 3 年年度自由現金流（億元）`，來源寫 `qf.csv`。
- 金融業 → `不適用（金融業）`。
- 取 qf 中 `period_end` 月份＝12 的列（各年 Q4），用該列 `ttm_fcf`（Q4 的近四季＝全年），取最近 3 年；顯示 `2023 12.3　2024 -4.5　2025 8.0`（億元、一位小數；缺值寫 `2024 —`；該列 `cash_carried` 為 True 的年份加註 `（沿用前季）`）。
- 結尾判定：3 年都有值且皆 >0 → `；3 年皆為正`；否則 `；⚠ 未滿 3 年皆為正（技能不做反向 DCF）`。
- 沒有任何 12 月的列 → 回 None（讓 row 印無資料）。

## 要新增的測試（`tests/test_stock_pack.py` 末尾，名稱照寫）
- `test_gnews_parse_basic`：餵假 RSS（3 則：一則 31 天前、兩則同標題、一則 title 帶「 - 經濟日報」），opener 注入 → 只剩 2 則（含去重後 1 則＋另 1 則，依你的樣本設計），title 已去掉媒體尾巴，欄位 `date,title,source,link`。
- `test_gnews_fail_no_raise`：opener 丟 `TimeoutError` → 回 `(None, meta)`，`meta["status"]=="未取得"`、`meta["reason"]=="TimeoutError"`。
- `test_pack_gnews_disabled_by_default`：`build_pack("2317", now=NOW)` → 沒有 `basis/gnews.csv`、`manifest["gnews"]["status"]` 以「未抓」開頭；brief 有 `新聞：未取得`。
- `test_pack_gnews_injected`：傳 `news_fetch=lambda c, n, now: (df, meta_ok)` → 有 `basis/gnews.csv`，brief 有 `## 新聞標題`、`- 2026-11-20｜…｜…` 這種列、不含 `http`。
- `test_brief_annual_fcf`：用 `_v4` 樣板，qf 給 2023-12／2024-12／2025-12 三列 `ttm_fcf` 1.2e9／-4.5e8／8e8 → 行內含 `2023 12.0`、`2024 -4.5`、`2025 8.0`、`⚠ 未滿 3 年皆為正`；改成全正 → 含 `3 年皆為正`。
- `test_brief_annual_fcf_financial`：industry 金融 → `近 3 年年度自由現金流（億元）：不適用（金融業）`。

## PROOF_CMD（Opus 會重跑）
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_stock_pack.py -q
```
預期：全部 passed，**唯一允許的失敗**是既有的 `test_brief_partial_none_1810`（資料相依，寫死 1810 停損 12.9，與本任務無關，不要改它）。
實網冒煙（Opus 也會跑）：
```
cd D:/g/claude/tw-hold/app && PYTHONIOENCODING=utf-8 python -c "import stock_pack as sp; r=sp.build_pack('9930', news_fetch=sp.fetch_gnews); b=sp.build_brief(r.files); i=b.index('## 新聞標題'); print(b[i:i+800]); print(r.manifest['gnews'])"
```
預期：印出新聞段（有幾則或「無相關新聞」或「未取得」都可，但不能噴例外），`gnews.status` 為 ok 或 未取得。

## 不准做
- 不改 build_brief「只讀 files、不連網」的原則（網路只在 build_pack 透過 news_fetch）。
- 不改其他段落、不改既有測試（brief 版本字串除外）、不改 `test_brief_partial_none_1810`。
- 不加 cron／workflow、不動 `material_news` 相關程式、不 push。
- 不用網路搜尋／瀏覽器工具；實網只允許跑上面那條冒煙指令。
- 暫存檔、一次性腳本只能放 `D:\g\claude\tw-hold\collab\tmp_sonnet\`，結束前刪掉。禁 stash／reset／checkout；只 `git add` 自己改的檔。
- 不確定就停下，寫進回報「需要決定的事」（問題一句＋2–3 選項＋你的建議）；欄名小差異自行採用並註明。

## 完成後
- 一個 commit（訊息：`brief v5：Google News 標題（產包當下抓）＋近 3 年年度 FCF`，結尾加 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`），commit 前確認 `git config user.email` 是 `300864627+tongxiaooppo-boop@users.noreply.github.com`，不是就停。
- 回報寫 `collab/from-sonnet-brief-v5.md`，欄位：完成項／commit hash／PROOF_CMD 輸出最後一行／冒煙輸出（原文貼上）／需要決定的事。不貼程式碼。
