# Lucis Studio 系統架構與設計決策（ARCHITECTURE）

> 適用版本：**`v0.2.x (Unreleased)`**  
> 配套檔案：進行中的功能計畫見 [plans/](plans/)；產品需求（`PRODUCT.md`）與決策過程（`WORKLOG.md`）為僅留本機的文件，不在公開倉庫；所有 JSON / TSV / Markdown 欄位契約詳見 [SPEC.md](SPEC.md)；AI 執行憲法與安全閘口見 [CLAUDE.md](../CLAUDE.md)。

---

## 1. 系統定位：從口播剪輯工具到多引擎中控中心

Lucis Studio 是一套 **AI Agent 原生的宣告式本地影音剪輯與特效中控工作台（Agent-Native, Local-First, Multi-Engine Control Hub）**。

`v0.1.0` 解決的是「單軌口播短影音自動剪輯（去贅詞、響度統一、驗剪點、字幕、輕量字卡）」；`v0.2.0` 在**完全向下相容既有 4 條輕量分線**的前提下，向上抽出一層**中控調度架構（Control Plane）**，一次補齊三塊核心能力：
1. **多分鏡／多素材 AI 自動化剪輯**：讓 AI 看懂無聲 B-roll、60fps 慢動作、HDR 與多機位素材，以多軌聲畫解耦時間軸（J/L-Cut、B-roll、轉場、卡拍）組裝成片。
2. **單格紙本手繪分鏡管線**：把紙上拍照轉成 AI 可讀原色稿、引擎可用的高對比線稿控制圖，以及零點數免費動態草稿（Animatic）。
3. **多引擎誇張特效調度**：以統一規格與安全閘口整合 **Remotion**（免費無限重算的動態字幕／2.5D 字卡／轉場／全片合成）、**Blender Headless**（免費本機 Metal GPU 物理光影 3D 棚拍與透明立體疊加）與 **Higgsfield CLI**（吃年費點數的寫實 VFX／Soul ID／Cinema Studio），並保留 **FCPXML 逃生門** 無縫銜接專業 NLE。

---

## 2. 五層中控架構全景

```mermaid
flowchart TB
    subgraph L1["Layer 1: 唯讀原始輸入層（使用者拖檔，AI 嚴格唯讀）"]
        I1["00_raw/<br/>實拍口播・無聲 B-roll・多機位・60fps"]
        I2["00_storyboard/<br/>單格大張紙本手繪分鏡拍照"]
        I3["03_audio/ & _library/<br/>配樂・SFX 索引・Soul IDs・Whisper 模型"]
    end

    subgraph L2["Layer 2: 感知與場記層（把非結構化媒體轉為結構化事實）"]
        P1["shot_logger.py<br/>ffprobe・場景切點・時間碼聯絡表・多機位對齊<br/>→ media_catalog.json"]
        P2["storyboard_prep.py<br/>轉正・Divide-Blur 去陰影淨化線稿・免費 Animatic<br/>→ storyboard_panels/ + storyboard.md"]
        P3["beat_detect.py + talkcut align<br/>拍點與能量曲線 → beats.json<br/>逐字對齊時間 → words.json"]
    end

    subgraph L3["Layer 3: 宣告式規格核心（04_edit/ — Single Source of Truth）"]
        S1["輕量口播線：取捨.json + 字幕稿.txt + 動畫表.json"]
        S2["旗艦多軌線：timeline.json (v2.0)<br/>V1/V2/V3 + A1/A2/A3/A4 + generators"]
    end

    subgraph L4["Layer 4: Harness 閘口與路由（CLAUDE.md + .claude/skills/）"]
        G1["Intake Gate（new-reel-project + init_project.py）"]
        G2["Storyboard & Paper-Edit Gate（storyboard.md / 文字稿 / Proxy）"]
        G3["Grammar & Cost Gate（timeline_compiler lint / higgsfield estimate + --approved）"]
        G4["Visual & Audio QA Gate（talkcut verify / face-safe / layout-qa / seam_qa）"]
    end

    subgraph L5["Layer 5: 多引擎編譯、渲染與封存（scripts/engines/ & scripts/）"]
        E1["timeline_compiler.py<br/>FFmpeg Proxy 秒剪・多軌正式渲染・FCPXML 匯出"]
        E2["remotion_adapter.py + scripts/remotion/<br/>錨點解析・手繪對比 Still・DOM 排版探針・ProRes 4444・Master 合成"]
        E2B["blender_adapter.py + scripts/blender/<br/>Headless 3D・Metal GPU 鎖・手繪對比 Still・MP4 / ProRes 4444 透明層"]
        E3["higgsfield_adapter.py<br/>@higgsfield/cli・上傳快取・兩段式生成・cost_log.jsonl"]
        E4["talkcut.py / svgreel.py / hyperframes / archive_project.py"]
    end

    L1 --> L2 --> L3 --> L4 --> L5
```

---

## 3. 兩條端到端工作流（雙入口模式）

### 模式 A：Audio-First（口播配多分鏡與誇張特效）
1. **建案**：`init_project.py cinema-9x16 <主題>` 建立 `00_raw/` 與 `00_storyboard/`。
2. **語音＋視覺雙盤點**：`talkcut transcribe` 轉逐字稿、`shot_logger.py scan` 為所有無聲 B-roll 與多機位建立聯絡表與 `media_catalog.json`、`beat_detect.py analyze` 算出 `beats.json`。
3. **口播定案與升級**：確認主口播文字稿並產出 `04_edit/words.json`，必要時用 `timeline_compiler.py from-talkcut` 一鍵升級為 `04_edit/timeline.json`。
4. **多軌組裝與秒剪審節奏**：編寫 `V2_broll`（L-Cut／慢動作）、`A1`（J-Cut）、`A2_ambience`、`A3_sfx` 與 `generators` → `lint` → `render --proxy` 秒出 540×960 確認節奏。
5. **特效生成與精裝合片**：免費動態字幕／轉場走 `remotion_adapter.py`（先 `still`＋`layout-qa` 再渲染）；免費物理 3D／透明立體道具走 `blender_adapter.py`（先 `still` 看曝光再全算）；付費寫實特效走 `higgsfield_adapter.py`（`estimate` → 使用者確認 → `keyframe` → `video`）→ `render-master` 或 FFmpeg 正式合成 → `qa-strip`＋`seam_qa`（接縫／曝光／卡幀／SFX）品管交片。

### 模式 B：Visual-First（無口播／單格手繪分鏡驅動）
1. **手繪前處理**：單格拍照放入 `00_storyboard/` → `storyboard_prep.py prep` 轉正淨化並產出 `storyboard.md` 骨架。
2. **解讀確認與免費 Animatic**：AI 逐格看原色圖填寫 `storyboard.md`（標明待確認疑問）→ 使用者確認 → `storyboard_prep.py animatic` 產出 `v00_animatic.mp4`（配樂或靜音）先確認節奏。
3. **素材配對與生成**：實拍補齊的格子放 `00_raw/` 進 `media_catalog.json`；需動態排版／字幕的格子派 `remotion`（帶 `sketch_ref` 左右對比＋`layout-qa`）；需物理 3D 棚拍／立體道具的格子派 `blender`（帶 `sketch_ref` 左右對比）；需寫實魔幻 VFX 的格子派 `higgsfield`（以 `pNN_clean.png` 跑 `Sketch → Keyframe → Video`）。
4. **合成與 NLE 逃生門**：整合進 `timeline.json` 正式出片，若需達芬奇精細調色直接 `export-fcpxml` 交接。

---

## 4. 關鍵架構決策紀錄（ADR）

### ADR-01：所有核心腳本採 `python3 -I` ＋ 純標準庫（無第三方 Python 套件）
- **背景**：系統環境 Python 隨 Homebrew 升級（如 Python 3.14），若依賴全域 pip 套件極易壞掉或與不同 Agent shell 環境衝突。
- **決策**：`scripts/` 與 `scripts/engines/` 下所有 Python 腳本均以標準庫＋系統二進位檔（`ffmpeg`、`ffprobe`、`magick`、`whisper-cli`、`higgsfield`、`blender`、`trash` 與 macOS 原生 `swift` Apple Vision）實作，並明確以 `python3 -I`（隔離模式）呼叫。
- **影響**：跨機器與跨 Agent（Claude Code / Antigravity / Codex）零環境配置成本；缺點是較重的數值演算法（如 `beat_detect.py`、`sync-multicam` 與 `seam_qa.py` 曝光／音訊統計）須自行以 `array`/`math` 實作精簡版。

### ADR-02：Higgsfield 採 `@higgsfield/cli`（吃現有年費點數），不串獨立付費 API
- **背景**：Higgsfield 獨立 API 採另外儲值的美金計費，與網頁版年費訂閱點數不相通；但官方 CLI（`higgsfield 1.2+`）透過 `higgsfield auth login` 直接使用現有年費訂閱點數，並原生提供 `account status`、`generate cost`、`upload create` 與 `--json`。
- **決策**：由 `higgsfield_adapter.py` 封裝 CLI，並強制加上三重硬閘口（無 `--approved` 退碼 `2`、SHA-256 指紋快取防重複扣點、`max_retries` 達上限退碼 `3`）以及不可變記帳檔 `04_edit/cost_log.jsonl`，避免網頁版 Unlimited 優惠不適用 CLI 時意外耗乾年費點數。

### ADR-03：Remotion 採官方 Agent Skills ＋ 內建本機 Range HTTP 伺服器
- **背景**：Remotion 官方已棄用舊版託管 `@remotion/mcp`，改以 Agent Skills（`remotion-dev/skills`）＋ Studio WebMCP 提供代理能力；同時 Remotion 渲染 `<OffthreadVideo>` 需要可隨機定位的 HTTP 來源。
- **決策**：
  1. 將外部開源知識庫收斂於 `docs/vendor-skills/`（包含 `remotion/`、`video-shotcraft/` 與 `blender/`，由 `vfx-director` 按需讀取），**嚴禁展開至頂層自動發現區**，避免日常對話啟動上下文膨脹。
  2. `remotion_adapter.py render-master` 在執行期間於 `127.0.0.1:0` 啟動一次性唯讀執行緒 HTTP 伺服器（完整支援 `Accept-Ranges` / `206 Partial Content`），直接對應專案目錄與 `_library/`，**零複製串流原始 4K 影片，嚴格維持 `00_raw/` 唯讀且不佔雙倍硬碟空間**。

### ADR-04：單格紙本手繪分鏡採「原色版＋Divide-Blur 淨化版」雙軌輸出
- **背景**：手機拍紙本一定有檯燈黃光、手機陰影與彩色標記。AI 讀意圖需要看到紅藍螢光筆備註；但下游 Sketch-to-Keyframe 引擎若吃進紙張陰影會污染生圖品質。
- **決策**：`storyboard_prep.py` 同時產出 `pNN.png`（原色閱讀版）與 `pNN_clean.png`（ImageMagick `Divide_Src` 除以高斯模糊背景圖去陰影＋高對比拉白底黑線），各司其職。

### ADR-05：雙合成後端（FFmpeg ＋ Remotion）與 FCPXML 專業 NLE 逃生門
- **背景**：純 FFmpeg 適合高速 Proxy 與線性多軌，但做複雜鏡頭震動、物理彈跳字幕與 3D 元件會陷入 `filter_complex` 維護地獄；而純自動化永遠無法 100% 取代達芬奇的手動電影調色。
- **決策**：統一規格檔 `timeline.json` 可分別編譯到三種目標：① `timeline_compiler.py render --proxy`（540×960 秒審節奏）、② `timeline_compiler.py render` 或 `remotion_adapter.py render-master`（最終 1080p 成片）、③ `timeline_compiler.py export-fcpxml`（FCPXML v1.10 匯入 DaVinci Resolve / Final Cut Pro 接手精修）。

### ADR-06：分線上下文隔離（`_profiles/`）與 `CLAUDE.md` 輕量化
- **背景**：把所有系列風格與完整 Schema 塞進單一提示詞會造成跨系列風格污染與 token 浪費。
- **決策**：`CLAUDE.md` 只保留跨分線憲法與強制閘口；分線細節留在 `_profiles/<profile>/profile.md`；深層架構與 Schema 契約放在 `docs/`，僅於修改工作台或撰寫複雜規格時按需查閱。

### ADR-07：Blender Headless 3D 採全域 GPU 排他鎖＋雙輸出契約（免費補齊物理 3D 缺口）
- **背景**：Remotion 擅長 2D/2.5D 動態排版，Higgsfield 擅長寫實生成但需扣年費點數且不可逐像素精準控制；兩者之間存在「免費、可控物理光影、真實 3D 產品棚拍與透明立體道具」缺口。
- **決策**：以純標準庫 `blender_adapter.py` 封裝本機 Blender Headless（Apple Silicon Metal GPU）並附共用工具庫 `scripts/blender/lucis_blender.py`（自動相容 Blender 4.x/5.x API 與 AgX 色彩管理）：
  1. 以 `fcntl.flock` 實作全域 GPU 鎖（`/tmp/lucis-blender-gpu.lock`），防止併發渲染撐爆 Apple Silicon 統一記憶體；
  2. 輸出採 `transparent: true` → ProRes 4444 透明 `.mov`、`transparent: false` → H.264 `.mp4`，與 `timeline_compiler`／`remotion_adapter` 無縫銜接。

### ADR-08：口播案字幕永遠最後燒錄（`talkcut animate --subtitle`）
- **背景**：2026-12 案先燒字幕再疊動畫，佐證截圖的半透明暗化遮罩把字幕一起壓暗；改成「無字幕粗剪 → 疊動畫 → 燒字幕」後，`talkcut` 的輸出又只能寫進 `05_exports/`，多出無人審片的中間檔，違反「只有要給使用者審的版本進 `05_exports/`」。
- **決策**：`talkcut animate <專案> <無字幕粗剪> <輸出> --subtitle` 一次完成：疊完動畫的中間檔放暫存目錄，接著燒 `字幕.srt`，只有含字幕的成片寫入 `05_exports/`；字幕字數與寬度檢查在疊動畫前先跑，不合格不花算圖時間。不帶 `--subtitle` 的 `animate` 與 `subtitle` 行為不變。

### ADR-09：審片先看即時預覽，規格檔單向驅動 Remotion Studio（`remotion_adapter.py studio`）
- **背景**：包裝階段每改一張卡的位置或時間，`talkcut animate` 就整片重新編碼，使用者只能看完整匯出檔來審；2026-11 的 EP01 因此匯出 32 版。Remotion Studio 能即時播放疊層，但實測它的視覺編輯是把改動寫回 TSX 原始碼，而本工作台的合成由 props 資料驅動（`.map()` 產生各層），時間軸上的片段無法直接拖曳存檔。
- **決策**：採**單向**流程——規格檔（`timeline.json`，或口播案的 `剪輯表.csv`＋`動畫表.json`）仍是唯一依據；`studio` 指令監看規格檔並重寫 `--props` 檔，靠 Studio 自身的 props 熱更新反映到畫面。調整由 AI 改規格檔、使用者在 Studio 看結果，定案後才匯出一次。預覽中繼檔全放系統暫存目錄，`00_raw/` 與專案資料夾不被寫入。
- **已知限制**：不支援在 Studio 內拖曳存回規格檔；圖片資訊卡的 `x`／`y`／`width` 定位尚未對應（預覽以滿版置中顯示並印出提醒）；預覽音量未做 `-16 LUFS` 校正；靜態字幕為近似樣式，字數與安全區仍以 `talkcut subtitle` 的檢查為準。

### ADR-10：共用操作面——使用者的手動調整也寫回規格檔（`scripts/studio/surface.py`）
- **背景**：ADR-09 只解決「AI 改、使用者看」。使用者 2026-12-11 釐清的需求是雙向的：他要能手動微調，AI 要讀得懂他改了什麼；且產品不限口播（本機文件 `PRODUCT.md` 的 R3、R4、P7）。評估過改用現成剪輯軟體，但那會讓作品同時存在於軟體專案檔與規格檔兩處。
- **決策**：
  1. **規格檔仍是唯一依據**。操作面是規格檔之上的一層：使用者的操作由後端寫進與 AI 相同的檔案，並全部記入 `04_edit/改動紀錄.jsonl`；AI 以 `surface.py changes` 讀取，不靠記憶或猜測。
  2. **核心不分專案類型**。前端只認「主畫面段落、疊加層、字幕」三種東西；後端依專案類型決定寫哪個檔（口播類寫 `動畫表.json`／`取捨.json`／`字幕稿.txt`，多軌時間軸類寫 `timeline.json`）。新類型只需補後端的對應，不必改前端的概念。
  3. **句子留刪寫進 `取捨.json`，不寫 `候選片段.tsv`**。`talkcut islands` 會由 `取捨.json` 重建 `候選片段.tsv`，把手動決定放在 `取捨.json` 才不會被重建洗掉，也維持「`取捨.json` 是口播剪法唯一依據」。
  4. **剪接改變時自動平移疊加層並留紀錄**；字幕只在預覽換算、不改寫 `words.json`，定案前重跑 `align`。
  5. **預覽元件沿用成片的合成**：前端以 `@remotion/player` 直接播放 `MasterComposition`，由 esbuild 於啟動時打包，不引入新的相依套件。
  6. **只綁本機**（`127.0.0.1`），並拒絕非本機來源的寫入請求。
- **已知限制**：使用者能動手的只有三種操作；企劃型專案所需的素材清單、製作任務、佔位與音訊軌尚未涵蓋（見 [plans/2026-12_edit-surface-v1.md](plans/2026-12_edit-surface-v1.md) 第 11 節）；外部改動只在操作面執行期間被記錄；多軌時間軸類沒有句子清單。

### ADR-11：雙語字幕寫在同一份字幕稿（`中文 // English`）
- **背景**：2026-12 行銷長辦公室介紹案要上中下英雙語字幕。原本 `talkcut` 字幕每行同一樣式，英文行會被中文的每行字數上限擋下，對齊時也會拿英文去比中文逐字稿；操作面也只能改中文。
- **決策**：英文和中文寫在 `字幕稿.txt` 同一行，用 `//` 分開，時間只由中文對齊決定，兩種語言的時間永遠一致；`edit_config.json` 的 `subtitle.secondary` 決定英文樣式，有設才啟用，並要求每則都有英文（兩邊不一致就中止，不靜默出半套字幕）。`字幕.srt` 每則最後一行是英文，可直接上傳平台。操作面沿用「改一行字幕」的操作，不新增操作種類。
- **已知限制**：英文固定一行，太長要拆成兩則字幕；Remotion 動態字幕（`pop`／`neon`）尚未支援雙語，預覽的英文字型為近似樣式。

---

## 5. 如何擴充新的外部引擎適配器

若未來需要接入新工具（例如 Runway、Veo、ElevenLabs SFX、本機 Apple Silicon 人物去背 `matting_adapter.py`），請遵守以下統一接入規範：

1. **獨立腳本位置**：置於 `scripts/engines/<engine>_adapter.py`，確保可用 `python3 -I` 獨立執行。
2. **四階段標準介面**：
   - `status` / `estimate`（零付費乾跑，呈現估價與相依檢查）
   - `run`（凡涉及付費或耗時生成，必須支援參數 SHA-256 快取；付費引擎必須強制 `--approved` 閘口與 `max_retries` 上限）
   - `preview`（產出縮圖總覽或與參考圖的並排對比圖）
   - `select`（在 `04_edit/timeline.json` 的 `generators.<id>.takes` 標記 `status: "selected"`）
3. **檔案落點與記帳**：
   - 產出統一放 `02_graphics/<gen_id>/`（中繼快取放 `previews/` 或 `renders/`，讓 `archive_project.py` 自動識別清理）。
   - 任何扣點或花費必追加一筆 JSONL 至 `04_edit/cost_log.jsonl`。
4. **同步更新文件**：依 [CLAUDE.md](../CLAUDE.md) 紀律更新 `docs/CAPABILITIES.tsv`、`docs/RADAR.md`、`docs/SPEC.md`、對應 Skill（如 `vfx-director`）與 `CHANGELOG.md`，並執行 `python3 -I scripts/check_context_budget.py`。

---

## 6. 上下文預算與漸進揭露（Progressive Disclosure）

隨著 Studio 橫向擴張到更多多媒體領域（影音、音訊、海報、互動網頁）與更多外部開源工具，必須確保「每次啟動新對話的預載上下文成本維持 **O(1) 常數級**」：

| 層級 | 載入時機 | 檔案範圍 | 硬性預算上限 |
|---|---|---|---|
| **Tier 0：常駐啟動層** | 每次對話自動預載 | `CLAUDE.md` ＋ 頂層自動發現 Skills 的 YAML frontmatter | `CLAUDE.md` ≤ 80 行 / 9 KB；頂層 Skill ≤ 12 個、frontmatter 總量 ≤ 4.5 KB |
| **Tier 1：任務路由層** | 命中任務時按需讀取 | 當前 1 條 `_profiles/<profile>/profile.md` ＋ 1–2 支 `.claude/skills/` ＋ `docs/CAPABILITIES.tsv`（每引擎僅 1 行） | 單支自建 `SKILL.md` ≤ 120 行 |
| **Tier 2：深度參考層** | 修改系統或寫複雜元件時按需讀取 | `docs/ARCHITECTURE.md`、`docs/SPEC.md`、`docs/RADAR.md`、`docs/vendor-skills/<tool>/`、腳本原始碼 | **啟動成本 0 bytes**（無限擴充不影響日常對話） |

- **自動化守門**：[check_context_budget.py](../scripts/check_context_budget.py) 會檢查上述全部硬上限，並強制確認 `scripts/engines/*.py` 每支引擎皆已登記於 [CAPABILITIES.tsv](CAPABILITIES.tsv)。
- **持續演化閉環**：收到外部 GitHub 開源連結或新模型時，由 [.claude/skills/repo-scout/SKILL.md](../.claude/skills/repo-scout/SKILL.md) 執行重疊／缺口體檢、四級取用決策（`Lv.0`–`Lv.3`）與 [RADAR.md](RADAR.md) 留痕。
