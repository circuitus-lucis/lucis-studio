# Lucis Studio 技術雷達與開源評估帳本（RADAR）

> 記錄所有評估過的外部開源專案、Skill、CLI 與模型。無論最終「採用、借鑑、暫緩或略過」，一律留痕以避免重複研究與盲目膨脹依賴。
> 評估流程與四級取用原則（`Lv.0 借鑑手法` / `Lv.1 知識 Skill` / `Lv.2 可抽換適配器` / `Lv.3 略過`）見 [.claude/skills/repo-scout/SKILL.md](../.claude/skills/repo-scout/SKILL.md)。

| 日期 | 來源／Repo | 領域與架構層 | 決策等級 | 上下文成本策略 | 結論與採用理由 |
|---|---|---|---|---|---|
| 2026-11-25 | `erwin50331/svg-scene-atlas` | 向量互動場景（L5 引擎） | `Lv.2 Adapter` | 獨立 Skill + `svgreel.py` | 以虛擬時鐘＋安全掃描封裝為 `svgreel.py`，獨立分線 `svg-scene` 隔離。 |
| 2026-12-02 | `remotion-dev/skills` + `remotion@4` | 程式化動態字幕／3D／Master 合成（L5 引擎＋知識） | `Lv.1 + Lv.2` | **按需載入**（移出頂層自動發現區，集中於 `docs/vendor-skills/remotion/`，僅 `vfx-director` 按需讀） | 彌補純 FFmpeg 難做誇張動態字幕與複雜鏡頭動勢的缺口；零邊際成本無限重算。 |
| 2026-12-02 | `@higgsfield/cli` (`higgsfield 1.2+`) | 生成式寫實 VFX／Soul ID／Cinema Studio（L5 引擎） | `Lv.2 Adapter` | 封裝於 `higgsfield_adapter.py` | 直吃既有年費訂閱點數（不另走付費 API），外層包 `estimate`、`--approved`、指紋快取、`max_retries` 與 `cost_log.jsonl`。 |
| 2026-12-02 | `@remotion/mcp`（舊託管 MCP） | Remotion 文件查詢 | `Lv.3 Skip` | 零 | 官方已棄用並轉向 Agent Skills＋Studio WebMCP，不引入過時伺服器。 |
