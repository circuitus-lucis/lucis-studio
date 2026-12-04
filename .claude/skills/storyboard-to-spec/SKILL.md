---
name: storyboard-to-spec
description: 把使用者單格大張紙本手繪分鏡拍照（00_storyboard/）轉譯為結構化分鏡表（04_edit/storyboard.md）、免費動態分鏡草稿（Animatic），以及供 Remotion / Blender / Higgsfield 使用的淨化結構控制圖。凡專案含 00_storyboard/ 原稿時觸發。
---

# 單格紙本手繪分鏡 → 規格與控制圖（Storyboard-to-Spec）

工具：`python3 -I scripts/engines/storyboard_prep.py`

## 核心原則
- `00_storyboard/` 與 `00_raw/` 同等**嚴格唯讀**，絕不修改、搬移或刪除使用者拍下的原稿照片。
- 手繪草圖同時具備雙重價值：① 給 AI 讀懂構圖與運鏡意圖（看原色版 `pNN.png`），② 給 Remotion / Blender / Higgsfield 當作構圖鎖定底圖（用白底去陰影線稿淨化版 `pNN_clean.png`）。
- **先核對解讀，再轉規格，先出免費 Animatic 驗節奏，最後才動付費引擎**。

## 標準 SOP

### 1. 前處理與淨化
```bash
python3 -I scripts/engines/storyboard_prep.py prep <專案>
```
- 若照片四邊拍到過多桌面背景，可加 `--margin 5`（或適當百分比）微裁邊。
- 產出：`04_edit/storyboard_panels/pNN.png`（原色閱讀版）、`pNN_clean.png`（白底高對比線稿版）、`storyboard_sheet.png`（總覽）與初始 `04_edit/storyboard.md`。

### 2. AI 逐格看圖解讀（Storyboard Interpretation Gate）
- 實際用讀圖工具檢視 `storyboard_sheet.png` 與每一張 `pNN.png`（不要猜，一定要看圖）。
- 完整填寫 `04_edit/storyboard.md` 表格：
  - **秒數**：依口白或預期節奏填寫（如 `2.5s`）。
  - **畫面構圖（前中後景）**：人物位置（左／中／右、景別）、物件與文字區域。
  - **箭頭／運鏡解讀**：明確翻譯手繪箭頭（例如「鏡頭順時針急推」、「物件從右飛入」）。
  - **建議引擎／素材配對**：若同時有 `04_edit/media_catalog.json`，直接標出哪幾格用實拍素材、哪幾格派給 `remotion`、哪幾格派給 `blender`、哪幾格派給 `higgsfield`。
  - **待確認疑問**：所有筆跡潦草或符號多義的格子，**一律誠實列出問使用者，嚴禁自行腦補直接進生成**。
- **閘口完成條件**：使用者確認 `storyboard.md` 解讀無誤。

### 3. 免費動態分鏡草稿（Animatic）
- 在寫一行 Remotion／Blender 程式碼或花 1 點 Higgsfield 點數之前，先串出免費 Animatic 驗證全片節奏：
```bash
python3 -I scripts/engines/storyboard_prep.py animatic <專案> [--audio <粗剪成片或配樂>] --out v00_animatic
```
- 交給使用者快速看節奏；節奏調順後，修改 `storyboard.md` 秒數並轉譯為 `04_edit/timeline.json`（每顆對應特效鏡頭填上 `"sketch_ref": "04_edit/storyboard_panels/pNN_clean.png"`）。
