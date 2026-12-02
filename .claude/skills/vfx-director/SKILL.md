---
name: vfx-director
description: Lucis Studio 多引擎誇張特效中控調度技能：引擎路由決策樹（Image / HyperFrames / Remotion / Higgsfield CLI / svgreel）、Higgsfield 年費點數審批閘口、Sketch → Keyframe → Video 兩段式低成本生成、SFX 音效對拍與 Seam QA 四幀接縫品管。
---

# 多引擎誇張特效調度（VFX Director）

核心工具：
- Remotion 特效與 Master 合成：`python3 -I scripts/engines/remotion_adapter.py`（需要查官方 Remotion 寫法時，按需閱讀 [docs/vendor-skills/remotion/SKILL.md](../../../docs/vendor-skills/remotion/SKILL.md) 路由表）
- Higgsfield CLI（吃現有年費點數）：`python3 -I scripts/engines/higgsfield_adapter.py`
- 特效接縫四幀自檢：`python3 -I scripts/engines/seam_qa.py`
- SFX 混音與抽幀：`python3 -I scripts/talkcut/talkcut.py sfx` / `extract-frame`

## 1. 引擎路由決策樹（禁止殺雞用牛刀或亂燒點數）

| 需求類型 | 首選引擎 | 成本 | 適用說明 |
|---|---|---:|---|
| 靜態截圖、直角微陰影資訊卡 | `image`（`talkcut animate` / `timeline V3`） | 免費 | 速度最快，保留原圖清晰度 |
| 16:9 舊系列簡單概念字卡 | `hyperframes` | 免費 | 輕量 HTML 無狀態 `render(t)` |
| 誇張逐字動態字幕、3D／數據爆衝字卡、鏡頭震動、急推、Glitch、轉場、全片合成 | **`remotion`** | 免費 | 100% 精準可控、無限重算、可吃 `words.json` 與 `beats.json` |
| 寫實／超現實魔幻 VFX、人物變身、電影運鏡（Cinema Studio）、角色一致性鏡頭（Soul ID）、AI B-roll | **`higgsfield`** | **扣年費點數** | 必須先過點數預算閘口，優先走兩段式 Keyframe → Video |
| 台灣／地點扁平向量插畫空景 | `svgreel` | 免費 | 附 CC BY 4.0 標註 |
| 轉場撞擊聲、Whoosh、Riser、Pop | **`sfx`**（`_library/sfx/index.tsv`） | 免費 | 誇張特效必配，強化視覺體感 |

## 2. Remotion 程式化特效工作流（零點數主力）
1. **寫元件前**：按需查閱 [docs/vendor-skills/remotion/SKILL.md](../../../docs/vendor-skills/remotion/SKILL.md) 對應子參考；所有動畫必須是 `useCurrentFrame()` 驅動的無狀態純函數，並嚴守 1080×1920 30fps 與安全區規範。
2. **先對齊錨點**：若 `timeline.json` 使用 `anchor_word` 或 `anchor_beat`，先跑：
   ```bash
   python3 -I scripts/engines/remotion_adapter.py resolve-anchors <專案>
   ```
3. **單幀比對再全算**：先跑 `still` 輸出單幀（若有綁定 `sketch_ref` 會自動產出「手繪 vs Remotion」左右對比圖），看圖確認構圖無誤再跑 `render-overlay`（透明 ProRes 4444 `.mov`）或 `render-master`（全片合成）。
4. **誇張動態字幕**：先確認 `04_edit/words.json` 已由 `talkcut align` 產生，再透過 `render-subtitles` 輸出透明字幕軌，或於 `timeline.json` 開啟 `kinetic_subtitles.enabled: true` 由 Master 一次合成。

## 3. Higgsfield 生成式 VFX 工作流（強制點數安全閘口）
> **鐵律**：`@higgsfield/cli` 吃使用者真實年費點數（且不適用網頁版 Unlimited 優惠）。**嚴禁在未獲得使用者明確點頭前加上 `--approved`！**

1. **查狀態與模型**（零扣點）：
   ```bash
   python3 -I scripts/engines/higgsfield_adapter.py status
   python3 -I scripts/engines/higgsfield_adapter.py models --video --query <關鍵字>
   ```
2. **先走估價閘口（零扣點）**：在 `04_edit/timeline.json` 的 `generators` 填好規格（建議搭配 `sketch_ref` 手繪淨化圖或 `start_frame_from` 實拍抽幀），執行：
   ```bash
   python3 -I scripts/engines/higgsfield_adapter.py estimate <專案>
   ```
   把表格（每顆模型、參考圖、預估點數、目前餘額）呈現給使用者確認。
3. **兩段式省點數生成（Sketch → Keyframe → Video）**：
   - 複雜或誇張特效鏡頭，**先跑 `--stage keyframe`** 生成低點數靜態關鍵幀，給使用者看「手繪 vs Keyframe」左右對比圖確認風格與構圖，呼叫 `select <專案> <gen_id> <take> --stage keyframe`。
   - 確認後再跑 `--stage video --approved`，adapter 會自動帶入已中選的 Keyframe（或實拍首尾幀）進影片模型，並記錄於 `04_edit/cost_log.jsonl`。
   - 單顆鏡頭預設 `max_retries: 2`；連續 2 次沒中必須停下來檢視 Contact Sheet 調整 Prompt 或換模型，禁止自動連抽。

## 4. 音效同步與接縫品管（Seam QA）
- 每一顆 `cutaway`、轉場或誇張特效進場點，至少搭配 1 組 `_library/sfx/index.tsv` 音效（如進場前 `-0.4s` 放 Riser、切點 `0.0s` 放 Whoosh/Boom）。
- 合成完畢後，**交給使用者審片前必跑四幀接縫自檢並實際看圖**：
  ```bash
  python3 -I scripts/engines/seam_qa.py check <專案> <成片名>
  ```
  確認無色偏突變、透明邊緣黑框、人臉瞬間跳動或字幕遮擋。
