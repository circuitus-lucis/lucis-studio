#!/usr/bin/env python3
"""口播素材粗剪：逐字稿 → 候選片段 → 剪輯表 → 成片。

  talkcut.py transcribe <專案>          00_raw 每支影片轉逐字稿（含逐字時間）→ 04_edit/transcripts/
  talkcut.py islands <專案>             依靜音切出說話片段並配上文字 → 04_edit/候選片段.tsv
  talkcut.py table <專案>               候選片段中 keep=1 的列 → 04_edit/剪輯表.csv（對齊到影格）
  talkcut.py render <專案> <vNN_描述>   依剪輯表出片 → 05_exports/vNN_描述.mp4
  talkcut.py align <專案> <成片名>      成片逐字時間對齊 04_edit/字幕稿.txt → 字幕.srt、逐句時間軸.md、words.json
                                         雙語：每則寫「中文 // English」，只用中文對齊，英文排在中文下方（需設 subtitle.secondary）
  talkcut.py subtitle <專案> <來源> <輸出>  字幕.srt 燒進來源成片 → 05_exports/<輸出>.mp4（檢查安全區寬度與每行字數上限）
  talkcut.py animate <專案> <來源> <輸出> [--subtitle]  依 04_edit/動畫表.json 疊上透明動畫／圖片資訊卡或 cutaway B-roll → 05_exports/<輸出>.mp4
                                         --subtitle：來源用無字幕粗剪，疊完動畫直接燒字幕，中間檔不進 05_exports
  talkcut.py sfx <專案> <來源> <輸出> [--plan 路徑]  依音效事件表混入 _library/sfx/ 音效（不動視訊軌）→ 05_exports/<輸出>.mp4
  talkcut.py music <專案> <來源> <輸出>     依 edit_config.json 的 music 疊上配樂（支援 ducking）→ 05_exports/<輸出>.mp4
  talkcut.py extract-frame <專案> <成片或原始檔名> <秒數> [--out 路徑]  抽無損單幀 PNG（供 Higgsfield 首尾幀橋接）
  talkcut.py grid <專案> <成片名> [秒數]    抽幀畫 100px 座標格線、字幕區與 Apple Vision 人臉避讓框（擺放資訊卡用）
  talkcut.py face-safe <專案> <成片名> [--samples 5]  多幀掃描人臉移動聯集並輸出安全擺卡區域座標
  talkcut.py words <專案> <起秒> <迄秒>     印出成片該段的逐字時間（依目前剪輯表）
  talkcut.py verify <專案> <成片名> [--table 剪輯表_vNN.csv]  逐一重新辨識成片接點，報告切到字／殘音與建議剪點

設定讀 04_edit/edit_config.json 的 output、layout、silence_cut、transcribe、subtitle、music。
"""
import csv, json, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIDEO_EXT = {".mov", ".mp4", ".m4v"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
VOICE_EQ = {
    "off": "",
    "mild": "highpass=f=85:poles=2",
    "cafe": "highpass=f=100:poles=2,equalizer=f=135:t=q:w=1.2:g=-5.5,equalizer=f=240:t=q:w=1.2:g=-2.0,equalizer=f=2200:t=q:w=1.0:g=2.5",
}
TABLE_HEADER = ["順序", "原始檔", "畫面", "原始檔起點(秒)", "長度(秒)", "時間軸起(秒)", "時間軸迄(秒)", "對應片段檔"]
CAND_HEADER = ["id", "keep", "file", "start", "end", "dur", "text"]


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw)


def project(arg):
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else ROOT / p
    if not (p / "04_edit").is_dir():
        sys.exit(f"找不到 {p}/04_edit")
    return p


def config(p):
    return json.loads((p / "04_edit" / "edit_config.json").read_text(encoding="utf-8"))


def raws(p):
    d = p / "00_raw"
    files = sorted(f for f in d.iterdir() if f.suffix.lower() in VIDEO_EXT) if d.is_dir() else []
    if not files:
        sys.exit(f"{d} 沒有影片")
    return files


def wav16k(src, dst):
    run(["ffmpeg", "-n", "-v", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(dst)])


def duration(f):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]).stdout)


def resolve_asset(p, rel):
    f = Path(rel)
    if f.is_absolute():
        return f
    return p / f if (p / f).exists() else ROOT / f


def layout_mode(cfg):
    mode = cfg.get("layout", {}).get("mode", "letterbox")
    if mode not in ("letterbox", "cover", "contain"):
        sys.exit(f"不支援的 layout.mode：{mode}（可用 letterbox / cover / contain）")
    return mode


def voice_eq(cfg):
    """回傳 (標籤, ffmpeg 濾鏡字串)。支援預設名（off / mild / cafe）或自訂 ffmpeg audio filter。"""
    v = (cfg.get("audio", {}).get("voice_eq") or cfg.get("output", {}).get("voice_eq") or "off").strip()
    if v in VOICE_EQ:
        return ("" if v == "off" else v), VOICE_EQ[v]
    return "custom", v


def frame_vf(cfg):
    o, lay = cfg["output"], cfg["layout"]
    w, h, mode = o["width"], o["height"], layout_mode(cfg)
    if mode == "letterbox":
        return f"scale={w}:-2,setsar=1"
    if mode == "cover":
        return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={lay['background']},setsar=1"


# ---------- transcribe ----------
def cmd_transcribe(p):
    tc = config(p)["transcribe"]
    model = ROOT / tc["model"]
    out = p / "04_edit" / "transcripts"
    out.mkdir(exist_ok=True)
    prompt = tc.get("prompt", "以下是繁體中文的口播內容。")
    with tempfile.TemporaryDirectory(prefix="talkcut-") as tmp:
        for f in raws(p):
            dst = out / f"{f.stem}.json"
            if dst.exists():
                print(f"略過（已存在）{dst.name}")
                continue
            w = Path(tmp) / f"{f.stem}.wav"
            wav16k(f, w)
            run(["whisper-cli", "-m", str(model), "-l", tc.get("language", "zh"), "-nfa",
                 "--dtw", "large.v3.turbo", "--prompt", prompt, "-ojf", "-of", str(out / f.stem), "-f", str(w)])
            print(f"完成 {dst.name}")


def tokens(json_path):
    """回傳 [(秒, 文字)]，用 DTW 時間；去掉特殊 token。"""
    d = json.loads(json_path.read_bytes().decode("utf-8", "replace"))
    out = []
    for seg in d["transcription"]:
        for t in seg["tokens"]:
            if t["text"].startswith("[_") or t.get("t_dtw", -1) < 0:
                continue
            out.append((t["t_dtw"] / 100, t["text"]))
    return out


# ---------- islands ----------
def levels(wav):
    """50ms 音框能量的第 20、95 百分位（dBFS），約略代表背景噪音與說話大聲處。"""
    import array, math, wave
    with wave.open(str(wav)) as w:
        a = array.array("h", w.readframes(w.getnframes()))
        n = w.getframerate() // 20
    db = sorted(10 * math.log10(max(sum(x * x for x in a[i:i + n]) / n, 1) / 32768 ** 2)
                for i in range(0, len(a) - n, n))
    return db[int(0.2 * (len(db) - 1))], db[int(0.95 * (len(db) - 1))]


def load_decisions(p):
    f = p / "04_edit" / "取捨.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"order": None, "remove": []}


def timelapses(p):
    """取捨.json 的 timelapse：{檔名: 成片秒數}。整支無聲縮時檔壓成指定長度，配靜音。"""
    return load_decisions(p).get("timelapse", {})


def subtract(a, b, cuts, min_len=0.25):
    """[a,b] 扣掉 cuts 裡的範圍，回傳剩下且長度 ≥ min_len 的段。"""
    parts = [[a, b]]
    for c0, c1 in cuts:
        nxt = []
        for x, y in parts:
            if c1 <= x or c0 >= y:
                nxt.append([x, y])
                continue
            if c0 > x:
                nxt.append([x, c0])
            if c1 < y:
                nxt.append([c1, y])
        parts = nxt
    return [pp for pp in parts if pp[1] - pp[0] >= min_len]


def silences(wav, noise_db, min_sil):
    err = subprocess.run(["ffmpeg", "-v", "info", "-i", str(wav), "-af",
                          f"silencedetect=noise={noise_db}dB:d={min_sil}", "-f", "null", "-"],
                         text=True, capture_output=True).stderr
    st = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    en = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return st, en


def cmd_islands(p):
    sc = config(p)["silence_cut"]
    pre, post = sc["pad_before_sec"], sc["pad_after_sec"]
    dec = load_decisions(p)
    files = raws(p)
    # order 的項目可以是檔名，或 [檔名, 起, 迄]：指定範圍整段照用、不切靜音（例如冷開場重複用的片段）
    names = [n if isinstance(n, str) else n[0] for n in dec["order"] or []]
    if dec["order"]:
        by_name = {f.name: f for f in files}
        missing = [n for n in names if n not in by_name]
        if missing:
            sys.exit(f"取捨.json 的 order 有找不到的檔案：{missing}")
        files = ([by_name[n] if isinstance(n, str) else (by_name[n[0]], n[1], n[2]) for n in dec["order"]]
                 + [f for f in files if f.name not in names])
    tl = dec.get("timelapse", {})
    rows = []
    with tempfile.TemporaryDirectory(prefix="talkcut-") as tmp:
        for f in files:
            if isinstance(f, tuple):
                f, a, b = f
                tj = p / "04_edit" / "transcripts" / f"{f.stem}.json"
                txt = "".join(x for t, x in tokens(tj) if a <= t <= b).strip() if tj.exists() else ""
                rows.append({"id": f"{f.stem[-4:]}-X{a:g}", "keep": "1", "file": f.name, "start": f"{a:.2f}",
                             "end": f"{b:.2f}", "dur": f"{b - a:.2f}", "text": txt})
                continue
            use = dec["order"] is None or f.name in names
            if f.name in tl:
                if use:
                    rows.append({"id": f"{f.stem[-4:]}-TL", "keep": "1", "file": f.name, "start": "0.00",
                                 "end": f"{duration(f):.2f}", "dur": f"{duration(f):.2f}", "text": "（縮時）"})
                continue
            tj = p / "04_edit" / "transcripts" / f"{f.stem}.json"
            if not tj.exists():
                if not use:
                    continue
                sys.exit(f"缺逐字稿 {tj.name}，先跑 transcribe")
            if sc.get("enabled", True):
                w = Path(tmp) / f"{f.stem}.wav"
                wav16k(f, w)
                dur = duration(w)
                # 門檻跟著每支檔案的音量走：放在背景噪音與說話大聲處之間的某個比例
                lo, hi = levels(w)
                thr = lo + (hi - lo) * sc["threshold_position"]
                st, en = silences(w, f"{thr:.1f}", sc["min_silence_sec"])
                if len(en) < len(st):
                    en.append(dur)
                # 說話區 = 靜音的補集，前後加墊並合併重疊
                spans, cur = [], 0.0
                for s, e in zip(st, en):
                    if s > cur:
                        spans.append([max(0, cur - pre), min(dur, s + post)])
                    cur = e
                if cur < dur:
                    spans.append([max(0, cur - pre), dur])
            else:
                dur = duration(f)
                spans = [[0.0, dur]]
            # 取捨.json 的 keep：整段保留、不切靜音（例如笑場）
            forced = [(r[1], r[2]) for r in dec.get("keep", []) if r[0] == f.name]
            spans = sorted(spans + [list(k) for k in forced])
            merged = []
            for a, b in spans:
                if merged and a <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            # 套用取捨：扣掉要剪的範圍（可能把一段切成兩段）
            cuts = [(r[1], r[2]) for r in dec["remove"] if r[0] == f.name]
            pieces = [pp for a, b in merged for pp in subtract(a, b, cuts)]
            texts = [""] * len(pieces)
            for t, txt in tokens(tj):
                if not pieces:
                    break
                i = min(range(len(pieces)), key=lambda k: 0 if pieces[k][0] <= t <= pieces[k][1]
                        else min(abs(t - pieces[k][0]), abs(t - pieces[k][1])))
                if pieces[i][0] - 0.3 <= t <= pieces[i][1] + 0.3:
                    texts[i] += txt
            for n, ((a, b), txt) in enumerate(zip(pieces, texts), 1):
                txt = txt.strip()
                hold = any(a < k1 and b > k0 for k0, k1 in forced)
                rows.append({"id": f"{f.stem[-4:]}-{n:02d}", "keep": "1" if (txt or hold) and use else "0", "file": f.name,
                             "start": f"{a:.2f}", "end": f"{b:.2f}", "dur": f"{b - a:.2f}", "text": txt})
    out = p / "04_edit" / "候選片段.tsv"
    if out.exists():
        sys.exit(f"{out} 已存在（裡面可能有取捨紀錄），要重建請先改名或刪除")
    with out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, CAND_HEADER, delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    kept = [r for r in rows if r["keep"] == "1"]
    print(f"{out}：{len(rows)} 段，有文字 {len(kept)} 段，合計 {sum(float(r['dur']) for r in kept):.1f}s")


# ---------- table ----------
def cmd_table(p):
    cfg = config(p)
    o, mode = cfg["output"], layout_mode(cfg)
    eq_tag, _ = voice_eq(cfg)
    msuf = ("" if mode == "letterbox" else f"_{mode}") + (f"_EQ{eq_tag}" if eq_tag else "")
    fps, lufs, speed = o["fps"], o["loudness_lufs"], o.get("speed", 1)
    # 原始檔時間對齊到 speed/fps 的格點，變速後每段剛好是整數影格
    grid = speed / fps
    snap = lambda x: round(float(x) / grid) * grid
    with (p / "04_edit" / "候選片段.tsv").open(encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh, delimiter="\t") if r["keep"].strip() == "1"]
    tl = timelapses(p)
    out, t = [], 0.0
    for i, r in enumerate(rows, 1):
        if r["file"] in tl:
            a, b = float(r["start"]), float(r["end"])
            d = round(tl[r["file"]] * fps) / fps  # 縮時：成片長度由 取捨.json 指定
            seg = f"01_clips/{Path(r['file']).stem}_TL{d:.3f}{msuf}.mkv"
            out.append([i, r["file"], r["text"], f"{a:.4f}", f"{b - a:.4f}", f"{t:.4f}", f"{t + d:.4f}", seg])
            t += d
            continue
        a, b = snap(r["start"]), snap(r["end"])
        if b <= a:
            sys.exit(f"{r['id']} 長度為 0")
        seg = f"01_clips/{Path(r['file']).stem}_{a:.3f}_{b:.3f}_L{-lufs:g}_S{speed:g}{msuf}.mkv"
        d = (b - a) / speed  # 成片上的長度
        out.append([i, r["file"], r["text"], f"{a:.4f}", f"{b - a:.4f}", f"{t:.4f}", f"{t + d:.4f}", seg])
        t += d
    dst = p / "04_edit" / "剪輯表.csv"
    with dst.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(TABLE_HEADER)
        w.writerows(out)
    print(f"{dst}：{len(out)} 段，總長 {t:.1f}s（{int(t // 60)}:{t % 60:04.1f}）")


# ---------- render ----------
def loudness(src, eq_af=""):
    """整支原始檔（套用前置人聲 EQ 後）的整合響度（LUFS）。"""
    af = f"{eq_af},ebur128" if eq_af else "ebur128"
    err = subprocess.run(["ffmpeg", "-v", "info", "-i", str(src), "-vn", "-af", af, "-f", "null", "-"],
                         text=True, capture_output=True).stderr
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", err)[-1])


def cut_segment(p, row, cfg, gains, tl):
    o = cfg["output"]
    dst = p / row["對應片段檔"]
    if dst.exists():
        return
    src = p / "00_raw" / row["原始檔"]
    a, d = float(row["原始檔起點(秒)"]), float(row["長度(秒)"])
    speed = o.get("speed", 1)
    od = float(row["時間軸迄(秒)"]) - float(row["時間軸起(秒)"])  # 變速後長度
    tmp = dst.with_suffix(".part.mkv")
    tmp.unlink(missing_ok=True)
    vf_frame = frame_vf(cfg)
    if row["原始檔"] in tl:  # 縮時：整支壓到 od 秒，原始檔沒有聲音，配靜音
        run(["ffmpeg", "-n", "-v", "error", "-i", str(src), "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
             "-map", "0:v", "-map", "1:a", "-t", f"{od:.4f}",
             "-vf", f"setpts=PTS/{d / od:.4f},fps={o['fps']},{vf_frame}",
             "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-pix_fmt", "yuv420p",
             "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(tmp)])
        tmp.rename(dst)
        return
    fade = 0.01
    peak = 10 ** (o["true_peak_db"] / 20)
    _, eq_af = voice_eq(cfg)
    eq_prefix = f"{eq_af}," if eq_af else ""
    run(["ffmpeg", "-n", "-v", "error", "-ss", f"{a:.4f}", "-t", f"{d:.4f}", "-i", str(src), "-t", f"{od:.4f}",
         "-vf", f"setpts=PTS/{speed:g},fps={o['fps']},{vf_frame}",
         "-af", f"aresample=48000,{eq_prefix}volume={gains[row['原始檔']]:.2f}dB,alimiter=limit={peak:.3f}:level=disabled,"
                f"atempo={speed:g},apad,afade=t=in:d={fade},afade=t=out:st={od - fade:.4f}:d={fade}",
         "-c:v", "libx264", "-crf", "16", "-preset", "veryfast", "-pix_fmt", "yuv420p",
         "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(tmp)])
    tmp.rename(dst)


def contact_sheet(video, total, outdir, n=24):
    frames = []
    for i in range(n):
        t = total * (i + 0.5) / n
        f = outdir / f"c{i:02d}.png"
        run(["ffmpeg", "-n", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
             "-vf", "scale=216:-2", str(f)])
        frames.append(str(f))
    sheet = outdir / "contact.png"
    run(["magick", "montage", *frames, "-tile", "8x", "-geometry", "+4+4", "-background", "#808080", str(sheet)])
    return sheet


def cmd_render(p, name, dry=False):
    cfg = config(p)
    o, lay = cfg["output"], cfg["layout"]
    with (p / "04_edit" / "剪輯表.csv").open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    total = float(rows[-1]["時間軸迄(秒)"])
    out = p / "05_exports" / f"{name}.mp4"
    print(f"{len(rows)} 段，總長 {total:.1f}s → {out}")
    if dry:
        return
    if out.exists():
        sys.exit(f"{out} 已存在，換新版本號")
    (p / "01_clips").mkdir(exist_ok=True)
    # 每支原始檔各自（先套用前置 EQ 再）調到同一響度，兩次錄影的音量才會一致
    tl = timelapses(p)
    eq_tag, eq_af = voice_eq(cfg)
    names = sorted({r["原始檔"] for r in rows} - set(tl))
    with ThreadPoolExecutor(4) as ex:
        gains = dict(zip(names, ex.map(lambda n: o["loudness_lufs"] - loudness(p / "00_raw" / n, eq_af), names)))
    eq_note = f"（前置 EQ：{eq_tag}）" if eq_tag else ""
    print(f"響度補償 dB{eq_note}：" + "、".join(f"{Path(n).stem[-4:]} {g:+.1f}" for n, g in gains.items()))
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda r: cut_segment(p, r, cfg, gains, tl), rows))
    with tempfile.TemporaryDirectory(prefix="talkcut-") as tmp:
        lst = Path(tmp) / "list.txt"
        lst.write_text("".join(f"file '{(p / r['對應片段檔']).as_posix()}'\n" for r in rows), encoding="utf-8")
        part = out.with_name(out.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        vf = ["-vf", f"pad={o['width']}:{o['height']}:0:{lay['video_y']}:color={lay['background']}"] if layout_mode(cfg) == "letterbox" else []
        run(["ffmpeg", "-n", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), *vf,
             "-c:v", o["vcodec"], "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p", "-r", str(o["fps"]),
             "-c:a", o["acodec"], "-b:a", "192k", "-movflags", "+faststart", str(part)])
        part.rename(out)
        real = duration(out)
        print(f"完成 {out}（{real:.2f}s，剪輯表 {total:.2f}s）")
        sheet_dir = Path(tempfile.mkdtemp(prefix="talkcut-sheet-"))
        print(f"縮圖總覽 {contact_sheet(out, real, sheet_dir)}")


# ---------- words ----------
def timeline_tokens(p, rows=None):
    """原始檔逐字時間依剪輯表換算成成片時間 → [(成片秒數, 文字)]。"""
    speed = config(p)["output"].get("speed", 1)
    if rows is None:
        with (p / "04_edit" / "剪輯表.csv").open(encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
    cache, out = {}, []
    for r in rows:
        f = r["原始檔"]
        if f not in cache:
            tj = p / "04_edit" / "transcripts" / f"{Path(f).stem}.json"
            cache[f] = tokens(tj) if tj.exists() else []  # 縮時檔沒有逐字稿
        a, d, t0 = float(r["原始檔起點(秒)"]), float(r["長度(秒)"]), float(r["時間軸起(秒)"])
        out += [(t0 + (t - a) / speed, x) for t, x in cache[f] if a <= t < a + d]
    return out


def cmd_words(p, lo, hi):
    """印出成片 lo–hi 秒的逐字時間（對動畫、找剪點用）。逐字時間約比實際發音晚 0.15–0.25 秒。"""
    print(" ".join(f"{x}@{t:.2f}" for t, x in timeline_tokens(p) if lo <= t < hi))


# ---------- align ----------
def norm(s):
    """只留中英數字，用來把字幕稿和逐字稿對齊。"""
    return [c for c in s.lower() if c.isalnum()]


def split_bilingual(line):
    """字幕稿一則「中文 // English」→ (中文, 英文)；沒有 // 時英文為空字串。網址的 :// 不算分隔。"""
    m = re.search(r"(?<!:)//", line)
    return (line[:m.start()].strip(), line[m.end():].strip()) if m else (line.strip(), "")


def fmt_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def fmt_mmss(t):
    return f"{int(t // 60)}:{t % 60:05.2f}"


def char_times(toks):
    """逐字稿展開成「字 → 時間」，多字 token 在它和下一個 token 之間平均分配 → (字表, 時間表)。"""
    wc, wt = [], []
    for i, (t, txt) in enumerate(toks):
        cs = norm(txt)
        nxt = toks[i + 1][0] if i + 1 < len(toks) else t + 0.3
        for k, c in enumerate(cs):
            wc.append(c)
            wt.append(t + (nxt - t) * k / max(len(cs), 1))
    for i in range(1, len(wt)):  # DTW 在換段處偶爾倒退，強制時間只往後走
        wt[i] = max(wt[i], wt[i - 1])
    return wc, wt


def script_times(cc, wc, wt):
    """字幕稿的字 cc 對上逐字稿 (wc, wt) → (每個字的時間, 直接對上的字數)。"""
    import difflib
    # 依差異區塊對應：相同的字直接取時間；改字（例如 哈囉/Hello）按比例對到逐字稿同一段；
    # 逐字稿沒有的字，取前後兩個逐字稿字的中間
    pos = [0.0] * len(cc)
    matched = 0
    wt_at = lambda j: wt[min(max(j, 0), len(wt) - 1)]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, cc, wc, autojunk=False).get_opcodes():
        for k in range(i1, i2):
            if tag == "equal":
                pos[k] = wt[j1 + k - i1]
                matched += 1
            elif tag == "replace":
                pos[k] = wt_at(j1 + int((k - i1) * (j2 - j1) / (i2 - i1)))
            elif tag == "delete":
                pos[k] = (wt_at(j1 - 1) + wt_at(j1)) / 2 if j1 > 0 else wt_at(0)
    return pos, matched


def cmd_align(p, name):
    """用成片的逐字時間對齊 04_edit/字幕稿.txt → 字幕.srt、逐句時間軸.md。"""
    video = p / "05_exports" / f"{name}.mp4"
    paras = [[ln.strip() for ln in blk.splitlines() if ln.strip()]
             for blk in (p / "04_edit" / "字幕稿.txt").read_text(encoding="utf-8").split("\n\n")]
    paras = [b for b in paras if b]
    # 時間來源：原始檔逐字時間（每支單獨辨識，較準）依剪輯表換算成成片時間
    with (p / "04_edit" / "剪輯表.csv").open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if abs(float(rows[-1]["時間軸迄(秒)"]) - duration(video)) > 0.1:
        sys.exit(f"剪輯表總長和 {video.name} 不符，剪輯表可能已經改過")
    wc, wt = char_times(timeline_tokens(p))
    # 雙語：每則「中文 // English」只拿中文對齊逐字稿，英文照抄進字幕
    cues, seconds = [], []
    for pi, b in enumerate(paras):
        for line in b:
            first, second = split_bilingual(line)
            cues.append((pi, first))
            seconds.append(second)
    bilingual = bool((config(p).get("subtitle") or {}).get("secondary"))
    if any(seconds) and not bilingual:
        sys.exit("字幕稿有「// 英文」的雙語字幕，但 edit_config.json 沒設定 subtitle.secondary（第二語言的字級與字型）")
    if bilingual:
        missing = [line for (_, line), s in zip(cues, seconds) if not s]
        if missing:
            sys.exit("edit_config.json 設定了雙語字幕，但這些字幕沒有「// 英文」：" + "、".join(missing))
    cc, owner = [], []
    for ci, (_, line) in enumerate(cues):
        for c in norm(line):
            cc.append(c)
            owner.append(ci)
    pos, matched = script_times(cc, wc, wt)
    total = duration(video)
    starts, lasts = [None] * len(cues), [None] * len(cues)
    for i, ci in enumerate(owner):
        starts[ci] = pos[i] if starts[ci] is None else starts[ci]
        lasts[ci] = pos[i]
    for ci in range(len(cues)):  # 沒有字的字幕（例如「（笑）」）夾在前後兩則之間
        if starts[ci] is None:
            prev = lasts[ci - 1] + 0.3 if ci else 0
            nxt = next((starts[k] for k in range(ci + 1, len(cues)) if starts[k] is not None), total)
            starts[ci], lasts[ci] = prev, nxt - 0.3
    st = [max(0.0, s - 0.08) for s in starts]
    srt, spans = [], []
    for ci, (pi, line) in enumerate(cues):
        s = st[ci]
        nxt = st[ci + 1] if ci + 1 < len(cues) else total
        e = min(nxt, lasts[ci] + 0.45)
        if e - s < 0.6:  # 太短看不到：至少 0.6 秒，必要時把下一則往後推
            e = min(s + 0.6, total)
            if ci + 1 < len(cues) and st[ci + 1] < e:
                st[ci + 1] = e
        spans.append((pi, s, e))
        text = line.replace("|", "\n") + (f"\n{seconds[ci]}" if seconds[ci] else "")  # 雙語時英文固定在最後一行
        srt.append(f"{ci + 1}\n{fmt_srt(s)} --> {fmt_srt(e)}\n{text}\n")
    (p / "04_edit" / "字幕.srt").write_text("\n".join(srt), encoding="utf-8")
    md = [f"# 逐句時間軸（{name}）\n", "時間為成片時間。一段＝一句完整的話；字幕切法見 字幕稿.txt。\n",
          "| # | 起 | 迄 | 內容 |", "|---|---|---|---|"]
    for pi, b in enumerate(paras):
        ss = [s for q, s, _ in spans if q == pi]
        ee = [e for q, _, e in spans if q == pi]
        parts = [re.sub(r"(?<=[？！])\|", "", ln).replace("|", "，") for ln in (split_bilingual(x)[0] for x in b)]
        text = "".join(x if x.endswith(("？", "！", "。", "）")) or i == len(parts) - 1 or parts[i + 1].startswith("（")
                       else x + "，" for i, x in enumerate(parts))
        md.append(f"| {pi + 1} | {fmt_mmss(min(ss))} | {fmt_mmss(max(ee))} | {text} |")
    (p / "04_edit" / "逐句時間軸.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    # 同步產出 words.json（供 Remotion 動態字幕、SFX 與 timeline.json 的 anchor_word 精準對位）
    word_items = []
    idx = 0
    while idx < len(cc):
        ci = owner[idx]
        if cc[idx].isascii() and cc[idx].isalnum():
            j = idx + 1
            while j < len(cc) and owner[j] == ci and cc[j].isascii() and cc[j].isalnum():
                j += 1
            txt = "".join(cc[idx:j])
            s_t = pos[idx]
            e_t = pos[j] if j < len(pos) and owner[j] == ci else min(spans[ci][2], pos[j - 1] + 0.18)
            idx = j
        else:
            txt = cc[idx]
            s_t = pos[idx]
            e_t = pos[idx + 1] if idx + 1 < len(pos) and owner[idx + 1] == ci else min(spans[ci][2], s_t + 0.18)
            idx += 1
        word_items.append({
            "word": txt,
            "start": round(max(0.0, s_t), 3),
            "end": round(max(s_t + 0.04, e_t), 3),
            "cue_index": ci,
        })
    cue_items = [
        {"index": ci, "para_index": pi, "start": round(s, 3), "end": round(e, 3), "text": cues[ci][1],
         **({"secondary": seconds[ci]} if seconds[ci] else {})}
        for ci, (pi, s, e) in enumerate(spans)
    ]
    words_doc = {
        "video": f"{name}.mp4",
        "duration": round(total, 3),
        "cues": cue_items,
        "words": word_items,
    }
    (p / "04_edit" / "words.json").write_text(json.dumps(words_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"字幕 {len(cues)} 則、{len(paras)} 句；字幕稿 {len(cc)} 字中 {matched} 字直接對上逐字稿（已輸出 字幕.srt、逐句時間軸.md、words.json）")


# ---------- verify ----------
def energy(src, t0, t1):
    """原始檔 t0–t1 秒的 10ms 音框能量 → [(秒, dBFS)]。"""
    import array, math
    t0 = max(0.0, t0)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t0:.3f}", "-t", f"{t1 - t0:.3f}", "-i", str(src),
                          "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], check=True, capture_output=True).stdout
    a = array.array("h", raw)
    n = 160
    return [(t0 + i / 16000, 10 * math.log10(max(sum(x * x for x in a[i:i + n]) / n, 1) / 32768 ** 2))
            for i in range(0, len(a) - n + 1, n)]


def quiet_point(curve, x, lo, hi):
    """從剪點 x 往 lo（或 hi）方向找第一段安靜區，回傳 (建議剪點, 該點 dB, 安靜區起, 迄)。
    安靜＝比搜尋範圍內最低點高不到 6 dB。"""
    rng = [(t, d) for t, d in curve if lo <= t <= hi]
    floor = min(d for _, d in rng)
    seq = sorted(rng, reverse=lo < x)  # 由剪點往外掃
    run_ = []
    for t, d in seq:
        if d <= floor + 6:
            run_.append((t, d))
        elif run_:
            break
    t, d = min(run_, key=lambda z: z[1])
    ts = [z[0] for z in run_]
    return t, d, min(ts), max(ts) + 0.01


def hear(p, video, spans):
    """成片的多個 (起, 迄) 片段各自單獨辨識（一次載入模型）→ 每段 [(成片秒數, 文字)]。"""
    tc = config(p)["transcribe"]
    with tempfile.TemporaryDirectory(prefix="talkcut-verify-") as tmp:
        wavs = []
        for k, (a, b) in enumerate(spans):
            w = Path(tmp) / f"s{k:03d}.wav"
            run(["ffmpeg", "-n", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(video),
                 "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(w)])
            wavs.append(w)
        cmd = ["whisper-cli", "-m", str(ROOT / tc["model"]), "-l", tc.get("language", "zh"), "-nfa", "--dtw",
               "large.v3.turbo", "--prompt", tc.get("prompt", "以下是繁體中文的口播內容。"), "-ojf", "-np"]
        for w in wavs:
            cmd += ["-f", str(w)]
        run(cmd)
        return [[(a + t, x) for t, x in tokens(Path(f"{w}.json"))] for (a, _), w in zip(spans, wavs)]


def joint_issues(ec, et, heard, T, near=0.6, lag=0.2):
    """參考文字 (ec, et) 對照接點 T 附近重新辨識的結果 → [(側, 差異, 參考的字, 聽到的字)]。
    只留像是剪點造成的差異：靠近接點、不在辨識片段邊緣、三字以內、不是等長的聽錯字、不是英文。"""
    import difflib
    rc, rt = char_times(heard)
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ec, rc, autojunk=False).get_opcodes():
        if tag == "equal" or j1 == 0 or j2 == len(rc):
            continue
        a, b = "".join(ec[i1:i2]), "".join(rc[j1:j2])
        if not any(abs(t - T) <= near for t in et[i1:i2] + rt[j1:j2]):
            continue
        if max(len(a), len(b)) > 3 or (tag == "replace" and len(a) == len(b)) or (a + b).isascii():
            continue
        # 參考的字依剪輯表歸屬前後段；聽到的字要扣掉 DTW 延遲再比
        side = "後段開頭" if (et[i1] if i2 > i1 else rt[j1] - lag) >= T else "前段結尾"
        out.append((side, {"delete": "少字", "insert": "多字", "replace": "異字"}[tag], a, b))
    return out


def cmd_verify(p, name, table=None):
    """成片每個接點附近單獨重新辨識，找切到字或殘音的接點，附原始檔能量低點與建議剪點。只輸出報告。

    每個接點用三個錯開的片段（前後 2/2、1.5/2.5、2.5/1.5 秒）各辨識一次，分別對照 字幕稿.txt 與
    原始檔逐字稿（依剪輯表換算；還沒有字幕稿時只對照逐字稿）。同一種差異要在兩個以上片段、而且兩份參考都出現才標出：
    單次辨識的聽錯會被濾掉，字幕稿刪掉、但其實有講的贅詞也不會誤報。"""
    wins = [(2.0, 2.0), (1.5, 2.5), (2.5, 1.5)]
    video = p / "05_exports" / f"{name}.mp4"
    tpath = p / "04_edit" / (table or "剪輯表.csv")
    with tpath.open(encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    total = duration(video)
    if abs(float(rows[-1]["時間軸迄(秒)"]) - total) > 0.1:
        sys.exit(f"{tpath.name} 總長和 {video.name} 不符；舊版成片請用 --table 指定當時的剪輯表")
    # 兩份參考在成片上的（DTW）時間：原始檔逐字稿、對上逐字稿的字幕稿
    wc, wt = char_times(timeline_tokens(p, rows))
    script = p / "04_edit" / "字幕稿.txt"
    if script.exists():
        cc = norm(script.read_text(encoding="utf-8"))
        pos, _ = script_times(cc, wc, wt)
    else:
        print("沒有 04_edit/字幕稿.txt，只對照原始檔逐字稿（Whisper 略過的口誤會看不出來）")
        cc, pos = wc, wt
    joints = [(i, float(rows[i]["時間軸起(秒)"])) for i in range(1, len(rows))]
    print(f"{len(joints)} 個接點 × {len(wins)} 個片段重新辨識中…", flush=True)
    spans = [(max(0, T - lo), min(total, T + hi)) for _, T in joints for lo, hi in wins]
    heard = hear(p, video, spans)
    around = lambda cs, ts, T: ([c for c, t in zip(cs, ts) if T - 3 <= t <= T + 3], [t for t in ts if T - 3 <= t <= T + 3])
    flagged = []
    for n, (i, T) in enumerate(joints):
        ec, et = around(cc, pos, T)
        sc, st = around(wc, wt, T)
        votes, shown = {}, {}
        for h in heard[n * len(wins):(n + 1) * len(wins)]:
            src = {(s, k) for s, k, _, _ in joint_issues(sc, st, h, T)}
            for s, k, a, b in joint_issues(ec, et, h, T):
                v = votes.setdefault((s, k), [0, 0])
                v[0] += 1
                v[1] += (s, k) in src
                shown.setdefault((s, k), (a, b, "".join(char_times(h)[0])))
        hit = [(key, shown[key]) for key, (v0, v1) in votes.items() if v0 >= 2 and v1 >= 2]
        if hit:
            flagged.append((i, T, hit, "".join(ec)))
    print(f"{len(joints)} 個接點，疑似有問題 {len(flagged)} 個（成片 {video.name}，剪輯表 {tpath.name}）\n")
    for i, T, hit, e in flagged:
        L, R = rows[i - 1], rows[i]
        out = float(L["原始檔起點(秒)"]) + float(L["長度(秒)"])
        inn = float(R["原始檔起點(秒)"])
        print(f"■ 接點 {i}/{i + 1}  成片 {fmt_mmss(T)}  {L['原始檔']} 出點 {out:.3f} → {R['原始檔']} 入點 {inn:.3f}")
        print(f"  參考：{e}")
        for (side, kind), (a, b, r) in hit:
            print(f"  {side} {kind}：參考「{a}」／聽到「{b}」　（辨識：{r}）")
        # 依問題位置決定要動哪一個剪點、往哪個方向找能量低點
        fixes = set()
        for (side, kind), _ in hit:
            if side == "後段開頭":
                fixes.add(("入點", R["原始檔"], inn, "延後" if kind == "多字" else "提前"))
            else:
                fixes.add(("出點", L["原始檔"], out, "提前" if kind == "多字" else "延後"))
        for which, f, x, way in sorted(fixes):
            if f in timelapses(p):  # 縮時檔沒有聲音，不用找能量低點
                continue
            lo, hi = (x - 0.5, x) if way == "提前" else (x, x + 0.5)
            curve = energy(p / "00_raw" / f, x - 0.6, x + 0.6)
            t, d, q0, q1 = quiet_point(curve, x, lo, hi)
            print(f"  {which} {f} {x:.3f} 建議{way}到 {t:.2f}（{d:.0f} dB，安靜區 {q0:.2f}–{q1:.2f}）")
            pts = [(tt, dd) for k, (tt, dd) in enumerate(curve) if k % 2 == 0 and lo - 0.1 <= tt <= hi + 0.1]
            print("    能量 " + " ".join(f"{tt:.2f}:{dd:.0f}" for tt, dd in pts))
        print()
    print("只是報告：要修剪點請改 取捨.json 再重跑 islands / table / render，並對新成片再跑一次 verify。")


# ---------- subtitle ----------
def line_chars(s):
    """字幕一行的字數：全形字元算 1、半形字元算 0.5，空白不算。"""
    return sum(0 if c.isspace() else (0.5 if ord(c) < 0x2E80 else 1) for c in s)


def subtitle_cues(p, st):
    """讀 04_edit/字幕.srt → [(起, 迄, [中文行…], 英文行)]，並檢查中文每行字數上限（subtitle.max_chars_per_line）。
    設了 subtitle.secondary（雙語）時，每則最後一行是英文（align 寫入的固定位置）；否則英文行為空字串。"""
    blocks = (p / "04_edit" / "字幕.srt").read_text(encoding="utf-8").strip().split("\n\n")
    bilingual = bool(st.get("secondary"))
    cues = []
    for b in blocks:
        ln = b.splitlines()
        a, e = [sum(float(x) * m for x, m in zip(t.replace(",", ".").split(":"), (3600, 60, 1))) for t in ln[1].split(" --> ")]
        if bilingual and len(ln) < 4:
            sys.exit(f"雙語字幕第 {ln[0]} 則缺中文或英文行，請改 字幕稿.txt（中文 // English）後重跑 align")
        cues.append((a, e, ln[2:-1], ln[-1]) if bilingual else (a, e, ln[2:], ""))
    max_chars = st.get("max_chars_per_line")
    if max_chars:
        too_long = [f"{line}（{line_chars(line):g} 字）" for _, _, lines, _ in cues for line in lines if line_chars(line) > max_chars]
        if too_long:
            sys.exit(f"超過每行 {max_chars} 字上限，未出片，請改 字幕稿.txt 斷行後重跑 align：" + "、".join(too_long))
    return cues


def cmd_subtitle(p, src_name, out_name, src=None):
    """把 04_edit/字幕.srt 燒進 05_exports/<src>.mp4（或指定的 src 路徑）→ 05_exports/<out>.mp4。"""
    cfg = config(p)
    o, st = cfg["output"], cfg["subtitle"]
    src, out = src or p / "05_exports" / f"{src_name}.mp4", p / "05_exports" / f"{out_name}.mp4"
    if out.exists():
        sys.exit(f"{out} 已存在，換新版本號")
    cues = subtitle_cues(p, st)
    W = st["box_right"] - st["box_left"]
    lh = round(st["size_px"] * st["line_height"])
    shadow = st.get("shadow", False)
    main = (st["font"], st["size_px"], st["stroke_px"], st["color"])
    sec = st.get("secondary") or {}
    if sec:  # 雙語：英文一行排在中文兩行之下，字型字級可另設
        sub = (sec.get("font", st["font"]), sec["size_px"], sec.get("stroke_px", st["stroke_px"]), sec.get("color", st["color"]))
        y_sub = st["stroke_px"] * 2 + lh * 2 + sec.get("gap_px", 6)
        H = y_sub + round(sec["size_px"] * st["line_height"]) + sub[2] * 2 + (16 if shadow else 0)
    else:
        H = lh * 2 + st["stroke_px"] * 4 + (16 if shadow else 0)
    fps, total = o["fps"], duration(src)
    snap = lambda t: round(t * fps) / fps
    with tempfile.TemporaryDirectory(prefix="talkcut-sub-") as tmp:
        tmp = Path(tmp)
        blank = tmp / "blank.png"
        run(["magick", "-size", f"{W}x{H}", "xc:none", f"PNG32:{blank}"])  # 固定 RGBA，格式不一致會讓字幕軌壞掉
        too_wide = []
        def render(i_cue):
            i, (_, _, lines, second) = i_cue
            f = tmp / f"c{i:04d}.png"
            draw = ["-size", f"{W}x{H}", "xc:none", "-gravity", "north"]
            y0 = st["stroke_px"] * 2 + (lh if len(lines) == 1 else 0)  # 單行時貼齊下面那一行的位置
            rows = [(line, y0 + k * lh, main) for k, line in enumerate(lines)] + ([(second, y_sub, sub)] if second else [])
            for line, y, (font, size, stroke, color) in rows:
                draw += ["-font", font, "-pointsize", str(size),
                         "-stroke", st["stroke_color"], "-strokewidth", str(stroke * 2), "-fill", st["stroke_color"],
                         "-annotate", f"+0+{y}", line, "-stroke", "none", "-fill", color, "-annotate", f"+0+{y}", line]
                wpx = int(run(["magick", "-font", font, "-pointsize", str(size), f"label:{line}",
                               "-format", "%w", "info:"]).stdout)
                if wpx + stroke * 2 > W:
                    too_wide.append(f"{line}（{wpx}px）")
            if shadow:
                # 基底空白畫布定死 W×H，文字圖層複製出柔和黑影再平鋪回 W×H
                cmd = ["magick", "-size", f"{W}x{H}", "xc:none", "(", *draw, ")",
                       "(", "+clone", "-background", "black", "-shadow", "65x4+0+4", ")",
                       "+swap", "-background", "none", "-layers", "flatten", f"PNG32:{f}"]
            else:
                cmd = ["magick", *draw, f"PNG32:{f}"]
            run(cmd)
            return f
        with ThreadPoolExecutor(6) as ex:
            pngs = list(ex.map(render, enumerate(cues)))
        if too_wide:
            sys.exit("超出安全區寬度，未出片，請改 字幕稿.txt 斷行後重跑 align：" + "、".join(too_wide))
        lst, t = [], 0.0
        for (a, e, _, _), f in zip(cues, pngs):
            a, e = snap(a), snap(e)
            if a > t:
                lst.append((blank, a - t))
            lst.append((f, e - a))
            t = e
        lst.append((blank, max(snap(total) - t, 1 / fps)))
        txt = "".join(f"file '{f.as_posix()}'\nduration {d:.4f}\n" for f, d in lst) + f"file '{blank.as_posix()}'\n"
        (tmp / "list.txt").write_text(txt, encoding="utf-8")
        part = out.with_name(out.stem + ".part.mp4")
        part.unlink(missing_ok=True)
        run(["ffmpeg", "-n", "-v", "error", "-i", str(src), "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
             "-filter_complex", f"[1:v]fps={fps},format=rgba[s];[0:v][s]overlay={st['box_left']}:{st['top_y']}:eof_action=pass[v]",
             "-map", "[v]", "-map", "0:a", "-c:v", o["vcodec"], "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
             "-r", str(fps), "-c:a", "copy", "-movflags", "+faststart", str(part)])
        part.rename(out)
    print(f"完成 {out}（{duration(out):.2f}s，{len(cues)} 則字幕）")


# ---------- animate ----------
def pos_expr(val, axis):
    if val is None:
        return "0"
    if isinstance(val, (int, float)):
        return f"{val:g}"
    if val == "center":
        return "(W-w)/2" if axis == "x" else "(H-h)/2"
    return str(val)


def cmd_animate(p, src_name, out_name, burn_sub=False):
    """依 04_edit/動畫表.json 疊上透明動畫（如 HyperFrames ProRes 4444 MOV）或圖片資訊卡（PNG/JPG/WebP）。
    burn_sub：疊完動畫的中間檔放暫存目錄，接著燒 04_edit/字幕.srt，只有含字幕的成片進 05_exports
    （字幕永遠在動畫之上，半透明遮罩不會壓暗字幕）。"""
    o = config(p)["output"]
    src, out = p / "05_exports" / f"{src_name}.mp4", p / "05_exports" / f"{out_name}.mp4"
    if out.exists():
        sys.exit(f"{out} 已存在，換新版本號")
    if burn_sub:
        if not (p / "04_edit" / "字幕.srt").exists():
            sys.exit("--subtitle 需要 04_edit/字幕.srt，先跑 align")
        subtitle_cues(p, config(p)["subtitle"])  # 先檢查字數，不合格就不花時間疊動畫
    items = json.loads((p / "04_edit" / "動畫表.json").read_text(encoding="utf-8")).get("items", [])
    if not items:
        sys.exit("04_edit/動畫表.json 沒有項目")
    inputs, chain, last = ["-i", str(src)], [], "0:v"
    for i, it in enumerate(items, 1):
        f = resolve_asset(p, it["file"])
        if not f.exists():
            sys.exit(f"找不到素材檔 {it['file']}")
        is_img = f.suffix.lower() in IMAGE_EXT
        mode = it.get("mode", "overlay")
        s = float(it["start"])
        if is_img:
            if "duration" not in it:
                sys.exit(f"圖片資訊卡缺少 duration：{it['file']}")
            d = float(it["duration"])
            inputs += ["-loop", "1", "-framerate", str(o["fps"]), "-t", f"{d:.3f}", "-i", str(f)]
            ops = ["format=rgba"]
            fade = float(it.get("fade", 0.25))
            x = "0" if mode == "cutaway" else pos_expr(it.get("x", "center"), "x")
            y = "0" if mode == "cutaway" else pos_expr(it.get("y", "center"), "y")
        else:
            d = float(it.get("duration", duration(f)))
            trim_in = float(it.get("in", 0.0))
            if trim_in > 0:
                inputs += ["-ss", f"{trim_in:.3f}", "-t", f"{d:.3f}", "-i", str(f)]
            elif "duration" in it:
                inputs += ["-t", f"{d:.3f}", "-i", str(f)]
            else:
                inputs += ["-i", str(f)]
            ops = []
            fade = float(it.get("fade", 0))
            if fade > 0 or mode == "cutaway":
                ops.append("format=rgba")
            x = "0" if mode == "cutaway" else pos_expr(it.get("x", 0), "x")
            y = "0" if mode == "cutaway" else pos_expr(it.get("y", 0), "y")
        if mode == "cutaway":
            ops.append(f"scale={o['width']}:{o['height']}:force_original_aspect_ratio=increase,crop={o['width']}:{o['height']},setsar=1")
        elif it.get("width"):
            ops.append(f"scale={int(it['width'])}:-1:flags=lanczos")
        if fade > 0:
            fd = min(fade, d / 2)
            ops += [f"fade=t=in:st=0:d={fd:.3f}:alpha=1", f"fade=t=out:st={max(0.0, d - fd):.3f}:d={fd:.3f}:alpha=1"]
        ops.append(f"setpts=PTS+{s:.3f}/TB")
        chain.append(f"[{i}:v]{','.join(ops)}[a{i}]")
        chain.append(f"[{last}][a{i}]overlay={x}:{y}:eof_action=pass:enable='between(t,{s:.3f},{s + d:.3f})'[v{i}]")
        last = f"v{i}"
        kind = "切出畫面" if mode == "cutaway" else ("圖卡" if is_img else "動畫")
        print(f"  [{kind}] {s:7.2f}s–{s + d:7.2f}s  ({x},{y})  {it['file']}")
    encode = lambda dst: run(["ffmpeg", "-n", "-v", "error", *inputs, "-filter_complex", ";".join(chain), "-map", f"[{last}]",
                              "-map", "0:a", "-c:v", o["vcodec"], "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                              "-r", str(o["fps"]), "-c:a", "copy", "-movflags", "+faststart", str(dst)])
    if burn_sub:
        with tempfile.TemporaryDirectory(prefix="talkcut-anim-") as tmp:
            mid = Path(tmp) / "animated.mp4"
            encode(mid)
            print(f"動畫已疊上（{len(items)} 個疊加項目，中間檔放暫存目錄），接著燒字幕")
            cmd_subtitle(p, None, out_name, src=mid)
        return
    part = out.with_name(out.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    encode(part)
    part.rename(out)
    print(f"完成 {out}（{duration(out):.2f}s，{len(items)} 個疊加項目）")


# ---------- music ----------
def cmd_music(p, src_name, out_name):
    """依 edit_config.json 的 music 疊上配樂（支援自動循環、說話時側鏈壓低音量 ducking、片尾淡出）。"""
    cfg = config(p)
    o, mc = cfg["output"], cfg.get("music", {})
    mfile = mc.get("file", "").strip()
    if not mfile:
        sys.exit("edit_config.json 的 music.file 未設定")
    bgm = resolve_asset(p, mfile)
    if not bgm.exists():
        sys.exit(f"找不到配樂檔 {mfile}")
    src, out = p / "05_exports" / f"{src_name}.mp4", p / "05_exports" / f"{out_name}.mp4"
    if out.exists():
        sys.exit(f"{out} 已存在，換新版本號")
    total = duration(src)
    vol = float(mc.get("volume_db", -20))
    fade = min(float(mc.get("fade_out_sec", 1.5)), total)
    duck = bool(mc.get("duck_under_voice", True))
    peak = 10 ** (o["true_peak_db"] / 20)
    chain = [f"[1:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{total:.4f},asetpts=PTS-STARTPTS,volume={vol:.1f}dB[bgm0]"]
    if duck:
        chain += [
            "[0:a]aresample=48000,aformat=channel_layouts=stereo,asplit=2[voice][sc]",
            "[bgm0][sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=400[bgm1]",
        ]
    else:
        chain += [
            "[0:a]aresample=48000,aformat=channel_layouts=stereo[voice]",
            "[bgm0]anull[bgm1]",
        ]
    if fade > 0:
        chain.append(f"[bgm1]afade=t=out:st={max(0.0, total - fade):.4f}:d={fade:.4f}[bgm]")
    else:
        chain.append("[bgm1]anull[bgm]")
    chain.append(f"[voice][bgm]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,alimiter=limit={peak:.3f}:level=disabled[aout]")
    part = out.with_name(out.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    run(["ffmpeg", "-n", "-v", "error", "-i", str(src), "-stream_loop", "-1", "-i", str(bgm),
         "-filter_complex", ";".join(chain), "-map", "0:v", "-map", "[aout]",
         "-c:v", "copy", "-c:a", o["acodec"], "-b:a", "192k", "-movflags", "+faststart", str(part)])
    part.rename(out)
    print(f"完成 {out}（{duration(out):.2f}s，配樂 {bgm.name}，{vol:+.1f} dB，duck={'開' if duck else '關'}）")


# ---------- Apple Vision face detection (macOS native, zero-dep) ----------
_VISION_FACE_SWIFT = r"""
import Foundation
import Vision
import ImageIO

guard CommandLine.arguments.count >= 2 else { exit(2) }
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let src = CGImageSourceCreateWithURL(url as CFURL, nil),
      let cgImg = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    print("[]")
    exit(0)
}
let req = VNDetectFaceRectanglesRequest()
let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
do {
    try handler.perform([req])
    let boxes = (req.results ?? []).map { obs -> [String: Double] in
        let b = obs.boundingBox
        return ["x": Double(b.origin.x), "y": Double(b.origin.y),
                "w": Double(b.size.width), "h": Double(b.size.height)]
    }
    let data = try JSONSerialization.data(withJSONObject: boxes)
    print(String(data: data, encoding: .utf8) ?? "[]")
} catch {
    print("[]")
}
"""


def detect_faces_vision(img_path: Path, width: int, height: int, pad_ratio: float = 0.22) -> list[dict]:
    """使用 macOS 原生 Apple Vision（零外部模型、零授權風險）偵測人臉並換算成像素座標與安全避讓框。"""
    if sys.platform != "darwin":
        return []
    r = subprocess.run(
        ["swift", "-", str(img_path)],
        input=_VISION_FACE_SWIFT,
        text=True,
        capture_output=True,
        check=False,
    )
    if r.returncode != 0 or not r.stdout.strip():
        return []
    try:
        raw_boxes = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return []
    faces = []
    for b in raw_boxes:
        x1 = int(round(b["x"] * width))
        w = int(round(b["w"] * width))
        # Vision 原點在左下角，換算為影像左上角座標
        y2 = int(round((1.0 - b["y"]) * height))
        h = int(round(b["h"] * height))
        y1 = max(0, y2 - h)
        x2 = min(width, x1 + w)
        px = int(round(w * pad_ratio))
        py_top = int(round(h * (pad_ratio + 0.18)))  # 上緣多留額頭與頭髮
        py_bot = int(round(h * pad_ratio))
        faces.append({
            "x1": max(0, x1), "y1": y1, "x2": x2, "y2": min(height, y2),
            "pad_x1": max(0, x1 - px), "pad_y1": max(0, y1 - py_top),
            "pad_x2": min(width, x2 + px), "pad_y2": min(height, y2 + py_bot),
        })
    return faces


def _summarize_safe_zones(faces: list[dict], width: int, height: int, sub_top: int) -> list[str]:
    if not faces:
        return [f"未偵測到人臉（自由區：X=48–{width - 48}，Y=80–{max(80, sub_top - 24)}）"]
    ux1 = min(f["pad_x1"] for f in faces)
    uy1 = min(f["pad_y1"] for f in faces)
    ux2 = max(f["pad_x2"] for f in faces)
    uy2 = max(f["pad_y2"] for f in faces)
    lines = [f"人臉安全避讓聯集：X={ux1}–{ux2}, Y={uy1}–{uy2}"]
    if uy1 - 80 >= 140:
        lines.append(f"  • 上方安全區：X=48–{width - 48}, Y=80–{uy1 - 12}（高 {uy1 - 92}px）")
    if ux1 - 48 >= 220:
        lines.append(f"  • 左側安全區：X=48–{ux1 - 12}, Y=80–{sub_top - 24}（寬 {ux1 - 60}px）")
    if (width - 48) - ux2 >= 220:
        lines.append(f"  • 右側安全區：X={ux2 + 12}–{width - 48}, Y=80–{sub_top - 24}（寬 {width - 60 - ux2}px）")
    if (sub_top - 24) - uy2 >= 140:
        lines.append(f"  • 胸前（字幕上方）安全區：X=48–{width - 48}, Y={uy2 + 12}–{sub_top - 24}（高 {sub_top - 36 - uy2}px）")
    return lines


# ---------- grid ----------
def cmd_grid(p, name, t=None):
    """抽一幀並畫上 100px 座標格線、字幕框與 Apple Vision 人臉避讓框，方便精準擺放不擋臉的資訊卡。"""
    cfg = config(p)
    o, st = cfg["output"], cfg["subtitle"]
    video = p / "05_exports" / f"{name}.mp4"
    total = duration(video)
    at = total / 2 if t is None else min(max(0.0, t), max(0.0, total - 0.05))
    outdir = Path(tempfile.mkdtemp(prefix="talkcut-grid-"))
    raw, out = outdir / "frame.png", outdir / "grid.png"
    run(["ffmpeg", "-n", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", str(raw)])
    W, H = o["width"], o["height"]
    lh = round(st["size_px"] * st["line_height"])
    sub_b = st["top_y"] + lh * 2 + st["stroke_px"] * 4
    faces = detect_faces_vision(raw, W, H)
    draw = ["-font", st["font"]]
    for x in range(100, W, 100):
        c = "rgba(255,40,90,0.85)" if x % 500 == 0 else "rgba(255,40,90,0.4)"
        draw += ["-stroke", c, "-strokewidth", "2" if x % 500 == 0 else "1", "-draw", f"line {x},0 {x},{H}",
                 "-stroke", "none", "-fill", "#ff285a", "-pointsize", "24", "-annotate", f"+{x + 4}+26", str(x)]
    for y in range(100, H, 100):
        c = "rgba(0,200,255,0.85)" if y % 500 == 0 else "rgba(0,200,255,0.4)"
        draw += ["-stroke", c, "-strokewidth", "2" if y % 500 == 0 else "1", "-draw", f"line 0,{y} {W},{y}",
                 "-stroke", "none", "-fill", "#00d4ff", "-pointsize", "24", "-annotate", f"+6+{y - 6}", str(y)]
    for f in faces:
        draw += ["-fill", "rgba(255,79,216,0.16)", "-stroke", "#ff4fd8", "-strokewidth", "3",
                 "-draw", f"rectangle {f['pad_x1']},{f['pad_y1']} {f['pad_x2']},{f['pad_y2']}",
                 "-stroke", "none", "-fill", "#ff4fd8", "-pointsize", "24",
                 "-annotate", f"+{f['pad_x1'] + 8}+{max(28, f['pad_y1'] - 8)}",
                 f"FACE AVOID ({f['pad_x1']}-{f['pad_x2']}, Y={f['pad_y1']}-{f['pad_y2']})"]
    draw += ["-fill", "rgba(255,216,77,0.18)", "-stroke", "#ffd84d", "-strokewidth", "3",
             "-draw", f"rectangle {st['box_left']},{st['top_y']} {st['box_right']},{sub_b}",
             "-stroke", "none", "-fill", "#ffd84d", "-pointsize", "26",
             "-annotate", f"+{st['box_left'] + 8}+{st['top_y'] - 8}", f"SUBTITLE ({st['box_left']}-{st['box_right']}, Y={st['top_y']})"]
    run(["magick", str(raw), *draw, str(out)])
    print(f"座標格線圖（{at:.2f}s / {total:.2f}s）：{out}")
    for line in _summarize_safe_zones(faces, W, H, st["top_y"]):
        print(line)


# ---------- face-safe ----------
def cmd_face_safe(p, name, samples: int = 5):
    """對成片多點抽幀並用 Apple Vision 計算人臉活動聯集，輸出精準的不遮臉擺卡安全區。"""
    cfg = config(p)
    o, st = cfg["output"], cfg["subtitle"]
    video = p / "05_exports" / f"{name}.mp4"
    if not video.exists():
        sys.exit(f"找不到成片：{video}")
    total = duration(video)
    W, H = o["width"], o["height"]
    n = max(1, samples)
    all_faces = []
    with tempfile.TemporaryDirectory(prefix="talkcut-face-") as tmp:
        for i in range(n):
            t = total * (i + 0.5) / n
            f = Path(tmp) / f"f{i:02d}.png"
            run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", str(f)])
            detected = detect_faces_vision(f, W, H)
            all_faces.extend(detected)
            tag = f"{len(detected)} 臉" if detected else "無臉"
            print(f"  @{t:6.2f}s  {tag}" + (f"  avoid=({detected[0]['pad_x1']}-{detected[0]['pad_x2']}, Y={detected[0]['pad_y1']}-{detected[0]['pad_y2']})" if detected else ""))
    print(f"多幀人臉安全區分析（共抽 {n} 幀，總長 {total:.2f}s）：")
    for line in _summarize_safe_zones(all_faces, W, H, st["top_y"]):
        print(line)


# ---------- extract-frame ----------
def cmd_extract_frame(p, name, t, out_path=None):
    """從成片（05_exports/<name>.mp4）或原始檔（00_raw/<name>）精準抽取無損單幀 PNG。"""
    cand = [p / "05_exports" / f"{name}.mp4", p / "05_exports" / name, p / "00_raw" / name, Path(name)]
    src = next((c for c in cand if c.is_file()), None)
    if not src:
        sys.exit(f"找不到影片來源：{name}")
    total = duration(src)
    at = min(max(0.0, t), max(0.0, total - 0.02))
    if out_path:
        out = Path(out_path)
        if not out.is_absolute():
            out = p / out
    else:
        out = p / "04_edit" / "frames" / f"{src.stem}_{at:.2f}s.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.3f}", "-i", str(src), "-frames:v", "1", str(out)])
    print(f"已抽幀（{at:.2f}s / {total:.2f}s）：{out}")


# ---------- sfx ----------
def load_sfx_index():
    idx = ROOT / "_library" / "sfx" / "index.tsv"
    mapping = {}
    if idx.exists():
        with idx.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                if row.get("id") and row.get("file"):
                    mapping[row["id"].strip()] = ROOT / "_library" / "sfx" / row["file"].strip()
    return mapping


def cmd_sfx(p, src_name, out_name, plan_path=None):
    """依音效事件表（sfx_track.json / timeline.json）把 _library/sfx/ 音效精準混入成片（不動視訊軌）。"""
    cfg = config(p)
    o = cfg["output"]
    src, out = p / "05_exports" / f"{src_name}.mp4", p / "05_exports" / f"{out_name}.mp4"
    if out.exists():
        sys.exit(f"{out} 已存在，換新版本號")
    if plan_path:
        pf = Path(plan_path) if Path(plan_path).is_absolute() else (p / plan_path)
    else:
        pf = next((c for c in (p / "04_edit" / "sfx_track.json", p / "04_edit" / "timeline.json") if c.exists()), None)
    if not pf or not pf.exists():
        sys.exit("找不到音效事件表（請建立 04_edit/sfx_track.json 或指定 --plan）")

    doc = json.loads(pf.read_text(encoding="utf-8"))
    events = doc.get("items") or doc.get("events") or []
    if not events and "audio_tracks" in doc:
        for tr in doc["audio_tracks"]:
            if tr.get("id", "").startswith("A3") or tr.get("type") == "sfx":
                events.extend(tr.get("clips", []))
    if not events:
        sys.exit(f"{pf.name} 沒有音效事件")

    sfx_map = load_sfx_index()
    peak = 10 ** (o["true_peak_db"] / 20)
    inputs = ["-i", str(src)]
    chain = ["[0:a]aresample=48000,aformat=channel_layouts=stereo[a0]"]
    mix_labels = ["[a0]"]

    for i, ev in enumerate(events, 1):
        if ev.get("file"):
            sf = resolve_asset(p, ev["file"])
        elif ev.get("sfx_id") in sfx_map:
            sf = sfx_map[ev["sfx_id"]]
        else:
            sys.exit(f"找不到音效檔或 sfx_id：{ev}")
        if not sf.exists():
            sys.exit(f"音效檔不存在：{sf}")
        at = max(0.0, float(ev.get("timeline_start", ev.get("at", ev.get("start", 0.0)))))
        db = float(ev.get("volume_db", ev.get("db", -10.0)))
        ms = int(round(at * 1000))
        inputs += ["-i", str(sf)]
        ops = ["aresample=48000", "aformat=channel_layouts=stereo"]
        if ev.get("duration"):
            ops.append(f"atrim=0:{float(ev['duration']):.3f}")
        ops.append(f"volume={db:.1f}dB")
        if ev.get("fade_out"):
            ops.append(f"afade=t=out:d={float(ev['fade_out']):.3f}")
        ops.append(f"adelay={ms}|{ms}")
        chain.append(f"[{i}:a]{','.join(ops)}[s{i}]")
        mix_labels.append(f"[s{i}]")
        print(f"  [SFX] {at:7.2f}s  {db:+5.1f} dB  {sf.name}")

    chain.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
        f"alimiter=limit={peak:.3f}:level=disabled[aout]"
    )
    part = out.with_name(out.stem + ".part.mp4")
    part.unlink(missing_ok=True)
    run(["ffmpeg", "-n", "-v", "error", *inputs, "-filter_complex", ";".join(chain),
         "-map", "0:v", "-map", "[aout]", "-c:v", "copy", "-c:a", o["acodec"], "-b:a", "192k",
         "-movflags", "+faststart", str(part)])
    part.rename(out)
    print(f"完成 {out}（{duration(out):.2f}s，混入 {len(events)} 個 SFX）")


def main():
    a = sys.argv[1:]
    cmds = {"transcribe", "islands", "table", "render", "align", "subtitle", "animate", "sfx", "music", "extract-frame", "grid", "face-safe", "words", "verify"}
    if len(a) < 2 or a[0] not in cmds:
        sys.exit(__doc__)
    p = project(a[1])
    if a[0] == "render":
        if len(a) < 3:
            sys.exit("render 需要輸出名稱，例如 v01_粗剪")
        cmd_render(p, a[2], dry="--dry-run" in a)
    elif a[0] == "align":
        if len(a) < 3:
            sys.exit("align 需要成片名稱，例如 v07_3分鐘版")
        cmd_align(p, a[2])
    elif a[0] == "extract-frame":
        if len(a) < 4:
            sys.exit("extract-frame 需要來源檔名與秒數，例如 v01_粗剪 12.40 [--out 路徑]")
        out_p = a[a.index("--out") + 1] if "--out" in a else None
        cmd_extract_frame(p, a[2], float(a[3]), out_p)
    elif a[0] == "sfx":
        if len(a) < 4:
            sys.exit("sfx 需要來源與輸出名稱，例如 v07_xxx v08_sfx [--plan 路徑]")
        plan_p = a[a.index("--plan") + 1] if "--plan" in a else None
        cmd_sfx(p, a[2], a[3], plan_p)
    elif a[0] == "grid":
        if len(a) < 3:
            sys.exit("grid 需要成片名稱，例如 v01_粗剪 [秒數]")
        cmd_grid(p, a[2], float(a[3]) if len(a) >= 4 else None)
    elif a[0] == "face-safe":
        if len(a) < 3:
            sys.exit("face-safe 需要成片名稱，例如 v01_粗剪 [--samples 5]")
        n_samp = int(a[a.index("--samples") + 1]) if "--samples" in a else 5
        cmd_face_safe(p, a[2], n_samp)
    elif a[0] == "verify":
        if len(a) < 3:
            sys.exit("verify 需要成片名稱，例如 v27_190版_13刀")
        cmd_verify(p, a[2], a[a.index("--table") + 1] if "--table" in a else None)
    elif a[0] == "words":
        if len(a) < 4:
            sys.exit("words 需要起訖秒數，例如 100 130")
        cmd_words(p, float(a[2]), float(a[3]))
    elif a[0] in ("subtitle", "animate", "music"):
        if len(a) < 4:
            sys.exit(f"{a[0]} 需要來源與輸出名稱，例如 v07_xxx v08_yyy")
        if a[0] == "animate":
            cmd_animate(p, a[2], a[3], burn_sub="--subtitle" in a)
        else:
            {"subtitle": cmd_subtitle, "music": cmd_music}[a[0]](p, a[2], a[3])
    else:
        {"transcribe": cmd_transcribe, "islands": cmd_islands, "table": cmd_table}[a[0]](p)


if __name__ == "__main__":
    main()
