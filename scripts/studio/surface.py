#!/usr/bin/env python3
"""surface：Lucis Studio 共用操作面（使用者與 AI 看同一份作品、都能改）。

子指令：
  surface.py serve <專案> [--port 3210] [--timeline 04_edit/timeline.json]
      開本機操作面（只綁 127.0.0.1）：即時預覽全片各層、句子留刪與理由、拖疊加層時間、改字幕文字。
      使用者的每個操作都寫回專案的規格檔，並記進 04_edit/改動紀錄.jsonl。
      AI 或其他程式直接改規格檔時，畫面自動更新，改動同樣記錄（actor=external）。
  surface.py changes <專案> [--all] [--ack]
      列出上次確認之後的改動（預設不含 AI 自己的確認紀錄）。AI 每次動手前先跑這個，讀完加 --ack 標記已讀。

規格檔仍是唯一依據；預覽用的中繼檔一律放系統暫存目錄。00_raw/ 與 00_storyboard/ 永不寫入。
"""
import argparse, csv, hashlib, http.server, json, shutil, socketserver, subprocess, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "engines"))
sys.path.insert(0, str(ROOT / "scripts" / "talkcut"))
import remotion_adapter as ra  # noqa: E402  組 props、預覽轉檔與 Range 素材伺服器
import talkcut as tc  # noqa: E402  逐字稿 token 讀取

REMOTION_DIR = ROOT / "scripts" / "remotion"
TALKCUT = ROOT / "scripts" / "talkcut" / "talkcut.py"
COMPILER = ROOT / "scripts" / "engines" / "timeline_compiler.py"
LOG_NAME = "改動紀錄.jsonl"
MANUAL_TAG = "（手動）"


class OpError(Exception):
    """操作無法套用；訊息會顯示給使用者。"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str):
    """原地覆寫（不換 inode，讓其他監看這個檔的程式收得到變動）。"""
    path.write_text(text, encoding="utf-8")


def write_json(path: Path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_table(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def table_spans(rows: list[dict]) -> list[tuple]:
    """剪輯表每列 → (檔名, 原始起, 原始迄, 成片起, 成片迄)。"""
    out = []
    for r in rows:
        a, d = float(r["原始檔起點(秒)"]), float(r["長度(秒)"])
        out.append((r["原始檔"], a, a + d, float(r["時間軸起(秒)"]), float(r["時間軸迄(秒)"])))
    return out


def film_to_raw(spans, t: float):
    """成片秒數 → (檔名, 原始檔秒數)；超出片尾回傳 None。"""
    for f, a, b, t0, t1 in spans:
        if t0 <= t < t1:
            return f, a + (t - t0) * (b - a) / max(1e-6, t1 - t0)
    return None


def raw_to_film(spans, f: str, raw: float):
    """(檔名, 原始檔秒數) → (成片秒數, 是否落在保留的段落內)。該時刻已被剪掉時，貼到同檔之後最近的保留段開頭。"""
    same = [s for s in spans if s[0] == f]
    for _, a, b, t0, t1 in same:
        if a <= raw <= b:
            return t0 + (raw - a) * (t1 - t0) / max(1e-6, b - a), True
    later = [s for s in same if s[1] >= raw]
    if later:
        return later[0][3], False
    if same:
        return same[-1][4], False
    return None, False


def remap_time(old_spans, new_spans, t: float):
    src = film_to_raw(old_spans, t)
    if not src:
        return None, False
    return raw_to_film(new_spans, *src)


def subtitle_line_units(s: str) -> float:
    """與 talkcut subtitle 相同的計數：全形 1、半形 0.5、空白不計。"""
    return sum(0 if c.isspace() else (0.5 if ord(c) < 128 else 1) for c in s)


# ---------------------------------------------------------------- 專案模型
class Project:
    def __init__(self, proj: Path, timeline_arg: str | None):
        self.proj = proj
        self.edit = proj / "04_edit"
        tl = Path(timeline_arg) if timeline_arg else self.edit / "timeline.json"
        self.tl_path = tl if tl.is_absolute() else proj / tl
        if timeline_arg and not self.tl_path.exists():
            raise SystemExit(f"錯誤：找不到時間軸規格：{self.tl_path}")
        self.kind = "timeline" if self.tl_path.exists() else "talkcut"
        if self.kind == "talkcut" and not (self.edit / "剪輯表.csv").exists():
            raise SystemExit(f"錯誤：{self.edit} 沒有 timeline.json，也沒有 剪輯表.csv")
        self.cache = Path(tempfile.gettempdir()) / "lucis-studio-surface" / hashlib.sha256(str(proj).encode()).hexdigest()[:12]
        self.cache.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.version = 0
        self.state: dict = {}
        self.notice = ""
        self.base_url = ""
        self.own_writes: dict[str, int] = {}      # 自己寫過的檔 → 寫完當下的 mtime_ns（用來分辨外部改動）
        self.snap: dict[str, object] = {}          # 各規格檔上次看到的內容（算外部改動的差異用）
        self.baseline_spans = None                 # words.json 對齊時的剪輯表（預覽時把字幕時間換算到目前剪法）
        self.cues_stale = False

    # ---- 規格檔路徑
    @property
    def spec_files(self) -> list[Path]:
        names = ["edit_config.json", "words.json", "字幕稿.txt"]
        if self.kind == "talkcut":
            names += ["剪輯表.csv", "動畫表.json", "取捨.json"]
        files = [self.edit / n for n in names]
        if self.kind == "timeline":
            files.append(self.tl_path)
        return files

    def mark_own(self, path: Path):
        self.own_writes[str(path)] = path.stat().st_mtime_ns
        self.snap[str(path)] = self.parse_spec(path)

    def parse_spec(self, path: Path):
        if not path.exists():
            return None
        try:
            if path.suffix == ".json":
                return read_json(path)
            if path.suffix == ".csv":
                return read_table(path)
            return path.read_text(encoding="utf-8")
        except Exception:
            return None

    # ---- 改動紀錄
    def log(self, actor: str, op: str, target: str, before=None, after=None, note: str = ""):
        entry = {"ts": now_iso(), "actor": actor, "op": op, "target": target}
        if before is not None:
            entry["before"] = before
        if after is not None:
            entry["after"] = after
        if note:
            entry["note"] = note
        with (self.edit / LOG_NAME).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def read_log(self) -> list[dict]:
        f = self.edit / LOG_NAME
        if not f.exists():
            return []
        out = []
        for ln in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(ln))
            except Exception:
                pass
        return out

    # ---- 時間軸文件
    def load_doc(self) -> dict:
        if self.kind == "timeline":
            return read_json(self.tl_path)
        tmp = self.cache / "timeline.json"
        r = run([sys.executable, "-I", str(COMPILER), "from-talkcut", str(self.proj), "--out", str(tmp)])
        if r.returncode != 0:
            raise OpError(f"由 剪輯表.csv 推導時間軸失敗：{(r.stderr or r.stdout).strip()[-300:]}")
        return read_json(tmp)

    # ---- 句子清單（口播類）
    def sentences(self) -> list[dict]:
        if self.kind != "talkcut":
            return []
        dec = tc.load_decisions(self.proj)
        order = [n if isinstance(n, str) else n[0] for n in (dec.get("order") or [])]
        rank = {n: i for i, n in enumerate(order)}
        out = []
        tsv = self.edit / "候選片段.tsv"
        table = read_table(self.edit / "剪輯表.csv")
        kept = []
        if tsv.exists():
            with tsv.open(encoding="utf-8") as fh:
                kept = [r for r in csv.DictReader(fh, delimiter="\t") if r["keep"].strip() == "1"]
        aligned = len(kept) == len(table)
        for i, r in enumerate(kept):
            out.append({
                "id": f"k|{r['file']}|{r['start']}|{r['end']}", "state": "kept", "file": r["file"],
                "start": float(r["start"]), "end": float(r["end"]), "text": r["text"],
                "filmStart": float(table[i]["時間軸起(秒)"]) if aligned else None,
            })
        tok_cache: dict[str, list] = {}
        for r in dec.get("remove", []):
            f, a, b = r[0], float(r[1]), float(r[2])
            reason = r[3] if len(r) > 3 else ""
            if f not in tok_cache:
                tj = self.edit / "transcripts" / f"{Path(f).stem}.json"
                tok_cache[f] = tc.tokens(tj) if tj.exists() else []
            text = "".join(x for t, x in tok_cache[f] if a <= t <= b).strip()
            out.append({
                "id": f"r|{f}|{a:.2f}|{b:.2f}", "state": "removed", "file": f, "start": a, "end": b,
                "text": text, "reason": reason, "by": "user" if reason.startswith(MANUAL_TAG) else "ai", "filmStart": None,
            })
        out.sort(key=lambda s: (rank.get(s["file"], 10 ** 6), s["start"]))
        return out

    # ---- 字幕
    def script_lines(self) -> list[str] | None:
        f = self.edit / "字幕稿.txt"
        if not f.exists():
            return None
        return [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def init_baseline(self):
        """words.json 的字幕時間對的是某一版剪輯表；記住那一版，之後預覽才能把字幕換算到目前的剪法。"""
        wp = self.edit / "words.json"
        if self.kind != "talkcut" or not wp.exists():
            return
        saved = self.cache / "baseline_spans.json"
        key = str(wp.stat().st_mtime_ns)
        if saved.exists():
            d = read_json(saved)
            if d.get("words_mtime") == key:
                self.baseline_spans = [tuple(s) for s in d["spans"]]
                return
        spans = table_spans(read_table(self.edit / "剪輯表.csv"))
        total = spans[-1][4] if spans else 0.0
        if abs(total - float(read_json(wp).get("duration", -1))) <= 0.15:
            self.baseline_spans = spans
            write_json(saved, {"words_mtime": key, "spans": spans})
        else:
            self.cues_stale = True

    def cues(self, cur_spans) -> list[dict]:
        wp = self.edit / "words.json"
        if not wp.exists():
            return []
        raw = read_json(wp).get("cues", [])
        lines = self.script_lines()
        out = []
        for c in raw:
            i = int(c["index"])
            text = lines[i] if lines is not None and i < len(lines) else c.get("text", "")
            start, end, ok = float(c["start"]), float(c["end"]), True
            if self.baseline_spans is not None and cur_spans is not None and cur_spans != self.baseline_spans:
                s, ok = remap_time(self.baseline_spans, cur_spans, start)
                e, _ = remap_time(self.baseline_spans, cur_spans, max(start, end - 0.02))
                if s is None or not ok:
                    continue  # 這句話已被剪掉
                start, end = s, max(s + 0.3, e if e is not None else s + (end - float(c["start"])))
            out.append({"index": i, "start": round(start, 3), "end": round(end, 3), "text": text})
        return out

    # ---- 組出給前端的狀態
    def build(self):
        with self.lock:
            doc = self.load_doc()
            props = ra.build_master_props(self.proj, doc, self.base_url, preview_cache=self.cache)
            cur_spans = table_spans(read_table(self.edit / "剪輯表.csv")) if self.kind == "talkcut" else None
            cues = self.cues(cur_spans)
            if cues:
                sub = props.get("subtitles") or {}
                if not sub.get("enabled"):
                    sub = {"enabled": True, "words": [], "styleMode": "static"}
                sub["cues"] = cues
                if sub.get("styleMode") == "static":
                    sub["words"] = []
                props["subtitles"] = sub

            segments, layers = [], []
            for tr in doc.get("video_tracks", []):
                is_ov = tr.get("id", "").startswith(("V2", "V3")) or tr.get("type") in ("overlay", "broll")
                for k, c in enumerate(tr.get("clips", [])):
                    start = float(c.get("timeline_start", 0.0))
                    if not is_ov:
                        sp = float(c.get("speed", 1.0)) or 1.0
                        dur = float(c["duration"]) if c.get("duration") else (float(c["out"]) - float(c["in"])) / sp
                        segments.append({"id": c.get("id", f"c{k}"), "start": start, "end": start + dur, "text": c.get("note", "")})
                        continue
                    src = c.get("source") or c.get("generator_ref") or ""
                    hit = next((o for o in props["overlayClips"] + props["videoClips"] if o["id"] == c.get("id")), None)
                    dur = float(c["duration"]) if c.get("duration") else (hit["duration"] if hit else 0.0)
                    name = Path(src).parent.parent.name if "/renders/" in src else Path(src).stem
                    layers.append({
                        "id": c.get("id", f"ov{k}"), "index": k, "track": tr.get("id", ""), "label": name or c.get("id", ""),
                        "note": c.get("note", ""), "start": start, "duration": round(dur, 3),
                        "missing": hit is None, "hasDuration": c.get("duration") is not None,
                        "isImage": Path(src).suffix.lower() in ra.IMAGE_EXT,
                    })
            self.version += 1
            self.state = {
                "version": self.version, "project": self.proj.name, "kind": self.kind,
                "fps": props["fps"], "durationSec": props["durationSec"], "props": props,
                "segments": segments, "layers": layers, "sentences": self.sentences(), "cues": cues,
                "cuesStale": self.cues_stale,
                "cutChanged": self.baseline_spans is not None and cur_spans is not None and cur_spans != self.baseline_spans,
                "canEditCues": (self.edit / "字幕稿.txt").exists(),
                "maxCharsPerLine": (self.config().get("subtitle") or {}).get("max_chars_per_line"),
                "log": self.read_log()[-60:], "notice": self.notice,
            }

    def config(self) -> dict:
        f = self.edit / "edit_config.json"
        return read_json(f) if f.exists() else {}

    # ---------------------------------------------------------------- 使用者操作
    def apply(self, op: dict):
        with self.lock:
            kind = op.get("op")
            if kind == "layer.update":
                self.op_layer(op)
            elif kind == "cue.update":
                self.op_cue(op)
            elif kind in ("sentence.drop", "sentence.restore"):
                self.op_sentence(op)
            else:
                raise OpError(f"不支援的操作：{kind}")
            self.build()

    def op_layer(self, op: dict):
        lid, changes = op["id"], {}
        if "start" in op:
            changes["start"] = max(0.0, round(float(op["start"]), 2))
        if "duration" in op:
            changes["duration"] = max(0.1, round(float(op["duration"]), 2))
        if not changes:
            return
        if self.kind == "talkcut":
            path = self.edit / "動畫表.json"
            doc = read_json(path)
            items = doc.get("items", [])
            idx = int(lid[2:]) - 1 if lid.startswith("ov") and lid[2:].isdigit() else -1
            if not 0 <= idx < len(items):
                raise OpError("找不到這個疊加層（規格檔可能剛被改過，請重試）")
            it = items[idx]
            src = self.proj / it.get("file", "")
            if "duration" in changes and src.exists() and src.suffix.lower() not in ra.IMAGE_EXT:
                changes["duration"] = min(changes["duration"], round(ra.media_duration(src), 2))
            before = {k: it.get(k) for k in changes}
            it.update(changes)
            write_json(path, doc)
            self.mark_own(path)
            self.log("user", "layer.update", it.get("file", lid), before, changes, it.get("note", ""))
            return
        doc = read_json(self.tl_path)
        for tr in doc.get("video_tracks", []):
            for c in tr.get("clips", []):
                if c.get("id") == lid:
                    mapped = {("timeline_start" if k == "start" else k): v for k, v in changes.items()}
                    before = {k: c.get(k) for k in mapped}
                    c.update(mapped)
                    write_json(self.tl_path, doc)
                    self.mark_own(self.tl_path)
                    self.log("user", "layer.update", f"{tr.get('id', '')}/{lid}", before, mapped, c.get("note", ""))
                    return
        raise OpError("找不到這個疊加層")

    def op_cue(self, op: dict):
        path = self.edit / "字幕稿.txt"
        if not path.exists():
            raise OpError("這個專案沒有 字幕稿.txt")
        idx, new = int(op["index"]), str(op["text"]).strip()
        if not new or "\n" in new:
            raise OpError("字幕不可為空，換行請用 |")
        lines = path.read_text(encoding="utf-8").split("\n")
        seen = -1
        for n, ln in enumerate(lines):
            if not ln.strip():
                continue
            seen += 1
            if seen == idx:
                before = ln.strip()
                if before == new:
                    return
                lines[n] = new
                write_text(path, "\n".join(lines))
                self.mark_own(path)
                limit = (self.config().get("subtitle") or {}).get("max_chars_per_line")
                over = [p for p in tc.split_bilingual(new)[0].split("|") if limit and subtitle_line_units(p) > limit]
                note = f"有 {len(over)} 行超過每行 {limit} 字，燒字幕前需調整斷行" if over else ""
                self.log("user", "cue.update", f"字幕第 {idx + 1} 則", before, new, note)
                self.notice = note
                return
        raise OpError("找不到這一則字幕")

    def op_sentence(self, op: dict):
        if self.kind != "talkcut":
            raise OpError("這類專案沒有句子清單")
        path = self.edit / "取捨.json"
        old_text = path.read_text(encoding="utf-8") if path.exists() else None
        dec = json.loads(old_text) if old_text else {"order": None, "remove": []}
        f, a, b = op["file"], round(float(op["start"]), 2), round(float(op["end"]), 2)
        text = str(op.get("text", ""))[:60]
        if op["op"] == "sentence.drop":
            entry = [f, a, b, f"{MANUAL_TAG}使用者刪除這一句：{text}"]
            dec.setdefault("remove", []).append(entry)
            log_args = ("sentence.drop", f"{f} {a:.2f}–{b:.2f}", None, entry, text)
        else:
            hit = next((r for r in dec.get("remove", []) if r[0] == f and abs(float(r[1]) - a) < 0.011 and abs(float(r[2]) - b) < 0.011), None)
            if not hit:
                raise OpError("刀單裡找不到這一刀（規格檔可能剛被改過，請重試）")
            dec["remove"].remove(hit)
            log_args = ("sentence.restore", f"{f} {a:.2f}–{b:.2f}", hit, None, text)

        old_spans = table_spans(read_table(self.edit / "剪輯表.csv"))
        tsv = self.edit / "候選片段.tsv"
        backup = self.cache / f"候選片段_{int(time.time() * 1000)}.tsv"
        had_tsv = tsv.exists()
        if had_tsv:
            shutil.copy2(tsv, backup)
        write_json(path, dec)
        try:
            if had_tsv:
                tsv.unlink()
            for sub in ("islands", "table"):
                r = run([sys.executable, "-I", str(TALKCUT), sub, str(self.proj)])
                if r.returncode != 0:
                    raise OpError(f"talkcut {sub} 失敗：{(r.stderr or r.stdout).strip()[-300:]}")
        except Exception:
            # 還原：刀單、句子清單都回到操作前
            if old_text is None:
                path.unlink(missing_ok=True)
            else:
                write_text(path, old_text)
            if had_tsv:
                shutil.copy2(backup, tsv)
                run([sys.executable, "-I", str(TALKCUT), "table", str(self.proj)])
            for p in (path, tsv, self.edit / "剪輯表.csv"):
                if p.exists():
                    self.mark_own(p)
            raise
        for p in (path, tsv, self.edit / "剪輯表.csv"):
            self.mark_own(p)
        self.log("user", *log_args)

        # 後段的疊加層跟著剪法平移，並把平移記下來
        new_spans = table_spans(read_table(self.edit / "剪輯表.csv"))
        ap = self.edit / "動畫表.json"
        if ap.exists():
            adoc = read_json(ap)
            moved = []
            for it in adoc.get("items", []):
                s0 = float(it.get("start", 0.0))
                s1, _ = remap_time(old_spans, new_spans, s0)
                if s1 is not None and abs(s1 - s0) > 0.02:
                    it["start"] = round(s1, 2)
                    moved.append({"file": it.get("file", ""), "before": s0, "after": it["start"]})
            if moved:
                write_json(ap, adoc)
                self.mark_own(ap)
                self.log("system", "layer.shift", "動畫表.json", None, moved, "剪接改變，後段疊加層自動跟著平移")
        self.notice = "剪接已改變：定案前需重新算圖、驗剪點並重新對齊字幕"

    # ---------------------------------------------------------------- 外部改動（AI 或手動改檔）
    def diff_external(self, path: Path, old, new) -> list[dict]:
        name = path.name
        out = []
        if name == "動畫表.json" and isinstance(old, dict) and isinstance(new, dict):
            o = {it.get("file"): it for it in old.get("items", [])}
            n = {it.get("file"): it for it in new.get("items", [])}
            for k in n.keys() - o.keys():
                out.append({"op": "layer.add", "target": k, "after": {x: n[k].get(x) for x in ("start", "duration")}})
            for k in o.keys() - n.keys():
                out.append({"op": "layer.remove", "target": k, "before": {x: o[k].get(x) for x in ("start", "duration")}})
            for k in o.keys() & n.keys():
                ch = {x for x in set(o[k]) | set(n[k]) if o[k].get(x) != n[k].get(x)}
                if ch:
                    out.append({"op": "layer.update", "target": k, "before": {x: o[k].get(x) for x in ch}, "after": {x: n[k].get(x) for x in ch}})
        elif name == "取捨.json" and isinstance(old, dict) and isinstance(new, dict):
            o = {json.dumps(r, ensure_ascii=False) for r in old.get("remove", [])}
            n = {json.dumps(r, ensure_ascii=False) for r in new.get("remove", [])}
            for r in sorted(n - o):
                out.append({"op": "cut.add", "target": "取捨.json", "after": json.loads(r)})
            for r in sorted(o - n):
                out.append({"op": "cut.remove", "target": "取捨.json", "before": json.loads(r)})
            if old.get("order") != new.get("order"):
                out.append({"op": "order.change", "target": "取捨.json", "before": old.get("order"), "after": new.get("order")})
        elif name == "字幕稿.txt" and isinstance(old, str) and isinstance(new, str):
            ol = [x.strip() for x in old.splitlines() if x.strip()]
            nl = [x.strip() for x in new.splitlines() if x.strip()]
            if len(ol) == len(nl):
                for i, (x, y) in enumerate(zip(ol, nl)):
                    if x != y:
                        out.append({"op": "cue.update", "target": f"字幕第 {i + 1} 則", "before": x, "after": y})
            else:
                out.append({"op": "script.rewrite", "target": "字幕稿.txt", "before": f"{len(ol)} 則", "after": f"{len(nl)} 則"})
        elif name == self.tl_path.name and isinstance(old, dict) and isinstance(new, dict):
            def clips(d):
                return {f"{tr.get('id', '')}/{c.get('id', i)}": c for tr in d.get("video_tracks", []) + d.get("audio_tracks", []) for i, c in enumerate(tr.get("clips", []))}
            o, n = clips(old), clips(new)
            for k in n.keys() - o.keys():
                out.append({"op": "clip.add", "target": k})
            for k in o.keys() - n.keys():
                out.append({"op": "clip.remove", "target": k})
            for k in o.keys() & n.keys():
                ch = {x for x in set(o[k]) | set(n[k]) if o[k].get(x) != n[k].get(x)}
                if ch:
                    out.append({"op": "clip.update", "target": k, "before": {x: o[k].get(x) for x in ch}, "after": {x: n[k].get(x) for x in ch}})
        if not out and name != "剪輯表.csv":
            out.append({"op": "file.change", "target": name})
        return out

    def poll_external(self) -> bool:
        changed = False
        with self.lock:
            for p in self.spec_files:
                key = str(p)
                m = p.stat().st_mtime_ns if p.exists() else 0
                if self.own_writes.get(key) == m:
                    continue
                new = self.parse_spec(p)
                old = self.snap.get(key)
                self.own_writes[key] = m
                if new == old:
                    continue
                if key in self.snap:
                    for d in self.diff_external(p, old, new):
                        self.log("external", d["op"], d["target"], d.get("before"), d.get("after"), "規格檔被 AI 或其他程式直接修改")
                self.snap[key] = new
                changed = True
            if changed:
                if self.kind == "talkcut" and (self.edit / "words.json").exists() and self.baseline_spans is None and not self.cues_stale:
                    self.init_baseline()
                try:
                    self.build()
                except Exception as e:  # 規格檔寫到一半或格式錯誤：沿用上一版
                    print(f"更新失敗（沿用上一版）：{e}", file=sys.stderr, flush=True)
        return changed


# ---------------------------------------------------------------- 前端打包與 HTTP
INDEX_HTML = """<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lucis Studio 操作面</title><link rel="stylesheet" href="/app.css"></head>
<body><div id="root"></div><script src="/app.js"></script></body></html>
"""


def bundle_frontend(cache: Path) -> Path:
    esbuild = REMOTION_DIR / "node_modules" / ".bin" / "esbuild"
    if not esbuild.exists():
        raise SystemExit(f"錯誤：找不到 esbuild，請先在 {REMOTION_DIR} 執行 npm install")
    out = cache / "app.js"
    r = run([str(esbuild), "src/surface/main.tsx", "--bundle", "--format=iife", "--jsx=automatic", "--target=es2020",
             "--define:process.env.NODE_ENV=\"production\"", "--log-level=error", f"--outfile={out}"], cwd=REMOTION_DIR)
    if r.returncode != 0:
        raise SystemExit(f"錯誤：操作面前端打包失敗：\n{r.stderr or r.stdout}")
    return out


def make_handler(pj: Project, app_js: Path, app_css: Path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def send(self, code: int, body: bytes, ctype: str):
            try:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def send_json(self, obj, code: int = 200):
            self.send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/":
                self.send(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            elif path == "/app.js":
                self.send(200, app_js.read_bytes(), "application/javascript; charset=utf-8")
            elif path == "/app.css":
                self.send(200, app_css.read_bytes(), "text/css; charset=utf-8")
            elif path == "/api/version":
                self.send_json({"version": pj.version})
            elif path == "/api/state":
                with pj.lock:
                    self.send_json(pj.state)
            else:
                self.send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path != "/api/op":
                self.send(404, b"not found", "text/plain")
                return
            if self.headers.get("Origin") and not self.headers["Origin"].startswith(("http://127.0.0.1", "http://localhost")):
                self.send_json({"ok": False, "error": "來源不被允許"}, 403)
                return
            try:
                op = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))).decode("utf-8"))
                pj.notice = ""
                pj.apply(op)
                with pj.lock:
                    self.send_json({"ok": True, "state": pj.state})
            except OpError as e:
                self.send_json({"ok": False, "error": str(e)})
            except Exception as e:
                self.send_json({"ok": False, "error": f"操作失敗：{e}"})

    return Handler


class ThreadedServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


def resolve_project(arg: str) -> Path:
    p = Path(arg)
    if not p.is_absolute():
        p = (Path.cwd() / p).resolve() if (Path.cwd() / p).exists() else (ROOT / p).resolve()
    if not (p / "04_edit").is_dir():
        raise SystemExit(f"錯誤：找不到 {p}/04_edit")
    return p


def cmd_serve(a):
    proj = resolve_project(a.project)
    pj = Project(proj, a.timeline)
    app_js = bundle_frontend(pj.cache)
    app_css = REMOTION_DIR / "src" / "surface" / "surface.css"
    asset_srv, pj.base_url = ra.start_asset_server(proj, pj.cache)
    for p in pj.spec_files:
        pj.snap[str(p)] = pj.parse_spec(p)
        pj.own_writes[str(p)] = p.stat().st_mtime_ns if p.exists() else 0
    pj.init_baseline()
    try:
        pj.build()
    except OpError as e:
        raise SystemExit(f"錯誤：{e}")
    srv = ThreadedServer(("127.0.0.1", a.port), make_handler(pj, app_js, app_css))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"操作面已啟動：http://127.0.0.1:{a.port}/ （{proj.name}，{pj.kind}；Ctrl+C 結束）", flush=True)
    try:
        while True:
            time.sleep(1)
            pj.poll_external()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
        asset_srv.shutdown()


OP_LABEL = {
    "layer.update": "調整疊加層", "layer.shift": "疊加層自動平移", "layer.add": "新增疊加層", "layer.remove": "移除疊加層",
    "cue.update": "改字幕文字", "script.rewrite": "字幕稿改寫", "sentence.drop": "刪除一句", "sentence.restore": "恢復一句",
    "cut.add": "加一刀", "cut.remove": "取消一刀", "order.change": "調整順序", "clip.add": "新增片段", "clip.remove": "移除片段",
    "clip.update": "調整片段", "file.change": "檔案變更", "ack": "AI 已讀",
}
ACTOR_LABEL = {"user": "使用者", "system": "系統", "external": "外部改檔", "ai": "AI"}


def cmd_changes(a):
    proj = resolve_project(a.project)
    f = proj / "04_edit" / LOG_NAME
    entries = []
    if f.exists():
        for ln in f.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(ln))
            except Exception:
                pass
    if not a.all:
        last_ack = max((i for i, e in enumerate(entries) if e.get("op") == "ack"), default=-1)
        entries = entries[last_ack + 1:]
    shown = [e for e in entries if e.get("op") != "ack"]
    if not shown:
        print("沒有新的改動。")
    for e in shown:
        line = f"{e['ts']}  [{ACTOR_LABEL.get(e['actor'], e['actor'])}] {OP_LABEL.get(e['op'], e['op'])}：{e.get('target', '')}"
        if e.get("op") == "layer.shift" and isinstance(e.get("after"), list):
            for m in e["after"]:
                line += f"\n    {Path(m['file']).stem}：{m['before']} 秒 → {m['after']} 秒"
        elif "before" in e or "after" in e:
            line += f"\n    前：{json.dumps(e.get('before'), ensure_ascii=False)}\n    後：{json.dumps(e.get('after'), ensure_ascii=False)}"
        if e.get("note"):
            line += f"\n    註：{e['note']}"
        print(line)
    if a.ack:
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now_iso(), "actor": "ai", "op": "ack", "target": f"{len(shown)} 筆"}, ensure_ascii=False) + "\n")
        print(f"已標記 {len(shown)} 筆為已讀。")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest="cmd", required=True)
    sv = sp.add_parser("serve", help="開本機操作面")
    sv.add_argument("project")
    sv.add_argument("--port", type=int, default=3210)
    sv.add_argument("--timeline", help="時間軸路徑（預設 04_edit/timeline.json；沒有時視為口播案）")
    sv.set_defaults(fn=cmd_serve)
    ch = sp.add_parser("changes", help="列出上次確認之後的改動")
    ch.add_argument("project")
    ch.add_argument("--all", action="store_true", help="列出全部紀錄")
    ch.add_argument("--ack", action="store_true", help="列完後標記為已讀")
    ch.set_defaults(fn=cmd_changes)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
