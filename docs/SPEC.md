# Lucis Studio 宣告式規格與介面契約（SPEC）

> 適用版本：**`v0.2.x (Unreleased)`**  
> 本文件定義 `04_edit/` 與 `_library/` 中所有宣告式檔案的正式 Schema、欄位語意、目錄唯讀邊界，以及各引擎工具的 Exit Code 安全契約。系統架構脈絡見 [ARCHITECTURE.md](ARCHITECTURE.md)。

---

## 1. 標準專案目錄契約

由 [init_project.py](../scripts/init_project.py) 建立（`cinema-9x16` 預設啟用全部目錄；一般口播分線加 `--storyboard` 亦會建立 `00_storyboard/`）：

| 路徑 | 權限（AI 視角） | 用途 | 封存行為（`archive_project.py`） |
|---|---|---|---|
| `00_raw/` | **嚴格唯讀** | 原始實拍、B-roll、多機位影片 | 永遠不自動刪除，僅提示大小 |
| `00_storyboard/` | **嚴格唯讀** | 單格大張紙本手繪分鏡拍照原檔 | 永遠永久保留 |
| `01_clips/` | 讀寫（快取） | `talkcut` / `timeline_compiler` 切片快取（`.mkv`） | 自動 `trash` |
| `02_graphics/` | 讀寫 | 資訊卡原圖、動畫／3D 場景原始碼、引擎生成 Takes | 保留原圖、原始碼（如 `scene.py`）與 `selected` Take；`trash` 廢片 Takes 與 `cards*`/`frames`/`renders`/`previews`/`.remotion`/`.hyperframes`/`node_modules` |
| `03_audio/` | 讀寫 | 專案專屬配樂或音效 | 若為空目錄自動 `trash` |
| `04_edit/` | 讀寫（核心規格） | 所有宣告式規格、逐字稿與記帳紀錄 | 保留規格檔；`trash` 可重建之 `media_index/`、`storyboard_panels/`、`frames/` |
| `05_exports/` | 寫入（`-n` 禁覆蓋） | 交付審片版、Animatic、Proxy、FCPXML | `--keep` 指定之定稿備份至 Google Drive 並核對後 `trash`；其餘 `trash` |
| `06_publish/` | 讀寫 | 上架文案、封面素材 | 若為空目錄自動 `trash` |
| `brief.md` | 讀寫 | 專案簡報與定位 | 自動回填發布日期與成片備份位置並保留 |

---

## 2. `04_edit/timeline.json`（v2.0 多軌中控時間軸規格）

`cinema-9x16`（及由 `timeline_compiler.py from-talkcut` 升級之專案）的唯一總控規格檔。

### 2.1 頂層結構

```json
{
  "version": "2.0",
  "profile": "cinema-9x16",
  "output": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "vcodec": "libx264",
    "acodec": "aac",
    "true_peak_db": -1.5,
    "compositor": "remotion"
  },
  "pacing": {
    "max_shot_sec": 3.5
  },
  "kinetic_subtitles": {
    "enabled": true,
    "style": "pop",
    "top_y": 1380,
    "font_size": 56,
    "accent_color": "#FFD84D",
    "highlight_words": ["關鍵詞"]
  },
  "video_tracks": [],
  "audio_tracks": [],
  "generators": {}
}
```

| 欄位 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `version` | string | 是 | 固定 `"2.0"` |
| `profile` | string | 否 | 對應 `_profiles/<profile>` 名稱 |
| `output.compositor` | `"ffmpeg" \| "remotion"` | 否 | 建議最終合成器（仍可手動指定呼叫任一編譯器） |
| `pacing.max_shot_sec` | number | 否 | 若設定，`timeline_compiler.py lint` 會對超過此秒數的 V1 鏡頭發出 `[WARN]` |
| `kinetic_subtitles` | object | 否 | Remotion `MasterComposition` 動態字幕設定（需先存在 `04_edit/words.json`）；`style` 可用 `"pop" \| "neon" \| "clean" \| "static"`（`static`＝整句靜態字幕，`\|` 換行、無逐字動畫） |

### 2.2 `video_tracks[]` 與視訊片段（Video Clip）

慣例軌道分層（由底往上疊加）：
- **`V1_main`**（`type: "main"`）：主敘事軌（A-roll、主分鏡、VFX 替換鏡頭），對應 FCPXML 主 spine（`lane=0`）。
- **`V2_broll`**（`type: "broll"`）：切出鏡頭、B-roll、特寫插鏡（L-Cut 蓋在 V1 上），對應 FCPXML `lane=1`。
- **`V3_fx_overlay`**（`type: "overlay"`）：透明 ProRes 4444 動畫、Remotion 內聯字卡、圖片資訊卡與去背前景，對應 FCPXML `lane=2`。

每個 `clips[]` 物件支援欄位：

| 欄位 | 型別 | 說明 |
|---|---|---|
| `id` | string | 鏡頭唯一識別碼（如 `c01`、`b01`、`ov01`） |
| `source` | string | 專案內或 `_library/` 相對路徑（與 `generator_ref` 擇一） |
| `generator_ref` | string | 指向 `generators.<id>`；編譯器自動取其 `rendered_file` 或 `status == "selected"` 之 take |
| `timeline_start` | number | 在成片時間軸上的起始秒數 |
| `in` / `out` | number | 原始素材裁切起訖秒數（選填；若缺省則取完整素材） |
| `duration` | number | 成片上的呈現秒數（優先於 `(out - in) / speed`） |
| `speed` | number | 變速倍率（預設 `1.0`；如 60fps 慢動作設 `0.5`） |
| `framing` | `"cover" \| "contain" \| "letterbox"` | 構圖縮放模式（預設 `"cover"`） |
| `hdr_to_sdr` | boolean | 若來源為 HLG/PQ HDR，設 `true` 自動做 tone-mapping 防發灰 |
| `shot_size` | `"EWS" \| "WS" \| "MS" \| "CU" \| "ECU"` | 景別標記；供 `lint` 偵測同來源同景別跳切 |
| `fade` | number | 透明淡入／淡出秒數（V2/V3 適用） |
| `transition_in` | `{ "type": string, "dur": number }` | V1 轉場入點；支援 `dissolve`、`fade`、`fadeblack`、`flash`、`wipe_left`、`wipe_right`、`whip_pan`、`whip_right`、`zoom` |
| `x` / `y` / `width` | number \| `"center"` | V3 疊加定位與縮放寬度（FFmpeg 合成器使用） |
| `shake` / `zoom_punch` / `glitch` | number / number / boolean | Remotion `MasterComposition` 鏡頭動勢特效（`shake` 0–1、`zoom_punch` 如 `0.15`） |
| `anchor_word` / `anchor_occurrence` / `anchor_offset` | string / int / number | 相對口白詞錨點；執行 `remotion_adapter.py resolve-anchors` 後自動換算並回寫 `timeline_start` |
| `anchor_beat` / `anchor_strong_beat` / `anchor_offset` | int / boolean / number | 相對 `beats.json` 拍點索引錨點；同上自動解析回寫 `timeline_start` |

### 2.3 `audio_tracks[]` 與音訊片段（Audio Clip）

慣例軌道分層（聲畫完全解耦，天然支援 J-Cut / L-Cut）：
- **`A1_voice`**（`type: "voice"`）：主口播人聲。每段自動依來源檔測 EBU R128 響度補償至 `lufs`（預設 `-16`）並前置 `voice_eq`（`"off" \| "mild" \| "cafe"`）。
- **`A2_ambience`**（`type: "ambience"`）：B-roll 現場環境音，以 `volume_db`（預設 `-18`）墊底保留臨場感。
- **`A3_sfx`**（`type: "sfx"`）：單點音效事件，支援 `sfx_id`（查 `_library/sfx/index.tsv`）或 `file`、`timeline_start`、`volume_db`（預設 `-10`），亦支援 `anchor_word` / `anchor_beat`。
- **`A4_music`**（`type: "music"`）：軌道層級直接設 `file`、`volume_db`（預設 `-20`）、`duck_under_voice`（預設 `true`，以 `A1_voice` 驅動側鏈壓縮）、`fade_out_sec`（預設 `1.5`）。

### 2.4 `generators`（外部引擎生成任務規格）

#### Remotion Generator
```json
"fx_card": {
  "engine": "remotion",
  "composition": "StatBurst3D",
  "duration": 2.4,
  "sketch_ref": "04_edit/storyboard_panels/p02_clean.png",
  "props": {
    "variant": "stat_burst",
    "tag": "FOCUS",
    "value": "10X",
    "headline": "關鍵突破",
    "accentColor": "#FFD84D",
    "topY": 320
  },
  "rendered_file": "02_graphics/fx_card/renders/fx_card.mov"
}
```
- **DOM 排版自動探針契約（`layout-qa`）**：所有 Remotion 可讀字卡／字幕元件均須標註 `data-qa="<名稱>"` 並支援選填 `qa?: boolean` 與 `safeArea?: { left, right, top, bottom }`（9:16 預設安全邊界 `left=48, right=48, top=80, bottom=160`）。執行 `remotion_adapter.py layout-qa` 時注入 `{ qa: true }`，偵測 `OUT`（出安全區）、`CLIP`（overflow 裁切）、`SPILL`（子元素溢出）與 `OVERLAP`（非嵌套 `[data-qa]` 互撞），要求 `FAILS 0` 才放行全片渲染。
- **Studio 即時預覽契約（`remotion_adapter.py studio`）**：唯讀預覽，不產生成片、不寫入專案。時間軸來源依序為 `--timeline` 指定檔 → `04_edit/timeline.json` → 由 `04_edit/剪輯表.csv`（＋`動畫表.json`、`edit_config.json`）即時推導；皆無則中止（exit `1`）。監看的檔案：時間軸來源、`edit_config.json`、`words.json` 與時間軸引用的素材檔。字幕：`kinetic_subtitles.enabled` 為真時同 `render-master`；否則若有 `words.json`，以其 `cues` 文字搭配 `edit_config.json` 的 `subtitle.top_y`／`size_px`／`box_left`／`box_right` 顯示 `static` 樣式。預覽模式下找不到的素材只印警告並略過（`render-master` 仍中止）。中繼檔位置：`<系統暫存目錄>/lucis-studio-preview/<專案路徑雜湊>/`。

#### 共用操作面（`scripts/studio/surface.py`）
- **`serve <專案> [--port 3210] [--timeline 路徑]`**：開本機操作面，只綁 `127.0.0.1`。專案有 `04_edit/timeline.json`（或以 `--timeline` 指定）時視為多軌時間軸類，否則以 `04_edit/剪輯表.csv` 視為口播類；兩者皆無則中止（exit `1`）。預覽沿用 `remotion_adapter.py` 的 props 組裝與 WebM 預覽檔；中繼檔放 `<系統暫存目錄>/lucis-studio-surface/<專案路徑雜湊>/`。永不寫入 `00_raw/` 與 `00_storyboard/`。
- **使用者操作與寫入的檔案**：

  | 操作（`op`） | 口播類寫入 | 多軌時間軸類寫入 | 之後自動執行 |
  |---|---|---|---|
  | `layer.update`（`id`、`start`、`duration`） | `動畫表.json` 對應項目的 `start`／`duration`（`duration` 不超過素材長度） | `timeline.json` 對應片段的 `timeline_start`／`duration` | 無 |
  | `cue.update`（`index`、`text`） | `字幕稿.txt` 第 `index` 則（非空行，從 0 起算） | 同左（有 `字幕稿.txt` 時） | 無；時間沿用 `words.json` |
  | `sentence.drop`（`file`、`start`、`end`） | `取捨.json` 的 `remove` 新增一筆，理由以「（手動）」開頭 | 不支援 | 重建 `候選片段.tsv`（舊檔備份至暫存目錄）→ `talkcut islands` → `table` |
  | `sentence.restore`（`file`、`start`、`end`） | 自 `取捨.json` 的 `remove` 移除對應那一筆 | 不支援 | 同上 |

- **剪接改變後的連動**：`sentence.*` 套用後，`動畫表.json` 每個項目的 `start` 依「該時刻對應的原始素材位置」換算到新的成片時間並寫回，另記一筆 `layer.shift`。字幕**不改寫** `words.json`：預覽時依同樣換算顯示，對應原始素材已被剪掉的字幕不顯示；定案前仍須重跑 `talkcut align`。失敗時 `取捨.json`、`候選片段.tsv`、`剪輯表.csv` 還原到操作前。
- **`04_edit/改動紀錄.jsonl`**（每行一筆，只增不改）：`ts`（ISO 8601）、`actor`（`user` 操作面上的使用者／`system` 連動／`external` 規格檔被 AI 或其他程式直接修改／`ai` 已讀標記）、`op`、`target`，以及選填的 `before`、`after`、`note`。`external` 的差異由操作面執行期間每秒比對規格檔內容得出，僅在操作面執行時記錄。
- **`changes <專案> [--all] [--ack]`**：列出最後一筆 `op: "ack"` 之後的紀錄；`--ack` 於列出後追加一筆已讀標記。AI 每次動手前先跑。
- **預覽與成片的差異**：剪點殘音與切字、音量、圖片資訊卡的 `x`／`y`／`width` 位置皆不保證與成片一致。

#### Higgsfield Generator
```json
"fx_hf_01": {
  "engine": "higgsfield",
  "stage": "keyframe",
  "keyframe_model": "flux_2",
  "video_model": "<video_job_type>",
  "workflow": "",
  "prompt": "...",
  "keyframe_prompt": "...",
  "video_prompt": "...",
  "params": {},
  "keyframe_params": {},
  "video_params": {},
  "soul_id": "lucis_main",
  "sketch_ref": "04_edit/storyboard_panels/p01_clean.png",
  "start_frame_from": { "source": "00_raw/A01.MOV", "at": 5.80 },
  "end_frame_from": null,
  "max_retries": 2,
  "keyframe_takes": [
    {
      "take": 1, "file": "02_graphics/fx_hf_01/keyframe_take01.png",
      "model": "flux_2", "fingerprint": "<sha256_16>", "job_id": "...",
      "credits": 1.0, "status": "selected", "created_at": "2026-12-02T..."
    }
  ],
  "takes": []
}
```
- **Soul ID 傳遞**：`soul_id` 可填註冊表別名或 Soul UUID，`higgsfield_adapter.py` 解析後一律以模型參數 `custom_reference_id` 傳給 CLI（Soul 2.0／Soul Cinematic 的 `model get` 參數名；若 `params` 已自帶 `custom_reference_id` 則不覆蓋）。
- **兩段式串接規則**：當 `stage == "video"` 時，`higgsfield_adapter.py` 依序自動挑選 `--start-image`：① `keyframe_takes` 中 `status == "selected"` 的圖片 → ② `start_frame_from` 自動抽出的無損實拍幀 → ③ `sketch_ref` 淨化線稿。

#### Blender Generator（本機免費 3D Headless）
```json
"fx_3d_01": {
  "engine": "blender",
  "script": "02_graphics/fx_3d_01/scene.py",
  "blend_file": null,
  "render_engine": "BLENDER_EEVEE",
  "duration": 3.0,
  "samples": 32,
  "transparent": false,
  "sketch_ref": "04_edit/storyboard_panels/p03_clean.png",
  "params": { "text": "LUCIS 3D" },
  "rendered_file": "02_graphics/fx_3d_01/renders/fx_3d_01_take01.mp4",
  "takes": [
    {
      "take": 1, "file": "02_graphics/fx_3d_01/renders/fx_3d_01_take01.mp4",
      "render_engine": "BLENDER_EEVEE", "samples": 32, "scale_pct": 100,
      "transparent": false, "frames": 90, "fingerprint": "<sha256_16>",
      "status": "selected", "created_at": "2026-12-04T..."
    }
  ]
}
```
- **雙輸出契約**：`transparent: true` 時自動封裝為 ProRes 4444 透明通道 `.mov`（`yuva444p10le`，供 `V3_fx_overlay` 疊加）；`transparent: false` 時封裝為 H.264 `.mp4`（供 `V1_main` / `V2_broll`）。`render_engine` 支援 `"BLENDER_EEVEE"`（預設）或 `"CYCLES"`（Apple Silicon Metal GPU）。

---

## 3. 感知與場記資料契約

### 3.1 `04_edit/media_catalog.json`（由 `shot_logger.py` 維護）

```json
{
  "version": "1.0",
  "updated_at": "ISO-8601",
  "project": "2026-12_主題",
  "clips": [
    {
      "id": "M01",
      "file": "IMG_2001.MOV",
      "path": "00_raw/IMG_2001.MOV",
      "fingerprint": "<16-char hash>",
      "tech": {
        "width": 1080, "height": 1920, "orientation": "portrait", "aspect": "1080:1920",
        "fps": 60.0, "slowmo_capable": true, "duration": 8.4,
        "vcodec": "hevc", "pix_fmt": "yuv420p10le",
        "color_transfer": "arib-std-b67", "is_hdr": true, "has_audio": true, "rotation": 0
      },
      "scene_cuts": [3.2, 6.1],
      "subclips": [{ "id": "s01", "start": 0.0, "end": 3.2, "dur": 3.2 }],
      "contact_sheet": "04_edit/media_index/sheets/IMG_2001.png",
      "contact_tiles": 6,
      "transcript_exists": false,
      "sync": { "ref_file": "IMG_2000.MOV", "offset_sec": 1.42, "confidence": 0.87 },
      "annotations": {
        "role": "b_roll",
        "shot_size": "CU",
        "camera_move": "push_in",
        "usable_ranges": [[1.2, 4.5]],
        "visual_summary": "手沖咖啡熱氣特寫",
        "mood": "calm",
        "tags": ["咖啡", "特寫"],
        "audio_notes": "水聲清脆可當 A2 環境音"
      }
    }
  ]
}
```
- **增量快取保證**：重跑 `shot_logger.py scan` 時，只要 `fingerprint` 不變且聯絡表存在即跳過，並**保留既有的 `annotations` 與 `sync` 欄位**。

### 3.2 `04_edit/storyboard.md` 與 `04_edit/storyboard_panels/manifest.json`
- `storyboard.md` 表格第 1 欄必須包含格號（如 `` `p01` ``），第 3 欄為秒數（如 `2.5s`），供 `storyboard_prep.py animatic` 自動解析；第 4 欄文字會自動印在 Animatic 底部作為對照標註。
- `manifest.json` 記錄每格 `panel`、`source`、`source_path`、`color_path`（原色版）、`clean_path`（線稿淨化版）與 `hash`。

### 3.3 `04_edit/words.json`（由 `talkcut.py align` 同步產出）
```json
{
  "video": "v01_粗剪.mp4",
  "duration": 42.5,
  "cues": [{ "index": 0, "para_index": 0, "start": 0.2, "end": 3.6, "text": "..." }],
  "words": [{ "word": "爆炸", "start": 1.4, "end": 2.1, "cue_index": 0 }]
}
```
- 連續英數自動合併為單詞，中文單字逐一對齊，直接相容 Remotion `KineticSubtitle` 與 `anchor_word` 查詢。
- 雙語字幕時，`cues[].text` 只含中文，英文另存 `cues[].secondary`；`words` 只含中文字。

### 3.3.1 雙語字幕（`字幕稿.txt` ＋ `edit_config.json` 的 `subtitle.secondary`）
- **字幕稿寫法**：一則一行，`中文 // English`；中文仍可用 `|` 斷兩行，英文固定一行。`//` 前後空白可省；網址的 `://` 不視為分隔。
- **設定**：`subtitle.secondary` 為物件時啟用，`size_px` 必填；`font`、`color`、`stroke_px` 未填時沿用中文設定，`gap_px`（中文兩行區與英文之間的距離）預設 `6`。英文排在中文兩行區之下，中文只有一行時貼齊下面那一行，英文位置固定。
- **`talkcut align`**：只用中文對齊逐字稿；`字幕.srt` 每則最後一行是英文。
- **`talkcut subtitle`**：每行字數上限只檢查中文；寬度檢查中英文都做（英文用 `secondary` 的字型字級量）。
- **操作面**：字幕清單整行顯示與編輯 `中文 // English`，字數警告只算中文；預覽的 `static` 樣式把英文以 `secondary.size_px` 另起一行。

### 3.4 `04_edit/beats.json`（由 `beat_detect.py analyze` 產出）
```json
{
  "audio": "bgm.mp3",
  "duration": 60.0,
  "bpm": 120.0,
  "beat_period_sec": 0.5,
  "beats": [0.5, 1.0, 1.5],
  "strong_beats": [0.5, 2.5, 4.5],
  "impact_peaks": [{ "t": 12.5, "strength": 0.94 }],
  "energy_curve": [{ "t": 0.0, "energy": 0.35 }]
}
```

### 3.5 成本記帳與上傳快取
- **`04_edit/cost_log.jsonl`**（每行一筆不可變紀錄）：`timestamp`, `engine`, `gen_id`, `stage`, `take`, `model`, `job_id`, `credits_spent`, `balance_after`, `fingerprint`, `file`。
- **`04_edit/upload_cache.json`**：`{ "<file_sha256>": { "upload_id": "...", "file": "...", "uploaded_at": "..." } }`。

---

## 4. 共用素材庫索引契約（`_library/`）

- **`_library/sfx/index.tsv`**（Tab 分隔；後 3 欄為授權溯源欄位，向下相容既有 6 欄格式）：
  ```tsv
  id	category	file	duration_sec	tags	notes	source_url	license	author
  whoosh_01	whoosh	whoosh_01.wav	0.45	轉場,快切	輕快氣流掃過聲	https://freesound.org/...	CC0	author_name
  ```
- **`_library/brand/soul_ids.json`**：
  ```json
  {
    "souls": {
      "lucis_main": {
        "id": "<higgsfield_soul_uuid>",
        "name": "lucis_main",
        "model": "soul-2",
        "note": "本人正面／側面常用形象",
        "trained_at": "<ISO8601>",
        "image_count": 20,
        "images_sha256": "<照片集合＋模型指紋>",
        "credits_spent": 25.0
      }
    }
  }
  ```
  - 由 `higgsfield_adapter.py soul-create --approved` 訓練成功後自動寫入；`id` 為必填，其餘欄位為訓練溯源（舊格式僅 `id`／`note` 仍相容）。
  - `model`：訓練旗標 `soul-2`（對應 `text2image_soul_v2`）或 `soul-cinematic`（對應 `soul_cinematic`）。
  - `images_sha256`：照片內容（不論檔名順序）＋訓練模型的指紋，用於擋下同組照片重複訓練扣點。
  - `credits_spent`：訓練前後帳戶餘額差（CLI 無訓練估價指令，以實扣為準）。
- **`_library/brand/soul_refs/<別名>/`**：`soul-create` 預設讀取的訓練照片（5–20 張 jpg／png／webp）。
- **`_library/brand/soul_tests/<別名>/<YYYYmmdd-HHMMSS>/`**：`soul-test` 試生圖輸出與 `contact_sheet.png`（上排訓練照、下排生成圖）。
- **`_library/brand/soul_cost_log.jsonl`**（僅追加）：每次 `soul_train`／`soul_test` 一行，含 `timestamp`、`action`、`alias`、`soul_id`、`model`、`credits_spent`、`balance_after`；訓練另附同期 `transactions`（`account transactions` 的 spend 紀錄）供對照。

---

## 5. 安全閘口與 Exit Code 契約

| 工具／條件 | 行為 | Exit Code |
|---|---|---:|
| 任何成片輸出（`talkcut`、`timeline_compiler`、`remotion_adapter`、`storyboard_prep`、`svgreel`）遇到目標檔已存在 | 嚴禁覆蓋，中止並要求換新版本號（寫入採 `.part.*` 原子替換） | `1` |
| `talkcut.py subtitle`／`animate --subtitle` 的字幕超出安全區寬度，或任一行超過 `edit_config.json` 的 `subtitle.max_chars_per_line`（全形字算 1、半形字算 0.5、空白不算） | 中止未出片並列出超限的行與字數（`--subtitle` 在疊動畫前就先檢查） | `1` |
| `talkcut.py align` 遇到字幕稿有 `// 英文` 但 `edit_config.json` 沒設 `subtitle.secondary`，或已設 `secondary` 但有字幕缺英文 | 中止並列出缺英文的字幕，不寫出 `字幕.srt` | `1` |
| `talkcut.py subtitle` 在雙語模式下遇到某則字幕缺中文或英文行 | 中止未出片 | `1` |
| `timeline_compiler.py lint` 偵測到 `ERROR`（缺檔、未中選 generator、負長度） | 中止並列出全部錯誤（僅 `WARN` 則正常通過回 `0`） | `1` |
| `remotion_adapter.py layout-qa` 偵測到任一 `OUT` / `CLIP` / `SPILL` / `OVERLAP` 或無探針回報 | 中止並印出違規幀號、具體違規項目與截圖路徑（全數通過回 `0`） | `1` |
| `seam_qa.py exposure --strict` 偵測到過曝、死白、全黑、暗部發灰或對比過平 | 印出各幀亮度分位數與異常項目並中止（未帶 `--strict` 僅列印 `WARN` 回 `0`） | `1` |
| `seam_qa.py freeze-check` 偵測到超過 `--max-sec`（預設 `3.0s`）之靜止畫面段 | 列出所有異常靜止起訖秒數並中止 | `1` |
| `seam_qa.py audit-sfx` 偵測到來源檔遺失／靜音，或成片時間窗無音效能量（`< --silence-db`）／爆音（`> -0.1 dBFS`） | 列出違規 SFX cue 與實測 dBFS 並中止 | `1` |
| `higgsfield_adapter.py run` 未帶 `--approved` | **安全閘口強制攔截，零扣點** | `2` |
| `higgsfield_adapter.py run` 該階段既有 `takes` 已達 `max_retries`（且未加 `--force`） | **抽卡上限攔截，零扣點** | `3` |
| `higgsfield_adapter.py run` 命中相同參數 SHA-256 指紋且檔案存在（且未加 `--force`） | 直接回傳快取檔路徑，**零扣點** | `0` |
| `higgsfield_adapter.py soul-create` 照片數不在 5–20、任一張格式不符／短邊 < 960px／Apple Vision 人臉數 ≠ 1、別名已登記或同組照片＋模型已訓練（後兩者可 `--force`） | **拒跑並列出全部原因，零扣點** | `2` |
| `higgsfield_adapter.py soul-create` 檢查全過但未帶 `--approved`；`soul-test` 未帶 `--approved` | 僅印檢查結果／官方估價單，**零扣點** | `0` |
| `higgsfield_adapter.py soul-create --approved` 訓練失敗或逾時（45 分鐘） | 已扣點仍寫入 `soul_cost_log.jsonl`，不登記註冊表並中止 | `1` |
| `blender_adapter.py status / still / render` 找不到本機 Blender 執行檔 | 提示安裝路徑或 `BLENDER_BIN` 環境變數並中止 | `2` |
| `blender_adapter.py still / render` 等待全域 GPU 鎖（`/tmp/lucis-blender-gpu.lock`）逾時 | 中止並提示檢查殘留 Blender 程序（防止 GPU 併發崩潰） | `4` |
| `blender_adapter.py render` 命中相同腳本＋參數 SHA-256 指紋且檔案存在（未加 `--force`） | 直接回傳快取檔路徑並同步 `rendered_file`，免重算 | `0` |
| `archive_project.py` 未加 `--apply` | 嚴格乾跑預覽，不動任何檔案、不上傳；加 `--apply` 一律使用 macOS `trash`（可復原），嚴格不動 `00_raw/` 與 `00_storyboard/` | `0` |
| `archive_project.py --apply` 成片備份（`rclone copyto --immutable` 至 `gdrive:lucis-studio/成片/<專案>/`）失敗、雲端已有同名但內容不同的檔案，或大小／MD5 核對不一致 | 在刪除任何本機檔案**之前**中止 | `1` |
| `archive_project.py --backup-only --keep <檔名> [--apply]` | 只備份、核對並 `trash` 本機成片，不做其他清理與搬移；供已在 `_archive/` 的專案補做 | `0` |
