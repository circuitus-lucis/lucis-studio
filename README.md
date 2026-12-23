# Lucis Studio

> **AI Agent 原生的宣告式本地影音剪輯工作台**  
> *Agent-Native, Local-First, Declarative Video Production Harness*

由 [巡曦創意顧問工作室（circuitus-lucis）](https://github.com/circuitus-lucis) 建置維護。

Lucis Studio 不是傳統時間軸剪輯軟體，也不是零散的 FFmpeg 指令集——它是一套為 **AI Agent（Claude Code、Antigravity 等）設計的影音剪輯 Harness**。  
分工原則只有一句話：**AI 從原始素材一路做到成片並完成自我品管；你只負責確認方向與審片。**

---

## 為什麼需要這套工作台？

傳統剪輯軟體（Premiere / DaVinci / CapCut）把剪輯決策鎖在黑盒專案檔裡，AI 看不見也改不動；而讓 AI 每次重寫一長串 `ffmpeg` 指令，又容易因為上下文混亂、切到半個字、音量爆掉、風格跑偏而反覆返工。

Lucis Studio 透過四個設計解法打破這個僵局：

1. **規格即時間軸（Spec-as-Timeline）**  
   把剪法、版型、字幕、圖片資訊卡、疊加動畫與運鏡全部抽象為可讀可改的純文字規格（`取捨.json`、`edit_config.json`、`字幕稿.txt`、`動畫表.json`、`shot_*.json`）。要改片一律先改規格再重跑，成片 100% 可重建、可追蹤。
2. **多風格分線隔離（`_profiles/`）**  
   不同拍攝比例（16:9 / 9:16）、平台安全區（IG Story vs Reels）、倍速節奏、音訊 EQ 與字卡美學各自打包在 `_profiles/<profile>/`。開案鎖定分線後，AI 只讀通用憲法＋該分線規範，**多系列並行絕不串台**。
3. **先定內容，再做包裝（Content Before Packaging）**  
   文字最便宜，影片與動畫最貴。流程強制鎖死：**開案訪談 → 盤點 → 提案 → 紙上剪輯（含前情斷點檢查）→ 粗剪與剪點驗證 → 鎖定剪輯 → 字幕 → 資訊卡／動畫 → 配樂 → 發布收尾**。
4. **把剪輯師的品管直覺寫成自動化自檢（Built-in QA）**  
   - **剪點驗證（`talkcut verify`）**：每個接點用三個錯開視窗重新辨識，交叉比對字幕稿與原始逐字稿抓出切字／殘音，直接拉出 10ms 音訊能量曲線給出低能量建議剪點（避開 Whisper DTW 延遲 `0.15–0.25s` 的坑）。
   - **室內低頻清理（`voice_eq`）**：咖啡廳／室內近桌收音先濾掉冷氣與桌面 `<160Hz` 低頻轟鳴，再做 EBU R128 `-16 LUFS` 響度統一，不再出現「拉音量把底噪拉爆」的問題。
   - **雙語字幕（`字幕稿.txt` 寫 `中文 // English`）**：只用中文對齊時間，英文以較小字級排在中文下方，每行字數只算中文、寬度中英文都檢查。
   - **座標格線擺位（`talkcut grid`）**：抽幀疊上 100px 座標格線與字幕區導線，讓 AI 看圖精準擺放 9:16 圖片資訊卡與字卡，不遮臉、不撞字幕、不壓 IG 介面。
   - **Local-First 與唯讀保護**：剪輯全程本機運行、零月費，唯一會上傳的是發布後的最終成片（備份到自己的 Google Drive）；原始素材 `00_raw/` 嚴格唯讀，個人素材與專案檔案完全由 `.gitignore` 隔離。

---

## 適用場景與邊界

Lucis Studio 很清楚自己的主場與極限：

- **最適合（90% 自動化主場）**：口播短影、限時動態（Stories）、知識分享、經驗／心路歷程、QA 問答、幕後操作解說、訪談精華切片、搭配圖片資訊卡／概念動畫或 SVG 動態插畫的直式內容。
- **不硬拚（交回專業 NLE）**：高度依賴藝術家即時手感與視覺情緒呼吸的類型——例如電影級調色、複雜音樂卡點旅行 Vlog、多軌視覺特效廣告片。

---

## 完整人機協作流程

```mermaid
flowchart LR
    A["1. 開案訪談<br/>new-reel-project"] --> B["2. 標準建案<br/>init_project.py"]
    B --> C["3. 盤點與提案<br/>ffprobe + Whisper"]
    C --> D["4. 紙上剪輯<br/>取捨.json + 審文字稿"]
    D --> E["5. 粗剪與驗剪點<br/>render + verify"]
    E --> F["6. 字幕與包裝<br/>subtitle + grid + animate + music"]
    F --> G["7. 抽幀自檢交片<br/>使用者審片發布"]
    G --> H["8. 發布後收尾<br/>archive_project.py"]
```

---

## 內建風格分線（`_profiles/`）

| 分線 | 適用情境 | 版型與節奏 | 預設包裝與特色 |
|---|---|---|---|
| **`cinema-9x16`** | 多分鏡多素材＋誇張特效旗艦短影 | 9:16 滿版、`04_edit/timeline.json` 多軌聲畫解耦（J/L-Cut・慢動作・卡拍） | 視覺場記（`shot_logger`）＋單格手繪分鏡（`00_storyboard/`＋免費 Animatic）＋ Remotion 動態字幕／Master 合成 ＋ Blender 免費物理 3D ＋ Higgsfield CLI（年費點數閘口）＋ SFX ＋ FCPXML 逃生門 |
| **`story-9x16`** | 質感限時動態（≤ 60s） | 9:16 滿版（`cover`）、1.0x 原速、溫和切長停頓或一鏡到底 | 上下 8:2 微陰影字幕（`Y=1470`）、直角微陰影圖片資訊卡（右上／左右對稱）、`voice_eq: mild`、無行銷黃字 CTA |
| **`lifestyle-9x16`** | 生活感口說 Reels（分享／心路／QA） | 9:16 滿版（`cover`）、1.0x 原速 | 下方安全區 8:2 微陰影字幕（`Y=1390` 避開 Reels 底部文案與右側按鈕）、圖片資訊卡 ＋ 9:16 毛玻璃特效字卡 ＋ 配樂閃避人聲 |
| **`talking-16x9`** | 知識／觀點口播系列（16:9 自拍） | 16:9 置中黑底（`letterbox`, `Y 520–1128`）、1.25x 緊湊切靜音 | 字幕 `Y=1160`、上方純黑區 `#band` HyperFrames 概念動畫 |
| **`svg-scene`** | 《SVG 動畫圖鑑》互動場景片段 | 9:16 運鏡錄製（1600×600 座標系）、30fps 靜音軌 | 虛擬時鐘逐幀錄製、支援按鈕表演觸發與 `cx/cy/zoom/ease` 運鏡、自動附 CC BY 4.0 標註 |

> **如何擴充自己的平台或客戶分線？**  
> 直接在 `_profiles/` 下新增一個資料夾（放入 `profile.md`、`brief.md`、`edit_config.json`，視需要附 `overlay_template.html`），`init_project.py` 會自動偵測並納入可用分線清單，完全不用改程式。

---

## 目錄架構

```text
lucis-studio/
├── CLAUDE.md                        # 工作台憲法、開案／點數／收尾閘口與 Release Note 紀律
├── CHANGELOG.md                     # 版本更新紀錄（Keep a Changelog）
├── docs/
│   ├── PRODUCT.md                   # 為誰做、要解決什麼、需求與驗收標準（僅本機，不入庫）
│   ├── plans/                       # 較大功能動工前的計畫：範圍、驗收、不做什麼、未決問題
│   ├── WORKLOG.md                   # 決策與教訓的日期紀錄（僅本機，不入庫）
│   ├── ARCHITECTURE.md              # 系統五層中控架構、雙入口流程、ADR 與漸進揭露設計
│   ├── SPEC.md                      # 所有宣告式規格 Schema（timeline.json 等）與安全契約
│   ├── CAPABILITIES.tsv             # 全 Studio 單行能力總表（O(1) 查詢入口）
│   ├── RADAR.md                     # 開源工具與新模型技術雷達帳本
│   └── vendor-skills/               # 外部套件按需知識庫（remotion / video-shotcraft / blender，啟動成本 0 bytes）
├── .claude/
│   ├── settings.json                # 禁止 AI 修改 00_raw/** 與 00_storyboard/**
│   └── skills/
│       ├── new-reel-project/        # 新專案初次訪談閘口（Intake Gate）
│       ├── repo-scout/              # 外部 GitHub 開源工具重疊／缺口體檢與四級吸收協議
│       ├── storyboard-to-spec/      # 單格紙本手繪分鏡解讀與免費 Animatic SOP
│       ├── multi-shot-editor/       # 多分鏡多素材視覺場記、多軌剪輯與 FCPXML SOP
│       ├── vfx-director/            # Remotion + Higgsfield 點數閘口與 Seam QA SOP
│       ├── talking-head-reel/       # 口播素材 → 成片完整 SOP
│       └── svg-scene-reel/          # SVG 動畫圖鑑場景錄製 SOP
├── _profiles/                       # 多風格分線設定（獨立上下文）
│   ├── cinema-9x16/                 # 多分鏡多素材＋手繪分鏡＋多引擎特效旗艦
│   ├── story-9x16/
│   ├── lifestyle-9x16/
│   ├── talking-16x9/
│   └── svg-scene/
├── scripts/
│   ├── init_project.py              # 依分線建立標準化新專案骨架
│   ├── archive_project.py           # 發布後乾跑預覽、成片備份至 Google Drive、trash 清理並封存至 _archive/
│   ├── check_context_budget.py      # 常駐啟動上下文預算自動守門員（防 O(N) 膨脹）
│   ├── engines/                     # 多分鏡與多引擎中控適配器
│   │   ├── shot_logger.py           # AI 視覺場記聯絡表與多機位音訊對齊
│   │   ├── storyboard_prep.py       # 單格紙本手繪轉正淨化與免費 Animatic
│   │   ├── beat_detect.py           # 配樂 BPM、拍點與重拍分析
│   │   ├── timeline_compiler.py     # 多軌時間軸 lint / Proxy 快剪 / 正式渲染 / FCPXML
│   │   ├── remotion_adapter.py      # Remotion 錨點、手繪比對、透明層與 Master 合成
│   │   ├── blender_adapter.py       # Blender Headless 3D（Metal GPU 鎖、快取與 MP4/ProRes 4444）
│   │   ├── higgsfield_adapter.py    # Higgsfield CLI 年費點數閘口與兩段式生成
│   │   └── seam_qa.py               # 特效與跨鏡 4 幀接縫自檢
│   ├── blender/                     # Blender 4.x/5.x 共用 3D 場景與棚拍工具庫（lucis_blender.py）
│   ├── remotion/                    # Remotion 4 動態字幕、3D 字卡與 Master 合成專案
│   ├── talkcut/talkcut.py           # 口播剪輯核心引擎（含 words.json / extract-frame / sfx）
│   ├── svgreel/svgreel.py           # SVG 場景虛擬時鐘逐幀錄製引擎
│   └── hyperframes/                 # HyperFrames 輕量透明疊加動畫樣板與固定版本 CLI
├── _library/                        # （gitignored）Whisper 模型、配樂、字型、SVG 快取
├── projects/                        # （gitignored）進行中專案
└── _archive/                        # （gitignored）已發布封存專案
```

---

## 工具指令速查

### 開案與收尾 Harness
```bash
# 列出所有可用風格分線
python3 -I scripts/init_project.py --list

# 建立新專案標準資料夾架構
python3 -I scripts/init_project.py story-9x16 "日常分享限動" --prompt "本片專有名詞"

# 發布後收尾：先乾跑預覽，確認清單後再加 --apply 備份成片（需 rclone 已設定 gdrive）、清理並封存至 _archive/
python3 -I scripts/archive_project.py projects/2026-12_日常分享限動 --keep v04_定稿.mp4
python3 -I scripts/archive_project.py projects/2026-12_日常分享限動 --keep v04_定稿.mp4 --apply
```

### 口播剪輯引擎 `scripts/talkcut/talkcut.py`
| 子指令 | 功能 |
|---|---|
| `transcribe <專案>` | 本機 `whisper-cli` + DTW 產生帶逐字時間的 JSON 逐字稿 |
| `islands <專案>` | 依每支檔案動態音量門檻切段（支援 `silence_cut.enabled: false` 一鏡到底），套用 `取捨.json` |
| `table <專案>` | 產出對齊影格格點的 `剪輯表.csv` |
| `render <專案> <vNN_描述>` | 前置低頻清理（`voice_eq: off / mild / cafe`）＋ `-16 LUFS` 響度統一 ＋ 版型合成（`letterbox / cover / contain`） |
| `verify <專案> <成片名>` | 接點三視窗重辨識，抓出切字／殘音並輸出 10ms 能量曲線與建議剪點 |
| `words <專案> <起> <迄>` | 查詢成片區間的逐字時間（對齊動畫／圖卡用） |
| `align <專案> <成片名>` | 將校對後的 `字幕稿.txt` 對回原始檔逐字時間，產出 `字幕.srt` 與 `逐句時間軸.md` |
| `subtitle <專案> <來源> <輸出>` | ImageMagick 繪製透明 `PNG32` 描邊＋微陰影字幕並燒錄（超出安全區寬度或每行字數上限 `max_chars_per_line` 自動中止） |
| `grid <專案> <成片名> [秒數]` | 抽幀繪製 100px 座標格線、字幕區導線與 macOS Apple Vision 人臉避讓框，方便 9:16 擺放資訊卡與字卡 |
| `face-safe <專案> <成片名>` | 多幀掃描人臉活動聯集，直接輸出不擋臉的安全擺卡座標區間 |
| `animate <專案> <來源> <輸出> [--subtitle]` | 依 `動畫表.json` 混排疊加透明 ProRes 4444 動畫、圖片資訊卡與 `mode: "cutaway"` 滿版切出畫面；`--subtitle` 以無字幕粗剪為來源，疊完直接燒字幕（字幕在最上層、中間檔不進 `05_exports/`） |
| `sfx <專案> <來源> <輸出>` | 依音效事件表將 `_library/sfx/` 音效精準混入成片（`-c:v copy` 不重編碼視訊） |
| `extract-frame <專案> <來源> <秒數>` | 抽取無損單幀 PNG（供 Higgsfield 首尾幀橋接） |
| `music <專案> <來源> <輸出>` | 自動循環／截斷配樂，支援說話側鏈閃避（ducking）與片尾淡出 |

### 共用操作面 `scripts/studio/surface.py`
```bash
# 開本機操作面：即時預覽、勾選句子留刪（附理由）、拖動畫時間、改字幕；改動寫回規格檔
python3 -I scripts/studio/surface.py serve <專案>
# AI 每次動手前先讀使用者的手動改動；讀完加 --ack
python3 -I scripts/studio/surface.py changes <專案>
```
使用者與 AI 看同一份作品：操作面上的每個動作都寫回 `04_edit/` 的規格檔並記入 `改動紀錄.jsonl`；AI 直接改規格檔時畫面自動更新。口播類與多軌時間軸類專案皆可用。

### 多分鏡・手繪分鏡・多引擎特效中控（`scripts/engines/`）
> 完整架構設計與 Schema 欄位契約詳見 **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** 與 **[docs/SPEC.md](docs/SPEC.md)**。

| 工具 | 核心子指令與功能 |
|---|---|
| `shot_logger.py` | `scan`（唯讀掃描 `00_raw/` 建時間碼聯絡表與 `media_catalog.json`）、`sync-multicam`（多機位音訊偏移對齊）、`summary` |
| `storyboard_prep.py` | `prep`（單格紙本手繪轉正＋去陰影線稿淨化＋`storyboard.md`）、`animatic`（免費動態分鏡草稿） |
| `beat_detect.py` | `analyze`（配樂 BPM、拍點、重拍與瞬態能量曲線 → `beats.json`） |
| `timeline_compiler.py` | `from-talkcut`、`lint`（文法與同景別跳切檢查）、`render [--proxy]`（多軌 J/L-Cut 編譯與秒剪預覽）、`qa-strip`、`export-fcpxml`（匯出 DaVinci / FCP） |
| `remotion_adapter.py` | `resolve-anchors`、`still`（手繪並排對比）、`layout-qa`（DOM 排版自動探針）、`render-overlay`（ProRes 4444 透明層）、`render-subtitles`（逐字動態字幕）、`render-master`（全片合成）、`studio`（Remotion Studio 即時預覽各層，改規格檔自動更新，不匯出） |
| `blender_adapter.py` | `status`、`init-scene`（3D 場景範本）、`still`（低解析預覽＋手繪並排對比＋曝光自檢）、`render`（全域 GPU 鎖＋SHA-256 快取＋MP4／ProRes 4444 透明層）、`select` |
| `higgsfield_adapter.py` | `status`、`models`、`soul-list`、`soul-create`（虛擬人 Soul ID 訓練：照片數／解析度／Apple Vision 單一人臉檢查＋防重複＋`--approved` 才扣點＋自動登記）、`soul-test`（每模型 3 張試生圖＋訓練照對照聯絡表）、`estimate`（零扣點官方估價）、`run --approved`（指紋快取＋抽卡上限＋兩段式 Keyframe→Video＋記帳）、`select` |
| `seam_qa.py` | `check`（四幀接縫圖＋數值曝光檢測）、`exposure`（過曝／發灰／對比量測）、`freeze-check`（異常卡幀／黑洞偵測）、`audit-sfx`（SFX 來源與成片能量稽核） |

---

## 本機環境需求（macOS）

- **Python 3.10+**
- **FFmpeg / FFprobe**：`brew install ffmpeg`
- **whisper.cpp**：`brew install whisper-cpp`，並下載 `ggml-large-v3-turbo.bin` 至 `_library/whisper-models/`
- **ImageMagick 7**：`brew install imagemagick`
- **Node.js ≥ 22**：使用 Remotion / HyperFrames 動畫時於對應目錄執行 `npm install`
- **Blender 4.2+ / 5.x（選用）**：使用 `blender_adapter.py` 免費 3D 物理光影算圖時安裝至 `/Applications/Blender.app`（自動啟用 Apple Silicon Metal GPU）
- **GitHub CLI (`gh`)** 與 headless browser（僅使用 `svgreel.py` 時需要）
- **macOS `trash`**（內建 `/usr/bin/trash`，所有清理皆移至垃圾桶而非不可逆 `rm`）

---

## 隱私與版本紀錄

- `.gitignore` 預設完整排除 `projects/`、`_archive/`、`_library/` 與所有影音圖片檔案，確保倉庫永遠只管理工作台工具、規範與樣板。
- 所有版本演進詳見 [CHANGELOG.md](CHANGELOG.md) 與 [GitHub Releases](https://github.com/circuitus-lucis/lucis-studio/releases)。
