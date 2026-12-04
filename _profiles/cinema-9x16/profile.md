# Profile：cinema-9x16（多分鏡多素材 ＋ 多引擎特效旗艦短影）

適用：具備**多分鏡／多機位／無聲 B-roll 混剪**、**單格紙本手繪分鏡驅動**、或需要**誇張特效（Remotion 動態字幕／轉場 ＋ Blender 免費物理 3D 棚拍與透明立體道具 ＋ Higgsfield 寫實 VFX ＋ SFX 音效）**的 9:16 旗艦短影音（IG Reels / Shorts / TikTok）。

## 兩種入口模式
1. **Audio-First（口播＋多分鏡特效）**：先走 `talkcut` 粗剪與 `words.json` 逐字時間 → 用 `shot_logger` 建立所有 B-roll／多機位視覺場記 → 升級為 `04_edit/timeline.json` 進行 J/L-Cut、B-roll 覆蓋、動態字幕與特效包裝。
2. **Visual-First（無口播／純手繪分鏡與節奏驅動）**：先將單格手繪分鏡放入 `00_storyboard/` → `storyboard_prep.py` 淨化＋產出 `storyboard.md` 確認 → 跑免費 `animatic` 驗節奏 → 配對 `00_raw/` 實拍素材與 Remotion / Blender / Higgsfield 生成鏡頭進 `04_edit/timeline.json`。

## 核心規格與安全區
- 輸出：1080×1920（9:16 滿版 `cover`）、30fps、H.264 + AAC。
- 安全區：`X 60–900`、`Y 250–1500`（避開 Reels 右側互動按鈕與底部文案列）。
- 多軌時間軸唯一依據：**`04_edit/timeline.json`**（`V1` 主敘事、`V2` B-Roll／切出、`V3` 透明疊加特效與去背層；`A1` 人聲 `-16 LUFS`、`A2` 環境音 `-18 dB`、`A3` SFX、`A4` 配樂含側鏈閃避）。
- 動態字幕：預設採 Remotion `KineticSubtitle`（吃 `words.json`，`top_y: 1380`、`pop` 或 `neon` 樣式）；若偏好靜態字幕亦可改用 `talkcut subtitle`。

## 必走品質與成本閘口
1. **手繪解讀閘口**：凡有 `00_storyboard/`，必先跑 `storyboard_prep.py prep` 並交付 `04_edit/storyboard.md` 確認無誤，再出免費 `animatic`。
2. **視覺場記與文法檢查**：多素材必先跑 `shot_logger.py scan` 建 `media_catalog.json`；撰寫 `timeline.json` 後必跑 `timeline_compiler.py lint` 排除黑幀空洞、同景別跳切與 HDR 風險。
3. **Proxy 秒剪先行**：多分鏡節奏一律先出 `--proxy`（540×960 ultrafast）確認剪接節奏與 J/L-Cut，再進正式渲染或付費特效。
4. **Higgsfield 點數預算閘口**：嚴禁未經 `estimate` 與使用者同意直接帶 `--approved`；優先採 `Sketch → Keyframe → Video` 兩段式生成。
5. **交片多重視覺與音訊品管**：`remotion_adapter.py layout-qa`（DOM 排版零出框／零重疊）＋ `timeline_compiler.py qa-strip`（跨鏡連續性）＋ `seam_qa.py check / freeze-check / audit-sfx`（特效 4 幀接縫、數值曝光、卡幀與 SFX 稽核），有需要進 DaVinci Resolve / FCP 調色則隨時用 `export-fcpxml` 匯出。

## 開案檔案
由 `python3 -I scripts/init_project.py cinema-9x16 <主題>` 自動建立（預設同步建立空的 `00_raw/` 與 `00_storyboard/`，建完後兩者皆嚴格唯讀）。
