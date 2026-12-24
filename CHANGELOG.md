# Changelog

本檔案記錄 **Lucis Studio** 工作台工具、風格分線（`_profiles/`）與 AI Agent 操作規範（Skills / Harness）的所有版本更新。  
格式採 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版號遵循 [Semantic Versioning](https://semver.org/)。

---

## [Unreleased]

---

## [0.3.0] - 2026-12-24

**使用者與 AI 看同一份作品**：新增共用操作面與 Remotion Studio 即時預覽，不必每改一處就匯出整片；另加入雙語字幕、Blender 免費 3D、自動品管，以及發布後成片備份。

> 升級注意：`archive_project.py --apply` 現在會先把成片備份到 Google Drive，需先安裝 `rclone` 並設定名為 `gdrive` 的遠端；未設定時會中止，不會刪除任何檔案。

### Added
- **雙語字幕（`talkcut align`／`subtitle`＋操作面）**：`字幕稿.txt` 每則寫 `中文 // English`，`edit_config.json` 設 `subtitle.secondary`（英文字級、字型）即啟用。只用中文對齊逐字稿，英文排在中文下方、字級較小；每行字數上限只算中文，寬度中英文都檢查。操作面字幕清單可直接改英文，預覽同步顯示。
- **共用操作面（`scripts/studio/surface.py`，ADR-10）**：`serve <專案>` 開本機操作面（只綁 `127.0.0.1`），使用者與 AI 看同一份作品——即時預覽全片各層、句子清單（保留／刪除，附 AI 每一刀的理由，可勾選留刪）、時間軸（拖疊加層的出現時間與長度，可用數字微調）、字幕文字編輯、改動紀錄。使用者的操作寫回 `04_edit/` 規格檔（`取捨.json`／`動畫表.json`／`字幕稿.txt`／`timeline.json`）並記入 `04_edit/改動紀錄.jsonl`；刪句或恢復句子後自動重建剪輯表、平移後段疊加層並留紀錄；AI 直接改規格檔時畫面自動更新並記為外部改動。`changes <專案> [--ack]` 供 AI 動手前讀取使用者的改動。口播類與多軌時間軸類皆支援（後者無句子清單）。
- **合作方式寫入規範**：`CLAUDE.md` 與 `talking-head-reel` 技能新增「第一版在操作面交付、一次只改一處、動手前先讀使用者改動、定案才匯出」。
- **產品與過程文件**：新增 `docs/plans/`（功能動工前的計畫；首份為共用操作面 v1），以及僅留本機、不入庫的 `docs/PRODUCT.md`（為誰做、需求與驗收標準）與 `docs/WORKLOG.md`（決策與教訓的日期紀錄）；`ARCHITECTURE.md` 新增 ADR-10（共用操作面），`CLAUDE.md` 與 `README.md` 加入入口。
- **Remotion Studio 即時預覽（`remotion_adapter.py studio <專案>`）**：不匯出就能在瀏覽器逐層看全片（主畫面／透明疊加／字幕／音訊各自一列、可拖時間軸與開關圖層）。執行期間監看 `04_edit/` 規格檔與疊加層素材，一有變動就重組 props，Studio 畫面約 1–2 秒內自動更新。口播案沒有 `timeline.json` 時由 `剪輯表.csv`＋`動畫表.json` 即時推導；瀏覽器無法播放的 ProRes 4444 疊加層自動轉成帶 alpha 的 WebM 預覽檔。props、推導的時間軸與預覽檔一律放系統暫存目錄，不寫入專案（ADR-09）。
- **`KineticSubtitle` 的 `static` 樣式**：整句靜態字幕（`|` 換行、無逐字動畫），供 Studio 預覽口播案時對應 `talkcut` 燒錄的字幕稿文字與 `edit_config.json` 的字級／位置。
- **`talkcut.py animate --subtitle`**：以無字幕粗剪為來源，疊完動畫後直接燒 `字幕.srt`，字幕永遠在最上層（動畫的半透明遮罩不再壓暗字幕），中間檔放暫存目錄、不進 `05_exports/`（ADR-08）。
- **`talkcut.py subtitle` 每行字數檢查**：除了安全區寬度，也依 `edit_config.json` 的 `subtitle.max_chars_per_line` 檢查（全形 1、半形 0.5、空白不計），超限即中止並列出該行；`--subtitle` 模式在疊動畫前先檢查。
- **Higgsfield 虛擬人 Soul ID 訓練與驗證（`higgsfield_adapter.py soul-create` / `soul-test`）**：
  - `soul-create`：零扣點檢查照片數（CLI 限 5–20）、短邊 ≥ 960px、沿用 `talkcut.py` Apple Vision 偵測每張恰一張臉，並以別名與「照片集合＋模型」指紋擋下重複訓練；`--approved` 才訓練、`soul-id wait` 等候完成，以前後餘額差＋同期交易紀錄記帳至 `_library/brand/soul_cost_log.jsonl`，自動登記 `soul_ids.json` 並印出試生圖估價。
  - `soul-test`：以 `custom_reference_id` 對 Soul 2.0／Soul Cinematic 各試生 3 張（9:16／1.5k），輸出至 `_library/brand/soul_tests/` 並拼「訓練照 vs 生成圖」聯絡表。
- **Blender Headless 3D 免費算圖管線（`scripts/engines/blender_adapter.py` + `scripts/blender/lucis_blender.py` + `docs/vendor-skills/blender/GUIDE.md`）**：
  - 純 Python 標準庫封裝本機 Blender 4.x/5.x（Apple Silicon Metal GPU、AgX 色彩管理），提供 `status`、`init-scene`（內建 `studio_product` / `title_3d` / `camera_orbit` 範本）、`still`（低解析單幀＋手繪並排對比＋自動數值曝光檢測）、`render`（`fcntl` 全域 GPU 排他鎖＋SHA-256 指紋快取防重算＋透明 ProRes 4444 `.mov`／H.264 `.mp4` 雙輸出）與 `select`，無縫銜接 `timeline_compiler.py`、`remotion_adapter.py` 與 `archive_project.py`（新增 `frames/` 中繼清理）。
- **Remotion DOM 自動排版探針（`LayoutQAProbe` + `qa.mjs` + `remotion_adapter.py layout-qa`）**：在渲染前自動偵測 `[data-qa]` 元素的安全區越界（`OUT`）、容器裁切（`CLIP`）、子文字溢出（`SPILL`）與字卡／字幕互撞（`OVERLAP`），要求 `FAILS 0` 才放行全片合成。
- **全自動數值視覺與音訊品管（`scripts/engines/seam_qa.py` 升級，純標準庫遵守 ADR-01）**：
  - `exposure`（並整合進 `check`）：純 Python 標準庫＋`ffprobe`/`ffmpeg` 自動計算亮度分位數、高光過曝比例、暗部發灰與對比／彩度。
  - `freeze-check`：以 FFmpeg `freezedetect` 自動抓出超過門檻秒數的異常卡幀或轉場黑洞。
  - `audit-sfx`：核對每個 SFX cue 來源檔有效且在成片對應時間窗確實有音訊能量、無爆音。
- **macOS 原生人臉安全區偵測（`talkcut.py grid` / `face-safe`）**：以 Apple Vision（`VNDetectFaceRectanglesRequest`，零外部依賴與模型）自動標出人臉安全避讓框，並支援多幀抽樣計算人臉移動聯集與推薦擺卡區域。
- **按需鏡頭配方與動效判例庫（`docs/vendor-skills/video-shotcraft/`，啟動成本 0 bytes）**：收斂 Apache-2.0 124 張鏡頭配方分類索引與 MIT/Apache-2.0 動效實戰避坑準則，由 `vfx-director` 按需查閱；同步於 `_library/sfx/index.tsv` 補上 `source_url / license / author` 授權溯源欄位。
- **開源成長與吸收機制（Repo Scout Harness）**：
  - `.claude/skills/repo-scout/SKILL.md`：收到外部 GitHub 開源連結或新模型時的 5 步體檢協議（重疊／缺口分析、授權與安全審查、四級取用策略 `Lv.0`–`Lv.3`）。
  - `docs/CAPABILITIES.tsv`：全 Studio 單行能力總表，讓 AI 以 O(1) 成本掌握所有工具與適配器。
  - `docs/RADAR.md`：技術雷達與評估帳本，記錄所有評估過的外部專案與決策依據。
- **常駐啟動上下文預算守門員（`scripts/check_context_budget.py`）**：自動檢查 `CLAUDE.md` 行數／大小、頂層自動發現 Skill 數量與 frontmatter 總量，以及 `scripts/engines/` 索引覆蓋率，防止系統隨規模擴張造成啟動上下文過載。

### Fixed
- `LayoutQAProbe`：在 `<Player>` 內呼叫 `getInputProps()` 會丟錯，導致操作面預覽全黑；改為取不到時視為沒有輸入參數（算圖與 `layout-qa` 行為不變）。
- `timeline_compiler.py from-talkcut --out <專案外路徑>`：檔案已寫出卻在最後印訊息時因 `relative_to` 拋 `ValueError`，改為專案外路徑直接印絕對路徑。
- `higgsfield_adapter.py`：`timeline.json` 的 `soul_id` 原以 Soul 模型參數清單（`higgsfield model get`）中沒有的 `soul_id` 傳遞，改為 Soul 模型實際參數 `custom_reference_id`。

### Changed
- **發布後收尾：成片備份到 Google Drive、本機不留**：`archive_project.py --apply` 先以 `rclone` 上傳最終成片至 `gdrive:lucis-studio/成片/<專案>/` 並核對大小與 MD5，一致後才清理本機檔案；失敗或雲端已有同名不同內容的檔案時中止、本機不動。`rclone` 低階重試提高至 100 次，避免大檔收尾被限流時整支重傳。備份位置寫入 `brief.md`。新增 `--backup-only` 供已封存專案補做。本機只留剪輯經驗（`04_edit/`、`brief.md`、動畫原始碼）；原始素材與逐字稿不上傳，`00_raw/` 仍由使用者自己刪。
- `remotion_adapter.py`：`render-master` 組 props 的邏輯抽成 `build_master_props()` 與 `studio` 共用（正式合成行為不變，缺素材仍中止）；本機素材伺服器新增選用的 `/cache/*` 唯讀路徑。
- `talking-head-reel` 技能：字幕與動畫一律以無字幕粗剪為來源、字幕最後燒錄；新增句中短贅詞（0.3 秒內）下刀條件——前後都要有明顯安靜區，切完單獨重辨識，切不乾淨就保留。
- **外部多包 Skill 漸進揭露重構**：將 14 包重複展開的官方 Remotion Skills 自頂層自動發現區 `.agents/skills/` 收斂至按需參考區 `docs/vendor-skills/remotion/`（由 `vfx-director` 按需載入），常駐啟動 Skill 數立刻由 20 個降至 7 個、啟動成本降回 O(1)。
- 更新 `CLAUDE.md`、`docs/ARCHITECTURE.md` 與 `README.md`，納入三層漸進揭露預算規範。

---

## [0.2.0] - 2026-12-03

重大架構升級：**從口播剪輯工具進化為「多分鏡／多素材 AI 自動化剪輯 ＋ 多引擎誇張特效中控中心 ＋ 單格紙本手繪分鏡管線」**，完整向下相容 `v0.1.0` 所有分線與 `talkcut` 指令。

### Added
- **多分鏡／多素材 AI 自動化剪輯核心（`scripts/engines/`）**：
  - `shot_logger.py`：唯讀掃描 `00_raw/`（含無聲 B-roll、60fps 慢動作、HDR 素材），自動偵測場景切點、產出帶時間碼的聯絡表與增量快取的 `04_edit/media_catalog.json`，並支援多機位音訊互相關對齊（`sync-multicam`）。
  - `beat_detect.py`：純 Python 標準庫＋FFmpeg 分析配樂 BPM、規則拍點、重拍與瞬態重擊點，產出 `04_edit/beats.json`。
  - `timeline_compiler.py`：多軌聲畫解耦時間軸引擎（`04_edit/timeline.json`，`V1/V2/V3 + A1/A2/A3/A4`），支援 `from-talkcut` 一鍵升級、`lint` 剪輯文法靜態檢查（黑幀空洞、同景別跳切、HDR 未轉換提醒）、`render --proxy`（540×960 ultrafast 秒出節奏快剪）、J/L-Cut、B-Roll 慢動作、HDR→SDR、轉場、`qa-strip` 跨鏡連續性抽幀，以及 **`export-fcpxml` 專業 NLE 逃生門**（可無縫匯入 DaVinci Resolve / Final Cut Pro）。
- **單格紙本手繪分鏡管線（`scripts/engines/storyboard_prep.py` ＋ `.claude/skills/storyboard-to-spec/`）**：
  - 新增與 `00_raw/` 同級的唯讀原稿區 `00_storyboard/`（`.claude/settings.json` 與 `archive_project.py` 同步鎖定保護）。
  - 自動轉正、去陰影黃光，同時輸出「原色閱讀版 `pNN.png`」與「白底高對比線稿淨化版 `pNN_clean.png`」、總覽表與 `04_edit/storyboard.md` 解讀確認閘口，並支援免費動態分鏡草稿（`animatic`）。
- **多引擎誇張特效調度（Remotion ＋ Higgsfield CLI ＋ Seam QA）**：
  - `scripts/remotion/` ＋ `scripts/engines/remotion_adapter.py`：建立固定版本 Remotion 4 專案（內建 `KineticSubtitle` 逐字動態字幕、`CameraFxWrapper` 鏡頭震動／急推／Glitch、`OverlayCard` 3D 數據爆衝卡、`MasterComposition` 全片合成器），安裝官方 Remotion Agent Skills（`.agents/skills/remotion-*`），支援 `resolve-anchors`（依 `words.json` / `beats.json` 對位）、手繪並排 `still` 對比、透明 ProRes 4444 Overlay 與零複製 Range HTTP 串流 Master 合成。
  - `scripts/engines/higgsfield_adapter.py`：封裝本機 `@higgsfield/cli`（直吃現有年費訂閱點數），提供零扣點 `status` / `models` / `soul-list` / `estimate`（呼叫 `higgsfield generate cost`）、強制 `--approved` 點數安全閘口、SHA-256 參數指紋快取防重跑、`max_retries` 抽卡上限、`Sketch → Keyframe → Video` 兩段式生成、`upload_cache.json` 與 `cost_log.jsonl` 不可變記帳。
  - `scripts/engines/seam_qa.py`：為所有特效與切出鏡頭產出「入前／入點／出前／出後」四幀接縫自檢條。
- **旗艦分線與導演 Skills**：
  - 新增 `_profiles/cinema-9x16/`（多分鏡多素材＋手繪分鏡＋多引擎特效旗艦分線）。
  - 新增 `.claude/skills/storyboard-to-spec/`、`multi-shot-editor/`、`vfx-director/` 三套標準作業流程技能。
- **共用資產索引**：建立 `_library/sfx/index.tsv` 與 `_library/brand/soul_ids.json` 結構。
- **正式系統架構與規格文件（`docs/`）**：新增 `docs/ARCHITECTURE.md`（五層中控架構、雙入口流程、ADR 設計決策與新引擎接入指南）與 `docs/SPEC.md`（完整 Schema 契約與 Exit Code 安全閘口定義）。

### Changed
- `scripts/talkcut/talkcut.py`：`align` 同步輸出 `04_edit/words.json`；新增 `extract-frame`（無損抽單幀）與 `sfx`（不動視訊軌混入音效）；`animate` 擴充支援 `mode: "cutaway"`（滿版切出保留原人聲）。
- `scripts/init_project.py`：新增 `--storyboard` 旗標並依分線設定自動建立空的 `00_storyboard/`。
- `scripts/archive_project.py`：永久保護 `00_storyboard/` 與中選 Takes／規格檔，自動以 `trash` 清理未中選廢片 Takes、聯絡表／分鏡淨化圖／抽幀快取與 Remotion 中繼快取。
- `CLAUDE.md`、`.claude/settings.json`、`.claude/skills/new-reel-project/SKILL.md`、`.gitignore`：納入 `00_storyboard/` 唯讀保護、Higgsfield 點數預算閘口（Credit Gate）與多分鏡／接縫視覺品管紀律。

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
