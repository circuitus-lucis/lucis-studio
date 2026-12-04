# Lucis Studio 技術雷達與開源評估帳本（RADAR）

> 記錄所有評估過的外部開源專案、Skill、CLI 與模型。無論最終「採用、借鑑、暫緩或略過」，一律留痕以避免重複研究與盲目膨脹依賴。
> 評估流程與四級取用原則（`Lv.0 借鑑手法` / `Lv.1 知識 Skill` / `Lv.2 可抽換適配器` / `Lv.3 略過`）見 [.claude/skills/repo-scout/SKILL.md](../.claude/skills/repo-scout/SKILL.md)。

| 日期 | 來源／Repo | 領域與架構層 | 決策等級 | 上下文成本策略 | 結論與採用理由 |
|---|---|---|---|---|---|
| 2026-11-25 | `erwin50331/svg-scene-atlas` | 向量互動場景（L5 引擎） | `Lv.2 Adapter` | 獨立 Skill + `svgreel.py` | 以虛擬時鐘＋安全掃描封裝為 `svgreel.py`，獨立分線 `svg-scene` 隔離。 |
| 2026-12-02 | `remotion-dev/skills` + `remotion@4` | 程式化動態字幕／3D／Master 合成（L5 引擎＋知識） | `Lv.1 + Lv.2` | **按需載入**（移出頂層自動發現區，集中於 `docs/vendor-skills/remotion/`，僅 `vfx-director` 按需讀） | 彌補純 FFmpeg 難做誇張動態字幕與複雜鏡頭動勢的缺口；零邊際成本無限重算。 |
| 2026-12-02 | `@higgsfield/cli` (`higgsfield 1.2+`) | 生成式寫實 VFX／Soul ID／Cinema Studio（L5 引擎） | `Lv.2 Adapter` | 封裝於 `higgsfield_adapter.py` | 直吃既有年費訂閱點數（不另走付費 API），外層包 `estimate`、`--approved`、指紋快取、`max_retries` 與 `cost_log.jsonl`。 |
| 2026-12-02 | `@remotion/mcp`（舊託管 MCP） | Remotion 文件查詢 | `Lv.3 Skip` | 零 | 官方已棄用並轉向 Agent Skills＋Studio WebMCP，不引入過時伺服器。 |
| 2026-12-03 | `Vincentwei1021/video-shotcraft` | Remotion 鏡頭配方庫／動效判例（L5 知識） | `Lv.1（已落地）` | **按需載入**（僅收斂索引至 `docs/vendor-skills/video-shotcraft/`，啟動成本 0 bytes） | 已收斂 124 張鏡頭配方分類索引與判例準則（Apache-2.0）；使用者不採用剪映匯出，繼續沿用既有 `export-fcpxml`（DaVinci / FCP）。 |
| 2026-12-03 | `mylxsw/cinematic-video-skill` | 紀錄片動效／DOM 排版探針／節奏規則（L4 QA） | `Lv.0（已落地）` | 零 | 已將 DOM 自動排版探針（`OUT/CLIP/SPILL/OVERLAP`）落地為 `LayoutQAProbe.tsx`＋`qa.mjs`＋`remotion_adapter.py layout-qa`，並收納閱讀停留節奏準則。 |
| 2026-12-03 | `vibegameengine/video-motion-craft` | 動效判例法（Case Law）＋避坑清單（L4 QA） | `Lv.0（已落地）` | 零 | 已萃取動效避坑條文至 `docs/vendor-skills/video-shotcraft/MOTION_CRAFT_RULES.md` 與 `vfx-director`。 |
| 2026-12-03 | `sub-level/marketing-videos` | 發表片方法論／參考片量測（L3 規格） | `Lv.0（已落地）` | 零 | 已收納「參考片逐幀量測」與「Variants as Props」原則至 `MOTION_CRAFT_RULES.md` 與 `vfx-director`；不接其付費 Higgsfield MCP。 |
| 2026-12-03 | `Leonxlnx/escapement` | 數值曝光 QA＋GPU 渲染鎖＋音效授權溯源（L4/L5） | `Lv.0（已落地）` | 零 | 已落地 `seam_qa.py exposure`、`_library/sfx/index.tsv` 授權溯源，以及全域 GPU 渲染鎖設計（導入 `blender_adapter.py`）。 |
| 2026-12-03 | `kiselas/every-frame-is-code` | HTML/Canvas 去廉價 AI 動效感準則（L5 知識） | `Lv.0（已落地）` | 零 | 已萃取去廉價動效感反模式至 `MOTION_CRAFT_RULES.md`。 |
| 2026-12-03 | `sarpstar/cinecode` | 先審前兩場製片閘口（L3 流程） | `Lv.0（已落地）` | 零 | 已吸收「先審前 1–2 場再全算」閘口概念；不引入純程式從零拍故事片引擎。 |
| 2026-12-03 | `berlinify/motion-lab` | 三管線實驗室（Remotion＋Motion Canvas＋Satori） | `Lv.3 Skip` | 零 | **無 LICENSE（商用法律風險）**、高度重疊、依賴過重且含聯網 HDRI，明確排除。 |
| 2026-12-03 | `Vincentwei1021/video-talkcraft` | 口播動效／字級對齊／人臉安全區（L2＋L4＋L5） | `Lv.3 Skip` | 零（**嚴禁複製任何程式碼或卡片**） | ⚠️ **PolyForm Noncommercial 1.0.0（禁止未授權商用）**，明確排除。其暴露之通用缺口改以 Clean-Room 方式自行實作（macOS 原生 Apple Vision 人臉避讓框、`seam_qa.py freeze-check` 與 `audit-sfx`）。 |
| 2026-12-04 | `Blender 5.x Headless` (`bpy` + Metal GPU) | 物理光影 3D 棚拍／透明立體疊加／程式化 CG（L5 引擎） | `Lv.2 Adapter（已落地）` | 按需指南收斂於 `docs/vendor-skills/blender/`（啟動成本 0 bytes） | 免費開源（GPL 執行檔、產出素材歸創作者），以 `blender_adapter.py`＋`scripts/blender/lucis_blender.py` 封裝，含全域 GPU 排他鎖、SHA-256 指紋快取、手繪對比與 MP4／ProRes 4444 雙輸出。 |
