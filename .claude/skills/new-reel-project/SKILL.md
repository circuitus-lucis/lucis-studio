---
name: new-reel-project
description: 全新專案的標準開案流程（初次訪談 → 選擇專案類型與參數 → 執行 scripts/init_project.py 建置資料夾架構 → 引導放素材）。只要使用者要開新片、丟新素材、或 projects/ 尚未有對應專案資料夾時，必須最先觸發本流程，禁止跳過訪談直接建檔。
---

# 新專案初次訪談與架構建立（Project Intake）

工具：`python3 -I scripts/init_project.py`（`--list` 查看所有可用分線）。

## 強制閘口（Intake Gate）
在建立任何新專案資料夾之前，**必須先對使用者進行一輪簡潔、結構化的初次訪談**（若環境支援選擇題工具優先用單輪問卷，不要分五六輪零碎追問；使用者在開場訊息已經明確講過的項目可直接預帶為預設／確認，不要重複硬問）。

## 初次訪談必確認 4 件事
1. **專案類型（分線 `_profiles/`）**：
   - `cinema-9x16`：多分鏡／多素材＋手繪分鏡＋多引擎特效旗艦（Remotion 動態字幕／轉場＋Blender 免費物理 3D＋Higgsfield 寫實 VFX＋SFX＋J/L-Cut）
   - `story-9x16`：9:16 質感限時動態（≤ 60s、1.0x 原速、上下 8:2 微陰影字幕、圖片資訊卡）
   - `lifestyle-9x16`：9:16 生活感口說 Reels（經驗分享／心路歷程／QA、1.0x 原速、8:2 字幕、圖卡＋特效字卡＋配樂）
   - `talking-16x9`：16:9 橫拍口播黑底系列（1.25x 緊湊、上方黑區概念動畫）
   - `svg-scene`：SVG 動畫圖鑑場景錄製（9:16 運鏡空景／表演）
2. **專案名稱與資料夾名**：
   - 依主題提出 `YYYY-MM_<簡短主題>` 供確認或修改。
3. **素材型態、目標長度與剪輯節奏**（口播／影片類適用）：
   - 單支一鏡到底口播 vs 多分鏡多素材（含無聲 B-roll／多機位）vs 無口播純手繪分鏡驅動（Visual-First）；
   - 目標長度與上限、節奏偏好（例如 1.0x 原速／1.25x 緊湊／對拍快剪）；
   - **是否會提供單格紙本手繪分鏡拍照**（若會，開案加 `--storyboard` 預建唯讀的 `00_storyboard/`，`cinema-9x16` 預設已開啟）。
4. **包裝需求與關鍵詞**：
   - 需要哪些包裝（靜態字幕／Remotion 動態字幕／圖片資訊卡／Remotion 動效／Blender 免費 3D 棚拍與透明立體字卡／Higgsfield 寫實 VFX／SFX／配樂）；
   - 片中會出現的人名、專有名詞或領域術語（直接寫入 `edit_config.json` 的 `transcribe.prompt`）。

## 確認後的標準建案動作
使用者確認以上項目後：
1. 讀取對應的 `_profiles/<profile>/profile.md`（**只讀這條分線，不混讀其他分線**）。
2. 執行標準建案腳本建立一致的資料夾架構：
   ```bash
   python3 -I scripts/init_project.py <profile> "<主題>" --prompt "<專有名詞>" [--speed <倍速>] [--silence-cut on|off] [--storyboard]
   ```
   - 口播／旗艦類自動建立：`00_raw/`（僅此時建空資料夾）、（若啟用）`00_storyboard/`、`02_graphics/`、`03_audio/`、`04_edit/edit_config.json`、`05_exports/`、`06_publish/`、`brief.md`。
   - SVG 類自動建立：`04_edit/`、`05_exports/`、`06_publish/`、`brief.md`。
3. 把初次訪談確認好的定位、節奏、包裝與特別需求補齊寫進 `brief.md`。
4. 清楚告知使用者每個素材該拖進哪個資料夾（`00_raw/` 放原始影片、`00_storyboard/` 放單格手繪拍照、`02_graphics/` 放已裁切圖片資訊卡、`03_audio/` 放配樂），並提醒 **`00_raw/` 與 `00_storyboard/` 建好後 AI 即轉為嚴格唯讀**。
5. 等使用者放好素材回報後，依類型銜接：
   - 有手繪分鏡 → `storyboard-to-spec`（先淨化＋`storyboard.md` 確認＋免費 Animatic）；
   - 多分鏡多素材／特效 → `multi-shot-editor` ＋ `vfx-director`；
   - 一般口播 → `talking-head-reel`（第 2 步盤點 → 2.5 步提案）；
   - SVG 場景 → `svg-scene-reel`。
