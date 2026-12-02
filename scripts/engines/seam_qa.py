#!/usr/bin/env python3
"""seam_qa：特效接縫、數值曝光、卡幀與音效在場自檢工具（Visual & Audio QA）。

子指令：
  seam_qa.py check <專案> <成片名> [--timeline 04_edit/timeline.json]
      針對每個特效／切出鏡頭抽 4 幀並排聯絡表，並同步對每幀執行數值曝光與高光過曝檢查。
  seam_qa.py exposure <圖片或影片> [--times 1.0,3.5] [--samples 5] [--day]
      數值曝光與色彩品管（luma 分位數、高光過曝比例、暗部發灰、對比與飽和度）。
  seam_qa.py freeze-check <影片> [--max-sec 3.0] [--noise -60dB]
      使用 FFmpeg freezedetect 偵測超過門檻秒數的異常靜止畫面或轉場黑洞。
  seam_qa.py audit-sfx <專案> <成片名> [--plan 04_edit/sfx_track.json]
      核對每個 SFX cue 來源檔有效且在成片對應時間窗確實有音訊能量（防漏混／靜音檔／爆音）。
"""
import argparse, array, csv, json, math, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd, check=True, text=True):
    return subprocess.run(cmd, check=check, text=text, capture_output=True)


def resolve_project(arg):
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not (p / "04_edit").is_dir():
        die(f"找不到 {p}/04_edit")
    return p


def video_info(path: Path) -> tuple[float, float]:
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=r_frame_rate", "-of", "json", str(path)])
    d = json.loads(r.stdout)
    dur = float(d["format"].get("duration", 0.0))
    fps = 30.0
    for s in d.get("streams", []):
        rf = s.get("r_frame_rate", "")
        if "/" in rf:
            a, b = rf.split("/")
            if float(b) > 0:
                fps = float(a) / float(b)
                break
    return dur, fps


def _load_rgb_bytes(img_path: Path) -> bytes:
    """用 FFmpeg 縮放並解碼為 RGB24 位元組（純標準庫，遵守 ADR-01 零第三方 Python 依賴）。"""
    probe = run([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height", "-of", "csv=p=0", str(img_path),
    ]).stdout.strip().splitlines()[0].split(",")
    w, h = int(probe[0]), int(probe[1])
    target_w = min(320, w)
    target_h = max(2, int(round(h * (target_w / max(1, w)))) // 2 * 2)
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(img_path), "-vf", f"scale={target_w}:{target_h}",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        check=True, capture_output=True,
    ).stdout


def evaluate_exposure(img_path: Path, day: bool = False) -> dict:
    """純標準庫數值曝光與色彩檢測（參考 MIT escapement exposure_check 指標設計）。"""
    raw = _load_rgb_bytes(img_path)
    total_px = len(raw) // 3
    if total_px <= 0:
        die(f"無法解碼影像像素：{img_path}")

    hist = [0] * 256
    clipped = 0
    near_white = 0
    sat_sum = 0.0
    # 0.2126*R + 0.7152*G + 0.0722*B（整數權重近似總和 10000）
    for i in range(0, total_px * 3, 3):
        r, g, b = raw[i], raw[i + 1], raw[i + 2]
        cmax = r if r >= g and r >= b else (g if g >= b else b)
        cmin = r if r <= g and r <= b else (g if g <= b else b)
        lum_i = (2126 * r + 7152 * g + 722 * b) // 10000
        if lum_i > 255:
            lum_i = 255
        hist[lum_i] += 1
        if cmax >= 252:  # > 0.985 * 255
            clipped += 1
        if lum_i >= 235:  # > 0.92 * 255
            near_white += 1
        if cmax > 0:
            sat_sum += (cmax - cmin) / cmax

    def pct(q: float) -> float:
        target = q * total_px
        acc = 0
        for v, cnt in enumerate(hist):
            acc += cnt
            if acc >= target:
                return v / 255.0
        return 1.0

    p1, p5, p50, p95, p99 = pct(0.01), pct(0.05), pct(0.50), pct(0.95), pct(0.99)
    clipped_pct = clipped * 100.0 / total_px
    near_white_pct = near_white * 100.0 / total_px
    contrast = p95 - p5
    sat = sat_sum / total_px

    issues = []
    clip_limit = 8.0 if day else 3.5
    white_limit = 22.0 if day else 12.0
    if clipped_pct > clip_limit:
        issues.append(f"高光過曝({clipped_pct:.1f}%>{clip_limit:.1f}%)")
    if near_white_pct > white_limit:
        issues.append(f"大面積死白({near_white_pct:.1f}%>{white_limit:.1f}%)")
    if not day and p1 > 0.16 and contrast < 0.35:
        issues.append(f"暗部發灰(p1={p1:.2f},contrast={contrast:.2f})")
    if p99 < 0.06:
        issues.append(f"疑似全黑幀(p99={p99:.3f})")
    elif contrast < 0.15:
        issues.append(f"對比過平(p95-p5={contrast:.2f})")

    return {
        "p1": round(p1, 3), "p5": round(p5, 3), "p50": round(p50, 3),
        "p95": round(p95, 3), "p99": round(p99, 3),
        "clipped_pct": round(clipped_pct, 2),
        "near_white_pct": round(near_white_pct, 2),
        "contrast": round(contrast, 3),
        "sat": round(sat, 3),
        "status": "PASS" if not issues else "WARN",
        "issues": issues,
    }


def collect_seams(proj: Path, tl_arg: str | None) -> list[tuple[str, float, float]]:
    seams = []
    tl = Path(tl_arg) if tl_arg else (proj / "04_edit" / "timeline.json")
    if not tl.is_absolute():
        tl = proj / tl
    if tl.exists():
        doc = json.loads(tl.read_text(encoding="utf-8"))
        for tr in doc.get("video_tracks", []):
            tid = tr.get("id", "")
            for c in tr.get("clips", []):
                if tid.startswith(("V2", "V3")) or c.get("generator_ref"):
                    ts = float(c.get("timeline_start", 0.0))
                    if "duration" in c and c["duration"] is not None:
                        d = float(c["duration"])
                    elif "in" in c and "out" in c:
                        d = (float(c["out"]) - float(c["in"])) / max(0.01, float(c.get("speed", 1.0)))
                    else:
                        d = 2.0
                    seams.append((f"{tid}:{c.get('id', c.get('generator_ref', 'fx'))}", ts, ts + d))
    else:
        anim = proj / "04_edit" / "動畫表.json"
        if anim.exists():
            for i, it in enumerate(json.loads(anim.read_text(encoding="utf-8")).get("items", []), 1):
                s = float(it["start"])
                d = float(it.get("duration", 2.0))
                seams.append((f"fx{i:02d}:{Path(it['file']).stem[:16]}", s, s + d))
    return seams


def cmd_check(a):
    proj = resolve_project(a.project)
    video = proj / "05_exports" / f"{a.name}.mp4"
    if not video.exists():
        die(f"找不到成片：{video}")
    seams = collect_seams(proj, a.timeline)
    if not seams:
        die("找不到可檢查的特效或切出鏡頭（請確認 timeline.json 或 動畫表.json）")

    dur, fps = video_info(video)
    dt = max(1.0 / fps, 0.04)
    out_dir = Path(tempfile.mkdtemp(prefix="seam-qa-"))
    args = ["magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc"]
    exp_warnings = []

    for idx, (label, s, e) in enumerate(seams, 1):
        pts = [
            ("入前", max(0.0, s - dt)),
            ("入點", min(dur - dt, max(0.0, s + dt))),
            ("出前", min(dur - dt, max(0.0, e - dt))),
            ("出後", min(dur - dt, max(0.0, e + dt))),
        ]
        for k, (tag, t) in enumerate(pts):
            f = out_dir / f"s{idx:02d}_{k}.png"
            run(["ffmpeg", "-n", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=270:-2", str(f)])
            args += ["-label", f"{label} [{tag} {t:.2f}s]", str(f)]
            if not a.no_exposure:
                m = evaluate_exposure(f, day=a.day)
                if m["status"] != "PASS":
                    exp_warnings.append(f"  - {label} [{tag} {t:.2f}s]：{', '.join(m['issues'])}（p50={m['p50']}, clip={m['clipped_pct']}%）")

    sheet = out_dir / "seam_qa.png"
    run(args + [
        "-tile", "4x",
        "-geometry", "+8+8",
        "-background", "#18181b",
        "-fill", "#ffd84d",
        "-pointsize", "16",
        str(sheet),
    ])
    print(f"特效接縫四幀自檢圖（共 {len(seams)} 組接縫，每列 4 格＝入前／入點／出前／出後）：{sheet}")
    if not a.no_exposure:
        if exp_warnings:
            print(f"數值曝光異常（{len(exp_warnings)} 幀需複核）：")
            print("\n".join(exp_warnings))
        else:
            print(f"數值曝光自檢：PASS（{len(seams) * 4} 幀均無過曝／全黑／發灰）")


def cmd_exposure(a):
    targets: list[tuple[str, Path]] = []
    tmp_dir: Path | None = None
    for raw in a.inputs:
        p = Path(raw).resolve()
        if not p.exists():
            die(f"找不到檔案：{p}")
        if p.suffix.lower() in IMAGE_EXT:
            targets.append((p.name, p))
        else:
            dur, _ = video_info(p)
            if tmp_dir is None:
                tmp_dir = Path(tempfile.mkdtemp(prefix="exposure-qa-"))
            if a.times:
                ts_list = [min(max(0.0, float(x.strip())), max(0.0, dur - 0.05)) for x in a.times.split(",") if x.strip()]
            else:
                n = max(1, a.samples)
                ts_list = [dur * (i + 0.5) / n for i in range(n)]
            for idx, t in enumerate(ts_list):
                out_img = tmp_dir / f"{p.stem}_f{idx:02d}.png"
                run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(p), "-frames:v", "1", str(out_img)])
                targets.append((f"{p.name}@{t:.2f}s", out_img))

    warns = 0
    for label, img in targets:
        m = evaluate_exposure(img, day=a.day)
        if m["status"] != "PASS":
            warns += 1
        extra = f" | {', '.join(m['issues'])}" if m["issues"] else ""
        print(
            f"[{m['status']}] {label:28s} "
            f"p1={m['p1']:.2f} p50={m['p50']:.2f} p95={m['p95']:.2f} "
            f"clip={m['clipped_pct']:.1f}% white={m['near_white_pct']:.1f}% "
            f"ctr={m['contrast']:.2f} sat={m['sat']:.2f}{extra}"
        )
    print(f"SUMMARY: {len(targets) - warns}/{len(targets)} PASS（{warns} WARN）")
    if warns > 0 and a.strict:
        sys.exit(1)


def cmd_freeze_check(a):
    video = Path(a.video).resolve()
    if not video.exists():
        die(f"找不到影片：{video}")
    dur, _ = video_info(video)
    r = run([
        "ffmpeg", "-v", "info", "-i", str(video),
        "-vf", f"freezedetect=n={a.noise}:d={a.max_sec:.2f}",
        "-f", "null", "-",
    ], check=False)
    stderr = r.stderr or ""
    starts = [float(x) for x in re.findall(r"freeze_start:\s*([0-9.]+)", stderr)]
    ends = [float(x) for x in re.findall(r"freeze_end:\s*([0-9.]+)", stderr)]
    durs = [float(x) for x in re.findall(r"freeze_duration:\s*([0-9.]+)", stderr)]
    freezes = []
    for i, st in enumerate(starts):
        en = ends[i] if i < len(ends) else dur
        fd = durs[i] if i < len(durs) else max(0.0, en - st)
        freezes.append((st, en, fd))

    if not freezes:
        print(f"[PASS] 卡幀檢查通過：{video.name}（總長 {dur:.2f}s，無超過 {a.max_sec:.2f}s 之靜止段）")
        return
    print(f"[FAIL] 偵測到 {len(freezes)} 段異常靜止畫面（門檻 >= {a.max_sec:.2f}s）：")
    for idx, (st, en, fd) in enumerate(freezes, 1):
        print(f"  {idx}. {st:.2f}s → {en:.2f}s（持續 {fd:.2f}s）")
    sys.exit(1)


def _load_sfx_index() -> dict[str, Path]:
    idx = ROOT / "_library" / "sfx" / "index.tsv"
    mapping = {}
    if idx.exists():
        with idx.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                if row.get("id") and row.get("file"):
                    mapping[row["id"].strip()] = ROOT / "_library" / "sfx" / row["file"].strip()
    return mapping


def _audio_window_db(media: Path, start: float, win_sec: float) -> tuple[float, float]:
    """純標準庫回傳指定時間窗的 (peak_dbfs, rms_dbfs)，無訊號回傳 (-120.0, -120.0)。"""
    raw = subprocess.run([
        "ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.05, win_sec):.3f}",
        "-i", str(media), "-vn", "-ac", "1", "-ar", "24000", "-f", "f32le", "-",
    ], check=False, capture_output=True).stdout
    if len(raw) < 4:
        return -120.0, -120.0
    samples = array.array("f")
    samples.frombytes(raw[: len(raw) - (len(raw) % 4)])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return -120.0, -120.0
    peak = 0.0
    sq_sum = 0.0
    for s in samples:
        a = abs(s)
        if a > peak:
            peak = a
        sq_sum += s * s
    rms = math.sqrt(sq_sum / len(samples))
    peak_db = 20.0 * math.log10(peak) if peak > 1e-6 else -120.0
    rms_db = 20.0 * math.log10(rms) if rms > 1e-6 else -120.0
    return peak_db, rms_db


def cmd_audit_sfx(a):
    proj = resolve_project(a.project)
    video = proj / "05_exports" / f"{a.name}.mp4"
    if not video.exists():
        die(f"找不到成片：{video}")

    if a.plan:
        pf = Path(a.plan) if Path(a.plan).is_absolute() else (proj / a.plan)
    else:
        pf = next((c for c in (proj / "04_edit" / "sfx_track.json", proj / "04_edit" / "timeline.json") if c.exists()), None)
    if not pf or not pf.exists():
        die("找不到音效事件表（04_edit/sfx_track.json 或 04_edit/timeline.json）")

    doc = json.loads(pf.read_text(encoding="utf-8"))
    events = doc.get("items") or doc.get("events") or []
    if not events and "audio_tracks" in doc:
        for tr in doc["audio_tracks"]:
            if tr.get("id", "").startswith("A3") or tr.get("type") == "sfx":
                events.extend(tr.get("clips", []))
    if not events:
        die(f"{pf.name} 沒有可稽核的 SFX 事件")

    sfx_map = _load_sfx_index()
    vid_dur, _ = video_info(video)
    fails = 0
    for i, ev in enumerate(events, 1):
        label = ev.get("id") or ev.get("sfx_id") or Path(ev.get("file", f"sfx_{i}")).stem
        at = float(ev.get("timeline_start", ev.get("at", ev.get("start", 0.0))))
        win = min(float(ev.get("duration", 0.8)), 0.8)
        issues = []

        # 1. 檢查來源 SFX 檔是否存在且非靜音
        sf = None
        if ev.get("file"):
            cand = Path(ev["file"])
            sf = cand if cand.is_absolute() else (proj / cand if (proj / cand).exists() else ROOT / cand)
        elif ev.get("sfx_id") in sfx_map:
            sf = sfx_map[ev["sfx_id"]]
        if not sf or not sf.exists():
            issues.append("來源音效檔遺失")
        else:
            src_peak, _ = _audio_window_db(sf, 0.0, 2.0)
            if src_peak < -55.0:
                issues.append(f"來源檔近乎靜音({src_peak:.1f}dBFS)")

        # 2. 檢查成片對應時間窗
        if at >= vid_dur:
            issues.append(f"時間點超出成片長度({at:.2f}s>={vid_dur:.2f}s)")
            peak_db, rms_db = -120.0, -120.0
        else:
            peak_db, rms_db = _audio_window_db(video, at, win)
            if peak_db < a.silence_db:
                issues.append(f"成片此處無音效能量(peak={peak_db:.1f}dBFS<{a.silence_db:.1f})")
            elif peak_db > -0.1:
                issues.append(f"成片此處疑似爆音(peak={peak_db:.1f}dBFS)")

        status = "PASS" if not issues else "FAIL"
        if issues:
            fails += 1
        detail = f" | {', '.join(issues)}" if issues else ""
        print(f"[{status}] #{i:02d} {label:20s} @{at:6.2f}s peak={peak_db:6.1f}dBFS rms={rms_db:6.1f}dBFS{detail}")

    print(f"SUMMARY: {len(events) - fails}/{len(events)} SFX cues PASS（{fails} FAIL）")
    if fails > 0:
        sys.exit(1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    ck = sp.add_parser("check", help="產生所有特效與切出鏡頭的 4 幀接縫對比圖（附數值曝光檢查）")
    ck.add_argument("project")
    ck.add_argument("name", help="05_exports/ 下的成片名（不含 .mp4）")
    ck.add_argument("--timeline", help="時間軸路徑")
    ck.add_argument("--day", action="store_true", help="日間高亮度外景模式（放寬高光門檻）")
    ck.add_argument("--no-exposure", action="store_true", help="僅拼四幀圖，略過數值曝光分析")
    ck.set_defaults(fn=cmd_check)

    ex = sp.add_parser("exposure", help="對圖片或影片抽幀執行數值曝光與對比檢測")
    ex.add_argument("inputs", nargs="+", help="圖片或影片路徑")
    ex.add_argument("--times", help="影片抽幀秒數（逗號分隔，例如 1.0,4.5）")
    ex.add_argument("--samples", type=int, default=5, help="未指定 --times 時影片平均抽幀數（預設 5）")
    ex.add_argument("--day", action="store_true", help="日間高亮度外景模式")
    ex.add_argument("--strict", action="store_true", help="有 WARN 時回傳非零結束碼")
    ex.set_defaults(fn=cmd_exposure)

    fz = sp.add_parser("freeze-check", help="偵測影片異常卡幀／靜止畫面段")
    fz.add_argument("video", help="影片路徑")
    fz.add_argument("--max-sec", type=float, default=3.0, help="允許的最長靜止秒數（預設 3.0s）")
    fz.add_argument("--noise", default="-60dB", help="FFmpeg freezedetect 噪訊門檻（預設 -60dB）")
    fz.set_defaults(fn=cmd_freeze_check)

    sx = sp.add_parser("audit-sfx", help="驗證 SFX cue 來源檔與成片對應時間窗音訊能量")
    sx.add_argument("project")
    sx.add_argument("name", help="05_exports/ 下的成片名（不含 .mp4）")
    sx.add_argument("--plan", help="sfx_track.json 或 timeline.json 路徑")
    sx.add_argument("--silence-db", type=float, default=-48.0, help="低於此 peak dBFS 視為漏混（預設 -48.0）")
    sx.set_defaults(fn=cmd_audit_sfx)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
