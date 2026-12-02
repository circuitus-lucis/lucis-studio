# video-shotcraft 按需鏡頭配方索引（124 Cards · Apache-2.0）

> **上游來源**：[`Vincentwei1021/video-shotcraft`](https://github.com/Vincentwei1021/video-shotcraft)（Apache-2.0 授權）  
> **線上動態畫廊（選鏡必逛）**：https://vincentwei1021.github.io/video-shotcraft/  
> **設計原則**：依 Lucis Studio O(1) 漸進揭露規範，本處僅存精簡分類索引（常駐啟動上下文 `0 bytes`），由 `vfx-director` 在需要設計特定 Remotion 鏡頭時**按需查表**；需要某張卡的完整參數與實作細節時，再依路徑按需讀取上游單卡：  
> `https://raw.githubusercontent.com/Vincentwei1021/video-shotcraft/main/references/shots/<分類>/<卡名>.md`

---

## 10 大分類 124 張鏡頭配方總表

| 分類 | 數量 | 適用場景 | 鏡頭配方卡清單 |
|---|---:|---|---|
| **`opening`** | 11 | 片頭 Hook、品牌開場、標題破題 | `brand-ink-open`, `crane-rise-reveal`, `dataviz-landscape-open`, `fracture`, `icon-field-colorize`, `letterspace-materialize`, `magician-card-flourish`, `orbit-ring-title-open`, `spotlight-hero-card`, `stroke-segment-build`, `text-as-mask` |
| **`typography`** | 22 | 誇張動態標題、逐字節奏字卡、數據亮點、打字機 | `blur-slide`, `brace-expand`, `countdown-arc-scatter`, `document-typewriter-reveal`, `flying-words`, `glitch-cycle`, `gradient-word-sweep`, `lead-word-zoom-assemble`, `marker-underline-title`, `outline-word-fill`, `paper-title-card`, `pill-chip-slot-cycle-handled`, `pill-slot-cycle`, `text-column-converge`, `title-demote-to-label`, `type-assembly-moves`, `type-entrance-moves`, `type-rhythm-sync`, `typewriter-moves`, `vertical-word-roll-blur-cycle`, `word-relay-filmstrip`, `word-relay-geometry` |
| **`ui-entrance`** | 21 | 產品卡片進場、列表堆疊、3D 輪播、SVG 描邊、系統整合圖 | `avatar-bracket-carousel`, `bezier-source-converge-merge`, `card-stack`, `carousel-3d`, `cloner-depth-echo`, `deck-deal-flyin`, `doc-park-left-pill-deal`, `draw-svg-trace`, `element-body-moves`, `integration-hub-map`, `list-reveal`, `list-stack-press`, `neon-frame-forerun`, `neon-frame-orbit-drop`, `page-waterfall-wall`, `product-card-progressive-assemble`, `radial-wave`, `research-card-stack-scroll`, `row-embed`, `value-stagger-gradient`, `wall-reveal-moves` |
| **`interaction`** | 11 | 介面操作模擬、輸入篩選、主題切換、語音波紋 | `autolayout-gap-dial`, `canvas-materialize-moves`, `chip-grid-single-select-blackout`, `collab-cursor-moves`, `glass-pill-dictation-typing`, `hashtag-to-pill-materialize`, `picker-carousel-feature-cycle`, `segmented-thumb-hero`, `theme-switch-moves`, `type-and-filter`, `voice-waveform-live` |
| **`data`** | 5 | 數據圖表、前後對比滑桿、儀表板讀數、時間軸巡遊 | `before-after-slider-scrub`, `chart-live-moves`, `gauge-readout-moves`, `scroll-brake-moves`, `timeline-travel` |
| **`camera`** | 10 | 3D 空間運鏡、急推衝擊（Crash Zoom）、俯視滑移、視差景深 | `basic-3d-scene`, `crash-zoom-punch`, `cursor-flyover`, `depth-layer-moves`, `graze-face-tour`, `overhead-camera-moves`, `space-camera-moves`, `steep-tilt-glide`, `tension-camera-moves`, `terminal-3d` |
| **`effects`** | 15 | 光掃高光、HUD 掃描框、衝擊砸入、版畫質感、光暈飛線 | `assemble-then-type-flyin`, `aurora-bloom-bg-flip`, `brand-frame-snap`, `fui-hud-moves`, `glow-flyline-moves`, `icon-performance-moves`, `impact-feedback`, `light-play-moves`, `radial-ripple-phone-chips`, `riso-print-hits`, `scan-bracket-sweep`, `scanline-annotate-focus`, `scanline-assemble-flyin`, `slam-entrance-moves`, `spotlight-sweep-moves` |
| **`transition`** | 15 | 無黑洞硬推轉場、翻卡、圓形遮罩匹配剪輯、頁翻、撕裂條紋 | `bottom-push-stack-wipe`, `card-flip-reveal`, `card-flock-tumble`, `circle-match-iris`, `gradient-transition`, `line-carry-transition`, `mosaic-reframe`, `page-turn-transitions`, `print-texture-transitions`, `shot-transitions`, `tear-streak-transitions`, `transition-hidden-cut`, `transition-travel`, `white-flash-logo-simplify-cut`, `wipe-transitions` |
| **`rhythm`** | 8 | 音樂卡拍切鏡、四分格並行、速度曲線凍結、預告片文法 | `beat-cut-moves`, `beat-step-list-theme-cycle`, `panel-grid-moves`, `quad-split-parallel-scenes`, `rhythm-interrupt-moves`, `sakuga-timing-shift`, `speed-ramp-freeze`, `trailer-grammar-moves` |
| **`outro`** | 6 | 片尾品牌鎖定、顆粒溶解、跑馬燈收尾、UI 收合變形 | `grain-dissolve`, `logo-shrink-wordmark-lockup`, `neon-triple-marquee`, `outro-group-photo-launch`, `ui-strip-away-outro`, `ui-to-brand-morph` |

## 搭配閱讀

- 動效判例法與避坑準則：[MOTION_CRAFT_RULES.md](MOTION_CRAFT_RULES.md)
- 上游授權與署名：[ATTRIBUTION.md](ATTRIBUTION.md)
