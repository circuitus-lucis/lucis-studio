#!/usr/bin/env python3
"""higgsfield_adapter：Higgsfield CLI（@higgsfield/cli 1.2+，走現有年費點數）的中控適配器與點數安全閘口。

子指令：
  higgsfield_adapter.py status
      查詢登入帳號、訂閱方案與可用年費點數餘額（零扣點）。
  higgsfield_adapter.py models [--video|--image] [--query 關鍵字]
      查詢可用的 Higgsfield 模型 job_type（零扣點）。
  higgsfield_adapter.py soul-list
      列出帳號內的 Soul ID 與 _library/brand/soul_ids.json 註冊清單（零扣點）。
  higgsfield_adapter.py estimate <專案> [--gen id] [--stage keyframe|video] [--timeline 路徑]
      針對 timeline.json 內待生成的 Higgsfield 鏡頭呼叫 `higgsfield generate cost --json`，
      產出官方精準點數估價表與餘額對照（零扣點，正式執行前必跑）。
  higgsfield_adapter.py run <專案> --gen <id> --approved [--stage keyframe|video] [--force]
      執行實際生成（強制防呆：無 --approved 拒跑、同參數指紋自動快取、超過 max_retries 強制中止）。
      支援 Sketch → Keyframe（低點數靜態圖＋手繪左右對比）→ Video（影片模型＋Contact Sheet）兩段式省點數工作流，
      自動寫入 04_edit/cost_log.jsonl 記帳並更新 timeline.json 的 takes。
  higgsfield_adapter.py select <專案> <gen_id> <take編號> [--stage keyframe|video]
      將指定 take 標記為 selected 寫回 timeline.json。
"""
import argparse, hashlib, json, re, shutil, subprocess, sys, tempfile, urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOUL_REGISTRY = ROOT / "_library" / "brand" / "soul_ids.json"


def die(msg, code=1):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(code)


def hf_bin() -> str:
    b = shutil.which("higgsfield") or shutil.which("hf")
    if not b:
        die("找不到 higgsfield CLI（請安裝 @higgsfield/cli 並執行 higgsfield auth login）")
    return b


def run(cmd, check=True):
    return subprocess.run(cmd, check=check, text=True, capture_output=True)


def run_hf_json(args: list[str]) -> dict | list:
    cmd = [hf_bin(), *args, "--json"]
    r = run(cmd, check=False)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        die(f"Higgsfield CLI 執行失敗（{' '.join(args[:3])}）：\n{err}")
    txt = r.stdout.strip()
    try:
        return json.loads(txt)
    except json.JSONDecodeError:
        # 嘗試從混合輸出中擷取最後一個 JSON 物件或陣列
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])\s*$", txt)
        if m:
            return json.loads(m.group(1))
        die(f"無法解析 Higgsfield JSON 回應：\n{txt[:600]}")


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


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def resolve_soul_id(alias_or_id: str | None) -> str | None:
    if not alias_or_id:
        return None
    if SOUL_REGISTRY.exists():
        try:
            souls = json.loads(SOUL_REGISTRY.read_text(encoding="utf-8")).get("souls", {})
            if alias_or_id in souls:
                val = souls[alias_or_id]
                return val["id"] if isinstance(val, dict) else str(val)
        except json.JSONDecodeError:
            pass
    return alias_or_id


def ensure_extracted_frame(proj: Path, gen_id: str, spec: dict, suffix: str) -> Path:
    src_rel = spec["source"]
    src = Path(src_rel) if Path(src_rel).is_absolute() else (proj / src_rel)
    if not src.exists():
        die(f"找不到抽幀來源影片：{src}")
    at = float(spec["at"])
    out = proj / "04_edit" / "frames" / f"{gen_id}_{suffix}_{at:.2f}s.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.3f}", "-i", str(src), "-frames:v", "1", str(out)])
    return out


def upload_cached(proj: Path, local_file: Path) -> str:
    """上傳本地素材至 Higgsfield 並依檔案 SHA-256 快取 upload_id，避免重試重複上傳。"""
    cache_path = proj / "04_edit" / "upload_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    digest = file_sha256(local_file)
    if digest in cache:
        return cache[digest]["upload_id"]
    res = run_hf_json(["upload", "create", str(local_file)])
    uid = res.get("id") or res.get("upload_id") or res.get("uuid")
    if not uid:
        die(f"upload create 回傳中找不到 upload_id：{res}")
    cache[digest] = {
        "upload_id": uid,
        "file": local_file.name,
        "uploaded_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return uid


def build_gen_plan(proj: Path, gen_id: str, gen: dict, stage_override: str | None, do_upload: bool) -> dict:
    """組合指定 stage 的模型名稱、參數、參考媒體與參數指紋。"""
    stage = stage_override or gen.get("stage", "video")
    if stage not in ("keyframe", "video"):
        die(f"不支援的 stage：{stage}（可用 keyframe / video）")

    is_wf = bool(gen.get("workflow")) and stage == "video"
    if is_wf:
        model = gen["workflow"]
    elif stage == "keyframe":
        model = gen.get("keyframe_model") or gen.get("image_model") or "flux_2"
    else:
        model = gen.get("video_model") or gen.get("model")
        if not model:
            die(f"generator '{gen_id}' 缺少 model / video_model 設定")

    prompt = gen.get(f"{stage}_prompt") or gen.get("prompt", "")
    params = dict(gen.get("params") or {})
    params.update(gen.get(f"{stage}_params") or {})

    soul = resolve_soul_id(gen.get("soul_id"))
    if soul and "custom_reference_id" not in params and "soul_id" not in params:
        params["soul_id"] = soul

    # 解析參考素材（手繪單格、已確認 keyframe、實拍首尾幀）
    media_flags: list[tuple[str, Path]] = []
    if stage == "keyframe":
        if gen.get("sketch_ref"):
            sf = proj / gen["sketch_ref"] if not Path(gen["sketch_ref"]).is_absolute() else Path(gen["sketch_ref"])
            if not sf.exists():
                die(f"找不到手繪參考圖：{sf}")
            media_flags.append(("--image-references", sf))
        if gen.get("start_frame_from"):
            media_flags.append(("--image-references", ensure_extracted_frame(proj, gen_id, gen["start_frame_from"], "start")))
    else:
        # Video 階段優先吃已中選的 Keyframe；否則吃實拍抽幀或手繪參考
        sel_kf = next((t for t in reversed(gen.get("keyframe_takes", [])) if t.get("status") == "selected"), None)
        if sel_kf and sel_kf.get("file"):
            kf_p = proj / sel_kf["file"]
            if kf_p.exists():
                media_flags.append(("--start-image", kf_p))
        elif gen.get("start_frame_from"):
            media_flags.append(("--start-image", ensure_extracted_frame(proj, gen_id, gen["start_frame_from"], "start")))
        elif gen.get("sketch_ref"):
            sf = proj / gen["sketch_ref"] if not Path(gen["sketch_ref"]).is_absolute() else Path(gen["sketch_ref"])
            if sf.exists():
                media_flags.append(("--start-image", sf))

        if gen.get("end_frame_from"):
            media_flags.append(("--end-image", ensure_extracted_frame(proj, gen_id, gen["end_frame_from"], "end")))

    # 計算參數指紋（用於防重複扣點快取）
    fp_obj = {
        "stage": stage,
        "is_wf": is_wf,
        "model": model,
        "prompt": prompt,
        "params": params,
        "media": [(fl, file_sha256(p)[:16]) for fl, p in media_flags],
    }
    fingerprint = hashlib.sha256(json.dumps(fp_obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]

    cli_args: list[str] = []
    if prompt:
        cli_args += ["--prompt", prompt]
    for k, v in sorted(params.items()):
        flag = f"--{k.replace('_', '-')}"
        if isinstance(v, bool):
            cli_args += [flag, "true" if v else "false"]
        elif v is not None:
            cli_args += [flag, str(v)]
    for fl, p in media_flags:
        val = upload_cached(proj, p) if do_upload else str(p)
        cli_args += [fl, val]

    return {
        "stage": stage,
        "is_workflow": is_wf,
        "model": model,
        "prompt": prompt,
        "cli_args": cli_args,
        "media_files": media_flags,
        "fingerprint": fingerprint,
    }


def extract_result_urls(obj) -> list[str]:
    urls = []
    if isinstance(obj, str) and obj.startswith(("http://", "https://")):
        urls.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("url", "output_url", "video_url", "image_url", "download_url") and isinstance(v, str) and v.startswith("http"):
                urls.append(v)
            else:
                urls.extend(extract_result_urls(v))
    elif isinstance(obj, list):
        for it in obj:
            urls.extend(extract_result_urls(it))
    # 去重保序
    return list(dict.fromkeys(urls))


# ---------- subcommands ----------
def cmd_status(_a):
    st = run_hf_json(["account", "status"])
    print("=== Higgsfield 帳號與年費點數狀態 ===")
    print(f"  帳號：{st.get('email', '-')}")
    print(f"  方案：{st.get('subscription_plan_type', '-')}")
    print(f"  可用點數：{st.get('credits', 0):.2f} credits")


def cmd_models(a):
    args = ["model", "list"]
    if a.video:
        args.append("--video")
    elif a.image:
        args.append("--image")
    items = run_hf_json(args)
    q = (a.query or "").lower()
    matched = [
        m for m in items
        if not q or q in (m.get("job_type", "") + " " + m.get("display_name", "")).lower()
    ]
    print(f"可用模型（顯示 {len(matched)}/{len(items)}）：")
    for m in matched[:40]:
        print(f"  - {m.get('job_type', ''):<28} [{m.get('type', ''):<5}]  {m.get('display_name', '')}")


def cmd_soul_list(_a):
    remote = run_hf_json(["soul-id", "list"])
    print("=== Higgsfield 雲端 Soul ID ===")
    if isinstance(remote, list) and remote:
        for s in remote:
            print(f"  - {s.get('id', '-')}  name={s.get('name', '-')}  status={s.get('status', '-')}")
    else:
        print("  （目前無雲端 Soul ID）")
    if SOUL_REGISTRY.exists():
        reg = json.loads(SOUL_REGISTRY.read_text(encoding="utf-8")).get("souls", {})
        print(f"\n=== 本機跨專案註冊表（{SOUL_REGISTRY.relative_to(ROOT)}）===")
        for k, v in reg.items():
            print(f"  - {k}: {v}")
        if not reg:
            print("  （尚未登記別名）")


def cmd_estimate(a):
    proj = resolve_project(a.project)
    _, doc = load_timeline(proj, a.timeline)
    gens = doc.get("generators") or {}
    targets = [
        (gid, g) for gid, g in gens.items()
        if g.get("engine") == "higgsfield" and (not a.gen or gid == a.gen)
    ]
    if not targets:
        die("timeline.json 中沒有符合條件的 higgsfield generator")

    acct = run_hf_json(["account", "status"])
    balance = float(acct.get("credits", 0.0))

    print(f"=== Higgsfield 點數估價單（零扣點乾跑｜方案：{acct.get('subscription_plan_type')}｜餘額：{balance:.2f} credits）===\n")
    print("| 鏡頭 ID | 階段 | 模型 | 參考輸入 | 已抽 / 上限 | 預估點數 |")
    print("|---|---|---|---|---|---:|")
    total_cost = 0.0
    for gid, g in targets:
        plan = build_gen_plan(proj, gid, g, a.stage, do_upload=False)
        cost_cmd = ["generate", "cost", *(["workflow", plan["model"]] if plan["is_workflow"] else [plan["model"]]), *plan["cli_args"]]
        # 過濾掉本地圖片路徑給 cost（部分模型 cost 不需要上傳圖檔，若失敗退回不含媒體的純參數估價）
        r = run([hf_bin(), *cost_cmd, "--json"], check=False)
        if r.returncode != 0:
            clean_args = []
            skip = False
            for tok in plan["cli_args"]:
                if skip:
                    skip = False
                    continue
                if tok in ("--image-references", "--start-image", "--end-image", "--video-references", "--audio-references"):
                    skip = True
                    continue
                clean_args.append(tok)
            cost_cmd_fb = ["generate", "cost", *(["workflow", plan["model"]] if plan["is_workflow"] else [plan["model"]]), *clean_args]
            r = run([hf_bin(), *cost_cmd_fb, "--json"], check=False)
        if r.returncode == 0:
            c_json = json.loads(r.stdout.strip())
            est = float(c_json.get("credits", 0.0))
            est_str = f"{est:.2f}"
            total_cost += est
        else:
            est_str = f"估價失敗({(r.stderr or r.stdout).strip()[:40]})"

        takes_key = "keyframe_takes" if plan["stage"] == "keyframe" else "takes"
        n_takes = len(g.get(takes_key, []))
        max_r = int(g.get("max_retries", 2))
        refs = "、".join(p.name for _, p in plan["media_files"]) or "純文字"
        print(f"| `{gid}` | {plan['stage']} | `{plan['model']}` | {refs} | {n_takes}/{max_r} | {est_str} |")

    print(f"\n預估總消耗：{total_cost:.2f} credits（執行後預估剩餘：{balance - total_cost:.2f} credits）")
    print("確認無誤後，請逐顆執行（必須帶 --approved 才會扣點）：")
    for gid, g in targets:
        st = a.stage or g.get("stage", "video")
        print(f"  python3 -I scripts/engines/higgsfield_adapter.py run {a.project} --gen {gid} --stage {st} --approved")


def cmd_run(a):
    if not a.approved:
        die(
            "安全閘口攔截：未加 --approved 拒絕執行付費生成。\n"
            "請先執行 `estimate` 呈現官方點數估價單給使用者確認，取得同意後再加上 --approved。",
            code=2,
        )
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen or gen.get("engine") != "higgsfield":
        die(f"找不到 higgsfield generator '{a.gen}'")

    plan = build_gen_plan(proj, a.gen, gen, a.stage, do_upload=True)
    stage = plan["stage"]
    takes_key = "keyframe_takes" if stage == "keyframe" else "takes"
    takes = gen.setdefault(takes_key, [])
    max_r = int(gen.get("max_retries", 2))

    # 1. 參數指紋快取檢查（防誤重跑重複扣點）
    if not a.force:
        cached = next((t for t in takes if t.get("fingerprint") == plan["fingerprint"] and t.get("file") and (proj / t["file"]).exists()), None)
        if cached:
            print(f"命中參數指紋快取（零扣點，不重複呼叫）：{cached['file']}（take {cached['take']}，如確實要重抽請加 --force）")
            return

    # 2. 抽卡次數上限防呆
    if len(takes) >= max_r and not a.force:
        die(
            f"抽卡上限攔截：'{a.gen}'（{stage}）已嘗試 {len(takes)}/{max_r} 次。\n"
            "請先與使用者檢視既有 takes 並調整 Prompt／模型，若仍需加抽請加 --force。",
            code=3,
        )

    # 3. 執行前估價與餘額紀錄
    acct_before = run_hf_json(["account", "status"])
    bal_before = float(acct_before.get("credits", 0.0))

    create_cmd = ["generate", *(["workflow", plan["model"]] if plan["is_workflow"] else ["create", plan["model"]]), *plan["cli_args"], "--wait"]
    print(f"正在呼叫 Higgsfield（{a.gen} / {stage} / {plan['model']}，目前餘額 {bal_before:.2f}）…", flush=True)
    res = run_hf_json(create_cmd)

    urls = extract_result_urls(res)
    if not urls:
        die(f"生成完成但回應中找不到可下載的結果 URL：\n{json.dumps(res, ensure_ascii=False)[:800]}")

    take_num = len(takes) + 1
    out_dir = proj / "02_graphics" / a.gen
    out_dir.mkdir(parents=True, exist_ok=True)
    url = urls[0]
    ext = ".png" if stage == "keyframe" else ".mp4"
    m_ext = re.search(r"\.(png|jpg|jpeg|webp|mp4|mov)(?:\?|$)", url, re.I)
    if m_ext:
        ext = "." + m_ext.group(1).lower()
    fname = f"keyframe_take{take_num:02d}{ext}" if stage == "keyframe" else f"take{take_num:02d}{ext}"
    dst = out_dir / fname
    urllib.request.urlretrieve(url, str(dst))

    acct_after = run_hf_json(["account", "status"])
    bal_after = float(acct_after.get("credits", bal_before))
    spent = round(max(0.0, bal_before - bal_after), 2)
    job_id = res.get("id") or res.get("job_id") or ""

    take_rec = {
        "take": take_num,
        "file": dst.relative_to(proj).as_posix(),
        "model": plan["model"],
        "fingerprint": plan["fingerprint"],
        "job_id": job_id,
        "credits": spent,
        "status": "candidate",
        "created_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
    takes.append(take_rec)
    tl_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 寫入不可變成本紀錄 04_edit/cost_log.jsonl
    cost_log = proj / "04_edit" / "cost_log.jsonl"
    log_entry = {
        "timestamp": take_rec["created_at"],
        "engine": "higgsfield",
        "gen_id": a.gen,
        "stage": stage,
        "take": take_num,
        "model": plan["model"],
        "job_id": job_id,
        "credits_spent": spent,
        "balance_after": bal_after,
        "fingerprint": plan["fingerprint"],
        "file": take_rec["file"],
    }
    with cost_log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

    print(f"完成生成：{take_rec['file']}（實耗 {spent:.2f} credits，剩餘 {bal_after:.2f} credits）")

    # 產出視覺審核圖（Keyframe 與手繪並排對比；Video 產出 8 格聯絡表）
    if stage == "keyframe" and gen.get("sketch_ref"):
        sketch = proj / gen["sketch_ref"]
        if sketch.exists():
            cmp_p = out_dir / f"compare_kf_take{take_num:02d}.png"
            run([
                "magick", "montage", "-font", "/System/Library/Fonts/STHeiti Medium.ttc",
                "-label", "手繪分鏡", str(sketch),
                "-label", f"Higgsfield Keyframe take{take_num:02d}", str(dst),
                "-tile", "2x1", "-geometry", "540x960+12+12",
                "-background", "#18181b", "-fill", "#ffffff", "-pointsize", "24",
                str(cmp_p),
            ])
            print(f"手繪 vs Keyframe 對比圖：{cmp_p.relative_to(proj)}")
    elif stage == "video" and ext in (".mp4", ".mov"):
        sheet = out_dir / f"take{take_num:02d}_contact.png"
        r_d = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(dst)], check=False)
        dur = float(r_d.stdout.strip() or 3.0)
        run([
            "ffmpeg", "-y", "-v", "error", "-i", str(dst),
            "-vf", f"fps={8 / max(0.5, dur):.3f},scale=270:-1,tile=4x2:padding=6:color=#18181b",
            "-frames:v", "1", str(sheet),
        ], check=False)
        if sheet.exists():
            print(f"影片聯絡表預覽：{sheet.relative_to(proj)}")


def cmd_select(a):
    proj = resolve_project(a.project)
    tl_path, doc = load_timeline(proj, a.timeline)
    gen = (doc.get("generators") or {}).get(a.gen)
    if not gen:
        die(f"找不到 generator '{a.gen}'")
    stage = a.stage or gen.get("stage", "video")
    takes_key = "keyframe_takes" if stage == "keyframe" else "takes"
    takes = gen.get(takes_key, [])
    found = False
    for t in takes:
        if int(t.get("take", -1)) == a.take:
            t["status"] = "selected"
            found = True
        elif t.get("status") == "selected":
            t["status"] = "rejected"
    if not found:
        die(f"'{a.gen}'（{stage}）找不到 take {a.take}")
    tl_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已將 {a.gen}（{stage}）的 take {a.take:02d} 標記為 selected")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)

    sp.add_parser("status", help="查詢 Higgsfield 登入帳號與年費餘額").set_defaults(fn=cmd_status)

    md = sp.add_parser("models", help="列出可用模型 job_type")
    md.add_argument("--video", action="store_true")
    md.add_argument("--image", action="store_true")
    md.add_argument("--query", help="關鍵字過濾")
    md.set_defaults(fn=cmd_models)

    sp.add_parser("soul-list", help="列出雲端 Soul ID 與本機註冊表").set_defaults(fn=cmd_soul_list)

    es = sp.add_parser("estimate", help="零扣點估價分鏡表（執行前必跑）")
    es.add_argument("project")
    es.add_argument("--gen", help="只估單一 generator id")
    es.add_argument("--stage", choices=("keyframe", "video"))
    es.add_argument("--timeline", help="時間軸路徑")
    es.set_defaults(fn=cmd_estimate)

    rn = sp.add_parser("run", help="執行生成（必須帶 --approved 才會扣點）")
    rn.add_argument("project")
    rn.add_argument("--gen", required=True)
    rn.add_argument("--approved", action="store_true", help="已獲使用者確認點數估價後才可加上")
    rn.add_argument("--stage", choices=("keyframe", "video"))
    rn.add_argument("--force", action="store_true", help="略過快取或抽卡上限強制重抽")
    rn.add_argument("--timeline", help="時間軸路徑")
    rn.set_defaults(fn=cmd_run)

    sl = sp.add_parser("select", help="標記中選 take")
    sl.add_argument("project")
    sl.add_argument("gen")
    sl.add_argument("take", type=int)
    sl.add_argument("--stage", choices=("keyframe", "video"))
    sl.add_argument("--timeline", help="時間軸路徑")
    sl.set_defaults(fn=cmd_select)

    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
