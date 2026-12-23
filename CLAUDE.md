# Lucis Studio

AI Agent 原生的宣告式本地影音剪輯工作台（IG Reels、Stories、Shorts 與 SVG 動態場景）。分工：AI 從素材一路做到成片，使用者負責審內容與審片。

## 新專案開案閘口（Intake Gate，必走）
- **只要是全新專案（`projects/` 尚未有該專案資料夾），禁止直接建資料夾或開剪**：必須先依 `.claude/skills/new-reel-project/SKILL.md` 對使用者做一輪簡潔的「初次訪談」，確認 **(1) 專案類型分線、(2) 專案資料夾名、(3) 目標長度與剪輯節奏、(4) 包裝需求與專有名詞**。
- 使用者確認後，一律執行 `python3 -I scripts/init_project.py <profile> <主題> ...` 建立標準化的初始資料夾架構，再引導使用者放素材。

## 發布後收尾閘口（Post-Publish Archive Gate）
- 使用者確認某專案「已發出／確定發布」，先乾跑：`python3 -I scripts/archive_project.py <專案> --keep <最終成片>`，列出保留項、清理項與可釋放空間。
- 已出片的專案只需保留剪輯經驗（`04_edit/`、`brief.md`、動畫原始碼）與最終成片，其餘影音檔一律列入清理；`00_raw/` 仍由使用者自己刪。
- 使用者點頭後加 `--apply` 以 `trash` 清理、回填發布日期、移入 `_archive/` 並 commit；`00_raw/` 與 `00_storyboard/` 永不自動刪除，只印大小與備份後可手動執行的 `trash` 指令。

## 付費生成點數閘口（Credit Gate，必走）
- 凡會消耗付費／訂閱點數的外部引擎（如 `@higgsfield/cli`，直扣使用者年費點數且不適用網頁版 Unlimited 優惠），**嚴禁未經確認直接呼叫生成**。
- 必走流程：先跑 `python3 -I scripts/engines/higgsfield_adapter.py estimate <專案>` 呈現官方點數估價單與帳號餘額，待使用者明確點頭同意後，才可加 `--approved` 執行；優先採 `Sketch → Keyframe → Video` 兩段式生成，單顆鏡頭預設 `max_retries: 2`，達上限強制停下來改 Prompt 或換模型。

## 工作台原則
- `projects/` 只放進行中的專案，資料夾命名 `YYYY-MM_主題`。
- **多風格分線（`_profiles/`）**：不同拍攝比例與視覺風格各自獨立，避免上下文互染。可用分線（`init_project.py --list` 查看）：
  - `cinema-9x16`：多分鏡多素材＋單格紙本手繪分鏡＋多引擎誇張特效旗艦（`timeline.json` 多軌 J/L-Cut、Remotion 動態字幕／Master 合成、Blender 免費 3D、Higgsfield 寫實 VFX、SFX、FCPXML 逃生門）。
  - `talking-16x9`：16:9 橫拍自拍口播、黑底置中、1.25x 緊湊節奏、上方黑區概念動畫。
  - `story-9x16`：9:16 一鏡到底質感限時動態（≤ 60s）、1.0x 原速自然口說、上下 8:2 字幕、圖片資訊卡疊加。
  - `lifestyle-9x16`：9:16 一鏡到底生活感口說 Reels（經驗分享／心路歷程／QA）、1.0x 原速、上下約 8:2 字幕、圖片資訊卡＋特效字卡＋配樂。
  - `svg-scene`：SVG 動畫圖鑑場景錄製（9:16 運鏡空景／表演片段）。
  - 進入專案工作時，只讀本檔（通用規範）＋該專案 `brief.md` 指定的 `_profiles/<profile>/profile.md`，不混用其他分線的版型與美學設定。
- **原始素材與原稿區唯讀保護（`00_raw/` 與 `00_storyboard/`）**：`init_project.py` 僅在建立全新專案時建好空資料夾方便使用者拖檔；**建立完成後 `00_raw/` 與 `00_storyboard/` 嚴格唯讀，嚴禁 AI 在其中新增、修改、搬移或刪除任何檔案**（`.claude/settings.json` 亦已鎖定規則）。
- 已發布的專案清理後整包移到 `_archive/`，資料夾名稱不變；清理的留刪原則見 talking-head-reel skill「發布後收尾」與 `archive_project.py`。
- 跨專案共用的素材（配樂、SFX 索引 `_library/sfx/index.tsv`、Soul IDs `_library/brand/soul_ids.json`、B-roll、字型、LUT、片頭片尾、品牌）放 `_library/`，專案內只引用、不複製。
- 可重複使用的處理流程寫成 `scripts/` 裡的腳本，不要每次重打一長串 ffmpeg。開案建架構用 `scripts/init_project.py`，發布後清理封存用 `scripts/archive_project.py`，口播剪輯用 `scripts/talkcut/talkcut.py`，多軌多分鏡／手繪分鏡／Remotion／Blender／Higgsfield 調度用 `scripts/engines/` 下的適配器，輕量 HTML 動畫用 `scripts/hyperframes/`，SVG 場景用 `scripts/svgreel/svgreel.py`。
- **產品與決策脈絡**：動功能前先讀 [docs/PRODUCT.md](docs/PRODUCT.md)；較大功能先寫 `docs/plans/`；決定與教訓記 [docs/WORKLOG.md](docs/WORKLOG.md)。兩檔僅本機，不可入庫。
- **架構與規格文件**：改引擎、加適配器或查 `timeline.json` 等欄位契約時，查 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 與 [docs/SPEC.md](docs/SPEC.md)。

## 剪輯流程
- **合作方式**：第一版與每次調整都在操作面交付（`python3 -I scripts/studio/surface.py serve <專案>`），一次只改一處並說明；動手前先跑 `surface.py changes <專案>` 讀使用者的手動改動，不可改回；定案才匯出。
- **一般口播案**：剪法唯一依據是 `04_edit/取捨.json`（搭配 `edit_config.json`、`字幕稿.txt`、`動畫表.json`）。
- **多分鏡／多素材／重特效案（`cinema-9x16`）**：剪法與特效調度的唯一總控依據是 `04_edit/timeline.json`（由 `shot_logger.py` 視覺場記 `media_catalog.json`、`storyboard_prep.py` 手繪解讀 `storyboard.md`、`beat_detect.py` 拍點 `beats.json` 與 `talkcut align` 逐字時間 `words.json` 支撐）；先跑 `timeline_compiler.py lint` 與 `--proxy` 秒剪驗節奏，必要時可隨時用 `export-fcpxml` 匯出進 DaVinci Resolve / FCP。
- **SVG 場景片段**：剪法依據為 `04_edit/shot_<描述>.json`（規格見 svg-scene-reel skill）。
- `04_edit/edit_config.json` 管版型、響度、變速、切靜音、轉錄、字幕樣式與配樂；改樣式先改這份。
- 先定內容、再做包裝：口播案審文字稿、手繪分鏡案審 `storyboard.md` 與免費 Animatic、多分鏡案審 `--proxy` 快剪；確認節奏與內容鎖定後，才進精裝字幕、Remotion／Blender 免費特效與 Higgsfield 付費生成。
- 大幅刪改（超過全片一成，或會動到已做好的動畫／資訊卡／付費 VFX）先列刀單（台詞、秒數、理由）給使用者確認再動手。
- 成片放 `05_exports/`，命名 `vNN_描述.mp4`，版本號遞增，ffmpeg 一律用 `-n`。只有要給使用者審的版本進 `05_exports/`；自我檢查用的中間版輸出到暫存目錄。
- 交給使用者審片前先自我檢查：
  - 畫面：抽幀拼成縮圖總覽並實際看圖，確認構圖、字幕、資訊卡／動畫（不遮臉、不超區）與黑邊；
  - 音訊剪點（口播類）：成片重新轉逐字稿（`talkcut verify`），逐一核對每個接點沒有切到字或殘音；
  - 跨鏡與特效接縫（多分鏡／特效類）：跑 `remotion_adapter.py layout-qa`、`timeline_compiler.py qa-strip` 與 `seam_qa.py check / freeze-check / audit-sfx` 確認切點、排版、曝光與音效。

## 平台共通規格
- 輸出容器與編碼：1080×1920（9:16）、30fps、H.264 + AAC。
- 響度：每支原始檔先各自調到 -16 LUFS（`talkcut` 自動處理）。
- 版型、字幕位置、安全區與字卡樣式因分線而異，以該專案對應的 `_profiles/<profile>/profile.md` 與 `04_edit/edit_config.json` 為準。
- IG Reels 長度上限：待確認；IG Story（限時動態）上限 60 秒。

## 成長與上下文預算紀律（O(1) 漸進揭露）
- **外部開源評估**：收到外部 GitHub Repo、Skill 或新模型連結時，一律依 `.claude/skills/repo-scout/SKILL.md` 先查 [docs/CAPABILITIES.tsv](docs/CAPABILITIES.tsv) 與 [docs/RADAR.md](docs/RADAR.md) 分析重疊與缺口，優先選輕量可抽換方案並留痕於 `docs/RADAR.md`。
- **嚴禁常駐上下文膨脹**：外部多包 Skill 嚴禁直接散落至頂層 `.agents/skills/` 或 `.claude/skills/`，一律收斂至 `docs/vendor-skills/<tool>/` 按需查閱；修改工作台規範或新增引擎後，必跑 `python3 -I scripts/check_context_budget.py` 確認常駐啟動預算 PASS。

## 版本更新與文件同步紀律
- 每次對工作台工具（`scripts/`）、分線規範（`_profiles/`）、技能（`.claude/skills/`）或本文件進行升級時，**必須同步核對並更新** [docs/SPEC.md](docs/SPEC.md)（Schema／Exit Code 契約）、[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)（架構／ADR）、[docs/CAPABILITIES.tsv](docs/CAPABILITIES.tsv)、[README.md](README.md) 與 [CHANGELOG.md](CHANGELOG.md)，並跑 `python3 -I scripts/check_context_budget.py` 確認預算 PASS。
- 累積到一個版本里程碑（或使用者要求發版／push 更新）時，以 Semantic Versioning（`vMAJOR.MINOR.PATCH`）打 tag 並用 `gh release create` 建立對應的 GitHub Release Notes（內容精簡對齊 `CHANGELOG.md`）。
