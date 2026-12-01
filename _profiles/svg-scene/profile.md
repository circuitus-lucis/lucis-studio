# Profile：svg-scene（SVG 動畫圖鑑場景片段）

適用：把《SVG 動畫圖鑑》的互動插畫場景錄成 9:16 直式 Reels 片段（空景、地點片頭、開橋／煙火等表演高潮）。

## 定位與工具
- 工具：`python3 -I scripts/svgreel/svgreel.py <子指令>`
- 流程與鏡頭規格細節見 `.claude/skills/svg-scene-reel/SKILL.md`。
- 剪法唯一依據：`04_edit/shot_<描述>.json`（`scene`、`out`、`duration`、`actions`、`camera`）。
- 輸出：1080×1920、30fps、靜音軌（配樂另行處理）。
- 上架授權：圖像採 CC BY 4.0，貼文必須標註 `svgreel render` 印出的「上架標註」。
