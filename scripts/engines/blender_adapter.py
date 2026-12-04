#!/usr/bin/env python3
"""blender_adapter：Lucis Studio 的 Blender Headless 3D 渲染中控適配器（零點數、純標準庫）。

遵守 ADR-01（python3 -I 純標準庫）、ARCHITECTURE.md §5（四階段標準介面＋SHA-256 快取），
並內建全域 GPU 渲染鎖（防止併發 Blender 算圖撐爆 Apple Silicon 統一記憶體）。

子指令：
  blender_adapter.py status
      檢查本機 Blender 路徑、版本、Apple Silicon Metal GPU 與 GPU 鎖狀態。
  blender_adapter.py init-scene <專案> --gen <id> [--template studio_product|title_3d|camera_orbit]
      於 02_graphics/<id>/scene.py 建立標準可執行 3D 場景骨架並寫入 timeline.json。
  blender_adapter.py still <專案> --gen <id> [--frame 15] [--scale 50] [--samples 16] [--timeline ...]
      於全域 GPU 鎖下渲染快速預覽單幀；若綁定 sketch_ref 自動產出手繪並排對比圖，並自動跑數值曝光檢查。
  blender_adapter.py render <專案> --gen <id> [--scale 100] [--samples 32] [--force] [--timeline ...]
      於全域 GPU 鎖下逐幀渲染並以 FFmpeg 封裝成 MP4（不透明）或 ProRes 4444 .mov（透明疊加），
      含 SHA-256 指紋快取防重算，完成後自動寫回 timeline.json。
  blender_adapter.py select <專案> <gen_id> <take> [--timeline ...]
      將指定 take 標記為 selected 並更新 rendered_file。
"""
import argparse
import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLENDER_LIB_DIR = ROOT / "scripts" / "blender"
GPU_LOCK_PATH = Path(tempfile.gettempdir()) / "lucis-blender-gpu.lock"

SCENE_TEMPLATES = {
    "studio_product": '''"""Lucis Studio Blender 3D 場景：{gen_id}（studio_product 棚拍幾何展示範本）"""
import math
import bpy
import lucis_blender as lb

cfg = lb.parse_lucis_args()
params = cfg.get("params") or {{}}
lb.clear_scene()
scene = lb.setup_scene(
    width=cfg.get("width", 1080),
    height=cfg.get("height", 1920),
    fps=cfg.get("fps", 30),
    duration_sec=cfg.get("duration_sec", 3.0),
    engine=cfg.get("render_engine", "BLENDER_EEVEE"),
    samples=cfg.get("samples", 32),
    transparent=cfg.get("transparent", False),
    scale_pct=cfg.get("scale_pct", 100),
)

# 建立展示主體（高光金屬圓環＋中心發光核心）
bpy.ops.mesh.primitive_torus_add(major_radius=1.15, minor_radius=0.26, major_segments=64, minor_segments=32, location=(0, 0, 0.5))
ring = bpy.context.active_object
ring.name = "HeroRing"
bpy.ops.object.shade_smooth()
ring.data.materials.append(lb.make_pbr_material("DarkMetal", (0.08, 0.09, 0.12, 1.0), metallic=0.92, roughness=0.22, coat_weight=0.6))

bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.48, location=(0, 0, 0.5))
core = bpy.context.active_object
core.name = "AccentCore"
bpy.ops.object.shade_smooth()
core.data.materials.append(lb.make_pbr_material("GoldGlow", (1.0, 0.82, 0.25, 1.0), metallic=0.2, roughness=0.18, emission_color=(1.0, 0.82, 0.25, 1.0), emission_strength=3.5))

if not cfg.get("transparent", False):
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0, 0, -0.75))
    floor = bpy.context.active_object
    floor.data.materials.append(lb.make_pbr_material("StudioFloor", (0.03, 0.035, 0.05, 1.0), metallic=0.15, roughness=0.28))

# 動畫關鍵幀（平滑加速旋轉＋緩慢推軌運鏡）
end_f = scene.frame_end
ring.rotation_euler = (math.radians(24), math.radians(-18), 0.0)
ring.keyframe_insert("rotation_euler", frame=1)
ring.rotation_euler = (math.radians(52), math.radians(22), math.radians(180))
ring.keyframe_insert("rotation_euler", frame=end_f)

cam, _ = lb.add_studio_camera(location=(0.0, -5.6, 1.8), target=(0.0, 0.0, 0.45), lens=50.0, dof_fstop=2.8)
cam.keyframe_insert("location", frame=1)
cam.location = (0.75, -4.4, 1.35)
cam.keyframe_insert("location", frame=end_f)

lb.add_three_point_lights(target=(0.0, 0.0, 0.45))
lb.execute_render(scene, cfg)
''',
    "title_3d": '''"""Lucis Studio Blender 3D 場景：{gen_id}（title_3d 透明立體字卡範本）"""
import math
import bpy
import lucis_blender as lb

cfg = lb.parse_lucis_args()
params = cfg.get("params") or {{}}
text_str = str(params.get("text", "LUCIS 3D"))
lb.clear_scene()
scene = lb.setup_scene(
    width=cfg.get("width", 1080),
    height=cfg.get("height", 1920),
    fps=cfg.get("fps", 30),
    duration_sec=cfg.get("duration_sec", 2.5),
    engine=cfg.get("render_engine", "BLENDER_EEVEE"),
    samples=cfg.get("samples", 24),
    transparent=cfg.get("transparent", True),
    scale_pct=cfg.get("scale_pct", 100),
)

bpy.ops.object.text_add(location=(0, 0, 0.6))
txt = bpy.context.active_object
txt.data.body = text_str
txt.data.align_x = "CENTER"
txt.data.align_y = "CENTER"
txt.data.extrude = 0.16
txt.data.bevel_depth = 0.025
txt.data.bevel_resolution = 4
txt.rotation_euler = (math.radians(90), 0, math.radians(-18))
txt.data.materials.append(lb.make_pbr_material("TitleGold", (1.0, 0.84, 0.3, 1.0), metallic=0.88, roughness=0.22, coat_weight=0.5))

end_f = scene.frame_end
txt.keyframe_insert("rotation_euler", frame=1)
txt.rotation_euler = (math.radians(90), 0, math.radians(12))
txt.keyframe_insert("rotation_euler", frame=end_f)

lb.add_studio_camera(location=(0.0, -7.2, 0.7), target=(0.0, 0.0, 0.6), lens=65.0)
lb.add_three_point_lights(target=(0.0, 0.0, 0.6))
lb.execute_render(scene, cfg)
''',
    "camera_orbit": '''"""Lucis Studio Blender 3D 場景：{gen_id}（camera_orbit 環繞運鏡空間範本）"""
import math
import bpy
import lucis_blender as lb

cfg = lb.parse_lucis_args()
lb.clear_scene()
scene = lb.setup_scene(
    width=cfg.get("width", 1080),
    height=cfg.get("height", 1920),
    fps=cfg.get("fps", 30),
    duration_sec=cfg.get("duration_sec", 3.0),
    engine=cfg.get("render_engine", "BLENDER_EEVEE"),
    samples=cfg.get("samples", 32),
    transparent=cfg.get("transparent", False),
    scale_pct=cfg.get("scale_pct", 100),
)

mat_pillar = lb.make_pbr_material("Pillar", (0.1, 0.12, 0.18, 1.0), metallic=0.65, roughness=0.28)
for idx in range(6):
    ang = idx * (2 * math.pi / 6)
    bpy.ops.mesh.primitive_cube_add(size=0.55, location=(math.cos(ang) * 2.0, math.sin(ang) * 2.0, 0.6 + (idx % 2) * 0.4))
    obj = bpy.context.active_object
    obj.scale = (0.6, 0.6, 2.2)
    obj.data.materials.append(mat_pillar)

bpy.ops.mesh.primitive_uv_sphere_add(radius=0.55, location=(0, 0, 0.7))
center = bpy.context.active_object
bpy.ops.object.shade_smooth()
center.data.materials.append(lb.make_pbr_material("CenterOrb", (0.98, 0.84, 0.32, 1.0), metallic=0.8, roughness=0.15, emission_color=(1.0, 0.78, 0.25, 1.0), emission_strength=1.4))

cam, _ = lb.add_studio_camera(location=(0.0, -5.8, 2.2), target=(0.0, 0.0, 0.7), lens=42.0)
end_f = scene.frame_end
for step in range(5):
    f = 1 + round((end_f - 1) * step / 4)
    a = math.radians(-35 + step * 18)
    cam.location = (math.sin(a) * 5.8, -math.cos(a) * 5.8, 2.2 - step * 0.15)
    cam.keyframe_insert("location", frame=f)

lb.add_three_point_lights(target=(0.0, 0.0, 0.7))
lb.execute_render(scene, cfg)
''',
}


def die(msg: str, code: int = 1):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(code)


def run(cmd, env=None, check=True):
    return subprocess.run(cmd, env=env, check=check, text=True, capture_output=True)


def find_blender() -> Path | None:
    env_bin = os.environ.get("BLENDER_BIN") or os.environ.get("BLENDER")
    if env_bin and Path(env_bin).is_file():
        return Path(env_bin)
    which = shutil.which("blender")
    if which:
        return Path(which)
    mac_app = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac_app.is_file():
        return mac_app
    return None


def require_blender() -> Path:
    b = find_blender()
    if not b:
        die("找不到 Blender 執行檔（請安裝 Blender 至 /Applications/Blender.app 或設定 BLENDER_BIN 環境變數）", code=2)
    return b


@contextlib.contextmanager
def gpu_lock(timeout_sec: float = 600.0):
    """全域 GPU 排他鎖：確保同一時間只有一個 Blender Headless 程序佔用 Apple Silicon GPU。"""
    GPU_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    fh = GPU_LOCK_PATH.open("a+", encoding="utf-8")
    t0 = time.monotonic()
    waited = False
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not waited:
                    print(f"[GPU Lock] 等待另一項 Blender 算圖釋放鎖（{GPU_LOCK_PATH}）...", file=sys.stderr)
                    waited = True
                if time.monotonic() - t0 > timeout_sec:
                    die(f"等待 GPU 鎖逾時（>{timeout_sec:.0f}s），請檢查是否有殘留 Blender 程序", code=4)
                time.sleep(0.5)
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps({"pid": os.getpid(), "started_at": datetime.datetime.now().isoformat()}))
        fh.flush()
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


def resolve_project(arg: str) -> Path:
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not (p / "04_edit").is_dir():
        die(f"找不到 {p}/04_edit")
    return p


def load_timeline(proj: Path, tl_arg: str | None) -> tuple[Path, dict]:
    p = Path(tl_arg) if tl_arg else (proj / "04_edit" / "timeline.json")
    if not p.is_absolute():
        p = proj / p
    if not p.exists():
        die(f"找不到時間軸規格：{p}")
    return p, json.loads(p.read_text(encoding="utf-8"))


def save_timeline(tl_path: Path, doc: dict):
    tl_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def blender_env() -> dict:
    env = os.environ.copy()
    prev = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{BLENDER_LIB_DIR}:{prev}" if prev else str(BLENDER_LIB_DIR)
    return env


def compute_fingerprint(scene_script: Path, blend_file: Path | None, cfg: dict) -> str:
    h = hashlib.sha256()
    h.update(scene_script.read_bytes())
    if blend_file and blend_file.exists():
        st = blend_file.stat()
        h.update(f"{blend_file.name}:{st.st_size}:{int(st.st_mtime)}".encode())
    stable = {k: v for k, v in cfg.items() if k not in ("mode", "output_path", "frames_dir", "frame")}
    h.update(json.dumps(stable, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return h.hexdigest()[:16]


def build_render_cfg(doc: dict, gen: dict, *, scale_override=None, samples_override=None) -> dict:
    o = doc.get("output") or {}
    return {
        "width": int(gen.get("width", o.get("width", 1080))),
        "height": int(gen.get("height", o.get("height", 1920))),
        "fps": int(gen.get("fps", o.get("fps", 30))),
        "duration_sec": float(gen.get("duration", 3.0)),
        "render_engine": str(gen.get("render_engine", "BLENDER_EEVEE")),
        "samples": int(samples_override if samples_override is not None else gen.get("samples", 32)),
        "transparent": bool(gen.get("transparent", False)),
        "scale_pct": int(scale_override if scale_override is not None else gen.get("scale_pct", 100)),
        "params": gen.get("params") or {},
    }


def _invoke_blender(blender: Path, scene_script: Path, blend_file: Path | None, cfg: dict, lock_timeout: float):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(cfg, tf, ensure_ascii=False)
        cfg_path = Path(tf.name)
    cmd = [str(blender), "--background"]
    if blend_file and blend_file.exists():
        cmd.append(str(blend_file))
    else:
        cmd.append("--factory-startup")
    cmd += [
        "--python-exit-code", "1",
        "--python-expr", f"import sys; sys.path.insert(0, {str(BLENDER_LIB_DIR)!r})",
        "--python", str(scene_script),
        "--", "--lucis-config", str(cfg_path),
    ]
    try:
        with gpu_lock(timeout_sec=lock_timeout):
            r = run(cmd, env=blender_env(), check=False)
        if r.returncode != 0:
            tail = "\n".join((r.stderr or r.stdout or "").splitlines()[-40:])
            die(f"Blender 渲染失敗（exit={r.returncode}）：\n{tail}")
    finally:
        cfg_path.unlink(missing_ok=True)


# ---------- status ----------
def cmd_status(_a):
    b = find_blender()
    if not b:
        print("Blender 狀態：未安裝（可透過 brew install --cask blender 或官網安裝至 /Applications/Blender.app）")
        sys.exit(2)
    ver = run([str(b), "--version"], check=False).stdout.splitlines()[0] if b else "unknown"
    probe_code = (
        "import bpy, json; s=bpy.context.scene; "
        "eng=[e.identifier for e in s.render.bl_rna.properties['engine'].enum_items]; "
        "p=bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type='METAL'; p.get_devices(); "
        "devs=[(d.name,d.type,d.use) for d in p.devices]; "
        "print('PROBE_JSON:' + json.dumps({'engines': eng, 'devices': devs}))"
    )
    pr = run([str(b), "--background", "--python-expr", probe_code], check=False)
    info = {}
    for line in (pr.stdout or "").splitlines():
        if line.startswith("PROBE_JSON:"):
            info = json.loads(line.split("PROBE_JSON:", 1)[1])
            break
    print(f"Blender 執行檔：{b}")
    print(f"版本          ：{ver}")
    print(f"可用渲染引擎  ：{', '.join(info.get('engines', [])) or 'BLENDER_EEVEE, CYCLES'}")
    devs = info.get("devices", [])
    if devs:
        print("GPU／裝置     ：" + " | ".join(f"{n} [{t}]{' ✓' if u else ''}" for n, t, u in devs))
    print(f"GPU 全域鎖路徑：{GPU_LOCK_PATH}")
    print("點數成本      ：免費（本機運算，零點數消耗）")


# ---------- init-scene ----------
def cmd_init_scene(a):
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen_dir = proj / "02_graphics" / a.gen
    gen_dir.mkdir(parents=True, exist_ok=True)
    scene_file = gen_dir / "scene.py"
    if scene_file.exists() and not a.force:
        die(f"{scene_file} 已存在（如欲覆蓋請加 --force）")
    scene_file.write_text(SCENE_TEMPLATES[a.template].format(gen_id=a.gen), encoding="utf-8")

    gens = doc.setdefault("generators", {})
    gens[a.gen] = {
        "engine": "blender",
        "script": scene_file.relative_to(proj).as_posix(),
        "render_engine": a.render_engine,
        "duration": float(a.duration),
        "samples": int(a.samples),
        "transparent": bool(a.transparent or a.template == "title_3d"),
        "params": {},
        "takes": [],
    }
    save_timeline(tl_path, doc)
    print(f"已建立 Blender 3D 場景骨架：{scene_file.relative_to(proj)}（template={a.template}）")
    print(f"已登記於 {tl_path.relative_to(proj)} -> generators.{a.gen}")


# ---------- still ----------
def cmd_still(a):
    blender = require_blender()
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "blender":
        die(f"找不到 Blender generator '{a.gen}'")

    script_rel = gen.get("script") or f"02_graphics/{a.gen}/scene.py"
    scene_script = (proj / script_rel) if not Path(script_rel).is_absolute() else Path(script_rel)
    if not scene_script.exists():
        die(f"找不到 Blender 場景腳本：{scene_script}")
    blend_rel = gen.get("blend_file")
    blend_file = ((proj / blend_rel) if not Path(blend_rel).is_absolute() else Path(blend_rel)) if blend_rel else None

    out_dir = proj / "02_graphics" / a.gen / "previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    still_path = out_dir / f"still_f{a.frame:04d}.png"

    cfg = build_render_cfg(doc, gen, scale_override=a.scale, samples_override=a.samples)
    cfg.update({"mode": "still", "frame": int(a.frame), "output_path": str(still_path)})
    t0 = time.monotonic()
    _invoke_blender(blender, scene_script, blend_file, cfg, a.lock_timeout)
    elapsed = time.monotonic() - t0
    if not still_path.exists():
        die(f"Blender 未產出單幀圖：{still_path}")

    print(f"Blender 單幀預覽：{still_path}（{cfg['render_engine']}，scale={cfg['scale_pct']}%，samples={cfg['samples']}，耗時 {elapsed:.1f}s）")

    # 若綁定手繪 sketch_ref，自動拼出左右對比圖
    sketch_rel = gen.get("sketch_ref")
    if sketch_rel:
        sketch = (proj / sketch_rel) if not Path(sketch_rel).is_absolute() else Path(sketch_rel)
        if sketch.exists():
            cmp_path = out_dir / f"compare_f{a.frame:04d}.png"
            run([
                "magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc",
                "-label", "手繪分鏡", str(sketch),
                "-label", f"Blender ({a.gen} f{a.frame})", str(still_path),
                "-tile", "2x1", "-geometry", "540x960+12+12",
                "-background", "#18181b", "-fill", "#ffffff", "-pointsize", "24",
                str(cmp_path),
            ])
            print(f"手繪 vs Blender 左右對比圖：{cmp_path}")

    # 自動跑 seam_qa 數值曝光檢查（非透明模式）
    if not cfg["transparent"] and not a.no_exposure:
        r = run([sys.executable, "-I", str(ROOT / "scripts" / "engines" / "seam_qa.py"), "exposure", str(still_path)], check=False)
        if r.stdout:
            print("曝光自檢：" + r.stdout.strip().splitlines()[0])


# ---------- render ----------
def cmd_render(a):
    blender = require_blender()
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "blender":
        die(f"找不到 Blender generator '{a.gen}'")

    script_rel = gen.get("script") or f"02_graphics/{a.gen}/scene.py"
    scene_script = (proj / script_rel) if not Path(script_rel).is_absolute() else Path(script_rel)
    if not scene_script.exists():
        die(f"找不到 Blender 場景腳本：{scene_script}")
    blend_rel = gen.get("blend_file")
    blend_file = ((proj / blend_rel) if not Path(blend_rel).is_absolute() else Path(blend_rel)) if blend_rel else None

    cfg = build_render_cfg(doc, gen, scale_override=a.scale, samples_override=a.samples)
    fp = compute_fingerprint(scene_script, blend_file, cfg)

    # SHA-256 指紋快取檢查（與 higgsfield_adapter 統一規範）
    takes = gen.setdefault("takes", [])
    if not a.force:
        for tk in reversed(takes):
            if tk.get("fingerprint") == fp and tk.get("file"):
                cached = proj / tk["file"]
                if cached.exists():
                    gen["rendered_file"] = tk["file"]
                    save_timeline(tl_path, doc)
                    print(f"[快取命中] 相同場景與參數指紋（{fp}），免重算：{tk['file']}")
                    return

    take_no = len(takes) + 1
    ext = ".mov" if cfg["transparent"] else ".mp4"
    gen_root = proj / "02_graphics" / a.gen
    frames_dir = gen_root / "frames" / f"take{take_no:02d}"
    renders_dir = gen_root / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    out = renders_dir / f"{a.gen}_take{take_no:02d}{ext}"
    part = out.with_name(out.stem + f".part{ext}")
    part.unlink(missing_ok=True)

    cfg.update({"mode": "animation", "frames_dir": str(frames_dir)})
    t0 = time.monotonic()
    _invoke_blender(blender, scene_script, blend_file, cfg, a.lock_timeout)

    pngs = sorted(frames_dir.glob("f_*.png"))
    if not pngs:
        die(f"Blender 未在 {frames_dir} 產出任何影格 PNG")

    fps = str(cfg["fps"])
    pattern = str(frames_dir / "f_%04d.png")
    if cfg["transparent"]:
        run([
            "ffmpeg", "-y", "-v", "error", "-framerate", fps, "-start_number", "1", "-i", pattern,
            "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le",
            "-vendor", "apl0", str(part),
        ])
    else:
        run([
            "ffmpeg", "-y", "-v", "error", "-framerate", fps, "-start_number", "1", "-i", pattern,
            "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(part),
        ])
    part.rename(out)
    elapsed = time.monotonic() - t0

    rel_out = out.relative_to(proj).as_posix()
    for tk in takes:
        if tk.get("status") == "selected":
            tk["status"] = "candidate"
    takes.append({
        "take": take_no,
        "file": rel_out,
        "render_engine": cfg["render_engine"],
        "samples": cfg["samples"],
        "scale_pct": cfg["scale_pct"],
        "transparent": cfg["transparent"],
        "frames": len(pngs),
        "fingerprint": fp,
        "status": "selected",
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
    })
    gen["rendered_file"] = rel_out
    save_timeline(tl_path, doc)

    fmt_note = "ProRes 4444 透明通道 .mov" if cfg["transparent"] else "H.264 .mp4"
    print(f"完成 Blender 3D 渲染：{rel_out}（{len(pngs)} 幀，{fmt_note}，fp={fp}，耗時 {elapsed:.1f}s，已寫回 timeline.json）")


# ---------- select ----------
def cmd_select(a):
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "blender":
        die(f"找不到 Blender generator '{a.gen}'")
    found = None
    for tk in gen.get("takes", []):
        if int(tk.get("take", -1)) == a.take:
            tk["status"] = "selected"
            found = tk
        elif tk.get("status") == "selected":
            tk["status"] = "candidate"
    if not found:
        die(f"找不到 {a.gen} 的 take {a.take}")
    gen["rendered_file"] = found["file"]
    save_timeline(tl_path, doc)
    print(f"已選定 {a.gen} take {a.take}：{found['file']}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    st = sp.add_parser("status", help="檢查本機 Blender 版本、Metal GPU 與鎖狀態")
    st.set_defaults(fn=cmd_status)

    ini = sp.add_parser("init-scene", help="建立標準 Blender 3D 場景腳本並登記於 timeline.json")
    ini.add_argument("project")
    ini.add_argument("--gen", required=True, help="generator id（例如 fx_3d_01）")
    ini.add_argument("--template", choices=tuple(SCENE_TEMPLATES), default="studio_product")
    ini.add_argument("--render-engine", choices=("BLENDER_EEVEE", "CYCLES"), default="BLENDER_EEVEE")
    ini.add_argument("--duration", type=float, default=3.0)
    ini.add_argument("--samples", type=int, default=32)
    ini.add_argument("--transparent", action="store_true", help="啟用透明背景（輸出 ProRes 4444 .mov 供 V3 疊加）")
    ini.add_argument("--force", action="store_true", help="覆蓋既有 scene.py")
    ini.add_argument("--timeline", help="時間軸路徑")
    ini.set_defaults(fn=cmd_init_scene)

    sl = sp.add_parser("still", help="快速渲染單幀預覽並與手繪稿並排對比＋數值曝光檢查")
    sl.add_argument("project")
    sl.add_argument("--gen", required=True)
    sl.add_argument("--frame", type=int, default=15)
    sl.add_argument("--scale", type=int, default=50, help="解析度百分比（預設 50%% 快速預覽）")
    sl.add_argument("--samples", type=int, default=16, help="預覽採樣數（預設 16）")
    sl.add_argument("--lock-timeout", type=float, default=600.0)
    sl.add_argument("--no-exposure", action="store_true")
    sl.add_argument("--timeline", help="時間軸路徑")
    sl.set_defaults(fn=cmd_still)

    rn = sp.add_parser("render", help="全動畫渲染並封裝為 MP4 或 ProRes 4444 .mov（含 GPU 鎖與指紋快取）")
    rn.add_argument("project")
    rn.add_argument("--gen", required=True)
    rn.add_argument("--scale", type=int, default=None, help="覆寫解析度百分比（預設依規格 100%%）")
    rn.add_argument("--samples", type=int, default=None, help="覆寫採樣數")
    rn.add_argument("--force", action="store_true", help="忽略指紋快取強制重算")
    rn.add_argument("--lock-timeout", type=float, default=600.0)
    rn.add_argument("--timeline", help="時間軸路徑")
    rn.set_defaults(fn=cmd_render)

    sel = sp.add_parser("select", help="選定指定 take 並回寫 rendered_file")
    sel.add_argument("project")
    sel.add_argument("gen")
    sel.add_argument("take", type=int)
    sel.add_argument("--timeline", help="時間軸路徑")
    sel.set_defaults(fn=cmd_select)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
