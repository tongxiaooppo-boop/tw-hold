【tw-hold】D:/g/claude/tw-hold — 個股頁「AI 分析師報告」下載區（任務書 v1，2026-11-30，Opus）

## 要讀的檔案（只准讀這些）
- `app/streamlit_app.py` 第 2540–2570 行（現有「📦 下載 AI 數據包」展開區）、2660–2680 行（`_stock_pack_zip`）
- `app/stock_pack.py`：只看 `zip_name`、`to_zip`、`build_pack` 的簽名與回傳（grep 定位，不必全讀）
- `app/ai_kit/skill_a.md`、`skill_b.md`、`guide.md`（Opus 已寫好，**內容不准改**）
- `app/feature_catalog.py`：只 grep「數據包」相關段落

## 規格（Opus 定，不准改）
1. `app/stock_pack.py` 新增 `def brief_name(code: str, day: str | None = None) -> str`，格式與 `zip_name` 一致，只是結尾 `_brief.md`（例 `2317_20261130_brief.md`，日期格式照 zip_name 現有寫法）。
2. 新檔 `app/ai_kit_view.py`（不 import streamlit 以外的 app 重模組）：
   ```python
   KIT_DIR = Path(__file__).parent / "ai_kit"
   KIT_FILES = {"skill_a": ("技能 A（核心）", "skill_a.md"),
                "skill_b": ("技能 B（補充）", "skill_b.md"),
                "guide":   ("使用說明書", "guide.md")}
   def read_kit(key: str) -> str          # 讀 KIT_DIR/檔名（utf-8）
   def render_kit(code: str, files: dict[str, bytes] | None) -> None
   ```
   `render_kit` 由上往下畫：
   - 一行 caption：「下載 A＋技能 A 就能用免費 ChatGPT 寫核心報告；要更完整，同一個對話再給下載 B＋技能 B。先看使用說明書。」
   - `st.toggle("📖 看使用說明書")` → 開啟時 `st.markdown(read_kit("guide"))`；旁邊 `st.download_button("⬇️ 說明書", ...)`（檔名 `ai_report_guide.md`）。
   - 下載 A／B：`files is None` 時只顯示提示「先按『準備數據包』」；否則兩個 download_button：`⬇️ 下載 A：摘要 brief.md`（內容 `files["brief.md"]`，檔名 `brief_name(code)`）、`⬇️ 下載 B：完整數據包 zip`（內容 `stock_pack.to_zip(files)`，檔名 `zip_name(code)`）。mime 一律 `application/octet-stream`（Streamlit 1.60 對 zip 會丟檔名，已實測）。
   - 技能 A、技能 B：各一個 download_button（檔名 `skill_a.md`、`skill_b.md`）＋各一個 `st.toggle("看技能 A")`／`("看技能 B")` 開啟時 `st.code(內容, language="markdown")`（方便複製）。
   - 所有 widget key 帶 `code` 避免重複（例 `f"_kit_guide_{code}"`）。
3. `streamlit_app.py`：
   - 把 `_stock_pack_zip(code, day) -> bytes` 改成 `_stock_pack_files(code, day) -> dict[str, bytes]`（快取裝飾器照舊，回傳 `res.files`）；呼叫端改用它。全檔 grep `_stock_pack_zip` 為 0。
   - 展開區標題改「🤖 AI 分析師報告（數據包＋技能＋說明書）」；原本的 caption 與「準備數據包」按鈕保留（按了才組包），組好後呼叫 `ai_kit_view.render_kit(code, files)`；沒按時呼叫 `render_kit(code, None)`（技能與說明書不用組包也能看、能下載）。組包失敗照舊 `st.warning`，並 `render_kit(code, None)`。
4. `app/feature_catalog.py`：個股查詢頁說明裡講到「下載 AI 數據包」的句子改成新名稱與用途（一句：下載摘要／完整數據包／兩份技能／說明書，交給聯網 AI 寫分析師報告），並更新 `UPDATED`。不准寫進估值名詞（`tests/test_glossary.py` 會擋）。

## 測試（新檔 `tests/test_ai_kit.py`，名稱照寫）
- `test_kit_files_exist`：三個檔都在且非空。
- `test_skill_split`：skill_a 有 `## 4.` 且沒有 `## 5.`；skill_b 有 `## 5.`。
- `test_guide_mentions_all`：guide 內同時出現「下載 A」「下載 B」「技能 A」「技能 B」。
- `test_brief_name_format`：`brief_name("2317", <固定日>)` 與 `zip_name` 同日期前綴、結尾 `_brief.md`。
- `test_view_no_heavy_import`：`import app.ai_kit_view` 後 `sys.modules` 不含 `app.streamlit_app`。

## 不准做
- 不改 `app/ai_kit/*.md` 內容、不改 `build_pack`／`build_brief`。不碰 `ai talk/`。
- 不 stash／reset／checkout；只 add 自己改的檔＋`app/ai_kit/` 三檔（Opus 寫的，一起 commit）＋回報檔。暫存放 tw-hold 內、結束前刪；不開背景程序。
- 不跑全套（Opus 會跑）。

## PROOF_CMD
```
cd D:/g/claude/tw-hold && PYTHONIOENCODING=utf-8 python -m pytest tests/test_ai_kit.py tests/test_stock_pack.py tests/test_glossary.py tests/test_feature_catalog.py -q
```
預期：全過（ai_kit 5＋stock_pack 19＋其餘既有數）。另跑 `python -c "import ast;ast.parse(open('app/streamlit_app.py',encoding='utf-8').read())"` 無錯。

## 回報：`collab/from-sonnet-aikit.md`
完成項（對規格編號）／commit hash／PROOF 數字／需要決定的事。不貼程式碼。commit 結尾 `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`；不要 push。
