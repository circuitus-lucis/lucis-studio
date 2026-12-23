#!/usr/bin/env python3
"""archive_project：專案確認發布後的標準收尾與封存工具。

預設為乾跑預覽（不刪不移不上傳）。加上 --apply 才實際執行：先把最終成片備份到 Google Drive 並核對 MD5，
核對一致後才以 macOS trash 清理本機成片、冗餘與中繼重剪檔，並整包移入 _archive/。備份失敗就中止，本機檔案完全不動。

用法：
  python3 -I scripts/archive_project.py <專案路徑> --keep <最終成片檔名> [--apply] [--date YYYY-MM-DD]
  python3 -I scripts/archive_project.py <已封存專案> --keep <最終成片檔名> --backup-only [--apply]

清理原則（防止反覆重剪、釋放空間，同時保留完整可追溯紀錄）：
  - 保留：brief.md（自動回填發布日期）、04_edit/（剪法、逐字稿、timeline.json、media_catalog.json、storyboard.md、cost_log.jsonl）、02_graphics/ 原圖・動畫原始碼與中選 Takes。
  - 備份：只上傳 --keep 指定的最終成片到 BACKUP_REMOTE；原始素材、逐字稿與其他檔案一律不上傳。
  - 清理（使用 trash，可自垃圾桶復原）：
      0. 05_exports/<最終成片>（僅在雲端備份核對一致之後）
      1. 01_clips/（剪接中繼分段檔）
      2. 05_exports/ 內除了 --keep 以外的所有舊版本成片（含 Animatic 與 Proxy 預覽檔）
      3. 02_graphics/ 內的中繼生成目錄（cards/、cards_*/、frames/、renders/、previews/、node_modules/、.hyperframes/、.remotion/）與 timeline.json 中未中選的廢片 Takes
      4. 04_edit/ 內可重建的圖片快取目錄（media_index/、storyboard_panels/、frames/）
      5. 清理後變成空目錄的選用資料夾（02_graphics/、03_audio/、06_publish/）
  - 嚴格不動：00_raw/ 與 00_storyboard/（原始素材與紙本手繪原稿絕不自動刪除，僅列出大小）。
"""
import argparse, datetime, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_DIR = ROOT / "_archive"
BACKUP_REMOTE = "gdrive:lucis-studio/成片"
# rclone 共用的 Google API 額度常被限流，且多半卡在最後一段收尾；預設重試 10 次就會整支從頭重傳，
# 提高次數讓它只重試被擋的那一段（rclone 每次會自行退避約 16 秒）。
RCLONE_RETRY = ("--low-level-retries", "100")
INTERMEDIATE_GFX_DIRS = {"cards", "frames", "renders", "previews", "node_modules", ".hyperframes", ".remotion"}
INTERMEDIATE_EDIT_DIRS = {"media_index", "storyboard_panels", "frames"}


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def path_size(p: Path) -> int:
    if not p.exists():
        return 0
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def fmt_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} GB"


def resolve_project(arg: str) -> Path:
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not p.is_dir():
        die(f"找不到專案資料夾：{p}")
    return p


def collect_trash_targets(proj: Path, keep_name: str):
    trash_list = []

    # 1. 01_clips/
    clips = proj / "01_clips"
    if clips.exists():
        trash_list.append((clips, "剪接暫存分段"))

    # 2. 05_exports/ 舊版本
    exports = proj / "05_exports"
    if exports.is_dir():
        kept = exports / keep_name
        if not kept.is_file():
            avail = sorted(f.name for f in exports.iterdir() if f.is_file())
            die(f"在 05_exports/ 找不到指定的最終成片 '{keep_name}'（現有：{', '.join(avail) or '無'}）")
        for f in sorted(exports.iterdir()):
            if f.name == keep_name:
                continue
            trash_list.append((f, "被取代的舊版本成片"))
    else:
        die(f"找不到 {exports}")

    # 3. 02_graphics/ 內中繼生成目錄（不動使用者放的原始圖片、動畫原始碼與中選 Takes）
    gfx = proj / "02_graphics"
    if gfx.is_dir():
        for item in sorted(gfx.iterdir()):
            if item.is_dir() and (item.name in INTERMEDIATE_GFX_DIRS or item.name.startswith("cards_")):
                trash_list.append((item, "中繼生成的卡片／渲染快取"))
            elif item.is_dir():
                for sub in sorted(item.iterdir()):
                    if sub.is_dir() and sub.name in INTERMEDIATE_GFX_DIRS:
                        trash_list.append((sub, "動畫／特效中繼快取"))

    # 3b. timeline.json 中未中選的 Higgsfield 廢片 Takes
    tl_path = proj / "04_edit" / "timeline.json"
    if tl_path.exists():
        try:
            tl = json.loads(tl_path.read_text(encoding="utf-8"))
            for gid, gen in (tl.get("generators") or {}).items():
                for tkey in ("takes", "keyframe_takes"):
                    takes = gen.get(tkey, [])
                    has_selected = any(t.get("status") == "selected" for t in takes)
                    if not has_selected:
                        continue
                    for tk in takes:
                        if tk.get("status") != "selected" and tk.get("file"):
                            f = proj / tk["file"]
                            if f.exists() and not any(f.is_relative_to(t) for t, _ in trash_list):
                                trash_list.append((f, f"未中選的生成廢片（{gid} take {tk.get('take')}）"))
        except json.JSONDecodeError:
            pass

    # 3c. 04_edit/ 可重建的聯絡表／分鏡淨化圖／抽幀快取（保留 json / md / srt / csv 規格紀錄）
    edit_dir = proj / "04_edit"
    if edit_dir.is_dir():
        for dname in sorted(INTERMEDIATE_EDIT_DIRS):
            d = edit_dir / dname
            if d.is_dir():
                trash_list.append((d, "可重建的聯絡表／中繼圖快取"))

    # 4. 殘留 .part.*
    for part in sorted(proj.rglob("*.part.*")):
        if "00_raw" in part.parts or "00_storyboard" in part.parts:
            continue
        if not any(part.is_relative_to(t) for t, _ in trash_list):
            trash_list.append((part, "殘留暫存檔"))

    return trash_list


def update_brief_publish_info(proj: Path, keep_name: str, pub_date: str):
    bf = proj / "brief.md"
    if not bf.exists():
        return
    txt = bf.read_text(encoding="utf-8")
    if re.search(r"^- 發布日期：\s*$", txt, re.M):
        txt = re.sub(r"^- 發布日期：\s*$", f"- 發布日期：{pub_date}（定稿：`05_exports/{keep_name}`）", txt, count=1, flags=re.M)
        bf.write_text(txt, encoding="utf-8")


def rclone(*args) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["rclone", *RCLONE_RETRY, *args], capture_output=True, text=True)
    except FileNotFoundError:
        die("找不到 rclone，無法備份成片；本機檔案未動")


def backup_target(proj: Path, keep_name: str) -> str:
    return f"{BACKUP_REMOTE}/{proj.name}/{keep_name}"


def backup_final(src: Path, target: str):
    """上傳成片並核對大小與 MD5；任何一步不符就中止（呼叫端此時尚未刪除任何檔案）。"""
    print(f"\n備份成片至 {target} …")
    # --immutable：雲端已有同名但內容不同的檔案時拒絕覆蓋
    up = rclone("copyto", "--immutable", str(src), target)
    if up.returncode != 0:
        die(f"備份上傳失敗，本機檔案未動：\n{up.stderr.strip()}")
    st = rclone("lsjson", "--stat", "--hash", target)
    try:
        info = json.loads(st.stdout) if st.returncode == 0 else None
    except json.JSONDecodeError:
        info = None
    if not info:
        die(f"讀不到雲端備份檔，本機檔案未動：\n{st.stderr.strip()}")
    with src.open("rb") as f:
        local_md5 = hashlib.file_digest(f, "md5").hexdigest()
    if info.get("Size") != src.stat().st_size or (info.get("Hashes") or {}).get("md5") != local_md5:
        die("雲端備份與本機成片不一致，本機檔案未動")
    print(f"備份核對一致（MD5 {local_md5}）")


def record_backup(proj: Path, target: str):
    bf = proj / "brief.md"
    if not bf.exists():
        return
    txt = bf.read_text(encoding="utf-8")
    if target in txt:
        return
    line = f"- 成片備份：`{target}`（{datetime.date.today():%Y-%m-%d} 核對一致，本機成片已清理）"
    new, n = re.subn(r"^- 發布日期：.*$", lambda m: f"{m.group(0)}\n{line}", txt, count=1, flags=re.M)
    bf.write_text(new if n else txt.rstrip("\n") + f"\n{line}\n", encoding="utf-8")


def run_backup_only(proj: Path, keep_name: str, apply: bool):
    src = proj / "05_exports" / keep_name
    if not src.is_file():
        die(f"找不到成片：{src}")
    target = backup_target(proj, keep_name)
    if not apply:
        print(f"=== 乾跑預覽（未上傳、未刪除，加 --apply 才執行）：{proj.name} ===")
        print(f"將備份並清理本機：05_exports/{keep_name}（{fmt_bytes(path_size(src))}） → {target}")
        return
    size = path_size(src)
    backup_final(src, target)
    subprocess.run(["trash", str(src)], check=True)
    record_backup(proj, target)
    print(f"完成：{proj.name} 本機成片已移至垃圾桶（{fmt_bytes(size)}）")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("project", help="進行中專案資料夾路徑（例如 projects/2026-12_日常分享限動）")
    p.add_argument("--keep", help="05_exports/ 中唯一要保留的最終發布檔名（例如 v04_定稿_字幕_資訊卡.mp4）")
    p.add_argument("--apply", action="store_true", help="實際執行 trash 清理並移至 _archive/（未加此參數為乾跑預覽）")
    p.add_argument("--date", default=datetime.date.today().strftime("%Y-%m-%d"), help="回填至 brief.md 的發布日期（預設今天）")
    p.add_argument("--backup-only", action="store_true", help="只備份成片並清理本機成片，不做其他清理與搬移（供已在 _archive/ 的專案補做）")
    a = p.parse_args()

    proj = resolve_project(a.project)
    if a.backup_only:
        if not a.keep:
            die("--backup-only 必須指定 --keep <檔名>")
        run_backup_only(proj, a.keep, a.apply)
        return
    exports = proj / "05_exports"
    if not a.keep:
        mp4s = sorted(f.name for f in exports.iterdir() if f.is_file() and f.suffix.lower() in {".mp4", ".mov"}) if exports.is_dir() else []
        if not mp4s:
            die("05_exports/ 沒有成片，請用 --keep 指定要保留的檔案")
        suggested = mp4s[-1]
        if a.apply:
            die(f"--apply 必須明確指定 --keep <檔名>（建議：{suggested}）")
        keep_name = suggested
        print(f"（未指定 --keep，預覽暫以最新版為準：{keep_name}）")
    else:
        keep_name = a.keep

    trash_list = collect_trash_targets(proj, keep_name)
    total_reclaim = sum(path_size(t) for t, _ in trash_list)
    raw_dir = proj / "00_raw"
    raw_size = path_size(raw_dir)
    sb_dir = proj / "00_storyboard"
    sb_size = path_size(sb_dir)
    kept_file = exports / keep_name
    dst = ARCHIVE_DIR / proj.name

    mode_label = "執行清理與封存" if a.apply else "乾跑預覽（未動任何檔案，加 --apply 才執行）"
    print(f"=== {mode_label}：{proj.name} ===")
    target = backup_target(proj, keep_name)
    print(f"備份定稿：05_exports/{keep_name}（{fmt_bytes(path_size(kept_file))}） → {target}，核對一致後清理本機檔")
    print(f"保留紀錄：brief.md、04_edit/ 規格與逐字稿")
    if trash_list:
        print(f"\n將移至垃圾桶（trash），共可釋放 {fmt_bytes(total_reclaim)}：")
        for t, reason in trash_list:
            rel = t.relative_to(proj)
            print(f"  - {rel}  ({fmt_bytes(path_size(t))})  [{reason}]")
    else:
        print("\n無可清理的冗餘中繼檔。")

    if raw_dir.exists() and raw_size > 0:
        print(f"\n原始素材 00_raw/（{fmt_bytes(raw_size)}）依規則嚴格保留不動。")
        print(f"  確認手機或 iCloud 有備份後，如需釋放空間請手動執行：")
        print(f"  trash '{dst / '00_raw'}'")
    if sb_dir.exists() and sb_size > 0:
        print(f"手繪分鏡原稿 00_storyboard/（{fmt_bytes(sb_size)}）依規則嚴格永久保留不動。")

    if not a.apply:
        print(f"\n目標封存位置：{dst.relative_to(ROOT) if dst.is_relative_to(ROOT) else dst}")
        return

    if dst.exists():
        die(f"封存目標已存在：{dst}")

    # 備份必須先成功並核對，之後才開始刪除任何檔案
    backup_final(kept_file, target)
    total_reclaim += path_size(kept_file)
    trash_list.append((kept_file, "已備份的最終成片"))

    for t, _ in trash_list:
        subprocess.run(["trash", str(t)], check=True)

    # 清理變成空的選用資料夾（絕不動 00_raw）
    for opt in ("02_graphics", "03_audio", "06_publish"):
        d = proj / opt
        if d.is_dir():
            non_ds = [x for x in d.iterdir() if x.name != ".DS_Store"]
            if not non_ds:
                subprocess.run(["trash", str(d)], check=True)

    update_brief_publish_info(proj, keep_name, a.date)
    record_backup(proj, target)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.move(str(proj), str(dst))
    print(f"\n完成封存：{dst.relative_to(ROOT)}（已釋放 {fmt_bytes(total_reclaim)}）")


if __name__ == "__main__":
    main()
