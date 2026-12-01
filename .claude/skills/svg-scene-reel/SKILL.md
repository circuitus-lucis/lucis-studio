---
name: svg-scene-reel
description: 把《SVG 動畫圖鑑》的動畫插畫場景錄成 Reels 直式片段，例如插畫空景、地點動畫片頭、表演高潮（開橋、煙火）。使用者描述想要的插畫動畫或地點動畫，或指定 SC 編號時使用。
---

# SVG 場景 → Reels 片段

工具：`python3 -I scripts/svgreel/svgreel.py <子指令>`（下文簡稱 `svgreel`）。
場景座標固定為 1600×600（x 向右、y 向下），輸出 1080×1920。zoom 1 時鏡頭涵蓋場景全高、可見寬度約 337 單位。

## 流程

1. **選場景**：在 `_library/svg-scenes/index.tsv` 用 grep 找地點、畫風、表演（欄位：id、title、region、style、tags、file、shows、summary）。檔案不存在就先跑 `svgreel index`。找不到合適的場景時，停下來向使用者說明，不要硬套。
2. **檢視**：執行 `svgreel inspect SC-xx`；需要表演就加 `--act '[{"at":0,"click":"<按鈕id>"}]'`，表演較長就調 `--times`。用 Read 看它印出的兩張圖：
   - `overview.png`：座標格線總覽，紅線是 x，每 100 一條；藍線是 y，每 100 一條；
   - `actions.png`：動作時間軸，3 欄排列，每格對應的秒數印在終端機。
   這一步的完成條件：鏡頭每個關鍵格的 `cx`，都能對應到格線上的一個具體物件或表演時間點。
3. **寫規格**：存到該專案的 `04_edit/shot_<描述>.json`。這份規格就是剪輯依據，成片由它重建。
4. **乾跑**：`svgreel render <規格> --dry-run`。確認印出的每個時間點的可見範圍都框住要拍的東西，而且沒有越界警告。
5. **渲染**：`svgreel render <規格>`。用 Read 看印出的縮圖總覽，逐格對照原本的意圖。不符合才修改規格，並換新的版本號重新渲染。
6. **交付**：回報規格重點與縮圖檢查結果，附上工具印出的「上架標註」。圖像採 CC BY 4.0 授權，貼文必須標註來源。

## 規格

```json
{
  "scene": "SC-72",
  "out": "projects/<專案>/05_exports/vNN_描述.mp4",
  "duration": 14, "fps": 30, "warmup": 3,
  "actions": [{"at": -3, "set": "timeRange", "value": 750}, {"at": 0, "click": "btnBridge"}],
  "camera": [
    {"t": 0, "cx": 1180},
    {"t": 5.5, "cx": 500, "ease": "inout"},
    {"t": 12, "cx": 1130, "ease": "linear", "zoom": 1.4, "cy": 380}
  ]
}
```

- **`camera`**：關鍵格。
  - `cx`、`cy` 是畫面中心的場景座標，`cy` 預設 300。
  - `zoom` 要 ≥ 1。zoom 為 z 時，可見寬約 337/z、高約 600/z。
  - `ease` 寫在「抵達的那一格」，可用 `inout`（預設）、`linear`、`in`、`out`。
  - 鏡頭超出場景邊界時會自動夾回，並印出警告。
- **`actions`**：
  - `at` 以錄製起點為 0 秒，負值表示在暖機期間觸發。
  - `click` 填按鈕 id；`set` 填控制項 id，並加上 `value`。
  - id 一律從 inspect 的輸出照抄，每個場景都不一樣。
- **跟拍移動物**：從 `actions.png` 取兩格估算速度（Δx ÷ Δt），用 `linear` 段讓 `cx` 跟著移動。
- **平移速度**：zoom 1 下每秒超過約 250 單位會顯得急；長距離換場改用 `inout`。

## 已知事項

- 錄製用逐幀虛擬時間，畫面不受電腦效能影響。場景內建的配樂不會錄進去（影片只有靜音軌），配樂另外處理。
- 時間拉桿 `timeRange` 在 SC-72 是 0～1000 對應一天（750 ≈ 18:00），換算出自場景程式碼。其他場景的換算方式要從 inspect 印出的 min/max 和畫面確認。
- `btnAuto` 顯示 pressed=true 時，表示自動播放開著，片中的時段會繼續流動。
- 只使用純插畫版，表演按鈕在畫面上隱藏，但仍然可以觸發。`fetch` 會先做安全掃描，掃描沒過的場景不使用。
