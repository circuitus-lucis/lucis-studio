---
name: repo-scout
description: 當使用者提供外部 GitHub 開源連結、新 AI 模型、Skill 或多媒體工具時觸發：分析與現有 Lucis Studio 架構的重疊與缺口、審查安全與相依成本、提出四級取用策略並確保常駐啟動上下文維持 O(1) 不膨脹。
---

# 開源工具評估與吸收協議（Repo Scout）

目標：讓 Lucis Studio 能持續吸收最前沿的多媒體開源工具與模型，同時**嚴守 O(1) 啟動上下文預算、零相依污染、引擎可隨時抽換**。

## 強制 5 步體檢流程

### 1. 先查能力總表與歷史雷達（禁止盲掃全庫）
- 只讀兩份輕量索引，不要把整個 `scripts/` 原始碼塞進上下文：
  1. [docs/CAPABILITIES.tsv](../../../docs/CAPABILITIES.tsv)（全 Studio 現有能力單行清單）
  2. [docs/RADAR.md](../../../docs/RADAR.md)（確認過去是否已評估過同類工具）
- 需要確認細節介面時，才按需查 [docs/ARCHITECTURE.md](../../../docs/ARCHITECTURE.md) 與 [docs/SPEC.md](../../../docs/SPEC.md)。

### 2. 檢視目標 Repo 體質與授權
- 透過公開文件／GitHub 檢視：核心能力、輸入輸出格式、授權條款（商用風險）、最後維護時間、硬體／依賴重量（會不會拉進數 GB 模型或破壞 `python3 -I` 隔離）、以及有無外傳本地隱私素材的風險。

### 3. 輸出結構化《重疊與缺口報告》
向使用者呈現精簡明確的對照表：
1. **架構落點**：屬於 5 層中的哪一層（`L2 感知`／`L3 規格`／`L4 閘口`／`L5 執行引擎`／新多媒體 `_profiles/` 分線）？
2. **重疊項目**：哪些功能我們現有引擎已經做到（不應重複引入）？
3. **實質補足**：它解決了哪個目前做不到、或做得不夠好的痛點？
4. **相依與成本評估**：免費本機 vs 訂閱點數 vs 按量付費；對 Mac Apple Silicon 環境的負擔。

### 4. 給出四級取用建議（優先選最輕量、可替換方案）

| 等級 | 策略 | 適用情境與落地規範 |
|---|---|---|
| **Lv.0** | **只借鑑手法（Borrow Pattern）** | 不裝套件，只萃取最精華的演算法、FFmpeg 濾鏡或 Prompt 結構寫進既有腳本／Skill（最推薦，零維護債）。 |
| **Lv.1** | **按需知識庫（Vendor Knowledge）** | 外部開源 Skill／文件套件**嚴禁直接展開塞進頂層自動發現區（`.agents/skills/` 或 `.claude/skills/`）**；一律收斂存於 `docs/vendor-skills/<tool>/`，僅由對應的領域總管 Skill 在需要時按需讀取。 |
| **Lv.2** | **可抽換適配器（Wrap as Adapter）** | 獨立安裝工具，外層包一支純標準庫 `scripts/engines/<tool>_adapter.py`（實作 `estimate / run / preview / select`＋參數指紋快取；付費工具必加 `--approved` 與 `cost_log.jsonl`）。未來大廠模型取代時直接整顆換掉，上層 `timeline.json` 不動。 |
| **Lv.3** | **暫緩／不納入（Skip）** | 與現有功能高度重疊、維護停滯、授權受限或相依過重。 |

### 5. 結案留痕與上下文預算檢查
- 無論最終採用或略過，均在 [docs/RADAR.md](../../../docs/RADAR.md) 追加一筆紀錄。
- 若有新增引擎或分線，同步登記至 [docs/CAPABILITIES.tsv](../../../docs/CAPABILITIES.tsv)，並在結束前執行守門腳本確保常駐啟動上下文未超標：
  ```bash
  python3 -I scripts/check_context_budget.py
  ```
