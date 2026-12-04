# Blender Headless 3D 場景撰寫指南（Apple Silicon · Blender 5.x）

> 按需參考手冊（啟動上下文 `0 bytes`），由 `vfx-director` 在專案啟用 `engine: "blender"` 時按需閱讀。

---

## 1. 引擎選型原則（何時用 EEVEE vs Cycles）

| 渲染引擎 | 預設採樣 | 單幀耗時（Apple Silicon Metal） | 適用場景 |
|---|---:|---:|---|
| **`BLENDER_EEVEE`**（預設） | `24–48` | 極快（~0.2–0.8s） | 3D 標題字卡、幾何動態圖形、HUD 透明疊加（V3）、高速鏡頭運鏡、快速迭代 |
| **`CYCLES`**（Metal GPU） | `32–96`（啟用 Denoise） | 中等（~1–4s） | 玻璃折射、真實金屬反射、產品棚拍寫實光影、電影感陰影與景深 |

> **硬規則**：
> 1. 一律透過 `python3 -I scripts/engines/blender_adapter.py` 觸發算圖，**嚴禁直接手動平行執行多個 `blender` 程序**（必須經過全域 GPU 鎖 `/tmp/lucis-blender-gpu.lock`）。
> 2. 調整構圖與燈光階段，先用 `still --scale 50 --samples 16` 秒出預覽並看曝光自檢，鎖定後才跑 `render` 全動畫 100% 輸出。

---

## 2. Blender 5.x 避坑速查（實機驗證）

- **EEVEE 引擎名稱**：Blender 5.0+ 已由 `BLENDER_EEVEE_NEXT` 改回 **`BLENDER_EEVEE`**（使用 `lucis_blender.setup_scene()` 會自動相容 4.2 與 5.x）。
- **Compositor API**：Blender 5.x 移除 `scene.node_tree`，改用 **`scene.compositing_node_group`**。
- **色彩管理**：預設採 **`AgX`** + `AgX - Medium High Contrast`，高光會自然滾降而不死白；若要精準品牌純色疊加，可於透明模式改用 `Standard`。
- **9:16 構圖安全區**：主體建議落在畫面垂直 `Y = 20%–72%`（對應 1080×1920 的 `Y = 380–1380`），避開 IG Reels 下方字幕（`Y >= 1380`）與右側互動按鈕。
- **金屬／鏡面不變黑**：純金屬（`metallic > 0.8`）需要可反射的燈光或環境，務必保留 `add_three_point_lights()` 或發光平面（Area Light）。

---

## 3. 共用工具庫 `lucis_blender` API（自動注入 `PYTHONPATH`）

```python
import lucis_blender as lb

cfg = lb.parse_lucis_args()           # 讀取 adapter 傳入的 width/height/fps/params/mode
lb.clear_scene()                      # 清空預設場景，確保 100% 可重現
scene = lb.setup_scene(               # 自動設定解析度、fps、Metal GPU、AgX 與透明通道
    width=cfg.get("width", 1080),
    height=cfg.get("height", 1920),
    fps=cfg.get("fps", 30),
    duration_sec=cfg.get("duration_sec", 3.0),
    engine=cfg.get("render_engine", "BLENDER_EEVEE"),
    samples=cfg.get("samples", 32),
    transparent=cfg.get("transparent", False),
    scale_pct=cfg.get("scale_pct", 100),
)
cam, tgt = lb.add_studio_camera(location=(0, -5.5, 1.6), target=(0, 0, 0.5), lens=50.0, dof_fstop=2.8)
lb.add_three_point_lights(target=(0, 0, 0.5))
mat = lb.make_pbr_material("Hero", (0.1, 0.12, 0.18, 1.0), metallic=0.85, roughness=0.22, coat_weight=0.5)
lb.execute_render(scene, cfg)         # 自動區分 still / animation 並寫出影格
```

---

## 4. 透明通道疊加 vs 全畫面 CG 輸出

- **`transparent: true`**（供 `V3_fx_overlay` 疊在實拍人像／口播上）：`blender_adapter.py render` 自動輸出 RGBA PNG 序列並封裝為 **ProRes 4444（`yuva444p10le`, `.mov`）**。
- **`transparent: false`**（供 `V1_main` / `V2_broll` 獨立 3D 場景）：自動封裝為 **H.264（`yuv420p`, CRF 18, `.mp4`）**。
- 亦可指定既有外部 `.blend` 檔（`generators.<id>.blend_file`），由 `scene.py` 負責覆寫相機運鏡、材質參數與渲染輸出。
