"""lucis_blender：Lucis Studio 專用 Blender Python (bpy) 共用場景工具庫。

由 scripts/engines/blender_adapter.py 透過 PYTHONPATH 自動注入，供各專案
02_graphics/<gen_id>/scene.py 直接 import，屏蔽 Blender 4.x / 5.x API 差異，
並預設對齊 9:16 1080x1920 30fps、Apple Silicon Metal GPU 與 AgX 色彩管理。
"""
import json
import math
import sys
from pathlib import Path

import bpy


def parse_lucis_args() -> dict:
    """解析 blender_adapter.py 傳入 `-- --lucis-config <json>` 的執行期參數。"""
    argv = sys.argv
    if "--" not in argv:
        return {}
    extra = argv[argv.index("--") + 1 :]
    if "--lucis-config" in extra:
        cfg_path = Path(extra[extra.index("--lucis-config") + 1])
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    return {}


def clear_scene():
    """清空預設場景物件與孤立資料塊，確保每次渲染 100% 可重現。"""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _resolve_engine_id(scene, requested: str) -> str:
    avail = {e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items}
    req = requested.upper()
    if req in ("CYCLES",):
        return "CYCLES"
    # Blender 4.2 用 BLENDER_EEVEE_NEXT，Blender 5.0+ 改回 BLENDER_EEVEE
    for cand in (req, "BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        if cand in avail:
            return cand
    return next(iter(avail))


def _enable_apple_metal(scene):
    """在 Apple Silicon 上自動啟用 Cycles Metal GPU 裝置。"""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "METAL"
        prefs.get_devices()
        gpu_found = False
        for d in prefs.devices:
            if d.type == "METAL":
                d.use = True
                gpu_found = True
            else:
                d.use = False
        if gpu_found:
            scene.cycles.device = "GPU"
    except Exception:
        pass


def setup_scene(
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    duration_sec: float = 3.0,
    engine: str = "BLENDER_EEVEE",
    samples: int = 32,
    transparent: bool = False,
    scale_pct: int = 100,
    bg_color: tuple[float, float, float, float] = (0.015, 0.018, 0.028, 1.0),
):
    """設定標準解析度、fps、Metal GPU、AgX 色彩管理與輸出格式。"""
    scene = bpy.context.scene
    scene.render.engine = _resolve_engine_id(scene, engine)
    scene.render.resolution_x = int(width)
    scene.render.resolution_y = int(height)
    scene.render.resolution_percentage = int(scale_pct)
    scene.render.fps = int(fps)
    scene.frame_start = 1
    scene.frame_end = max(1, int(round(duration_sec * fps)))
    scene.render.film_transparent = bool(transparent)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA" if transparent else "RGB"
    scene.render.image_settings.color_depth = "8"

    if scene.render.engine == "CYCLES":
        _enable_apple_metal(scene)
        scene.cycles.samples = int(samples)
        scene.cycles.use_denoising = True
    else:
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = int(samples)

    # AgX 色彩管理（高光平滑滾降，不易死白）
    for vt in ("AgX", "Standard"):
        try:
            scene.view_settings.view_transform = vt
            break
        except Exception:
            continue
    for look in ("AgX - Medium High Contrast", "None"):
        try:
            scene.view_settings.look = look
            break
        except Exception:
            continue

    # 深色棚拍世界環境
    world = bpy.data.worlds.new("LucisWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = bg_color
        bg.inputs["Strength"].default_value = 0.0 if transparent else 0.6

    return scene


def add_studio_camera(
    location=(0.0, -5.2, 1.6),
    target=(0.0, 0.0, 0.4),
    lens: float = 50.0,
    dof_fstop: float | None = None,
):
    """建立含目標追蹤（TRACK_TO）與選用景深的主相機。"""
    scene = bpy.context.scene
    tgt = bpy.data.objects.new("CameraTarget", None)
    tgt.location = target
    scene.collection.objects.link(tgt)

    cam_data = bpy.data.cameras.new("LucisCamera")
    cam_data.lens = float(lens)
    cam_data.clip_start = 0.05
    cam_data.clip_end = 500.0
    if dof_fstop is not None:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_object = tgt
        cam_data.dof.aperture_fstop = float(dof_fstop)

    cam = bpy.data.objects.new("LucisCamera", cam_data)
    cam.location = location
    scene.collection.objects.link(cam)

    track = cam.constraints.new(type="TRACK_TO")
    track.target = tgt
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam
    return cam, tgt


def _add_area_light(name: str, location, target, energy: float, size: float, color):
    scene = bpy.context.scene
    ld = bpy.data.lights.new(name=name, type="AREA")
    ld.energy = float(energy)
    ld.size = float(size)
    ld.color = color
    lo = bpy.data.objects.new(name=name, object_data=ld)
    lo.location = location
    scene.collection.objects.link(lo)
    direction = (target[0] - location[0], target[1] - location[1], target[2] - location[2])
    dx, dy, dz = direction
    horiz = math.hypot(dx, dy)
    lo.rotation_euler = (math.atan2(horiz, -dz), 0.0, math.atan2(dy, dx) - math.pi / 2.0)
    return lo


def add_three_point_lights(
    target=(0.0, 0.0, 0.4),
    key_energy: float = 480.0,
    fill_energy: float = 160.0,
    rim_energy: float = 520.0,
    accent_color=(1.0, 0.85, 0.35),
):
    """快速架設三點棚拍燈光（暖白主光＋冷藍補光＋品牌色輪廓背光）。"""
    key = _add_area_light("KeyLight", (3.8, -3.2, 3.6), target, key_energy, 2.4, (1.0, 0.96, 0.9))
    fill = _add_area_light("FillLight", (-4.2, -2.4, 2.0), target, fill_energy, 3.5, (0.72, 0.84, 1.0))
    rim = _add_area_light("RimLight", (-1.5, 4.0, 3.2), target, rim_energy, 1.8, accent_color)
    return key, fill, rim


def make_pbr_material(
    name: str,
    base_color=(0.15, 0.16, 0.2, 1.0),
    metallic: float = 0.0,
    roughness: float = 0.35,
    emission_color=None,
    emission_strength: float = 0.0,
    coat_weight: float = 0.0,
):
    """建立相容 Blender 4.x / 5.x Principled BSDF 的 PBR 材質。"""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = base_color
        bsdf.inputs["Metallic"].default_value = float(metallic)
        bsdf.inputs["Roughness"].default_value = float(roughness)
        if "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = float(coat_weight)
        if emission_color is not None and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission_color
            bsdf.inputs["Emission Strength"].default_value = float(emission_strength)
    return mat


def execute_render(scene, cfg: dict):
    """依 blender_adapter 傳入的 config 執行單幀 still 或全動畫逐幀渲染。"""
    mode = cfg.get("mode", "still")
    if mode == "still":
        frame = int(cfg.get("frame", max(1, scene.frame_end // 2)))
        frame = max(scene.frame_start, min(scene.frame_end, frame))
        scene.frame_set(frame)
        scene.render.filepath = str(cfg["output_path"])
        bpy.ops.render.render(write_still=True)
    else:
        out_dir = Path(cfg["frames_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(out_dir / "f_")
        bpy.ops.render.render(animation=True)
