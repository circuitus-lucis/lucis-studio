#!/usr/bin/env python3
"""shot_logger：多分鏡／多素材 AI 視覺場記與多機位對齊引擎。

讓 AI 看懂 00_raw/ 中的所有影片（包含無聲 B-roll、運鏡空景、慢動作與多機位）：
  shot_logger.py scan <專案> [--force] [--interval 秒]
      唯讀掃描 00_raw/，擷取 ffprobe 規格（含 HDR 與 fps）、偵測場景切點、
      輸出帶時間碼的聯絡表（04_edit/media_index/sheets/），並建立／增量更新 04_edit/media_catalog.json。
  shot_logger.py sync-multicam <專案> <檔A> <檔B> [--max-lag 15]
      以音訊能量互相關計算兩支同場多機位錄影的毫秒偏移量，寫回 media_catalog.json。
  shot_logger.py summary <專案>
      以 Markdown 表格印出目前 media_catalog.json 場記摘要。

安全原則：00_raw/ 嚴格唯讀，絕不在其中新增、修改或刪除任何檔案。
"""
import argparse, array, hashlib, json, math, re, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDEO_EXT = {".mov", ".mp4", ".m4v", ".mkv"}
HDR_TRANSFERS = {"arib-std-b67", "smpte2084"}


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


def file_fingerprint(path: Path) -> str:
    st = path.stat()
    h = hashlib.sha256()
    h.update(f"{st.st_size}:{int(st.st_mtime)}:".encode())
    with path.open("rb") as fh:
        h.update(fh.read(65536))
        if st.st_size > 131072:
            fh.seek(-65536, 2)
            h.update(fh.read(65536))
    return h.hexdigest()[:16]


def parse_fps(rate_str: str) -> float:
    if not rate_str or rate_str == "0/0":
        return 0.0
    if "/" in rate_str:
        a, b = rate_str.split("/", 1)
        return round(float(a) / float(b), 3) if float(b) else 0.0
    return round(float(rate_str), 3)


def probe_video(path: Path) -> dict:
    r = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(path)])
    data = json.loads(r.stdout)
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not v:
        die(f"{path.name} 沒有視訊軌")

    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = 0
    if "tags" in v and "rotate" in v["tags"]:
        try:
            rot = int(v["tags"]["rotate"])
        except ValueError:
            rot = 0
    for sd in v.get("side_data_list", []):
        if "rotation" in sd:
            try:
                rot = int(sd["rotation"])
            except (ValueError, TypeError):
                pass
    if abs(rot) % 180 == 90:
        w, h = h, w

    dur = float(data.get("format", {}).get("duration") or v.get("duration") or 0.0)
    fps = parse_fps(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/0")
    transfer = (v.get("color_transfer") or "").lower()
    is_hdr = transfer in HDR_TRANSFERS or "bt2020" in (v.get("color_primaries") or "").lower()
    orientation = "portrait" if h > w else ("landscape" if w > h else "square")

    return {
        "width": w,
        "height": h,
        "orientation": orientation,
        "aspect": f"{w}:{h}" if w and h else "",
        "fps": fps,
        "slowmo_capable": fps >= 48.0,
        "duration": round(dur, 3),
        "vcodec": v.get("codec_name", ""),
        "pix_fmt": v.get("pix_fmt", ""),
        "color_transfer": transfer or "sdr",
        "is_hdr": is_hdr,
        "has_audio": a is not None,
        "rotation": rot,
    }


def detect_scene_cuts(path: Path, dur: float, threshold: float = 14.0) -> list[float]:
    if dur < 4.0:
        return []
    r = run(
        [
            "ffmpeg", "-v", "info", "-i", str(path),
            "-vf", f"scale=320:-2,scdet=t={threshold}",
            "-an", "-f", "null", "-",
        ],
        check=False,
    )
    cuts = []
    for m in re.finditer(r"lavfi\.scd\.time:\s*([\d.]+)", r.stderr):
        t = round(float(m.group(1)), 2)
        if 0.6 <= t <= dur - 0.6 and (not cuts or t - cuts[-1] >= 0.8):
            cuts.append(t)
    return cuts


def build_subclips(dur: float, cuts: list[float]) -> list[dict]:
    pts = [0.0] + cuts + [round(dur, 3)]
    out = []
    for i, (a, b) in enumerate(zip(pts, pts[1:]), 1):
        if b - a < 0.3:
            continue
        out.append({
            "id": f"s{i:02d}",
            "start": round(a, 2),
            "end": round(b, 2),
            "dur": round(b - a, 2),
        })
    return out


def make_contact_sheet(path: Path, dur: float, dst: Path, interval: float | None = None, max_tiles: int = 24):
    if interval is None:
        if dur <= 6:
            interval = 0.75
        elif dur <= 20:
            interval = 1.5
        elif dur <= 60:
            interval = 3.0
        else:
            interval = max(3.0, dur / max_tiles)

    n = max(1, min(max_tiles, int(math.ceil(dur / interval))))
    times = [round(min(dur - 0.05, (i + 0.35) * dur / n), 2) for i in range(n)] if dur > 0.2 else [0.0]
    times = [max(0.0, t) for t in times]

    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="shotlog-") as tmp:
        tmp = Path(tmp)
        args = ["magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc"]
        for i, t in enumerate(times):
            f = tmp / f"t{i:03d}.png"
            run([
                "ffmpeg", "-n", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path),
                "-frames:v", "1", "-vf", "scale='if(gt(iw,ih),320,-2)':'if(gt(iw,ih),-2,320)'",
                str(f),
            ])
            mm, ss = int(t // 60), t % 60
            label = f"{mm:02d}:{ss:04.1f} ({t:.1f}s)"
            args += ["-label", label, str(f)]
        cols = min(6, max(1, len(times)))
        args += [
            "-tile", f"{cols}x",
            "-geometry", "+6+6",
            "-background", "#18181b",
            "-fill", "#f4f4f5",
            "-pointsize", "16",
            str(dst),
        ]
        run(args)
    return len(times)


def cmd_scan(a):
    proj = resolve_project(a.project)
    raw_dir = proj / "00_raw"
    if not raw_dir.is_dir():
        die(f"找不到 {raw_dir}")
    files = sorted(f for f in raw_dir.iterdir() if f.is_file() and f.suffix.lower() in VIDEO_EXT)
    if not files:
        die(f"{raw_dir} 沒有影片檔")

    cat_path = proj / "04_edit" / "media_catalog.json"
    sheets_dir = proj / "04_edit" / "media_index" / "sheets"
    existing = {}
    if cat_path.exists():
        try:
            old = json.loads(cat_path.read_text(encoding="utf-8"))
            existing = {it["file"]: it for it in old.get("clips", [])}
        except json.JSONDecodeError:
            existing = {}

    clips = []
    scanned = skipped = 0
    for f in files:
        fp = file_fingerprint(f)
        prev = existing.get(f.name)
        sheet_rel = f"04_edit/media_index/sheets/{f.stem}.png"
        sheet_abs = proj / sheet_rel

        if prev and prev.get("fingerprint") == fp and sheet_abs.exists() and not a.force:
            clips.append(prev)
            skipped += 1
            continue

        tech = probe_video(f)
        cuts = detect_scene_cuts(f, tech["duration"])
        subclips = build_subclips(tech["duration"], cuts)
        tiles = make_contact_sheet(f, tech["duration"], sheet_abs, interval=a.interval)

        # 保留既有的人工／AI 場記註解欄位（若檔名相同重掃）
        annotations = (prev or {}).get("annotations", {
            "role": "",
            "shot_size": "",
            "camera_move": "",
            "usable_ranges": [],
            "visual_summary": "",
            "mood": "",
            "tags": [],
            "audio_notes": "",
        })
        sync = (prev or {}).get("sync", {})

        clips.append({
            "id": f"M{len(clips) + 1:02d}",
            "file": f.name,
            "path": f"00_raw/{f.name}",
            "fingerprint": fp,
            "tech": tech,
            "scene_cuts": cuts,
            "subclips": subclips,
            "contact_sheet": sheet_rel,
            "contact_tiles": tiles,
            "transcript_exists": (proj / "04_edit" / "transcripts" / f"{f.stem}.json").exists(),
            "sync": sync,
            "annotations": annotations,
        })
        scanned += 1
        hdr_tag = " [HDR]" if tech["is_hdr"] else ""
        slomo_tag = " [60fps+]" if tech["slowmo_capable"] else ""
        aud_tag = "" if tech["has_audio"] else " [無聲]"
        print(f"  [{f.name}] {tech['width']}x{tech['height']} {tech['fps']}fps {tech['duration']:.1f}s{hdr_tag}{slomo_tag}{aud_tag} → {tiles}格聯絡表")

    catalog = {
        "version": "1.0",
        "updated_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "project": proj.name,
        "clips": clips,
    }
    cat_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n場記索引完成：{cat_path.relative_to(proj)}（新掃描 {scanned} 支、快取略過 {skipped} 支，共 {len(clips)} 支）")
    print(f"聯絡表目錄：{sheets_dir.relative_to(proj)}/（請讓 AI 看聯絡表補齊 annotations 場記欄位）")


def pcm_envelope(video: Path, sr: int = 8000, hop_ms: int = 10) -> list[float]:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout
    samples = array.array("h", raw)
    hop = max(1, sr * hop_ms // 1000)
    env = []
    for i in range(0, len(samples) - hop + 1, hop):
        blk = samples[i:i + hop]
        rms = math.sqrt(sum(x * x for x in blk) / hop)
        env.append(rms)
    if not env:
        die(f"{video.name} 沒有有效音訊可供同步")
    mean = sum(env) / len(env)
    std = math.sqrt(sum((x - mean) ** 2 for x in env) / len(env)) or 1.0
    return [(x - mean) / std for x in env]


def cmd_sync_multicam(a):
    proj = resolve_project(a.project)
    fa, fb = proj / "00_raw" / a.file_a, proj / "00_raw" / a.file_b
    for f in (fa, fb):
        if not f.exists():
            die(f"找不到 {f}")

    hop_ms = 10
    ea = pcm_envelope(fa, hop_ms=hop_ms)
    eb = pcm_envelope(fb, hop_ms=hop_ms)
    max_shift = int(a.max_lag * 1000 / hop_ms)

    best_lag, best_score = 0, -1e9
    # 正 lag 表示 B 在 A 開始後 lag 幀才開始錄（B 時間軸起點 = A 時間 + offset）
    for lag in range(-max_shift, max_shift + 1):
        i0 = max(0, lag)
        j0 = max(0, -lag)
        n = min(len(ea) - i0, len(eb) - j0)
        if n < 50:
            continue
        dot = sum(ea[i0 + k] * eb[j0 + k] for k in range(n))
        score = dot / n
        if score > best_score:
            best_score = score
            best_lag = lag

    offset_sec = round(best_lag * hop_ms / 1000.0, 3)
    print(f"多機位對齊完成：{a.file_b} 相對 {a.file_a} 偏移 {offset_sec:+.3f}s（相關係數 {best_score:.3f}）")
    if offset_sec >= 0:
        print(f"  解讀：{a.file_b} 比 {a.file_a} 晚 {offset_sec:.3f}s 開錄（{a.file_a} 的 t 秒 ≈ {a.file_b} 的 t - {offset_sec:.3f} 秒）")
    else:
        print(f"  解讀：{a.file_b} 比 {a.file_a} 早 {-offset_sec:.3f}s 開錄（{a.file_a} 的 t 秒 ≈ {a.file_b} 的 t + {-offset_sec:.3f} 秒）")

    cat_path = proj / "04_edit" / "media_catalog.json"
    if cat_path.exists():
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        for c in cat.get("clips", []):
            if c["file"] == a.file_b:
                c["sync"] = {
                    "ref_file": a.file_a,
                    "offset_sec": offset_sec,
                    "confidence": round(best_score, 3),
                }
        cat_path.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"已寫回 {cat_path.relative_to(proj)}")


def cmd_summary(a):
    proj = resolve_project(a.project)
    cat_path = proj / "04_edit" / "media_catalog.json"
    if not cat_path.exists():
        die(f"找不到 {cat_path}，請先執行 scan")
    cat = json.loads(cat_path.read_text(encoding="utf-8"))
    print(f"# 素材場記摘要（{cat.get('project')}，共 {len(cat.get('clips', []))} 支）\n")
    print("| ID | 檔名 | 規格 | 秒數 | 角色 | 景別 | 運鏡 | 摘要 |")
    print("|---|---|---|---:|---|---|---|---|")
    for c in cat.get("clips", []):
        t = c["tech"]
        an = c.get("annotations", {})
        spec = f"{t['width']}×{t['height']} {t['fps']}p" + (" HDR" if t["is_hdr"] else "") + ("" if t["has_audio"] else " 無聲")
        print(f"| {c['id']} | `{c['file']}` | {spec} | {t['duration']:.1f}s | {an.get('role') or '-'} | {an.get('shot_size') or '-'} | {an.get('camera_move') or '-'} | {an.get('visual_summary') or '（待看聯絡表補齊）'} |")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    s = sp.add_parser("scan", help="掃描 00_raw/ 建立時間碼聯絡表與 media_catalog.json")
    s.add_argument("project", help="專案路徑")
    s.add_argument("--force", action="store_true", help="忽略快取全部重掃")
    s.add_argument("--interval", type=float, help="覆寫聯絡表抽幀間隔（秒）")
    s.set_defaults(fn=cmd_scan)

    m = sp.add_parser("sync-multicam", help="以音訊互相關對齊兩支同場多機位錄影")
    m.add_argument("project", help="專案路徑")
    m.add_argument("file_a", help="基準機位檔名（00_raw/ 內）")
    m.add_argument("file_b", help="副機位檔名（00_raw/ 內）")
    m.add_argument("--max-lag", type=float, default=15.0, help="最大搜尋偏移秒數（預設 15s）")
    m.set_defaults(fn=cmd_sync_multicam)

    sm = sp.add_parser("summary", help="印出場記 Markdown 摘要表")
    sm.add_argument("project", help="專案路徑")
    sm.set_defaults(fn=cmd_summary)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
