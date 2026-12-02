#!/usr/bin/env python3
"""beat_detect：配樂拍點（Beats）、重拍（Strong Beats）與能量曲線分析引擎。

純 Python 標準庫 ＋ FFmpeg 實作（零額外依賴），讓 AI 剪輯師能對拍切鏡與卡點放特效。

用法：
  beat_detect.py analyze <專案> [--audio <音檔路徑>] [--out <輸出json>]
      若未指定 --audio，自動讀取 04_edit/edit_config.json 的 music.file。
      預設輸出至 04_edit/beats.json。
"""
import argparse, array, json, math, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def die(msg):
    print(f"錯誤：{msg}", file=sys.stderr)
    sys.exit(1)


def resolve_project(arg):
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not (p / "04_edit").is_dir():
        die(f"找不到 {p}/04_edit")
    return p


def resolve_audio(proj: Path, rel: str) -> Path:
    f = Path(rel)
    if f.is_absolute() and f.exists():
        return f
    for cand in (proj / f, proj / "03_audio" / f, ROOT / f):
        if cand.exists():
            return cand
    die(f"找不到音訊檔：{rel}")


def extract_pcm(audio: Path, sr: int = 16000) -> array.array:
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(audio), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        check=True, capture_output=True,
    )
    a = array.array("h", r.stdout)
    if not a:
        die(f"{audio.name} 沒有有效音訊內容")
    return a


def analyze_audio(audio: Path, sr: int = 16000, hop_ms: int = 10) -> dict:
    samples = extract_pcm(audio, sr=sr)
    hop = sr * hop_ms // 1000
    n_frames = len(samples) // hop
    duration = len(samples) / sr

    # 1. 計算每 10ms 音框能量與高頻瞬態差分能量（抓鼓點／重擊）
    rms = []
    hf = []
    for i in range(n_frames):
        seg = samples[i * hop:(i + 1) * hop]
        e = math.sqrt(sum(x * x for x in seg) / hop) / 32768.0
        rms.append(e)
        # 一階差分近似高通，抓打擊樂瞬態
        d = math.sqrt(sum((seg[k] - seg[k - 1]) ** 2 for k in range(1, len(seg))) / max(1, len(seg) - 1)) / 32768.0
        hf.append(d)

    # 2. Onset 強度（正向能量上升斜率）
    onset = [0.0]
    for i in range(1, n_frames):
        o = max(0.0, rms[i] - rms[i - 1]) * 0.65 + max(0.0, hf[i] - hf[i - 1]) * 0.35
        onset.append(o)

    max_o = max(onset) or 1.0
    onset = [x / max_o for x in onset]

    # 3. 估計 BPM（65–175 BPM 範圍內自相關）
    fps = 1000.0 / hop_ms
    min_lag = int(round(fps * 60.0 / 175.0))
    max_lag = int(round(fps * 60.0 / 65.0))
    best_lag, best_corr = int(round(fps * 0.5)), -1.0
    step = max(1, n_frames // 3000)  # 長曲目降採樣加速自相關
    for lag in range(min_lag, min(max_lag + 1, n_frames // 2)):
        corr = sum(onset[i] * onset[i + lag] for i in range(0, n_frames - lag, step))
        # 輕微偏好 90–140 BPM 常見流行／短影節奏區間
        bpm_cand = 60.0 * fps / lag
        prior = 1.0 + 0.08 * math.exp(-((bpm_cand - 118.0) / 35.0) ** 2)
        if corr * prior > best_corr:
            best_corr = corr * prior
            best_lag = lag

    beat_period = best_lag / fps
    bpm = round(60.0 / beat_period, 1)

    # 4. 找最佳起始相位（phase alignment）建立規則拍點網格，並微調對齊附近真實瞬態
    best_phase, best_ps = 0, -1.0
    for ph in range(best_lag):
        s = sum(onset[i] for i in range(ph, n_frames, best_lag))
        if s > best_ps:
            best_ps = s
            best_phase = ph

    beats = []
    beat_strengths = []
    idx = best_phase
    search_win = max(2, int(0.04 * fps))  # ±40ms 吸附真實鼓點
    while idx < n_frames:
        lo, hi = max(0, idx - search_win), min(n_frames - 1, idx + search_win)
        pk = max(range(lo, hi + 1), key=lambda k: onset[k])
        t = round(pk / fps, 3)
        beats.append(t)
        beat_strengths.append(round(rms[pk], 4))
        idx += best_lag

    # 5. 挑出 4 拍一組的小節重拍（依四種相位平均能量挑最強的一組）
    bar_scores = [
        sum(beat_strengths[i] for i in range(offset, len(beats), 4))
        for offset in range(min(4, len(beats)))
    ]
    downbeat_phase = bar_scores.index(max(bar_scores)) if bar_scores else 0
    strong_beats = [beats[i] for i in range(downbeat_phase, len(beats), 4)]

    # 6. 擷取局部明顯重擊／Drop 瞬態（供誇張特效或轉場卡點）
    mean_o = sum(onset) / max(1, len(onset))
    thr = max(0.25, mean_o * 3.0)
    peaks = []
    min_gap = int(0.25 * fps)
    last_pk = -min_gap
    for i in range(1, n_frames - 1):
        if onset[i] >= thr and onset[i] >= onset[i - 1] and onset[i] >= onset[i + 1] and i - last_pk >= min_gap:
            peaks.append({"t": round(i / fps, 3), "strength": round(onset[i], 3)})
            last_pk = i

    # 7. 每 0.5 秒的能量曲線（0.0–1.0，辨識副歌／高潮段）
    win_half = max(1, int(0.5 * fps))
    raw_curve = [
        sum(rms[i:i + win_half]) / max(1, len(rms[i:i + win_half]))
        for i in range(0, n_frames, win_half)
    ]
    mx_c = max(raw_curve) or 1.0
    energy_curve = [{"t": round(i * 0.5, 2), "energy": round(v / mx_c, 3)} for i, v in enumerate(raw_curve)]

    return {
        "audio": audio.name,
        "duration": round(duration, 3),
        "bpm": bpm,
        "beat_period_sec": round(beat_period, 4),
        "beats": beats,
        "strong_beats": strong_beats,
        "impact_peaks": peaks[:80],
        "energy_curve": energy_curve,
    }


def cmd_analyze(a):
    proj = resolve_project(a.project)
    audio_rel = a.audio
    if not audio_rel:
        cfg_path = proj / "04_edit" / "edit_config.json"
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            audio_rel = (cfg.get("music") or {}).get("file", "").strip()
    if not audio_rel:
        die("請用 --audio 指定配樂檔，或在 edit_config.json 設定 music.file")

    audio = resolve_audio(proj, audio_rel)
    res = analyze_audio(audio)
    out = Path(a.out) if a.out else (proj / "04_edit" / "beats.json")
    if not out.is_absolute():
        out = proj / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    top_peaks = sorted(res["impact_peaks"], key=lambda x: x["strength"], reverse=True)[:5]
    peak_str = "、".join(f"{x['t']:.2f}s" for x in top_peaks)
    print(f"拍點分析完成：{out.relative_to(proj) if out.is_relative_to(proj) else out}")
    print(f"  音檔：{audio.name}（{res['duration']:.1f}s）｜BPM：{res['bpm']}｜拍點 {len(res['beats'])} 個｜重拍 {len(res['strong_beats'])} 個")
    if peak_str:
        print(f"  最強瞬態重擊點：{peak_str}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    an = sp.add_parser("analyze", help="分析配樂 BPM、拍點、重拍與能量曲線")
    an.add_argument("project", help="專案路徑")
    an.add_argument("--audio", help="配樂檔路徑（不填則讀 edit_config.json 的 music.file）")
    an.add_argument("--out", help="輸出 JSON 路徑（預設 04_edit/beats.json）")
    an.set_defaults(fn=cmd_analyze)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
