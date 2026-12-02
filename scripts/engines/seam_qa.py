#!/usr/bin/env python3
"""seam_qa：特效與跨鏡頭接縫四幀自檢工具（Seam Visual QA）。

針對 timeline.json（或 動畫表.json）中每個特效／切出鏡頭的進出接縫，
自動從成片抽取 4 張關鍵幀並排成一列：
  [切入前 1 幀] ｜ [切入第 1 幀] ｜ [切出前 1 幀] ｜ [切出後 1 幀]
供 AI 實際看圖檢查色偏突變、臉部跳動、透明邊緣黑框與構圖遮擋。

用法：
  seam_qa.py check <專案> <成片名> [--timeline 04_edit/timeline.json]
"""
import argparse, json, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def run(cmd):
    return subprocess.run(cmd, check=True, text=True, capture_output=True)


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
    dur = float(d["format"]["duration"])
    fps = 30.0
    for s in d.get("streams", []):
        rf = s.get("r_frame_rate", "")
        if "/" in rf:
            a, b = rf.split("/")
            if float(b) > 0:
                fps = float(a) / float(b)
                break
    return dur, fps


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
                # 檢查 V2 B-Roll、V3 Overlay 以及所有由外部引擎生成的鏡頭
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


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    ck = sp.add_parser("check", help="產生所有特效與切出鏡頭的 4 幀接縫對比圖")
    ck.add_argument("project")
    ck.add_argument("name", help="05_exports/ 下的成片名（不含 .mp4）")
    ck.add_argument("--timeline", help="時間軸路徑")
    ck.set_defaults(fn=cmd_check)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
