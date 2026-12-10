#!/usr/bin/env python3
"""timeline_compiler：多軌宣告式時間軸（04_edit/timeline.json）編譯、文法檢查、Proxy 快剪與 FCPXML 匯出引擎。

子指令：
  timeline_compiler.py from-talkcut <專案> [--out 04_edit/timeline.json]
      把既有口播案的 剪輯表.csv（＋動畫表.json、edit_config.json）一鍵轉為多軌 timeline.json。
  timeline_compiler.py lint <專案> [--timeline 04_edit/timeline.json]
      剪輯文法與技術靜態檢查（素材存在性、黑幀空洞、同景別跳切、HDR 未轉換、單鏡頭超長）。
  timeline_compiler.py render <專案> <vNN_描述> [--proxy] [--timeline 04_edit/timeline.json]
      多軌聲畫解耦編譯（V1/V2/V3 + A1/A2/A3/A4，支援 J/L-Cut、B-Roll、慢動作、HDR→SDR、轉場與 SFX）。
      加 --proxy 以 540x960 ultrafast 秒出節奏預覽版。
  timeline_compiler.py qa-strip <專案> <成片名> [--timeline 04_edit/timeline.json]
      在所有切點前後各抽 1 幀拼成跨鏡連續性品管對比條。
  timeline_compiler.py export-fcpxml <專案> [--out 05_exports/edit.fcpxml] [--timeline 04_edit/timeline.json]
      匯出標準 FCPXML v1.10，可無縫匯入 DaVinci Resolve / Final Cut Pro 做電影級調色或手工精修。
"""
import argparse, csv, hashlib, json, math, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET
from xml.dom import minidom

ROOT = Path(__file__).resolve().parents[2]
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VOICE_EQ = {
    "off": "",
    "mild": "highpass=f=85:poles=2",
    "cafe": "highpass=f=100:poles=2,equalizer=f=135:t=q:w=1.2:g=-5.5,equalizer=f=240:t=q:w=1.2:g=-2.0,equalizer=f=2200:t=q:w=1.0:g=2.5",
}
XFADE_MAP = {
    "dissolve": "fade",
    "fade": "fade",
    "fadeblack": "fadeblack",
    "flash": "fadewhite",
    "fadewhite": "fadewhite",
    "wipe_left": "wipeleft",
    "wipe_right": "wiperight",
    "whip_pan": "slideleft",
    "whip_right": "slideright",
    "zoom": "zoomin",
}
_FILTER_CACHE = {}


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, check=True):
    return subprocess.run(cmd, check=check, text=True, capture_output=True)


def resolve_project(arg):
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not (p / "04_edit").is_dir():
        die(f"找不到 {p}/04_edit")
    return p


def resolve_asset(proj: Path, rel: str) -> Path:
    f = Path(rel)
    if f.is_absolute():
        return f
    return proj / f if (proj / f).exists() else ROOT / f


def media_duration(path: Path) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(r.stdout.strip() or 0.0)


def has_audio_stream(path: Path) -> bool:
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)], check=False)
    return bool(r.stdout.strip())


def has_ffmpeg_filter(name: str) -> bool:
    if name not in _FILTER_CACHE:
        r = run(["ffmpeg", "-v", "error", "-filters"], check=False)
        _FILTER_CACHE[name] = bool(re.search(rf"\b{re.escape(name)}\b", r.stdout))
    return _FILTER_CACHE[name]


def atempo_chain(speed: float) -> str:
    """FFmpeg atempo 單段限制 [0.5, 2.0]，自動串接支援任意變速。"""
    if abs(speed - 1.0) < 1e-4:
        return ""
    parts = []
    s = speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append(f"atempo={s:.4f}")
    return ",".join(parts)


def load_sfx_index() -> dict[str, Path]:
    idx = ROOT / "_library" / "sfx" / "index.tsv"
    out = {}
    if idx.exists():
        with idx.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                if row.get("id") and row.get("file"):
                    out[row["id"].strip()] = ROOT / "_library" / "sfx" / row["file"].strip()
    return out


def load_timeline(proj: Path, tl_arg: str | None) -> tuple[Path, dict]:
    p = Path(tl_arg) if tl_arg else (proj / "04_edit" / "timeline.json")
    if not p.is_absolute():
        p = proj / p
    if not p.exists():
        die(f"找不到時間軸規格：{p}")
    return p, json.loads(p.read_text(encoding="utf-8"))


def resolve_clip_source(proj: Path, clip: dict, doc: dict) -> Path | None:
    if clip.get("source"):
        return resolve_asset(proj, clip["source"])
    gen_id = clip.get("generator_ref")
    if gen_id:
        gen = (doc.get("generators") or {}).get(gen_id)
        if not gen:
            return None
        # 優先取已中選的 take 或已渲染的輸出檔
        if gen.get("rendered_file"):
            return resolve_asset(proj, gen["rendered_file"])
        for tk in reversed(gen.get("takes", [])):
            if tk.get("status") == "selected" and tk.get("file"):
                return resolve_asset(proj, tk["file"])
        return None
    return None


def clip_timeline_dur(clip: dict, src: Path | None = None) -> float:
    if "duration" in clip and clip["duration"] is not None:
        return float(clip["duration"])
    speed = float(clip.get("speed", 1.0)) or 1.0
    if "in" in clip and "out" in clip:
        return max(0.0, (float(clip["out"]) - float(clip["in"])) / speed)
    if src and src.exists() and src.suffix.lower() not in IMAGE_EXT:
        return media_duration(src) / speed
    return 0.0


def timeline_total_duration(proj: Path, doc: dict) -> float:
    mx = 0.0
    for tr in doc.get("video_tracks", []):
        for c in tr.get("clips", []):
            src = resolve_clip_source(proj, c, doc)
            d = clip_timeline_dur(c, src)
            mx = max(mx, float(c.get("timeline_start", 0.0)) + d)
    for tr in doc.get("audio_tracks", []):
        for c in tr.get("clips", []):
            src = resolve_asset(proj, c["source"]) if c.get("source") else None
            d = clip_timeline_dur(c, src)
            mx = max(mx, float(c.get("timeline_start", 0.0)) + d)
    return round(mx, 4)


# ---------- from-talkcut ----------
def cmd_from_talkcut(a):
    proj = resolve_project(a.project)
    csv_path = proj / "04_edit" / "剪輯表.csv"
    if not csv_path.exists():
        die(f"找不到 {csv_path}")
    cfg_path = proj / "04_edit" / "edit_config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    o = cfg.get("output", {})
    fps = o.get("fps", 30)
    speed = o.get("speed", 1.0)
    framing = (cfg.get("layout") or {}).get("mode", "cover")
    eq = (cfg.get("audio") or {}).get("voice_eq", "mild")
    lufs = o.get("loudness_lufs", -16)

    with csv_path.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))

    v1_clips, a1_clips = [], []
    for r in rows:
        i = r["順序"]
        src = f"00_raw/{r['原始檔']}"
        tin = float(r["原始檔起點(秒)"])
        raw_d = float(r["長度(秒)"])
        ts = float(r["時間軸起(秒)"])
        te = float(r["時間軸迄(秒)"])
        sp = round(raw_d / max(0.01, te - ts), 4) if raw_d > 0 else speed
        v1_clips.append({
            "id": f"c{int(i):02d}",
            "source": src,
            "in": round(tin, 4),
            "out": round(tin + raw_d, 4),
            "timeline_start": round(ts, 4),
            "speed": sp,
            "framing": framing,
            "note": r.get("畫面", "")[:40],
        })
        if "（縮時）" not in r.get("畫面", ""):
            a1_clips.append({
                "id": f"a{int(i):02d}",
                "source": src,
                "in": round(tin, 4),
                "out": round(tin + raw_d, 4),
                "timeline_start": round(ts, 4),
                "speed": sp,
                "lufs": lufs,
                "voice_eq": eq,
            })

    v2_clips, v3_clips = [], []
    anim_path = proj / "04_edit" / "動畫表.json"
    if anim_path.exists():
        for k, it in enumerate(json.loads(anim_path.read_text(encoding="utf-8")).get("items", []), 1):
            mode = it.get("mode", "overlay")
            entry = {
                "id": f"ov{k:02d}",
                "source": it["file"],
                "timeline_start": float(it["start"]),
                "fade": float(it.get("fade", 0.25 if Path(it["file"]).suffix.lower() in IMAGE_EXT else 0.0)),
                "note": it.get("note", ""),
            }
            if "duration" in it:
                entry["duration"] = float(it["duration"])
            if "x" in it:
                entry["x"] = it["x"]
            if "y" in it:
                entry["y"] = it["y"]
            if "width" in it:
                entry["width"] = it["width"]
            if mode == "cutaway":
                entry["framing"] = "cover"
                v2_clips.append(entry)
            else:
                v3_clips.append(entry)

    audio_tracks = [
        {"id": "A1_voice", "type": "voice", "clips": a1_clips},
        {"id": "A2_ambience", "type": "ambience", "clips": []},
        {"id": "A3_sfx", "type": "sfx", "clips": []},
    ]
    mc = cfg.get("music") or {}
    if mc.get("file"):
        audio_tracks.append({
            "id": "A4_music",
            "type": "music",
            "file": mc["file"],
            "volume_db": mc.get("volume_db", -20),
            "duck_under_voice": mc.get("duck_under_voice", True),
            "fade_out_sec": mc.get("fade_out_sec", 1.5),
        })

    doc = {
        "version": "2.0",
        "profile": cfg.get("profile", "cinema-9x16"),
        "output": {
            "width": o.get("width", 1080),
            "height": o.get("height", 1920),
            "fps": fps,
            "vcodec": o.get("vcodec", "libx264"),
            "acodec": o.get("acodec", "aac"),
            "true_peak_db": o.get("true_peak_db", -1.5),
            "compositor": "ffmpeg",
        },
        "video_tracks": [
            {"id": "V1_main", "type": "main", "clips": v1_clips},
            {"id": "V2_broll", "type": "broll", "clips": v2_clips},
            {"id": "V3_fx_overlay", "type": "overlay", "clips": v3_clips},
        ],
        "audio_tracks": audio_tracks,
        "generators": {},
    }
    dst = Path(a.out) if a.out else (proj / "04_edit" / "timeline.json")
    if not dst.is_absolute():
        dst = proj / dst
    dst.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已轉出多軌時間軸：{dst.relative_to(proj) if dst.is_relative_to(proj) else dst}（V1 {len(v1_clips)} 鏡、V2 {len(v2_clips)}、V3 {len(v3_clips)}、A1 {len(a1_clips)} 段）")


# ---------- lint ----------
def cmd_lint(a):
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    errors, warns = [], []

    # 讀取 media_catalog 供 HDR 與景別檢查
    cat_hdr = {}
    cat_path = proj / "04_edit" / "media_catalog.json"
    if cat_path.exists():
        for c in json.loads(cat_path.read_text(encoding="utf-8")).get("clips", []):
            cat_hdr[c["path"]] = c.get("tech", {}).get("is_hdr", False)
            cat_hdr[c["file"]] = c.get("tech", {}).get("is_hdr", False)

    sfx_map = load_sfx_index()
    v1_spans = []
    v2_spans = []
    max_shot = (doc.get("pacing") or {}).get("max_shot_sec")

    for tr in doc.get("video_tracks", []):
        tid = tr.get("id", "?")
        clips = sorted(tr.get("clips", []), key=lambda x: float(x.get("timeline_start", 0.0)))
        prev = None
        for c in clips:
            cid = c.get("id", "?")
            src = resolve_clip_source(proj, c, doc)
            if not src:
                if c.get("generator_ref"):
                    errors.append(f"[{tid}/{cid}] generator_ref '{c['generator_ref']}' 尚未有中選的 take 或渲染檔")
                else:
                    errors.append(f"[{tid}/{cid}] 缺少 source 或 generator_ref")
                continue
            if not src.exists():
                errors.append(f"[{tid}/{cid}] 找不到素材檔：{src}")
                continue
            d = clip_timeline_dur(c, src)
            if d <= 0:
                errors.append(f"[{tid}/{cid}] 片段長度 <= 0（in/out 或 duration 有誤）")
                continue
            ts = float(c.get("timeline_start", 0.0))
            te = ts + d
            if tid.startswith("V1"):
                v1_spans.append((ts, te, cid, c))
            elif tid.startswith("V2"):
                v2_spans.append((ts, te, cid))

            # HDR 檢查
            if c.get("source") and cat_hdr.get(c["source"], False) and not c.get("hdr_to_sdr", False):
                warns.append(f"[{tid}/{cid}] 來源為 HDR 素材（{c['source']}），建議設 hdr_to_sdr: true 防發灰過曝")

            # 節奏上限檢查
            if max_shot and tid.startswith("V1") and d > float(max_shot):
                warns.append(f"[{tid}/{cid}] 鏡頭長 {d:.1f}s 超過目標節奏上限 {max_shot}s（可考慮切 B-roll 或換景別）")

            # V1 相鄰同景別跳切檢查（若未被 V2 B-roll 遮住）
            if tid.startswith("V1") and prev is not None:
                p_cid, p_c, p_te = prev
                if abs(ts - p_te) < 0.08:
                    same_sz = c.get("shot_size") and c.get("shot_size") == p_c.get("shot_size")
                    same_src = c.get("source") and c.get("source") == p_c.get("source")
                    if same_sz and same_src:
                        warns.append(f"[跳切風險 {p_cid}→{cid}] 連續兩鏡皆為同來源＋同景別 {c['shot_size']}，建議改換景別、插 B-roll 或微放大 115%")
            prev = (cid, c, te)

    # 檢查 V1 時間軸空洞（沒有被 V2 蓋住的純黑空洞）
    v1_spans.sort(key=lambda x: x[0])
    for (s1, e1, id1, _), (s2, e2, id2, _) in zip(v1_spans, v1_spans[1:]):
        if s2 - e1 > 0.08:
            covered = any(bs <= e1 + 0.04 and be >= s2 - 0.04 for bs, be, _ in v2_spans)
            if not covered:
                warns.append(f"[黑幀空洞] V1 在 {id1}({e1:.2f}s) 與 {id2}({s2:.2f}s) 之間有 {s2 - e1:.2f}s 未覆蓋空隙")

    # 檢查音軌素材
    for tr in doc.get("audio_tracks", []):
        tid = tr.get("id", "?")
        if tr.get("type") == "music" and tr.get("file"):
            mf = resolve_asset(proj, tr["file"])
            if not mf.exists():
                errors.append(f"[{tid}] 找不到配樂檔：{tr['file']}")
        for idx, c in enumerate(tr.get("clips", []), 1):
            if c.get("sfx_id"):
                sf = sfx_map.get(c["sfx_id"])
                if not sf or not sf.exists():
                    errors.append(f"[{tid}/#{idx}] 找不到 sfx_id '{c['sfx_id']}'（請檢查 _library/sfx/index.tsv）")
            elif c.get("source") or c.get("file"):
                f = resolve_asset(proj, c.get("source") or c.get("file"))
                if not f.exists():
                    errors.append(f"[{tid}/#{idx}] 找不到音訊來源：{f}")

    total = timeline_total_duration(proj, doc)
    print(f"=== Timeline Lint：{tl_path.relative_to(proj)}（總長 {total:.2f}s）===")
    print(f"錯誤：{len(errors)} 個｜警告：{len(warns)} 個")
    for e in errors:
        print(f"  [ERROR] {e}")
    for w in warns:
        print(f"  [WARN]  {w}")
    if not errors and not warns:
        print("  全部檢查通過！")
    if errors:
        sys.exit(1)


# ---------- render ----------
def build_hdr_vf(hdr_to_sdr: bool) -> str:
    if not hdr_to_sdr:
        return ""
    if has_ffmpeg_filter("zscale") and has_ffmpeg_filter("tonemap"):
        return "zscale=t=linear:npl=100,format=gbrpf32le,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
    return "eq=contrast=1.04:saturation=1.05"


def framing_vf(mode: str, w: int, h: int, bg: str = "#000000") -> str:
    if mode == "contain":
        return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={bg},setsar=1"
    if mode == "letterbox":
        return f"scale={w}:-2,pad={w}:{h}:0:(oh-ih)/2:color={bg},setsar=1"
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"


def render_vclip_cache(proj: Path, clip: dict, src: Path, w: int, h: int, fps: int, proxy: bool) -> Path:
    """把單顆視訊片段標準化快取至 01_clips/（支援變速、HDR→SDR、縮放裁切與 Proxy）。"""
    clips_dir = proj / "01_clips"
    clips_dir.mkdir(exist_ok=True)
    speed = float(clip.get("speed", 1.0)) or 1.0
    tin = float(clip.get("in", 0.0))
    d = clip_timeline_dur(clip, src)
    raw_d = d * speed
    framing = clip.get("framing", "cover")
    hdr = bool(clip.get("hdr_to_sdr", False))
    is_img = src.suffix.lower() in IMAGE_EXT

    sig_obj = {
        "src": str(src), "mtime": int(src.stat().st_mtime),
        "in": tin, "d": round(d, 4), "sp": speed, "w": w, "h": h, "fps": fps,
        "framing": framing, "hdr": hdr, "proxy": proxy,
    }
    key = hashlib.sha256(json.dumps(sig_obj, sort_keys=True).encode()).hexdigest()[:12]
    dst = clips_dir / f"tl_{clip.get('id', 'c')}_{key}.mkv"
    if dst.exists():
        return dst

    tmp = dst.with_suffix(".part.mkv")
    tmp.unlink(missing_ok=True)
    vf_parts = []
    if not is_img and abs(speed - 1.0) > 1e-4:
        vf_parts.append(f"setpts=PTS/{speed:g}")
    vf_parts.append(f"fps={fps}")
    hdr_vf = build_hdr_vf(hdr)
    if hdr_vf:
        vf_parts.append(hdr_vf)
    vf_parts.append(framing_vf(framing, w, h))

    crf = "26" if proxy else "16"
    preset = "ultrafast" if proxy else "veryfast"
    if is_img:
        cmd = [
            "ffmpeg", "-n", "-v", "error", "-loop", "1", "-framerate", str(fps), "-t", f"{d:.4f}", "-i", str(src),
            "-vf", ",".join(vf_parts),
            "-c:v", "libx264", "-crf", crf, "-preset", preset, "-pix_fmt", "yuv420p", "-an", str(tmp),
        ]
    else:
        cmd = [
            "ffmpeg", "-n", "-v", "error", "-ss", f"{tin:.4f}", "-t", f"{raw_d:.4f}", "-i", str(src),
            "-t", f"{d:.4f}", "-vf", ",".join(vf_parts),
            "-c:v", "libx264", "-crf", crf, "-preset", preset, "-pix_fmt", "yuv420p", "-an", str(tmp),
        ]
    run(cmd)
    tmp.rename(dst)
    return dst


def measure_lufs(src: Path, eq_af: str = "") -> float:
    af = f"{eq_af},ebur128" if eq_af else "ebur128"
    r = run(["ffmpeg", "-v", "info", "-i", str(src), "-vn", "-af", af, "-f", "null", "-"], check=False)
    hits = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(hits[-1]) if hits else -16.0


def pos_expr(val, axis: str) -> str:
    if val is None:
        return "0"
    if isinstance(val, (int, float)):
        return f"{val:g}"
    if val == "center":
        return "(W-w)/2" if axis == "x" else "(H-h)/2"
    return str(val)


def cmd_render(a):
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    o = doc.get("output", {})
    w = int(o.get("width", 1080))
    h = int(o.get("height", 1920))
    fps = int(o.get("fps", 30))
    if a.proxy:
        w, h = w // 2, h // 2
    peak = 10 ** (float(o.get("true_peak_db", -1.5)) / 20.0)
    total = timeline_total_duration(proj, doc)
    if total <= 0:
        die("timeline.json 總長度為 0")

    exports = proj / "05_exports"
    exports.mkdir(exist_ok=True)
    out = exports / f"{a.name}.mp4"
    if out.exists():
        die(f"{out} 已存在，請換新版本號（不覆蓋舊版）")

    # 1. 準備視訊軌（V1 / V2 標準化快取，V3 保留原透明層）
    v_tracks = doc.get("video_tracks", [])
    v1_jobs, v2_jobs, v3_items = [], [], []
    for tr in v_tracks:
        tid = tr.get("id", "")
        ttype = tr.get("type", "")
        for c in sorted(tr.get("clips", []), key=lambda x: float(x.get("timeline_start", 0.0))):
            src = resolve_clip_source(proj, c, doc)
            if not src or not src.exists():
                die(f"找不到視訊素材：{c}")
            d = clip_timeline_dur(c, src)
            if tid.startswith("V3") or ttype == "overlay":
                v3_items.append((c, src, d))
            elif tid.startswith("V2") or ttype == "broll":
                v2_jobs.append((c, src, d))
            else:
                v1_jobs.append((c, src, d))

    with ThreadPoolExecutor(4) as ex:
        v1_files = list(ex.map(lambda j: render_vclip_cache(proj, j[0], j[1], w, h, fps, a.proxy), v1_jobs))
        v2_files = list(ex.map(lambda j: render_vclip_cache(proj, j[0], j[1], w, h, fps, a.proxy), v2_jobs))

    with tempfile.TemporaryDirectory(prefix="tl-render-") as tmp:
        tmp = Path(tmp)
        # 2. 合成視訊軌（底層黑畫布 → V1（含轉場或定位）→ V2 B-Roll → V3 透明疊加層）
        v_inputs = ["-f", "lavfi", "-i", f"color=c=black:s={w}x{h}:r={fps}:d={total:.4f}"]
        v_chain = []
        last_v = "0:v"
        in_idx = 1

        # V1 若有連續 xfade 轉場則先做成一條 V1 串流，否則直接依 timeline_start 精準鋪上底布
        has_v1_xfade = any(c.get("transition_in") for c, _, _ in v1_jobs[1:])
        if has_v1_xfade and len(v1_jobs) >= 2:
            v1_base_idx = in_idx
            for f in v1_files:
                v_inputs += ["-i", str(f)]
                in_idx += 1
            cur_label = f"{v1_base_idx}:v"
            cur_end = v1_jobs[0][2]
            for k in range(1, len(v1_jobs)):
                tr_spec = v1_jobs[k][0].get("transition_in") or {}
                tr_type = XFADE_MAP.get(tr_spec.get("type", "dissolve"), "fade")
                tr_dur = min(float(tr_spec.get("dur", 0.2)), v1_jobs[k][2] / 2, cur_end / 2)
                off = max(0.0, cur_end - tr_dur)
                nxt = f"vx{k}"
                v_chain.append(f"[{cur_label}][{v1_base_idx + k}:v]xfade=transition={tr_type}:duration={tr_dur:.3f}:offset={off:.3f}[{nxt}]")
                cur_label = nxt
                cur_end = off + v1_jobs[k][2]
            start0 = float(v1_jobs[0][0].get("timeline_start", 0.0))
            v_chain.append(f"[{cur_label}]setpts=PTS+{start0:.4f}/TB[v1all]")
            v_chain.append(f"[{last_v}][v1all]overlay=0:0:eof_action=pass[v1out]")
            last_v = "v1out"
        else:
            for (c, _, d), f in zip(v1_jobs, v1_files):
                ts = float(c.get("timeline_start", 0.0))
                v_inputs += ["-i", str(f)]
                v_chain.append(f"[{in_idx}:v]setpts=PTS+{ts:.4f}/TB[v1_{in_idx}]")
                v_chain.append(f"[{last_v}][v1_{in_idx}]overlay=0:0:eof_action=pass:enable='between(t,{ts:.4f},{ts + d:.4f})'[vo_{in_idx}]")
                last_v = f"vo_{in_idx}"
                in_idx += 1

        # V2 B-Roll / Cutaway
        for (c, _, d), f in zip(v2_jobs, v2_files):
            ts = float(c.get("timeline_start", 0.0))
            fade = float(c.get("fade", 0.0))
            v_inputs += ["-i", str(f)]
            ops = ["format=rgba"] if fade > 0 else []
            if fade > 0:
                fd = min(fade, d / 2)
                ops += [f"fade=t=in:st=0:d={fd:.3f}:alpha=1", f"fade=t=out:st={max(0.0, d - fd):.3f}:d={fd:.3f}:alpha=1"]
            ops.append(f"setpts=PTS+{ts:.4f}/TB")
            v_chain.append(f"[{in_idx}:v]{','.join(ops)}[v2_{in_idx}]")
            v_chain.append(f"[{last_v}][v2_{in_idx}]overlay=0:0:eof_action=pass:enable='between(t,{ts:.4f},{ts + d:.4f})'[vo_{in_idx}]")
            last_v = f"vo_{in_idx}"
            in_idx += 1

        # V3 透明動畫／圖片資訊卡疊加
        for c, src, d in v3_items:
            ts = float(c.get("timeline_start", 0.0))
            is_img = src.suffix.lower() in IMAGE_EXT
            fade = float(c.get("fade", 0.25 if is_img else 0.0))
            if is_img:
                v_inputs += ["-loop", "1", "-framerate", str(fps), "-t", f"{d:.4f}", "-i", str(src)]
                ops = ["format=rgba"]
            else:
                v_inputs += ["-i", str(src)]
                ops = ["format=rgba"] if fade > 0 or a.proxy else []
            scale_factor = 0.5 if a.proxy else 1.0
            if c.get("width"):
                ops.append(f"scale={max(2, int(round(int(c['width']) * scale_factor)))}:-1:flags=lanczos")
            elif a.proxy and not is_img:
                ops.append(f"scale={w}:{h}:force_original_aspect_ratio=decrease")
            if fade > 0:
                fd = min(fade, d / 2)
                ops += [f"fade=t=in:st=0:d={fd:.3f}:alpha=1", f"fade=t=out:st={max(0.0, d - fd):.3f}:d={fd:.3f}:alpha=1"]
            ops.append(f"setpts=PTS+{ts:.4f}/TB")
            x = pos_expr(round(c["x"] * scale_factor) if isinstance(c.get("x"), (int, float)) else c.get("x", "center" if is_img else 0), "x")
            y = pos_expr(round(c["y"] * scale_factor) if isinstance(c.get("y"), (int, float)) else c.get("y", "center" if is_img else 0), "y")
            v_chain.append(f"[{in_idx}:v]{','.join(ops)}[v3_{in_idx}]")
            v_chain.append(f"[{last_v}][v3_{in_idx}]overlay={x}:{y}:eof_action=pass:enable='between(t,{ts:.4f},{ts + d:.4f})'[vo_{in_idx}]")
            last_v = f"vo_{in_idx}"
            in_idx += 1

        v_only = tmp / "video.mp4"
        crf = "26" if a.proxy else "18"
        preset = "ultrafast" if a.proxy else "medium"
        if v_chain:
            run([
                "ffmpeg", "-y", "-v", "error", *v_inputs,
                "-filter_complex", ";".join(v_chain), "-map", f"[{last_v}]",
                "-t", f"{total:.4f}", "-c:v", o.get("vcodec", "libx264"), "-crf", crf,
                "-preset", preset, "-pix_fmt", "yuv420p", "-r", str(fps), "-an", str(v_only),
            ])
        else:
            run([
                "ffmpeg", "-y", "-v", "error", *v_inputs,
                "-t", f"{total:.4f}", "-c:v", o.get("vcodec", "libx264"), "-crf", crf,
                "-preset", preset, "-pix_fmt", "yuv420p", "-r", str(fps), "-an", str(v_only),
            ])

        # 3. 合成多軌音訊（A1 人聲 / A2 環境音 / A3 SFX / A4 配樂含 ducking）
        sfx_map = load_sfx_index()
        lufs_cache = {}
        a_inputs = ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={total:.4f}"]
        a_chain = []
        voice_labels, other_labels = [], []
        music_spec = None
        ain = 1

        for tr in doc.get("audio_tracks", []):
            ttype = tr.get("type") or (
                "voice" if tr.get("id", "").startswith("A1")
                else "ambience" if tr.get("id", "").startswith("A2")
                else "sfx" if tr.get("id", "").startswith("A3")
                else "music" if tr.get("id", "").startswith("A4")
                else "other"
            )
            if ttype == "music" and tr.get("file"):
                music_spec = tr
                continue
            for c in tr.get("clips", []):
                if ttype == "sfx":
                    sf = resolve_asset(proj, c["file"]) if c.get("file") else sfx_map.get(c.get("sfx_id", ""))
                    if not sf or not sf.exists():
                        die(f"找不到音效：{c}")
                    at = max(0.0, float(c.get("timeline_start", c.get("at", 0.0))))
                    db = float(c.get("volume_db", c.get("db", -10.0)))
                    ms = int(round(at * 1000))
                    a_inputs += ["-i", str(sf)]
                    ops = ["aresample=48000", "aformat=channel_layouts=stereo", f"volume={db:.1f}dB", f"adelay={ms}|{ms}"]
                    a_chain.append(f"[{ain}:a]{','.join(ops)}[ax{ain}]")
                    other_labels.append(f"[ax{ain}]")
                    ain += 1
                    continue

                src = resolve_asset(proj, c["source"])
                if not src.exists() or not has_audio_stream(src):
                    continue
                tin = float(c.get("in", 0.0))
                speed = float(c.get("speed", 1.0)) or 1.0
                d = clip_timeline_dur(c, src)
                raw_d = d * speed
                ts = max(0.0, float(c.get("timeline_start", 0.0)))
                ms = int(round(ts * 1000))
                a_inputs += ["-ss", f"{tin:.4f}", "-t", f"{raw_d:.4f}", "-i", str(src)]
                ops = ["aresample=48000", "aformat=channel_layouts=stereo"]
                if ttype == "voice":
                    eq_name = c.get("voice_eq", "mild")
                    eq_af = VOICE_EQ.get(eq_name, eq_name)
                    if eq_af:
                        ops.append(eq_af)
                    target_lufs = float(c.get("lufs", -16.0))
                    ck = (str(src), eq_af)
                    if ck not in lufs_cache:
                        lufs_cache[ck] = measure_lufs(src, eq_af)
                    gain = target_lufs - lufs_cache[ck]
                    ops.append(f"volume={gain:.2f}dB")
                else:
                    db = float(c.get("volume_db", -18.0))
                    ops.append(f"volume={db:.1f}dB")
                at_f = atempo_chain(speed)
                if at_f:
                    ops.append(at_f)
                fd = min(0.015 if ttype == "voice" else 0.12, d / 3)
                ops += [f"atrim=0:{d:.4f}", "asetpts=PTS-STARTPTS", f"afade=t=in:d={fd:.3f}", f"afade=t=out:st={max(0.0, d - fd):.4f}:d={fd:.3f}", f"adelay={ms}|{ms}"]
                a_chain.append(f"[{ain}:a]{','.join(ops)}[ax{ain}]")
                (voice_labels if ttype == "voice" else other_labels).append(f"[ax{ain}]")
                ain += 1

        # 合併人聲軌
        if voice_labels:
            a_chain.append(f"[0:a]{''.join(voice_labels)}amix=inputs={len(voice_labels) + 1}:duration=first:dropout_transition=0:normalize=0[vbus]")
        else:
            a_chain.append("[0:a]anull[vbus]")

        final_buses = ["[vbus]"] + other_labels
        if music_spec:
            bgm = resolve_asset(proj, music_spec["file"])
            if not bgm.exists():
                die(f"找不到配樂檔：{bgm}")
            a_inputs += ["-stream_loop", "-1", "-i", str(bgm)]
            vol = float(music_spec.get("volume_db", -20.0))
            fade = min(float(music_spec.get("fade_out_sec", 1.5)), total)
            duck = bool(music_spec.get("duck_under_voice", True)) and bool(voice_labels)
            a_chain.append(f"[{ain}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.4f},asetpts=PTS-STARTPTS,volume={vol:.1f}dB[bgm0]")
            if duck:
                a_chain.append("[vbus]asplit=2[vbus_out][vbus_sc]")
                a_chain.append("[bgm0][vbus_sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=400[bgm1]")
                final_buses[0] = "[vbus_out]"
            else:
                a_chain.append("[bgm0]anull[bgm1]")
            if fade > 0:
                a_chain.append(f"[bgm1]afade=t=out:st={max(0.0, total - fade):.4f}:d={fade:.4f}[bgm]")
            else:
                a_chain.append("[bgm1]anull[bgm]")
            final_buses.append("[bgm]")

        a_chain.append(
            f"{''.join(final_buses)}amix=inputs={len(final_buses)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit={peak:.3f}:level=disabled[aout]"
        )
        a_only = tmp / "audio.m4a"
        run([
            "ffmpeg", "-y", "-v", "error", *a_inputs,
            "-filter_complex", ";".join(a_chain), "-map", "[aout]",
            "-t", f"{total:.4f}", "-c:a", o.get("acodec", "aac"), "-b:a", "192k", str(a_only),
        ])

        # 4. 原子寫入最終成片
        part = out.with_name(out.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        run([
            "ffmpeg", "-n", "-v", "error", "-i", str(v_only), "-i", str(a_only),
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart", str(part),
        ])
        part.rename(out)

    tag = "Proxy 快剪" if a.proxy else "正式多軌成片"
    print(f"完成{tag}：{out.relative_to(proj)}（{media_duration(out):.2f}s，{w}x{h} {fps}fps）")


# ---------- qa-strip ----------
def cmd_qa_strip(a):
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    video = proj / "05_exports" / f"{a.name}.mp4"
    if not video.exists():
        die(f"找不到成片：{video}")
    total = media_duration(video)

    cuts = set()
    for tr in doc.get("video_tracks", []):
        if tr.get("id", "").startswith(("V1", "V2")) or tr.get("type") in ("main", "broll"):
            for c in tr.get("clips", []):
                ts = float(c.get("timeline_start", 0.0))
                src = resolve_clip_source(proj, c, doc)
                d = clip_timeline_dur(c, src)
                if 0.2 <= ts <= total - 0.2:
                    cuts.add(round(ts, 3))
                if 0.2 <= ts + d <= total - 0.2:
                    cuts.add(round(ts + d, 3))
    cuts = sorted(cuts)
    if not cuts:
        die("時間軸中沒有內部切點可供抽幀")

    out_dir = Path(tempfile.mkdtemp(prefix="tl-qa-"))
    args = ["magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc"]
    for idx, t in enumerate(cuts, 1):
        for tag, off in (("前", -0.12), ("後", 0.12)):
            at = min(max(0.0, t + off), max(0.0, total - 0.02))
            f = out_dir / f"c{idx:03d}_{tag}.png"
            run(["ffmpeg", "-n", "-v", "error", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=240:-2", str(f)])
            args += ["-label", f"#{idx} {t:.2f}s ({tag})", str(f)]
    sheet = out_dir / "cut_qa_strip.png"
    run(args + ["-tile", "4x", "-geometry", "+6+6", "-background", "#18181b", "-fill", "#ffffff", "-pointsize", "16", str(sheet)])
    print(f"跨鏡連續性品管條（{len(cuts)} 個切點）：{sheet}")


# ---------- export-fcpxml ----------
def sec_to_fcp(sec: float, fps: int) -> str:
    frames = int(round(sec * fps))
    return f"{frames}/{fps}s"


def cmd_export_fcpxml(a):
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    o = doc.get("output", {})
    w, h, fps = int(o.get("width", 1080)), int(o.get("height", 1920)), int(o.get("fps", 30))
    total = timeline_total_duration(proj, doc)
    sfx_map = load_sfx_index()

    root = ET.Element("fcpxml", version="1.10")
    res = ET.SubElement(root, "resources")
    ET.SubElement(res, "format", id="r1", name=f"FFVideoFormat{w}x{h}p{fps}",
                  frameDuration=f"1/{fps}s", width=str(w), height=str(h))

    asset_ids = {}

    def reg_asset(path: Path) -> str:
        ap = path.resolve()
        key = str(ap)
        if key not in asset_ids:
            aid = f"r{len(asset_ids) + 2}"
            asset_ids[key] = aid
            is_img = ap.suffix.lower() in IMAGE_EXT
            dur = 10.0 if is_img else max(0.1, media_duration(ap))
            has_a = False if is_img else has_audio_stream(ap)
            attrs = {
                "id": aid,
                "name": ap.name,
                "start": "0s",
                "duration": sec_to_fcp(dur, fps),
                "hasVideo": "0" if ap.suffix.lower() in {".mp3", ".wav", ".m4a", ".aac"} else "1",
                "hasAudio": "1" if has_a or ap.suffix.lower() in {".mp3", ".wav", ".m4a", ".aac"} else "0",
            }
            if attrs["hasVideo"] == "1":
                attrs["format"] = "r1"
            el = ET.SubElement(res, "asset", **attrs)
            ET.SubElement(el, "media-rep", kind="original-media", src="file://" + quote(str(ap)))
        return asset_ids[key]

    lib = ET.SubElement(root, "library")
    evt = ET.SubElement(lib, "event", name=proj.name)
    prj = ET.SubElement(evt, "project", name=f"{proj.name}_edit")
    seq = ET.SubElement(prj, "sequence", format="r1", duration=sec_to_fcp(total, fps), tcStart="0s", tcFormat="NDF")
    spine = ET.SubElement(seq, "spine")

    # 主軌 V1 放 spine（空洞補 <gap>），V2/V3/音軌掛為 connected clips（lane >0 視訊、<0 音訊）
    v1_clips, connected = [], []
    for tr in doc.get("video_tracks", []):
        tid = tr.get("id", "")
        lane = 0 if tid.startswith("V1") else (1 if tid.startswith("V2") else 2)
        for c in tr.get("clips", []):
            src = resolve_clip_source(proj, c, doc)
            if not src or not src.exists():
                continue
            d = clip_timeline_dur(c, src)
            item = (float(c.get("timeline_start", 0.0)), d, float(c.get("in", 0.0)), src, c.get("id", src.stem), lane)
            (v1_clips if lane == 0 else connected).append(item)

    for tr in doc.get("audio_tracks", []):
        tid = tr.get("id", "")
        lane = -1 if tid.startswith("A1") else (-2 if tid.startswith("A2") else (-3 if tid.startswith("A3") else -4))
        if tr.get("type") == "music" and tr.get("file"):
            mf = resolve_asset(proj, tr["file"])
            if mf.exists():
                connected.append((0.0, total, 0.0, mf, mf.stem, lane))
            continue
        for c in tr.get("clips", []):
            if c.get("sfx_id"):
                sf = sfx_map.get(c["sfx_id"])
                if sf and sf.exists():
                    connected.append((float(c.get("timeline_start", 0.0)), media_duration(sf), 0.0, sf, c["sfx_id"], lane))
            elif c.get("source"):
                sf = resolve_asset(proj, c["source"])
                if sf.exists():
                    d = clip_timeline_dur(c, sf)
                    connected.append((float(c.get("timeline_start", 0.0)), d, float(c.get("in", 0.0)), sf, c.get("id", sf.stem), lane))

    v1_clips.sort(key=lambda x: x[0])
    cur = 0.0
    anchor_el = None
    for ts, d, tin, src, name, _ in v1_clips:
        if ts - cur > 0.02:
            g = ET.SubElement(spine, "gap", name="Gap", offset=sec_to_fcp(cur, fps), duration=sec_to_fcp(ts - cur, fps), start="0s")
            if anchor_el is None:
                anchor_el = g
            cur = ts
        aid = reg_asset(src)
        el = ET.SubElement(spine, "asset-clip", ref=aid, name=name,
                           offset=sec_to_fcp(cur, fps), duration=sec_to_fcp(d, fps), start=sec_to_fcp(tin, fps))
        if anchor_el is None:
            anchor_el = el
        cur += d
    if anchor_el is None:
        anchor_el = ET.SubElement(spine, "gap", name="Base", offset="0s", duration=sec_to_fcp(max(1.0, total), fps), start="0s")

    for ts, d, tin, src, name, lane in sorted(connected, key=lambda x: (x[5], x[0])):
        aid = reg_asset(src)
        ET.SubElement(anchor_el, "asset-clip", ref=aid, name=name, lane=str(lane),
                      offset=sec_to_fcp(ts, fps), duration=sec_to_fcp(d, fps), start=sec_to_fcp(tin, fps))

    xml_str = minidom.parseString(ET.tostring(root, encoding="utf-8")).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    out = Path(a.out) if a.out else (proj / "05_exports" / "edit.fcpxml")
    if not out.is_absolute():
        out = proj / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(xml_str, encoding="utf-8")
    print(f"已匯出專業剪輯軟體逃生門：{out.relative_to(proj)}（{len(asset_ids)} 個素材資源，可直接匯入 DaVinci Resolve / Final Cut Pro）")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    ft = sp.add_parser("from-talkcut", help="由 剪輯表.csv 升級產出多軌 timeline.json")
    ft.add_argument("project")
    ft.add_argument("--out", help="輸出路徑（預設 04_edit/timeline.json）")
    ft.set_defaults(fn=cmd_from_talkcut)

    ln = sp.add_parser("lint", help="剪輯文法與技術靜態檢查")
    ln.add_argument("project")
    ln.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json）")
    ln.set_defaults(fn=cmd_lint)

    rn = sp.add_parser("render", help="多軌聲畫解耦渲染（支援 --proxy 秒出快剪）")
    rn.add_argument("project")
    rn.add_argument("name", help="輸出成片檔名（不含 .mp4，如 v01_proxy）")
    rn.add_argument("--proxy", action="store_true", help="540x960 ultrafast 秒出節奏預覽版")
    rn.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json）")
    rn.set_defaults(fn=cmd_render)

    qa = sp.add_parser("qa-strip", help="抽切點前後幀拼成跨鏡連續性品管對比條")
    qa.add_argument("project")
    qa.add_argument("name", help="05_exports/ 下的成片名（不含 .mp4）")
    qa.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json）")
    qa.set_defaults(fn=cmd_qa_strip)

    ex = sp.add_parser("export-fcpxml", help="匯出標準 FCPXML v1.10 供 DaVinci Resolve / FCP 接手")
    ex.add_argument("project")
    ex.add_argument("--out", help="輸出路徑（預設 05_exports/edit.fcpxml）")
    ex.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json）")
    ex.set_defaults(fn=cmd_export_fcpxml)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
