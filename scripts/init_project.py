#!/usr/bin/env python3
"""init_project：依選定的 _profiles/<profile>/ 建立標準化的新專案資料夾架構。

用法：
  python3 -I scripts/init_project.py --list
  python3 -I scripts/init_project.py <profile> <主題> [選項]

範例：
  python3 -I scripts/init_project.py story-9x16 日常分享限動 --prompt "專有名詞A、專有名詞B"
  python3 -I scripts/init_project.py lifestyle-9x16 AI工作流QA --silence-cut off
  python3 -I scripts/init_project.py svg-scene 高雄大港橋開橋

安全原則：
  - 本腳本僅在「建立全新專案」時建立空的 00_raw/，方便使用者直接用 Finder 拖入原始素材。
  - 建立完成後，00_raw/ 嚴格唯讀，AI 絕不寫入、搬移或刪除其中任何檔案。
"""
import argparse, datetime, json, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES_DIR = ROOT / "_profiles"


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def available_profiles():
    if not PROFILES_DIR.is_dir():
        return {}
    out = {}
    for d in sorted(PROFILES_DIR.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        pm = d / "profile.md"
        first = ""
        if pm.exists():
            for line in pm.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("#"):
                    first = line.lstrip("#").strip()
                    break
        cfg_exists = (d / "edit_config.json").exists()
        has_sb = False
        if cfg_exists:
            try:
                has_sb = bool(json.loads((d / "edit_config.json").read_text(encoding="utf-8")).get("storyboard"))
            except json.JSONDecodeError:
                has_sb = False
        out[d.name] = {
            "dir": d,
            "summary": first or d.name,
            "has_video_pipeline": cfg_exists,
            "default_storyboard": has_sb,
        }
    return out


def cmd_list():
    profs = available_profiles()
    if not profs:
        die(f"找不到任何分線（{PROFILES_DIR}）")
    print("可用專案類型（_profiles/）：")
    for name, info in profs.items():
        kind = "口播／影片剪輯" if info["has_video_pipeline"] else "SVG 場景錄製"
        print(f"  - {name:<16} [{kind}]  {info['summary']}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("profile", nargs="?", help="分線名稱（用 --list 查看）")
    p.add_argument("topic", nargs="?", help="專案主題（會自動加上 YYYY-MM_ 前綴，若已含前綴則保留）")
    p.add_argument("--list", action="store_true", help="列出所有可用專案類型")
    p.add_argument("--date", default=datetime.date.today().strftime("%Y-%m"), help="年月前綴（預設本月 YYYY-MM）")
    p.add_argument("--title", help="寫入 brief.md 的標題（預設使用主題）")
    p.add_argument("--prompt", help="寫入 edit_config.json transcribe.prompt 的本片專有名詞／主題說明")
    p.add_argument("--speed", type=float, help="覆寫 edit_config.json output.speed（例如 1.0、1.25）")
    p.add_argument("--silence-cut", choices=("on", "off"), help="覆寫 edit_config.json silence_cut.enabled")
    p.add_argument("--storyboard", action="store_true", help="同時建立空的 00_storyboard/（放單格紙本手繪分鏡拍照）")
    p.add_argument("--fill-missing", action="store_true", help="若專案資料夾已存在，只補齊缺少的子資料夾，不覆蓋既有檔案")
    p.add_argument("--dry-run", action="store_true", help="只印出預計建立的架構，不實際寫入")
    p.add_argument("--projects-dir", help="覆寫專案根目錄（預設 projects/，測試用）")
    a = p.parse_args()

    if a.list:
        cmd_list()
        return

    profs = available_profiles()
    if not a.profile or not a.topic:
        p.print_help()
        sys.exit(2)
    if a.profile not in profs:
        die(f"找不到分線 '{a.profile}'，可用：{', '.join(profs)}")

    topic = a.topic.strip().replace("/", "_").replace("\\", "_")
    if not topic:
        die("主題不可為空")
    folder_name = topic if len(topic) >= 8 and topic[4] == "-" and topic[7] == "_" and topic[:4].isdigit() else f"{a.date}_{topic}"
    base = Path(a.projects_dir).resolve() if a.projects_dir else (ROOT / "projects")
    proj = base / folder_name

    if proj.exists() and not a.fill_missing:
        die(f"專案資料夾已存在：{proj}（若只需補齊缺漏資料夾，請加 --fill-missing）")

    info = profs[a.profile]
    pdir = info["dir"]
    is_video = info["has_video_pipeline"]
    want_sb = bool(a.storyboard or info.get("default_storyboard"))

    subdirs = (
        ["00_raw", "02_graphics", "03_audio", "04_edit", "05_exports", "06_publish"]
        if is_video
        else ["04_edit", "05_exports", "06_publish"]
    )
    if want_sb:
        subdirs.insert(1 if is_video else 0, "00_storyboard")

    if a.dry_run:
        print(f"[dry-run] 專案：{proj}")
        print(f"[dry-run] 分線：{a.profile}（{info['summary']}）")
        print(f"[dry-run] 資料夾：{', '.join(subdirs)}")
        return

    proj.mkdir(parents=True, exist_ok=True)
    created_dirs = []
    for sd in subdirs:
        target = proj / sd
        if not target.exists():
            target.mkdir(parents=True, exist_ok=True)
            created_dirs.append(sd)

    # 複製 brief.md（不覆蓋既有）
    brief_dst = proj / "brief.md"
    brief_src = pdir / "brief.md"
    created_files = []
    if brief_src.exists() and not brief_dst.exists():
        text = brief_src.read_text(encoding="utf-8")
        title = a.title or topic
        text = text.replace("# <專案名稱>", f"# {title}", 1)
        brief_dst.write_text(text, encoding="utf-8")
        created_files.append("brief.md")

    # 複製並微調 edit_config.json（口播／影片類，不覆蓋既有）
    cfg_src = pdir / "edit_config.json"
    cfg_dst = proj / "04_edit" / "edit_config.json"
    if cfg_src.exists() and not cfg_dst.exists():
        cfg = json.loads(cfg_src.read_text(encoding="utf-8"))
        if a.prompt:
            cfg.setdefault("transcribe", {})["prompt"] = f"以下是繁體中文的口播內容，講的是：{a.prompt}。"
        if a.speed is not None:
            cfg.setdefault("output", {})["speed"] = a.speed
        if a.silence_cut is not None:
            cfg.setdefault("silence_cut", {})["enabled"] = (a.silence_cut == "on")
        cfg_dst.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        created_files.append("04_edit/edit_config.json")

    rel = proj.relative_to(ROOT) if proj.is_relative_to(ROOT) else proj
    print(f"已建立專案：{rel}")
    print(f"分線：{a.profile}（{info['summary']}）")
    if created_dirs:
        print(f"建立資料夾：{', '.join(created_dirs)}")
    if created_files:
        print(f"建立設定檔：{', '.join(created_files)}")
    if is_video:
        print(f"請將原始影片放入：{proj / '00_raw'}")
        if want_sb:
            print(f"請將單格手繪分鏡拍照放入：{proj / '00_storyboard'}（建好後 AI 嚴格唯讀）")
        print(f"若有圖片資訊卡放入：{proj / '02_graphics'}")
        print(f"若有配樂檔放入：{proj / '03_audio'}（或共用 _library/music/）")
    elif want_sb:
        print(f"請將單格手繪分鏡拍照放入：{proj / '00_storyboard'}（建好後 AI 嚴格唯讀）")


if __name__ == "__main__":
    main()
