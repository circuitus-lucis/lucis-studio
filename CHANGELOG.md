# Changelog

本檔案記錄 **Lucis Studio** 工作台工具、風格分線（`_profiles/`）與 AI Agent 操作規範（Skills / Harness）的所有版本更新。  
格式採 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版號遵循 [Semantic Versioning](https://semver.org/)。

---

## [0.1.0] - 2026-12-02

首次公開發行 **Lucis Studio**（AI Agent 原生的宣告式本地影音剪輯工作台）。

### Added
- **多風格分線架構（`_profiles/`）**：抽離平台通用規範與單一系列視覺風格，內建 4 條獨立上下文分線：
  - `story-9x16`：9:16 質感限時動態（≤ 60s、1.0x 原速、上下 8:2 微陰影字幕、直角微陰影圖片資訊卡基準、無行銷黃字 CTA）。
  - `lifestyle-9x16`：9:16 生活感口說 Reels（分享／心路／QA、安全區 8:2 字幕、9:16 毛玻璃特效字卡樣板與配樂支援）。
  - `talking-16x9`：16:9 橫拍口播黑底系列（1.25x 緊湊切靜音、上方黑區 `#band` HyperFrames 概念動畫）。
  - `svg-scene`：《SVG 動畫圖鑑》9:16 運鏡錄製分線。
- **首尾生命週期 Harness**：
  - `scripts/init_project.py` ＋ `.claude/skills/new-reel-project/SKILL.md`：強制新專案初次訪談閘口（Intake Gate），依選定分線一鍵建置標準資料夾架構並預建空 `00_raw/`（建完後嚴格唯讀）。
  - `scripts/archive_project.py` ＋ 發布後收尾閘口：預設乾跑預覽，確認後以 macOS `trash` 清除 `01_clips/`、舊版成片、中繼卡片快取與空目錄，回填發布日期並移至 `_archive/`，嚴格不動 `00_raw/`。
- **口播剪輯引擎 `scripts/talkcut/talkcut.py`**：
  - 完整管線：`transcribe`、`islands`、`table`、`render`、`verify`（三視窗接點重辨識＋10ms 能量曲線建議剪點）、`words`、`align`、`subtitle`、`grid`、`animate`、`music`。
  - 支援 `layout.mode`（`letterbox` / `cover` / `contain`）、`silence_cut.enabled`（一鏡到底開關）、字幕柔和微陰影（`subtitle.shadow`）。
  - 支援 `audio.voice_eq`（`off` / `mild` 85Hz 高通 / `cafe` 咖啡廳清低頻＋提咬字），先濾低頻再算 `-16 LUFS`。
  - `animate` 同時支援滿版透明 `.mov` 動畫與任意定位圖片資訊卡（PNG/JPG/WebP，含縮放與淡入淡出）。
  - `grid` 抽幀繪製 100px 座標格線與字幕區導線；`music` 支援自動循環、側鏈閃避人聲（ducking）與片尾淡出。
- **SVG 場景錄製工具 `scripts/svgreel/svgreel.py`** 與 **HyperFrames 疊加動畫樣板 `scripts/hyperframes/`**。
- **公開倉庫隱私保護**：`.gitignore` 完整排除 `projects/`、`_archive/`、`_library/` 與所有影音圖片檔案。
