# Lucis Studio

**AI Agent 原生的宣告式本地影音剪輯工作台**（Agent-Native, Local-First, Declarative Video Production Harness）。

由 [巡曦創意顧問工作室（circuitus-lucis）](https://github.com/circuitus-lucis) 建置維護。
核心分工：**AI 負責從素材盤點、紙上剪輯、粗剪驗剪點、字幕、圖片資訊卡、動畫與配樂一路做到成片；人類只負責確認方向與審片。**

---

## 核心理念

1. **規格即時間軸（Spec-as-Timeline）**：所有剪法、版型、字幕、動畫與運鏡都以純文字規格驅動（`取捨.json`、`edit_config.json`、`字幕稿.txt`、`動畫表.json`、`shot_*.json`），AI 看得懂、改得動，成片完全可重建。
2. **多風格分線隔離（`_profiles/`）**：不同拍攝比例、平台安全區、節奏與美學規範獨立存放在 `_profiles/<profile>/`，開案鎖定分線，避免不同系列上下文互染。
3. **先定內容、再做包裝**：盤點 → 提案 → 紙上剪輯（審文字稿）→ 粗剪與剪點能量曲線驗證（`verify`）→ 鎖定剪輯 → 字幕／資訊卡／動畫／配樂。
4. **Local-First 與首尾閘口（Lifecycle Gates）**：全程本機執行（Whisper + FFmpeg + ImageMagick + HyperFrames），原始素材 `00_raw/` 嚴格唯讀、個人素材與封存檔完全由 `.gitignore` 隔離，不上傳任何私人影音。

---

## 目錄架構

```text
lucis-studio/
├── CLAUDE.md                        # 工作台共通憲法與開案／收尾閘口規則
├── .claude/
│   ├── settings.json                # 禁止 AI 修改 projects/**/00_raw/**
│   └── skills/
│       ├── new-reel-project/        # 新專案初次訪談閘口（Intake Gate）
│       ├── talking-head-reel/       # 口播素材 → 成片完整 SOP
│       └── svg-scene-reel/          # SVG 動畫圖鑑場景錄製 SOP
├── _profiles/                       # 多風格分線設定（各自獨立上下文）
│   ├── story-9x16/                  # 9:16 質感限時動態（≤ 60s、8:2 字幕、圖片資訊卡）
│   ├── lifestyle-9x16/              # 9:16 生活感口說 Reels（分享／QA、字卡＋配樂）
│   ├── talking-16x9/                # 16:9 橫拍口播黑底系列（1.25x、上方概念動畫）
│   └── svg-scene/                   # SVG 互動插畫場景錄製（9:16 運鏡）
├── scripts/
│   ├── init_project.py              # 標準開案建置資料夾架構
│   ├── archive_project.py           # 發布後清理冗餘重剪檔並封存至 _archive/
│   ├── talkcut/talkcut.py           # 口播剪輯核心引擎（轉錄／切段／響度與清低頻 EQ／驗剪點／字幕／圖卡動畫／配樂／座標格線）
│   ├── svgreel/svgreel.py           # SVG 場景虛擬時鐘逐幀錄製工具
│   └── hyperframes/                 # HyperFrames 透明疊加動畫樣板與固定版本 CLI
├── _library/                        # （不進 git）跨專案共用 Whisper 模型、配樂、字型、SVG 快取
├── projects/                        # （不進 git）進行中專案
└── _archive/                        # （不進 git）已發布封存專案
```

---

## 核心工具鏈

### 1. 開案與收尾 Harness
```bash
# 查看所有可用風格分線
python3 -I scripts/init_project.py --list

# 建立新專案標準資料夾架構
python3 -I scripts/init_project.py story-9x16 "日常分享限動" --prompt "本片專有名詞"

# 專案確認發布後：先乾跑預覽清理清單，確認後加 --apply 以 trash 清理並封存至 _archive/
python3 -I scripts/archive_project.py projects/2026-12_日常分享限動 --keep v04_定稿.mp4
python3 -I scripts/archive_project.py projects/2026-12_日常分享限動 --keep v04_定稿.mp4 --apply
```

### 2. 口播剪輯引擎 `talkcut.py`
| 子指令 | 功能 |
|---|---|
| `transcribe` | 使用本機 `whisper-cli` + DTW 產生帶逐字時間的 JSON 逐字稿 |
| `islands` | 依每支檔案動態門檻切出說話片段（支援 `silence_cut.enabled: false` 保留一鏡到底），套用 `取捨.json` |
| `table` | 產出影格對齊的 `剪輯表.csv` |
| `render` | 前置人聲低頻清理（`voice_eq: mild / cafe`）＋ EBU R128 `-16 LUFS` 響度統一 ＋ `letterbox / cover / contain` 版型輸出 |
| `verify` | 每個接點以三個錯開視窗重辨識，抓切字／殘音並附上 10ms 能量曲線與建議剪點 |
| `align` / `subtitle` | 字幕稿對齊原始檔逐字時間，以 ImageMagick 繪製透明 `PNG32` 描邊＋微陰影字卡燒錄 |
| `grid` | 抽幀繪製 100px 座標格線與字幕區導線，方便 9:16 圖片資訊卡避開人臉精準擺位 |
| `animate` | 依 `動畫表.json` 混排疊加透明 ProRes 4444 動畫（HyperFrames）與圖片資訊卡（PNG/JPG/WebP） |
| `music` | 自動循環／截斷配樂，支援說話側鏈壓低音量（ducking）與片尾淡出 |

---

## 本機環境需求（macOS）

- **Python 3.10+**
- **FFmpeg / FFprobe**（`brew install ffmpeg`）
- **whisper.cpp**（`whisper-cli`）與 `ggml-large-v3-turbo.bin` 放至 `_library/whisper-models/`
- **ImageMagick 7**（`brew install imagemagick`）
- **Node.js ≥ 22**（使用 HyperFrames 時於 `scripts/hyperframes/` 執行 `npm install`）
- **GitHub CLI (`gh`)** 與 headless browser（僅使用 `svgreel.py` 時需要）
- **macOS `trash`**（內建 `/usr/bin/trash`，用於安全清理）

---

## 授權與隱私說明

- 本倉庫僅包含工作台工具、設定範本與 AI Agent 操作規範（Skills / Harness）。
- 所有個人原始素材、圖片、逐字稿、中繼剪輯片段與成片皆透過 `.gitignore` 排除，不會提交至版本庫。
