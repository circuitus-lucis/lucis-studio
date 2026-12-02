# 動效實戰判例法與去廉價感準則（Motion Craft Rules）

> 按需查閱知識庫（啟動上下文 `0 bytes`），整理自 Apache-2.0／MIT 開源動效實戰專案（詳見 [ATTRIBUTION.md](ATTRIBUTION.md)）。撰寫 Remotion 或 HyperFrames 動畫前，由 `vfx-director` 按需參考。

---

## 1. 杜絕「廉價 AI 動效感」六條硬規則

1. **禁止線性緩動（No Linear Easing）**：所有 `interpolate()` 必須配非線性曲線（`Easing.out(Easing.cubic)` 等），進場首選 `spring()`，且一律加 `extrapolateLeft: "clamp", extrapolateRight: "clamp"`。
2. **進場必動 2–3 個屬性**：禁止純 `opacity` 淡入；至少組合 `opacity + translateY + scale`（或微幅 `rotateY`）。
3. **群組元素必須錯峰（Stagger）且具物理加速感**：多張卡／多行列表嚴禁同時齊出；批量進場採加速節拍（如發牌隱喻），滿版後停留 `>= 0.5s` 再切鏡。
4. **拒絕預設螢幕保護程式美學**：避免無理由的深藍底＋霓虹漸層＋裝飾用亂飄粒子＋每鏡都用 crossfade 淡出淡入。
5. **消滅轉場 0.4s 黑洞與雙重文字互撞**：舊場不可先淡出成黑畫面再進新場；改用「不透明新場推走舊場（push/wipe/iris）」或精準硬切，避免重疊期兩組標題字卡疊在一起。
6. **禁止計數器卡在 `0.0`**：數字動畫一入鏡就要在動，避免靜止在 `0` 半秒看起來像 Bug。

## 2. 節奏與閱讀停留法則

- **寧慢勿快**：初版動效幾乎總是偏快；開場合焦動作弧 `>= 3s`，打字／點擊等互動模擬依真人可跟著看懂的速度走。
- **40–60% 揭露＋閱讀停留**：每場關鍵文字應在該場 **40–60% 處完全呈現**，後面保留完整閱讀停留（短影 `>= 1.0–1.5s`、解說／紀錄片 `3–5s`），品牌字標落定至少 hold 滿 `1s`。
- **全畫面節拍衝擊限額**：音樂卡點預設只驅動「主角元素層」；作用于整畫面／相機層的大衝擊（`shake` / `zoom_punch` / 閃幀）**全片 `<= 3` 處**，只釘 `beats.json` 的最強 `strong_beats`，避免整支片隨鼓點不停抖動。

## 3. 工程化工作法

- **量測參考片，不靠感覺**：若使用者給參考片，先用 `talkcut extract-frame` 或 FFmpeg 抽連續幀，實測字高、進場幀數與停留秒數再寫程式。
- **Variants as Props**：同一套 Remotion 場景盡量以 Props 控制尺寸／色板／強調色，方便未來從單一程式碼輸出不同版本。
- **先審前兩場／單幀比對，再算全片**：複雜專案先出前 1–2 場 `still` 與 `layout-qa`，方向與質感過關再跑整片渲染。
- **FFmpeg 避坑**：注意 `-c copy` 在非關鍵幀切點或格式不一致時可能導致靜音／丟視訊軌；交片前一律經過 `remotion_adapter.py layout-qa` + `seam_qa.py check` + `freeze-check` + `audit-sfx`。
