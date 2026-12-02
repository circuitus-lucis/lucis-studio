---
name: multi-shot-editor
description: 多分鏡、多素材、多機位與無聲 B-roll 的真正 AI 自動化剪輯工作流：視覺場記建檔（shot_logger）、音樂拍點分析（beat_detect）、多軌聲畫解耦時間軸（timeline.json：J/L-Cut、B-roll、慢動作、HDR 統一）、文法檢查（lint）、Proxy 秒剪預覽、跨鏡連續性品管與 FCPXML 專業 NLE 匯出。
---

# 多分鏡／多素材 AI 自動化剪輯（Multi-Shot Editor）

核心工具：
- 場記與多機位：`python3 -I scripts/engines/shot_logger.py`
- 拍點分析：`python3 -I scripts/engines/beat_detect.py`
- 多軌編譯與匯出：`python3 -I scripts/engines/timeline_compiler.py`

## 標準 SOP

### 1. 視覺場記與素材感知（取代盲剪）
1. 執行唯讀掃描，為 `00_raw/` 全部影片（含無聲 B-roll、60fps 慢動作、HDR 素材）建立時間碼聯絡表：
   ```bash
   python3 -I scripts/engines/shot_logger.py scan <專案>
   ```
2. 若有同場多機位錄影，先跑音訊互相關對齊：
   ```bash
   python3 -I scripts/engines/shot_logger.py sync-multicam <專案> <主機檔名> <副機檔名>
   ```
3. **實際看聯絡表填場記**：用讀圖工具檢視 `04_edit/media_index/sheets/*.png`，逐支補齊 `04_edit/media_catalog.json` 中的 `annotations`：
   - `role`: `a_roll` / `b_roll` / `insert` / `multi_cam` / `vfx_plate`
   - `shot_size`: `EWS` / `WS` / `MS` / `CU` / `ECU`
   - `camera_move`: `static` / `pan` / `tilt` / `push_in` / `pull_out` / `tracking` / `handheld`
   - `usable_ranges`: 排除舉起手機／對焦晃動段，只標出穩定可用的 `[起秒, 迄秒]`
   - `visual_summary`、`mood`、`tags`、`audio_notes`（標記有無值得保留的現場環境音）。
4. 若有口播主軌，同時跑 `talkcut transcribe`（必要時先剪出主口播並用 `timeline_compiler.py from-talkcut` 作為多軌起手式）。
5. 若有配樂需要卡點，跑拍點偵測：
   ```bash
   python3 -I scripts/engines/beat_detect.py analyze <專案> --audio <配樂檔>
   ```

### 2. 提案與剪輯節奏設計（Paper Edit）
- 結合 `media_catalog.json`、`beats.json` 與（若有）`storyboard.md`，向使用者提出：
  1. 素材總表與淘汰清單（可用／晃動過重／HDR 提醒）。
  2. 全片結構與**節奏曲線**（例：0–3s Hook 每 0.8s 切鏡 → 中段 2–3s 敘事配 B-roll → 高潮對重拍快剪）。
  3. 手繪分鏡格與實拍素材／特效引擎的配對表。
- 使用者點頭後才寫 `04_edit/timeline.json`。

### 3. 撰寫多軌 `04_edit/timeline.json` 的剪輯文法紀律
- **聲畫解耦（J-Cut / L-Cut）**：不要讓所有鏡頭都聲畫同時硬切！敘事轉折處將 `A1_voice` 提早 `0.2–0.4s` 進場（J-Cut），或人聲繼續講而畫面提前切去 `V2_broll`（L-Cut）。
- **景別對比（Shot Size Contrast）**：相鄰兩顆同來源鏡頭避免連續同景別跳切（`MS → MS`），改切 `WS → CU`、插 `V2_broll` 或切副機位。
- **善用 60fps 與現場環境音**：`slowmo_capable: true` 的 B-roll 可設 `speed: 0.5` 做出電影慢動作；有氛圍的現場聲（倒咖啡、海浪、翻頁）放進 `A2_ambience`（約 `-18 dB`）增加臨場感。
- **HDR 防發灰**：`media_catalog.json` 標記 `is_hdr: true` 的鏡頭，務必設 `"hdr_to_sdr": true`。

### 4. 文法檢查 → Proxy 秒剪 → 正式渲染 → 品管
1. 跑靜態文法檢查，清完所有 `ERROR` 並檢視 `WARN`：
   ```bash
   python3 -I scripts/engines/timeline_compiler.py lint <專案>
   ```
2. **先出 Proxy 快剪審節奏**（540×960 ultrafast，幾秒內完成）：
   ```bash
   python3 -I scripts/engines/timeline_compiler.py render <專案> v01_proxy --proxy
   ```
3. 節奏確認後，出正式高畫質版（純剪輯走 `timeline_compiler.py render`；含誇張動態特效／Remotion 轉場走 `remotion_adapter.py render-master`）。
4. 交片前必跑跨鏡連續性品管並實際看圖：
   ```bash
   python3 -I scripts/engines/timeline_compiler.py qa-strip <專案> <成片名>
   ```
5. **專業 NLE 逃生門**：若使用者需要進 DaVinci Resolve / Final Cut Pro 做電影級調色或極致微調，一鍵匯出：
   ```bash
   python3 -I scripts/engines/timeline_compiler.py export-fcpxml <專案>
   ```
