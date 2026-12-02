#!/usr/bin/env python3
"""storyboard_prep：單格大張紙本手繪分鏡前處理與免費動態草稿（Animatic）引擎。

子指令：
  storyboard_prep.py prep <專案> [--force] [--margin 0]
      唯讀掃描 00_storyboard/ 中的單格拍照手繪分鏡，自動轉正、去陰影／黃光，
      同時產出「原色閱讀版 pNN.png」（保留彩色標記給 AI 判讀）與
      「高對比白底線稿淨化版 pNN_clean.png」（供 Higgsfield / Remotion 當結構控制圖），
      並生成總覽表 storyboard_sheet.png 與初始 04_edit/storyboard.md 骨架。
  storyboard_prep.py animatic <專案> [--audio <音檔或成片名>] [--out v00_animatic] [--default-dur 2.5]
      依 04_edit/storyboard.md 中的各格秒數，用 FFmpeg 產出免費動態分鏡草稿 MP4 先驗節奏。

安全原則：00_storyboard/ 嚴格唯讀，絕不在其中新增、修改或刪除任何檔案。
"""
import argparse, hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMG_EXT = {".jpg", ".jpeg", ".png", ".heic", ".webp"}
W, H = 1080, 1920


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


def natural_key(path: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def file_hash(path: Path) -> str:
    st = path.stat()
    h = hashlib.sha256(f"{st.st_size}:{int(st.st_mtime)}".encode())
    h.update(path.read_bytes()[:65536])
    return h.hexdigest()[:16]


def process_panel(src: Path, color_dst: Path, clean_dst: Path, margin_pct: float = 0.0):
    crop_ops = []
    if margin_pct > 0:
        keep = max(50.0, 100.0 - margin_pct * 2)
        crop_ops = ["-gravity", "center", "-crop", f"{keep:.1f}%x{keep:.1f}%+0+0", "+repage"]

    # 1. 原色閱讀版：轉正、適度自動色階、等比縮放進 1080×1920 乾淨白底（保留彩色筆跡與手寫備註）
    run([
        "magick", str(src), "-auto-orient", *crop_ops,
        "-auto-level", "-modulate", "104,110,100",
        "-resize", f"{W}x{H}", "-background", "white", "-gravity", "center", "-extent", f"{W}x{H}",
        f"PNG24:{color_dst}",
    ])

    # 2. 白底黑線淨化版（Divide-Blur 去手機拍攝陰影與紙張黃光，供 Sketch-to-Keyframe 引擎使用）
    run([
        "magick", str(src), "-auto-orient", *crop_ops,
        "-colorspace", "Gray",
        "(", "+clone", "-blur", "0x28", ")",
        "-compose", "Divide_Src", "-composite",
        "-compose", "Over",
        "-level", "22%,88%",
        "-sharpen", "0x1.0",
        "-resize", f"{W}x{H}", "-background", "white", "-gravity", "center", "-extent", f"{W}x{H}",
        f"PNG24:{clean_dst}",
    ])


def write_storyboard_md_skeleton(proj: Path, panels: list[dict]):
    md_path = proj / "04_edit" / "storyboard.md"
    if md_path.exists():
        return False
    lines = [
        f"# 手繪分鏡解讀表（{proj.name}）",
        "",
        "> 本文件由 AI 閱讀 `04_edit/storyboard_panels/` 後填寫，經使用者確認無誤再轉譯為 `04_edit/timeline.json`。",
        "> `秒數` 欄可供 `storyboard_prep.py animatic` 直接讀取產出免費動態草稿。",
        "",
        "| 格號 | 原稿檔名 | 秒數 | 對應口白／節奏 | 畫面構圖（前中後景） | 箭頭／運鏡解讀 | 建議引擎／素材配對 | 待確認疑問 |",
        "|---|---|---:|---|---|---|---|---|",
    ]
    for it in panels:
        lines.append(f"| `{it['panel']}` | `{it['source']}` | 2.5s | | | | | |")
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")
    return True


def cmd_prep(a):
    proj = resolve_project(a.project)
    sb_dir = proj / "00_storyboard"
    if not sb_dir.is_dir():
        die(f"找不到 {sb_dir}（請先將單格紙本手繪拍照放入 00_storyboard/）")
    imgs = sorted((f for f in sb_dir.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXT), key=natural_key)
    if not imgs:
        die(f"{sb_dir} 沒有圖片檔")

    out_dir = proj / "04_edit" / "storyboard_panels"
    out_dir.mkdir(parents=True, exist_ok=True)
    man_path = out_dir / "manifest.json"
    prev_map = {}
    if man_path.exists():
        try:
            prev_map = {x["source"]: x for x in json.loads(man_path.read_text(encoding="utf-8")).get("panels", [])}
        except json.JSONDecodeError:
            prev_map = {}

    panels = []
    sheet_args = ["magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc"]
    processed = skipped = 0
    for i, img in enumerate(imgs, 1):
        pid = f"p{i:02d}"
        fh = file_hash(img)
        c_dst = out_dir / f"{pid}.png"
        k_dst = out_dir / f"{pid}_clean.png"
        prev = prev_map.get(img.name)

        if prev and prev.get("hash") == fh and prev.get("panel") == pid and c_dst.exists() and k_dst.exists() and not a.force:
            skipped += 1
        else:
            process_panel(img, c_dst, k_dst, margin_pct=a.margin)
            processed += 1

        panels.append({
            "panel": pid,
            "source": img.name,
            "source_path": f"00_storyboard/{img.name}",
            "color_path": f"04_edit/storyboard_panels/{pid}.png",
            "clean_path": f"04_edit/storyboard_panels/{pid}_clean.png",
            "hash": fh,
        })
        sheet_args += ["-label", f"{pid}: {img.stem[:18]}", str(c_dst)]

    cols = min(4, max(1, len(panels)))
    sheet_path = out_dir / "storyboard_sheet.png"
    run(sheet_args + [
        "-tile", f"{cols}x",
        "-geometry", "270x480+8+8",
        "-background", "#18181b",
        "-fill", "#ffffff",
        "-pointsize", "20",
        str(sheet_path),
    ])

    man_path.write_text(json.dumps({"project": proj.name, "panels": panels}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    created_md = write_storyboard_md_skeleton(proj, panels)

    print(f"手繪分鏡前處理完成：共 {len(panels)} 格（新處理 {processed}、快取略過 {skipped}）")
    print(f"  單格圖目錄：{out_dir.relative_to(proj)}/（原色 pNN.png + 線稿淨化 pNN_clean.png）")
    print(f"  總覽縮圖：{sheet_path.relative_to(proj)}")
    if created_md:
        print("  已建立骨架：04_edit/storyboard.md（請 AI 看圖補齊解讀並給使用者確認）")


def parse_storyboard_durations(proj: Path, default_dur: float) -> list[tuple[str, float, str]]:
    """從 04_edit/storyboard.md 表格讀取 (panel_id, duration_sec, caption)；若無 md 則退回 manifest.json。"""
    md_path = proj / "04_edit" / "storyboard.md"
    out = []
    if md_path.exists():
        for line in md_path.read_text(encoding="utf-8").splitlines():
            if not line.strip().startswith("|"):
                continue
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) < 3:
                continue
            m = re.search(r"\b(p\d{2,})\b", cols[0], re.I)
            if not m:
                continue
            pid = m.group(1).lower()
            dur_m = re.search(r"([\d.]+)", cols[2])
            dur = float(dur_m.group(1)) if dur_m else default_dur
            note = cols[3] if len(cols) > 3 else ""
            out.append((pid, max(0.3, dur), note))
    if out:
        return out

    man_path = proj / "04_edit" / "storyboard_panels" / "manifest.json"
    if not man_path.exists():
        die("找不到 storyboard.md 或 storyboard_panels/manifest.json，請先執行 prep")
    man = json.loads(man_path.read_text(encoding="utf-8"))
    return [(it["panel"], default_dur, it["source"]) for it in man.get("panels", [])]


def resolve_audio(proj: Path, audio_arg: str) -> Path:
    p = Path(audio_arg)
    if p.is_absolute() and p.exists():
        return p
    for cand in [
        proj / audio_arg,
        proj / "05_exports" / f"{audio_arg}.mp4",
        proj / "03_audio" / audio_arg,
        ROOT / audio_arg,
    ]:
        if cand.exists():
            return cand
    die(f"找不到音訊或影片來源：{audio_arg}")


def cmd_animatic(a):
    proj = resolve_project(a.project)
    out_dir = proj / "05_exports"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{a.out}.mp4"
    if out.exists():
        die(f"{out} 已存在，請用 --out 指定新版本號（不覆蓋舊版）")

    items = parse_storyboard_durations(proj, a.default_dur)
    panel_dir = proj / "04_edit" / "storyboard_panels"
    font = "/System/Library/Fonts/STHeiti Medium.ttc"
    total = sum(d for _, d, _ in items)

    with tempfile.TemporaryDirectory(prefix="animatic-") as tmp:
        tmp = Path(tmp)
        concat_lines = []
        t = 0.0
        for idx, (pid, dur, note) in enumerate(items):
            src = panel_dir / f"{pid}.png"
            if not src.exists():
                die(f"找不到分鏡圖 {src}，請先執行 prep")
            dst = tmp / f"f{idx:03d}.png"
            badge = f"{pid.upper()}  |  {t:.1f}s - {t + dur:.1f}s ({dur:.1f}s)"
            cmd = [
                "magick", str(src),
                "-fill", "rgba(0,0,0,0.72)", "-draw", "rectangle 0,0 1080,88",
                "-font", font, "-pointsize", "36", "-fill", "#ffd84d",
                "-gravity", "northwest", "-annotate", "+32+24", badge,
            ]
            if note:
                short = note.replace("\n", " ")[:28]
                cmd += [
                    "-fill", "rgba(0,0,0,0.72)", "-draw", "rectangle 0,1780 1080,1920",
                    "-pointsize", "38", "-fill", "#ffffff",
                    "-gravity", "south", "-annotate", "+0+44", short,
                ]
            cmd.append(f"PNG24:{dst}")
            run(cmd)
            concat_lines.append(f"file '{dst.as_posix()}'\nduration {dur:.4f}\n")
            t += dur
        concat_lines.append(f"file '{(tmp / f'f{len(items) - 1:03d}.png').as_posix()}'\n")
        lst = tmp / "list.txt"
        lst.write_text("".join(concat_lines), encoding="utf-8")

        part = out.with_name(out.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        if a.audio:
            aud = resolve_audio(proj, a.audio)
            run([
                "ffmpeg", "-n", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", str(lst),
                "-i", str(aud),
                "-map", "0:v", "-map", "1:a", "-t", f"{total:.4f}",
                "-vf", "fps=30,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(part),
            ])
        else:
            run([
                "ffmpeg", "-n", "-v", "error",
                "-f", "concat", "-safe", "0", "-i", str(lst),
                "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                "-map", "0:v", "-map", "1:a", "-shortest",
                "-vf", "fps=30,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(part),
            ])
        part.rename(out)

    print(f"完成免費動態分鏡草稿：{out.relative_to(proj)}（{len(items)} 格，總長 {total:.1f}s）")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    pr = sp.add_parser("prep", help="前處理 00_storyboard/ 單格手繪拍照")
    pr.add_argument("project", help="專案路徑")
    pr.add_argument("--force", action="store_true", help="強制重新處理所有手繪圖")
    pr.add_argument("--margin", type=float, default=0.0, help="四邊裁除百分比（例如 5 代表四邊各裁 5%%）")
    pr.set_defaults(fn=cmd_prep)

    an = sp.add_parser("animatic", help="依 storyboard.md 秒數輸出免費動態分鏡草稿")
    an.add_argument("project", help="專案路徑")
    an.add_argument("--audio", help="選填：要對齊的粗剪成片名或音檔路徑")
    an.add_argument("--out", default="v00_animatic", help="輸出檔名（預設 v00_animatic）")
    an.add_argument("--default-dur", type=float, default=2.5, help="未填秒數時的預設每格秒數（預設 2.5s）")
    an.set_defaults(fn=cmd_animatic)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
