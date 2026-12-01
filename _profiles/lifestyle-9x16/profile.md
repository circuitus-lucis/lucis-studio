# Profile：lifestyle-9x16（生活感口說短影 Reels）

適用：9:16 一鏡到底的生活感口說 Reels，包含經驗分享、心路歷程、QA 互動問答。保留自然口說節奏，去贅詞贅語，搭配配樂、圖片資訊卡與較豐富的特效字卡。

## 定位與節奏
- 平台：IG Reels（9:16 滿版 1080×1920）。
- 語氣與節奏：自然、真誠、有生活感（**不刻意做行銷 CTA 強調，文字與註解維持低調自然，不主動用亮黃字催互動**）；**1.0x 原速**，預設僅修掉較長停頓（`min_silence_sec: 0.85`）與贅詞贅語；若想完全手動控刀，將 `silence_cut.enabled` 改為 `false`。
- 音訊：預設 `audio.voice_eq: "mild"`（先濾 85Hz 以下低頻再算 -16 LUFS）；咖啡廳或室內近桌悶音改為 `"cafe"`。

## 畫面、安全區與字幕
- 主畫面（9:16）：滿版填滿（`layout.mode: "cover"`），不留黑邊。
- IG Reels 安全區：`X 60–900`、`Y 250–1500`（右側 `X > 900` 有按讚／留言／分享按鈕，底部 `Y > 1520` 有帳號與文案列）。
- 字幕：視覺上落在螢幕上下約 **8 : 2** 偏下方且穩避開 Reels 底部文案（`box_left: 180`、`box_right: 900`、`top_y: 1390`，中心約 `Y 1455`）；STHeiti Medium 50px、白字＋黑描邊＋柔和微陰影（`shadow: true`），每行最多 13 字。

## 包裝：圖片資訊卡 ＋ 特效字卡 ＋ 配樂
1. **圖片資訊卡**：使用者切小／改形狀的圖片放 `02_graphics/`，先跑 `talkcut grid <專案> <成片名>` 找不遮臉、不壓字幕的位置，寫進 `04_edit/動畫表.json` 直接由 `talkcut animate` 疊上。
2. **特效字卡（HyperFrames）**：QA 題目卡、關鍵字重點卡、心路歷程章節卡等，從本資料夾的 `overlay_template.html` 起手。因為背景是實拍畫面，字卡預設帶有半透明深色底框與柔和陰影以確保可讀性；位置同樣先看 `talkcut grid` 避開臉部。
3. **配樂**：音檔放 `_library/music/`（跨專案共用）或專案 `03_audio/`，填進 `edit_config.json` 的 `music.file`，最後一步用 `talkcut music` 混音（自動對齊片長、說話時側鏈壓低音量 ducking、片尾淡出）。

## 開案檔案
從 `_profiles/lifestyle-9x16/` 複製：
- `brief.md` → 專案根目錄
- `edit_config.json` → `04_edit/edit_config.json`
