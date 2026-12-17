#!/usr/bin/env python3
"""remotion_adapter：Lucis Studio 的 Remotion 特效、動態字幕與 Master Compositor 調度適配器。

子指令：
  remotion_adapter.py resolve-anchors <專案> [--timeline 04_edit/timeline.json]
      將 timeline.json 中的 anchor_word（對照 words.json）與 anchor_beat（對照 beats.json）自動換算為精準秒數。
  remotion_adapter.py still <專案> --gen <id> [--frame 30] [--timeline 04_edit/timeline.json]
      呼叫 Remotion 渲染單幀預覽；若綁定手繪 sketch_ref，自動拼出「左：手繪分鏡／右：Remotion 單幀」對比圖。
  remotion_adapter.py render-overlay <專案> --gen <id> [--timeline 04_edit/timeline.json]
      輸出透明 ProRes 4444 .mov（alpha 通道）至 02_graphics/<gen_id>/renders/ 並寫回 timeline.json。
  remotion_adapter.py render-subtitles <專案> [--style pop|neon|clean] [--accent #FFD84D] [--top-y 1380]
      讀取 04_edit/words.json，輸出全片透明 ProRes 4444 誇張動態字幕軌。
  remotion_adapter.py render-master <專案> <vNN_描述> [--timeline 04_edit/timeline.json]
      啟動本機唯讀靜態檔伺服器（支援 Range 串流，不複製 00_raw），由 Remotion MasterComposition 全片合成 MP4。
  remotion_adapter.py layout-qa <專案> [--gen <id> | --subtitles | --master] [--frames 15,45]
      啟動 DOM 排版自動探針（OUT 安全區越界／CLIP 裁切／SPILL 溢出／OVERLAP 重疊），強制 0 誤報才放行全片渲染。
  remotion_adapter.py studio <專案> [--timeline 04_edit/timeline.json] [--port 3123] [--open]
      開 Remotion Studio 即時預覽全片各層（不匯出、不寫入專案）；沒有 timeline.json 的口播案自動由 剪輯表.csv 推導。
      執行期間監看 04_edit/ 的規格檔，一有變動就重組 props，Studio 畫面自動更新。
"""
import argparse, hashlib, http.server, json, mimetypes, os, re, socketserver, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
REMOTION_DIR = ROOT / "scripts" / "remotion"
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, cwd=None, check=True):
    return subprocess.run(cmd, cwd=cwd, check=check, text=True, capture_output=True)


def ensure_remotion_installed():
    cli = REMOTION_DIR / "node_modules" / ".bin" / "remotion"
    if not cli.exists():
        die(f"Remotion 尚未安裝，請先在 {REMOTION_DIR} 執行 npm install")
    return cli


def resolve_project(arg):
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


def media_duration(path: Path) -> float:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(r.stdout.strip() or 0.0)


# ---------- Range-aware local read-only HTTP server for Remotion ----------
def start_asset_server(proj: Path, cache: Path | None = None):
    """在 127.0.0.1 隨機埠啟動唯讀檔案伺服器（支援 /proj/*、/lib/*、選用的 /cache/* 及 HTTP Range），供 Remotion 零複製串流素材。"""
    proj_root = proj.resolve()
    lib_root = (ROOT / "_library").resolve()
    cache_root = cache.resolve() if cache else None

    class RangeHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def resolve_local(self) -> Path | None:
            rel = unquote(self.path.split("?", 1)[0])
            if rel.startswith("/proj/"):
                cand = (proj_root / rel[len("/proj/"):]).resolve()
                return cand if cand.is_relative_to(proj_root) and cand.is_file() else None
            if rel.startswith("/lib/"):
                cand = (lib_root / rel[len("/lib/"):]).resolve()
                return cand if cand.is_relative_to(lib_root) and cand.is_file() else None
            if cache_root and rel.startswith("/cache/"):
                cand = (cache_root / rel[len("/cache/"):]).resolve()
                return cand if cand.is_relative_to(cache_root) and cand.is_file() else None
            return None

        def do_HEAD(self):
            self._serve(head_only=True)

        def do_GET(self):
            self._serve(head_only=False)

        def _serve(self, head_only: bool):
            f = self.resolve_local()
            if not f:
                self.send_error(404)
                return
            size = f.stat().st_size
            ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            status = 200
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)", rng)
                if m:
                    if m.group(1):
                        start = int(m.group(1))
                    if m.group(2):
                        end = min(size - 1, int(m.group(2)))
                    status = 206
            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(length))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            if head_only:
                return
            with f.open("rb") as fh:
                fh.seek(start)
                rem = length
                while rem > 0:
                    chunk = fh.read(min(65536, rem))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except BrokenPipeError:
                        break
                    rem -= len(chunk)

    class ThreadedTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True

    srv = ThreadedTCPServer(("127.0.0.1", 0), RangeHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}"


def to_asset_url(base_url: str, proj: Path, rel: str) -> str:
    p = Path(rel)
    if not p.is_absolute():
        p = (proj / rel).resolve() if (proj / rel).exists() else (ROOT / rel).resolve()
    else:
        p = p.resolve()
    proj_r = proj.resolve()
    lib_r = (ROOT / "_library").resolve()
    if p.is_relative_to(proj_r):
        return f"{base_url}/proj/{p.relative_to(proj_r).as_posix()}"
    if p.is_relative_to(lib_r):
        return f"{base_url}/lib/{p.relative_to(lib_r).as_posix()}"
    die(f"素材路徑不在專案或 _library 範圍內：{p}")


# ---------- resolve-anchors ----------
def find_word_time(words: list[dict], phrase: str, occurrence: int = 1) -> float | None:
    target = "".join(c for c in phrase.lower() if c.isalnum())
    if not target:
        return None
    full = ""
    char_starts = []
    for w in words:
        for ch in w["word"].lower():
            if ch.isalnum():
                full += ch
                char_starts.append(w["start"])
    pos = -1
    start = 0
    for _ in range(max(1, occurrence)):
        pos = full.find(target, start)
        if pos < 0:
            return None
        start = pos + 1
    return char_starts[pos]


def cmd_resolve_anchors(a):
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    words_path = proj / "04_edit" / "words.json"
    beats_path = proj / "04_edit" / "beats.json"
    words = json.loads(words_path.read_text(encoding="utf-8")).get("words", []) if words_path.exists() else []
    beats_doc = json.loads(beats_path.read_text(encoding="utf-8")) if beats_path.exists() else {}

    updated = 0
    for tr_key in ("video_tracks", "audio_tracks"):
        for tr in doc.get(tr_key, []):
            for c in tr.get("clips", []):
                if c.get("anchor_word"):
                    if not words:
                        die("使用 anchor_word 但找不到 04_edit/words.json，請先執行 talkcut align")
                    t = find_word_time(words, c["anchor_word"], int(c.get("anchor_occurrence", 1)))
                    if t is None:
                        die(f"在 words.json 找不到 anchor_word：'{c['anchor_word']}'")
                    off = float(c.get("anchor_offset", 0.0))
                    c["timeline_start"] = round(max(0.0, t + off), 3)
                    updated += 1
                elif c.get("anchor_beat") is not None:
                    b_list = beats_doc.get("strong_beats" if c.get("anchor_strong_beat") else "beats", [])
                    idx = int(c["anchor_beat"])
                    if idx < 0 or idx >= len(b_list):
                        die(f"anchor_beat {idx} 超出 beats.json 範圍（共 {len(b_list)} 個）")
                    off = float(c.get("anchor_offset", 0.0))
                    c["timeline_start"] = round(max(0.0, b_list[idx] + off), 3)
                    updated += 1

    tl_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"錨點解析完成：{tl_path.relative_to(proj)}（更新 {updated} 個時間錨點）")


# ---------- still ----------
def cmd_still(a):
    cli = ensure_remotion_installed()
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "remotion":
        die(f"找不到 Remotion generator '{a.gen}'")

    comp = gen.get("composition", "StatBurst3D")
    props = dict(gen.get("props") or {})
    props.setdefault("fps", (doc.get("output") or {}).get("fps", 30))
    props.setdefault("durationSec", float(gen.get("duration", 3.0)))

    out_dir = proj / "02_graphics" / a.gen / "previews"
    out_dir.mkdir(parents=True, exist_ok=True)
    still_path = out_dir / f"still_f{a.frame:04d}.png"

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(props, tf, ensure_ascii=False)
        props_file = Path(tf.name)
    try:
        r = run([
            str(cli), "still", "src/index.ts", comp, str(still_path),
            f"--frame={a.frame}", f"--props={props_file}", "--image-format=png", "--overwrite",
        ], cwd=REMOTION_DIR, check=False)
        if r.returncode != 0:
            die(f"Remotion still 失敗：\n{r.stderr or r.stdout}")
    finally:
        props_file.unlink(missing_ok=True)

    print(f"Remotion 單幀預覽：{still_path}")
    sketch_rel = gen.get("sketch_ref")
    if sketch_rel:
        sketch = (proj / sketch_rel) if not Path(sketch_rel).is_absolute() else Path(sketch_rel)
        if sketch.exists():
            cmp_path = out_dir / f"compare_f{a.frame:04d}.png"
            run([
                "magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc",
                "-label", "手繪分鏡", str(sketch),
                "-label", f"Remotion ({comp} f{a.frame})", str(still_path),
                "-tile", "2x1", "-geometry", "540x960+12+12",
                "-background", "#18181b", "-fill", "#ffffff", "-pointsize", "24",
                str(cmp_path),
            ])
            print(f"手繪 vs Remotion 左右對比圖：{cmp_path}")


# ---------- render-overlay ----------
def cmd_render_overlay(a):
    cli = ensure_remotion_installed()
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "remotion":
        die(f"找不到 Remotion generator '{a.gen}'")

    comp = gen.get("composition", "StatBurst3D")
    props = dict(gen.get("props") or {})
    props.setdefault("fps", (doc.get("output") or {}).get("fps", 30))
    props.setdefault("durationSec", float(gen.get("duration", 3.0)))

    out_dir = proj / "02_graphics" / a.gen / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{a.gen}.mov"

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(props, tf, ensure_ascii=False)
        props_file = Path(tf.name)
    try:
        r = run([
            str(cli), "render", "src/index.ts", comp, str(out),
            f"--props={props_file}",
            "--codec=prores", "--prores-profile=4444",
            "--image-format=png", "--pixel-format=yuva444p10le", "--overwrite",
        ], cwd=REMOTION_DIR, check=False)
        if r.returncode != 0:
            die(f"Remotion overlay 渲染失敗：\n{r.stderr or r.stdout}")
    finally:
        props_file.unlink(missing_ok=True)

    gen["rendered_file"] = out.relative_to(proj).as_posix()
    tl_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"完成透明疊加動畫：{gen['rendered_file']}（ProRes 4444 alpha，已寫回 timeline.json）")


# ---------- render-subtitles ----------
def cmd_render_subtitles(a):
    cli = ensure_remotion_installed()
    proj = resolve_project(a.project)
    wp = proj / "04_edit" / "words.json"
    if not wp.exists():
        die(f"找不到 {wp}，請先執行 talkcut align 產生 words.json")
    wdoc = json.loads(wp.read_text(encoding="utf-8"))
    out = Path(a.out) if a.out else (proj / "02_graphics" / "kinetic_subtitles" / "renders" / "subtitles.mov")
    if not out.is_absolute():
        out = proj / out
    out.parent.mkdir(parents=True, exist_ok=True)

    props = {
        "cues": wdoc.get("cues", []),
        "words": wdoc.get("words", []),
        "durationSec": float(wdoc.get("duration", 10.0)),
        "fps": a.fps,
        "topY": a.top_y,
        "fontSize": a.font_size,
        "accentColor": a.accent,
        "styleMode": a.style,
        "highlightWords": [s.strip() for s in (a.highlight or "").split(",") if s.strip()],
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(props, tf, ensure_ascii=False)
        props_file = Path(tf.name)
    try:
        r = run([
            str(cli), "render", "src/index.ts", "KineticSubtitlesOnly", str(out),
            f"--props={props_file}",
            "--codec=prores", "--prores-profile=4444",
            "--image-format=png", "--pixel-format=yuva444p10le", "--overwrite",
        ], cwd=REMOTION_DIR, check=False)
        if r.returncode != 0:
            die(f"動態字幕渲染失敗：\n{r.stderr or r.stdout}")
    finally:
        props_file.unlink(missing_ok=True)
    print(f"完成誇張動態字幕軌：{out.relative_to(proj)}（{props['durationSec']:.2f}s，style={a.style}）")


# ---------- render-master / studio 共用：timeline.json → MasterComposition props ----------
def video_codec(path: Path) -> str:
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
             "-of", "csv=p=0", str(path)], check=False)
    return r.stdout.strip()


def preview_proxy(src: Path, cache: Path) -> Path:
    """瀏覽器解不了 ProRes 4444：把透明疊加層轉成帶 alpha 的 VP9 WebM 預覽檔（依來源大小與修改時間快取於暫存目錄）。"""
    st = src.stat()
    key = hashlib.sha256(f"{src}:{st.st_size}:{int(st.st_mtime)}".encode()).hexdigest()[:12]
    out = cache / f"{src.stem}_{key}.webm"
    if out.exists():
        return out
    part = cache / f"{src.stem}_{key}.part.webm"
    part.unlink(missing_ok=True)
    r = run(["ffmpeg", "-n", "-v", "error", "-i", str(src), "-an", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
             "-auto-alt-ref", "0", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "0", "-crf", "34", str(part)],
            check=False)
    if r.returncode != 0:
        die(f"預覽檔轉檔失敗：{src}\n{r.stderr}")
    part.rename(out)
    return out


def build_master_props(proj: Path, doc: dict, base_url: str, preview_cache: Path | None = None) -> dict:
    """把 timeline.json 組成 MasterComposition 的 props。preview_cache 有值時為 Studio 預覽模式：
    缺素材只警告並略過、ProRes 透明疊加層改走 WebM 預覽檔。"""
    fps = int((doc.get("output") or {}).get("fps", 30))
    video_clips, overlay_clips, audio_clips = [], [], []
    total = 0.0

    def pick_src(clip: dict) -> Path | None:
        if clip.get("source"):
            p = Path(clip["source"])
            return p if p.is_absolute() else (proj / p if (proj / p).exists() else ROOT / p)
        gid = clip.get("generator_ref")
        if gid:
            g = (doc.get("generators") or {}).get(gid, {})
            if g.get("rendered_file"):
                return proj / g["rendered_file"]
            for tk in reversed(g.get("takes", [])):
                if tk.get("status") == "selected" and tk.get("file"):
                    return proj / tk["file"]
        return None

    for tr in doc.get("video_tracks", []):
        is_ov = tr.get("id", "").startswith("V3") or tr.get("type") == "overlay"
        for c in tr.get("clips", []):
            ts = float(c.get("timeline_start", 0.0))
            gid = c.get("generator_ref")
            gen = (doc.get("generators") or {}).get(gid) if gid else None
            # 支援直接內聯 Remotion OverlayCard 元件，無需先算中繼 .mov
            if is_ov and gen and gen.get("engine") == "remotion" and not gen.get("rendered_file") and gen.get("composition") == "StatBurst3D":
                dur = float(c.get("duration", gen.get("duration", 3.0)))
                overlay_clips.append({
                    "id": c.get("id", gid),
                    "timeline_start": ts,
                    "duration": dur,
                    "cardProps": gen.get("props") or {},
                })
                total = max(total, ts + dur)
                continue
            src = pick_src(c)
            if not src or not src.exists():
                if preview_cache:
                    print(f"預覽略過（找不到素材）：{c.get('id', '')} {c.get('source') or gid or ''}", flush=True)
                    continue
                die(f"MasterComposition 找不到素材：{c}")
            sp = float(c.get("speed", 1.0)) or 1.0
            if "duration" in c and c["duration"] is not None:
                dur = float(c["duration"])
            elif "in" in c and "out" in c:
                dur = (float(c["out"]) - float(c["in"])) / sp
            else:
                dur = media_duration(src) / sp
            url = to_asset_url(base_url, proj, str(src))
            if preview_cache and is_ov and src.suffix.lower() == ".mov" and video_codec(src) == "prores":
                url = f"{base_url}/cache/{preview_proxy(src, preview_cache).name}"
            if preview_cache and is_ov and any(k in c for k in ("x", "y", "width")):
                print(f"預覽注意：{c.get('id', '')} 的 x／y／width 定位尚未支援，會以滿版置中顯示", flush=True)
            item = {
                "id": c.get("id", src.stem),
                "url": url,
                "isImage": src.suffix.lower() in IMAGE_EXT,
                "timeline_start": ts,
                "duration": dur,
                "in": float(c.get("in", 0.0)),
                "speed": sp,
                "shake": float(c.get("shake", 0.0)),
                "zoom_punch": float(c.get("zoom_punch", 0.0)),
                "glitch": bool(c.get("glitch", False)),
            }
            (overlay_clips if is_ov else video_clips).append(item)
            total = max(total, ts + dur)

    for tr in doc.get("audio_tracks", []):
        ttype = tr.get("type", "")
        if ttype == "music" and tr.get("file"):
            mf = (proj / tr["file"]) if (proj / tr["file"]).exists() else (ROOT / tr["file"])
            if mf.exists():
                vol = 10 ** (float(tr.get("volume_db", -20.0)) / 20.0)
                audio_clips.append({
                    "id": tr.get("id", "music"),
                    "url": to_asset_url(base_url, proj, str(mf)),
                    "timeline_start": 0.0,
                    "duration": max(1.0, total),
                    "volume": round(vol, 4),
                })
            continue
        for idx, c in enumerate(tr.get("clips", []), 1):
            sf = None
            if c.get("source") or c.get("file"):
                rel = c.get("source") or c.get("file")
                sf = (proj / rel) if (proj / rel).exists() else (ROOT / rel)
            if not sf or not sf.exists():
                continue
            sp = float(c.get("speed", 1.0)) or 1.0
            dur = float(c["duration"]) if c.get("duration") else (
                (float(c["out"]) - float(c["in"])) / sp if "in" in c and "out" in c else media_duration(sf) / sp
            )
            vol = 10 ** (float(c.get("volume_db", 0.0)) / 20.0)
            audio_clips.append({
                "id": c.get("id", f"aud_{idx}"),
                "url": to_asset_url(base_url, proj, str(sf)),
                "timeline_start": float(c.get("timeline_start", 0.0)),
                "duration": dur,
                "in": float(c.get("in", 0.0)),
                "speed": sp,
                "volume": round(vol, 4),
            })
            total = max(total, float(c.get("timeline_start", 0.0)) + dur)

    sub_cfg = doc.get("kinetic_subtitles") or {}
    wp = proj / "04_edit" / "words.json"
    subtitles = {"enabled": False, "cues": [], "words": []}
    if sub_cfg.get("enabled") and wp.exists():
        wd = json.loads(wp.read_text(encoding="utf-8"))
        subtitles = {
            "enabled": True,
            "cues": wd.get("cues", []),
            "words": wd.get("words", []),
            "topY": sub_cfg.get("top_y", 1380),
            "fontSize": sub_cfg.get("font_size", 56),
            "accentColor": sub_cfg.get("accent_color", "#FFD84D"),
            "highlightWords": sub_cfg.get("highlight_words", []),
            "styleMode": sub_cfg.get("style", "pop"),
        }
    elif preview_cache and wp.exists():
        # 口播案的成片字幕是 talkcut 燒的靜態字幕：預覽照 字幕稿 校正後的文字與 edit_config 的位置字級顯示
        ec = proj / "04_edit" / "edit_config.json"
        sc = (json.loads(ec.read_text(encoding="utf-8")).get("subtitle") or {}) if ec.exists() else {}
        subtitles = {
            "enabled": True,
            "cues": json.loads(wp.read_text(encoding="utf-8")).get("cues", []),
            "words": [],
            "topY": sc.get("top_y", 1380),
            "fontSize": sc.get("size_px", 56),
            "styleMode": "static",
        }
        if "box_left" in sc and "box_right" in sc:
            subtitles["boxWidth"] = sc["box_right"] - sc["box_left"]
        if sc.get("secondary"):  # 雙語：「中文 // English」的英文字級
            subtitles["secondaryFontSize"] = sc["secondary"]["size_px"]

    props = {
        "fps": fps,
        "durationSec": max(0.5, round(total, 3)),
        "videoClips": video_clips,
        "overlayClips": overlay_clips,
        "audioClips": audio_clips,
        "subtitles": subtitles,
    }
    return props


# ---------- render-master ----------
def cmd_render_master(a):
    cli = ensure_remotion_installed()
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    exports = proj / "05_exports"
    exports.mkdir(exist_ok=True)
    out = exports / f"{a.name}.mp4"
    if out.exists():
        die(f"{out} 已存在，請換新版本號（不覆蓋舊版）")

    srv, base_url = start_asset_server(proj)

    try:
        props = build_master_props(proj, doc, base_url)
        part = out.with_name(out.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(props, tf, ensure_ascii=False)
            props_file = Path(tf.name)
        try:
            r = run([
                str(cli), "render", "src/index.ts", "MasterComposition", str(part),
                f"--props={props_file}", "--codec=h264", "--crf=18", "--pixel-format=yuv420p", "--overwrite",
            ], cwd=REMOTION_DIR, check=False)
            if r.returncode != 0:
                die(f"Remotion MasterComposition 渲染失敗：\n{r.stderr or r.stdout}")
            part.rename(out)
        finally:
            props_file.unlink(missing_ok=True)
    finally:
        srv.shutdown()

    print(f"完成 Remotion Master 成片：{out.relative_to(proj)}（{media_duration(out):.2f}s）")


# ---------- studio ----------
def cmd_studio(a):
    cli = ensure_remotion_installed()
    proj = resolve_project(a.project)
    edit = proj / "04_edit"
    tl_path = Path(a.timeline) if a.timeline else edit / "timeline.json"
    if not tl_path.is_absolute():
        tl_path = proj / tl_path
    derived = not tl_path.exists()
    if derived and a.timeline:
        die(f"找不到時間軸規格：{tl_path}")
    if derived and not (edit / "剪輯表.csv").exists():
        die(f"{edit} 沒有 timeline.json，也沒有 剪輯表.csv 可推導")
    specs = [edit / n for n in (("剪輯表.csv", "動畫表.json") if derived else ())] + [edit / "edit_config.json", edit / "words.json"]
    if not derived:
        specs.append(tl_path)

    # 預覽用的中繼檔（props、推導的 timeline、WebM 預覽檔）一律放系統暫存目錄，不寫入專案
    cache = Path(tempfile.gettempdir()) / "lucis-studio-preview" / hashlib.sha256(str(proj).encode()).hexdigest()[:12]
    cache.mkdir(parents=True, exist_ok=True)
    props_file = cache / "props.json"
    srv, base_url = start_asset_server(proj, cache)
    sources: list[Path] = []

    def stamp():
        return [(p.stat().st_mtime_ns if p.exists() else 0) for p in specs + sources]

    def build():
        if derived:
            tmp_tl = cache / "timeline.json"
            r = run([sys.executable, "-I", str(ROOT / "scripts" / "engines" / "timeline_compiler.py"),
                     "from-talkcut", str(proj), "--out", str(tmp_tl)], check=False)
            if r.returncode != 0:
                die(f"由 剪輯表.csv 推導時間軸失敗：\n{r.stderr or r.stdout}")
            doc = json.loads(tmp_tl.read_text(encoding="utf-8"))
        else:
            doc = json.loads(tl_path.read_text(encoding="utf-8"))
        props = build_master_props(proj, doc, base_url, preview_cache=cache)
        # 重算過的動畫／素材檔也要觸發更新
        sources[:] = [proj / c["source"] for tr in doc.get("video_tracks", []) for c in tr.get("clips", []) if c.get("source")]
        props_file.write_text(json.dumps(props, ensure_ascii=False), encoding="utf-8")
        print(f"預覽已更新：主畫面 {len(props['videoClips'])} 段、疊加 {len(props['overlayClips'])} 層、"
              f"音訊 {len(props['audioClips'])} 段、總長 {props['durationSec']:.2f}s", flush=True)

    try:
        build()
        last = stamp()
        proc = subprocess.Popen([str(cli), "studio", "src/index.ts", f"--props={props_file}", f"--port={a.port}",
                                 *([] if a.open else ["--no-open"])], cwd=REMOTION_DIR)
        print("Remotion Studio 啟動中：開 MasterComposition 看全片；改 04_edit/ 規格檔或重算動畫，畫面會自動更新（Ctrl+C 結束）", flush=True)
        try:
            while proc.poll() is None:
                time.sleep(1)
                cur = stamp()
                if cur == last:
                    continue
                try:
                    build()
                except SystemExit:
                    pass  # die() 已印出原因；沿用上一版 props
                except Exception as e:
                    print(f"預覽更新失敗（沿用上一版）：{e}", file=sys.stderr, flush=True)
                last = stamp()
        except KeyboardInterrupt:
            pass
        finally:
            if proc.poll() is None:
                proc.terminate()
    finally:
        srv.shutdown()


# ---------- layout-qa ----------
def cmd_layout_qa(a):
    ensure_remotion_installed()
    qa_script = REMOTION_DIR / "qa.mjs"
    if not qa_script.exists():
        die(f"找不到排版探針腳本：{qa_script}")

    proj = resolve_project(a.project)
    fps = 30
    comp = "StatBurst3D"
    props: dict = {}
    default_frames: list[int] = []
    srv = None

    try:
        if a.gen:
            _, doc = load_timeline(proj, a.timeline)
            gen = (doc.get("generators") or {}).get(a.gen)
            if not gen or gen.get("engine") != "remotion":
                die(f"找不到 Remotion generator '{a.gen}'")
            comp = gen.get("composition", "StatBurst3D")
            fps = int((doc.get("output") or {}).get("fps", 30))
            dur = float(gen.get("duration", 3.0))
            props = dict(gen.get("props") or {})
            props.setdefault("fps", fps)
            props.setdefault("durationSec", dur)
            total_f = max(1, round(dur * fps))
            default_frames = sorted({max(1, round(total_f * 0.55)), max(1, total_f - max(5, round(fps * 0.5)))})
        elif a.subtitles:
            wp = proj / "04_edit" / "words.json"
            if not wp.exists():
                die(f"找不到 {wp}，請先執行 talkcut align 產生 words.json")
            wdoc = json.loads(wp.read_text(encoding="utf-8"))
            cues = wdoc.get("cues", [])
            comp = "KineticSubtitlesOnly"
            props = {
                "cues": cues,
                "words": wdoc.get("words", []),
                "durationSec": float(wdoc.get("duration", 10.0)),
                "fps": fps,
                "topY": a.top_y,
                "fontSize": a.font_size,
            }
            step = max(1, len(cues) // 8)
            default_frames = [max(0, round(((c["start"] + c["end"]) / 2) * fps)) for c in cues[::step]] or [15]
        else:
            # MasterComposition（同時檢查 OverlayCard 與 KineticSubtitle 是否重疊／出框）
            _, doc = load_timeline(proj, a.timeline)
            fps = int((doc.get("output") or {}).get("fps", 30))
            comp = "MasterComposition"
            srv, base_url = start_asset_server(proj)
            overlay_clips = []
            sample_times = []
            total = 0.0
            for tr in doc.get("video_tracks", []):
                is_ov = tr.get("id", "").startswith("V3") or tr.get("type") == "overlay"
                for c in tr.get("clips", []):
                    ts = float(c.get("timeline_start", 0.0))
                    gid = c.get("generator_ref")
                    gen = (doc.get("generators") or {}).get(gid) if gid else None
                    dur = float(c.get("duration", (gen or {}).get("duration", 2.0)))
                    total = max(total, ts + dur)
                    if is_ov and gen and gen.get("engine") == "remotion" and gen.get("composition") == "StatBurst3D":
                        overlay_clips.append({
                            "id": c.get("id", gid),
                            "timeline_start": ts,
                            "duration": dur,
                            "cardProps": gen.get("props") or {},
                        })
                        sample_times.append(ts + dur * 0.55)
            sub_cfg = doc.get("kinetic_subtitles") or {}
            wp = proj / "04_edit" / "words.json"
            subtitles = {"enabled": False, "cues": [], "words": []}
            if sub_cfg.get("enabled") and wp.exists():
                wd = json.loads(wp.read_text(encoding="utf-8"))
                cues = wd.get("cues", [])
                subtitles = {
                    "enabled": True,
                    "cues": cues,
                    "words": wd.get("words", []),
                    "topY": sub_cfg.get("top_y", 1380),
                    "fontSize": sub_cfg.get("font_size", 56),
                    "accentColor": sub_cfg.get("accent_color", "#FFD84D"),
                    "highlightWords": sub_cfg.get("highlight_words", []),
                    "styleMode": sub_cfg.get("style", "pop"),
                }
                if cues and not sample_times:
                    sample_times = [(c["start"] + c["end"]) / 2 for c in cues[:6]]
                total = max(total, float(wd.get("duration", 0.0)))
            props = {
                "fps": fps,
                "durationSec": max(1.0, round(total, 3)),
                "videoClips": [],
                "overlayClips": overlay_clips,
                "audioClips": [],
                "subtitles": subtitles,
            }
            default_frames = sorted({max(0, round(t * fps)) for t in sample_times}) or [15]

        frames_arg = a.frames if a.frames else ",".join(str(f) for f in default_frames)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(props, tf, ensure_ascii=False)
            props_file = Path(tf.name)
        try:
            cmd = ["node", str(qa_script), "--comp", comp, "--props", str(props_file), "--frames", frames_arg]
            if a.out_dir:
                cmd += ["--out-dir", str(Path(a.out_dir).resolve())]
            r = run(cmd, cwd=REMOTION_DIR, check=False)
            if r.stdout:
                print(r.stdout.rstrip())
            if r.stderr:
                print(r.stderr.rstrip(), file=sys.stderr)
            if r.returncode != 0:
                sys.exit(r.returncode)
        finally:
            props_file.unlink(missing_ok=True)
    finally:
        if srv:
            srv.shutdown()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    ra = sp.add_parser("resolve-anchors", help="依 words.json / beats.json 解析 timeline.json 中的相對錨點")
    ra.add_argument("project")
    ra.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json）")
    ra.set_defaults(fn=cmd_resolve_anchors)

    st = sp.add_parser("still", help="渲染單幀預覽並與手繪稿並排對比")
    st.add_argument("project")
    st.add_argument("--gen", required=True, help="generators 中的 id")
    st.add_argument("--frame", type=int, default=30, help="預覽幀號（預設 30）")
    st.add_argument("--timeline", help="時間軸路徑")
    st.set_defaults(fn=cmd_still)

    ro = sp.add_parser("render-overlay", help="輸出透明 ProRes 4444 .mov 疊加層")
    ro.add_argument("project")
    ro.add_argument("--gen", required=True, help="generators 中的 id")
    ro.add_argument("--timeline", help="時間軸路徑")
    ro.set_defaults(fn=cmd_render_overlay)

    rs = sp.add_parser("render-subtitles", help="依 words.json 輸出透明誇張動態字幕軌")
    rs.add_argument("project")
    rs.add_argument("--out", help="輸出路徑（預設 02_graphics/kinetic_subtitles/renders/subtitles.mov）")
    rs.add_argument("--style", choices=("pop", "neon", "clean"), default="pop")
    rs.add_argument("--accent", default="#FFD84D")
    rs.add_argument("--top-y", type=int, default=1380)
    rs.add_argument("--font-size", type=int, default=56)
    rs.add_argument("--fps", type=int, default=30)
    rs.add_argument("--highlight", help="逗號分隔的特別強調字詞")
    rs.set_defaults(fn=cmd_render_subtitles)

    rm = sp.add_parser("render-master", help="由 Remotion MasterComposition 全片合成 MP4")
    rm.add_argument("project")
    rm.add_argument("name", help="輸出檔名（不含 .mp4）")
    rm.add_argument("--timeline", help="時間軸路徑")
    rm.set_defaults(fn=cmd_render_master)

    qa = sp.add_parser("layout-qa", help="DOM 排版自動探針（檢查 OUT/CLIP/SPILL/OVERLAP）")
    qa.add_argument("project")
    qa.add_argument("--gen", help="檢查指定 Remotion generator")
    qa.add_argument("--subtitles", action="store_true", help="檢查 KineticSubtitlesOnly 動態字幕")
    qa.add_argument("--master", action="store_true", help="檢查 MasterComposition（含字卡與字幕重疊）")
    qa.add_argument("--frames", help="自訂抽檢幀號（逗號分隔，例如 15,45）")
    qa.add_argument("--top-y", type=int, default=1380, help="字幕檢查用 topY（預設 1380）")
    qa.add_argument("--font-size", type=int, default=56, help="字幕檢查用 fontSize（預設 56）")
    qa.add_argument("--out-dir", help="QA 截圖輸出目錄（預設暫存目錄）")
    qa.add_argument("--timeline", help="時間軸路徑")
    qa.set_defaults(fn=cmd_layout_qa)

    sd = sp.add_parser("studio", help="開 Remotion Studio 即時預覽全片各層（不匯出、不寫入專案）")
    sd.add_argument("project")
    sd.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json；口播案沒有時由 剪輯表.csv 推導）")
    sd.add_argument("--port", type=int, default=3123, help="Studio 連接埠（預設 3123）")
    sd.add_argument("--open", action="store_true", help="讓 Remotion 自動開系統瀏覽器（預設不開）")
    sd.set_defaults(fn=cmd_studio)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
