import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Player, PlayerRef } from "@remotion/player";
import { MasterComposition, MasterCompositionProps } from "../MasterComposition";

// ---------- 型別（對應 scripts/studio/surface.py 的 state） ----------
interface Segment { id: string; start: number; end: number; text: string }
interface Layer {
  id: string; track: string; label: string; note: string; start: number; duration: number;
  missing: boolean; hasDuration: boolean; isImage: boolean;
}
interface Sentence {
  id: string; state: "kept" | "removed"; file: string; start: number; end: number; text: string;
  reason?: string; by?: "ai" | "user"; filmStart: number | null;
}
interface Cue { index: number; start: number; end: number; text: string }
interface LogEntry { ts: string; actor: string; op: string; target: string; before?: unknown; after?: unknown; note?: string }
interface SurfaceState {
  version: number; project: string; kind: "talkcut" | "timeline"; fps: number; durationSec: number;
  props: MasterCompositionProps; segments: Segment[]; layers: Layer[]; sentences: Sentence[]; cues: Cue[];
  cuesStale: boolean; cutChanged: boolean; canEditCues: boolean; maxCharsPerLine: number | null;
  log: LogEntry[]; notice: string;
}
type Op = Record<string, unknown> & { op: string };

const fmt = (t: number) => {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${m}:${s < 10 ? "0" : ""}${s.toFixed(1)}`;
};
const lineUnits = (s: string) =>
  Array.from(s).reduce((n, c) => n + (/\s/.test(c) ? 0 : c.charCodeAt(0) < 128 ? 0.5 : 1), 0);

// ---------- 播放頭：只有需要目前影格的小元件訂閱，避免整頁每格重繪 ----------
const frameStore = {
  frame: 0,
  subs: new Set<() => void>(),
  set(f: number) { this.frame = f; this.subs.forEach((fn) => fn()); },
};
const useFrame = () => {
  const [f, setF] = useState(frameStore.frame);
  useEffect(() => {
    const fn = () => setF(frameStore.frame);
    frameStore.subs.add(fn);
    return () => { frameStore.subs.delete(fn); };
  }, []);
  return f;
};

const Playhead: React.FC<{ fps: number; pxPerSec: number }> = ({ fps, pxPerSec }) => {
  const f = useFrame();
  return <div className="playhead" style={{ left: (f / fps) * pxPerSec }} />;
};
const Clock: React.FC<{ fps: number; total: number }> = ({ fps, total }) => {
  const f = useFrame();
  return <span className="clock">{fmt(f / fps)} / {fmt(total)}</span>;
};

// ---------- 句子清單 ----------
const SentenceList = React.memo(function SentenceList({ items, busy, onToggle, onSeek }: {
  items: Sentence[]; busy: boolean; onToggle: (s: Sentence) => void; onSeek: (t: number) => void;
}) {
  const [onlyRemoved, setOnlyRemoved] = useState(false);
  const shown = onlyRemoved ? items.filter((s) => s.state === "removed") : items;
  const removed = items.filter((s) => s.state === "removed").length;
  if (!items.length) return <div className="empty">這類專案沒有句子清單。</div>;
  return (
    <div className="list">
      <div className="list-head">
        <span>保留 {items.length - removed} 句 · 刪除 {removed} 處</span>
        <label className="check"><input type="checkbox" checked={onlyRemoved} onChange={(e) => setOnlyRemoved(e.target.checked)} />只看刪掉的</label>
      </div>
      {shown.map((s) => (
        <div key={s.id} className={`row sentence ${s.state}`}>
          <input type="checkbox" aria-label={s.state === "kept" ? "保留中，取消勾選即刪除" : "已刪除，勾選即恢復"}
            checked={s.state === "kept"} disabled={busy} onChange={() => onToggle(s)} />
          <button className="chip" disabled={s.filmStart === null} onClick={() => s.filmStart !== null && onSeek(s.filmStart)}>
            {s.filmStart !== null ? fmt(s.filmStart) : "—"}
          </button>
          <div className="body">
            <div className="text">{s.text || "（停頓或無文字）"}</div>
            {s.state === "removed" && (
              <div className="reason"><span className={`tag ${s.by}`}>{s.by === "user" ? "你刪的" : "AI 刪的"}</span>{s.reason || "未記錄理由"}</div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
});

// ---------- 字幕清單 ----------
const CueRow: React.FC<{ cue: Cue; editable: boolean; limit: number | null; busy: boolean;
  onSave: (index: number, text: string) => void; onSeek: (t: number) => void }> = ({ cue, editable, limit, busy, onSave, onSeek }) => {
  const [val, setVal] = useState(cue.text);
  useEffect(() => setVal(cue.text), [cue.text]);
  const over = limit ? val.split(/(?<!:)\/\//)[0].split("|").some((p) => lineUnits(p) > limit) : false;  // 雙語時只算 // 前的中文
  const commit = () => { const v = val.trim(); if (v && v !== cue.text) onSave(cue.index, v); else setVal(cue.text); };
  return (
    <div className="row cue">
      <button className="chip" onClick={() => onSeek(cue.start)}>{fmt(cue.start)}</button>
      <div className="body">
        <input className={over ? "over" : ""} value={val} disabled={!editable || busy} aria-label={`字幕第 ${cue.index + 1} 則`}
          onChange={(e) => setVal(e.target.value)} onBlur={commit}
          onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "Escape") setVal(cue.text); }} />
        {over && <div className="warn">有一行超過每行 {limit} 字，燒字幕前要調整斷行</div>}
      </div>
    </div>
  );
};
const CueList = React.memo(function CueList({ cues, editable, limit, busy, onSave, onSeek }: {
  cues: Cue[]; editable: boolean; limit: number | null; busy: boolean; onSave: (i: number, t: string) => void; onSeek: (t: number) => void;
}) {
  if (!cues.length) return <div className="empty">這個專案還沒有字幕（需先跑字幕對齊）。</div>;
  return (
    <div className="list">
      <div className="list-head"><span>共 {cues.length} 則 · 用 | 換行 · 雙語用 // 接英文 · Enter 儲存</span></div>
      {cues.map((c) => <CueRow key={c.index} cue={c} editable={editable} limit={limit} busy={busy} onSave={onSave} onSeek={onSeek} />)}
    </div>
  );
});

// ---------- 改動紀錄 ----------
const ACTOR: Record<string, string> = { user: "你", system: "系統", external: "AI／改檔", ai: "AI" };
const OPNAME: Record<string, string> = {
  "layer.update": "調整疊加層", "layer.shift": "疊加層自動平移", "layer.add": "新增疊加層", "layer.remove": "移除疊加層",
  "cue.update": "改字幕", "script.rewrite": "字幕稿改寫", "sentence.drop": "刪除一句", "sentence.restore": "恢復一句",
  "cut.add": "加一刀", "cut.remove": "取消一刀", "order.change": "調整順序", "clip.add": "新增片段", "clip.remove": "移除片段",
  "clip.update": "調整片段", "file.change": "檔案變更", ack: "AI 已讀",
};
const shortName = (f: unknown) => String(f ?? "").split("/").filter((p) => p && p !== "renders").slice(-1)[0]?.replace(/\.[a-z0-9]+$/i, "") ?? "";
const plain = (v: unknown): string => {
  if (v === null || v === undefined) return "（無）";
  if (Array.isArray(v)) return v.map((x) => (typeof x === "object" ? plain(x) : String(x))).join("、");
  if (typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k} ${typeof x === "object" ? plain(x) : String(x)}`).join("，");
  return String(v);
};
const describe = (e: LogEntry): string[] => {
  if (e.op === "layer.shift" && Array.isArray(e.after)) {
    return (e.after as { file: string; before: number; after: number }[]).map((m) => `${shortName(m.file)}：${m.before} 秒 → ${m.after} 秒`);
  }
  if (e.before === undefined && e.after === undefined) return [];
  if (e.before === undefined || e.before === null) return [`新增：${plain(e.after)}`];
  if (e.after === undefined || e.after === null) return [`移除：${plain(e.before)}`];
  return [`${plain(e.before)} → ${plain(e.after)}`];
};
const LogList = React.memo(function LogList({ log }: { log: LogEntry[] }) {
  if (!log.length) return <div className="empty">還沒有任何改動紀錄。</div>;
  return (
    <div className="list">
      {[...log].reverse().map((e, i) => (
        <div key={i} className="row logrow">
          <span className={`tag ${e.actor}`}>{ACTOR[e.actor] ?? e.actor}</span>
          <div className="body">
            <div className="text">{OPNAME[e.op] ?? e.op}：{e.target.includes("/") ? shortName(e.target) : e.target}</div>
            {describe(e).map((ln, k) => <div key={k} className="reason">{ln}</div>)}
            {e.note && <div className="reason">{e.note}</div>}
            <div className="ts">{e.ts.replace("T", " ").slice(0, 19)}</div>
          </div>
        </div>
      ))}
    </div>
  );
});

// ---------- 時間軸 ----------
const LABEL_W = 148;
const Timeline: React.FC<{ st: SurfaceState; busy: boolean; selected: string | null; onSelect: (id: string | null) => void;
  onSeek: (t: number) => void; onLayer: (id: string, patch: { start?: number; duration?: number }) => void }> = ({ st, busy, selected, onSelect, onSeek, onLayer }) => {
  const [zoom, setZoom] = useState(1);
  const [viewW, setViewW] = useState(800);
  const wrap = useRef<HTMLDivElement>(null);
  const [draft, setDraft] = useState<{ id: string; start: number; duration: number } | null>(null);
  const drag = useRef<{ id: string; mode: "move" | "resize"; x0: number; start0: number; dur0: number; moved: boolean } | null>(null);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setViewW(el.clientWidth));
    ro.observe(el);
    setViewW(el.clientWidth);
    return () => ro.disconnect();
  }, []);

  const total = Math.max(1, st.durationSec);
  const laneW = Math.max(200, (viewW - LABEL_W) * zoom);
  const pps = laneW / total;
  const step = [1, 2, 5, 10, 15, 30, 60].find((s) => s * pps >= 56) ?? 60;
  const ticks = useMemo(() => Array.from({ length: Math.floor(total / step) + 1 }, (_, i) => i * step), [total, step]);

  const seekFromEvent = (e: React.MouseEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    onSeek(Math.max(0, Math.min(total, (e.clientX - r.left) / pps)));
  };
  const down = (e: React.PointerEvent, l: Layer, mode: "move" | "resize") => {
    if (busy) return;
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { id: l.id, mode, x0: e.clientX, start0: l.start, dur0: l.duration, moved: false };
    onSelect(l.id);
  };
  const move = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dt = (e.clientX - d.x0) / pps;
    if (Math.abs(e.clientX - d.x0) > 2) d.moved = true;
    if (d.mode === "move") setDraft({ id: d.id, start: Math.max(0, Math.round((d.start0 + dt) * 10) / 10), duration: d.dur0 });
    else setDraft({ id: d.id, start: d.start0, duration: Math.max(0.2, Math.round((d.dur0 + dt) * 10) / 10) });
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (!d || !draft || !d.moved) { setDraft(null); return; }
    if (d.mode === "move" && draft.start !== d.start0) onLayer(d.id, { start: draft.start });
    if (d.mode === "resize" && draft.duration !== d.dur0) onLayer(d.id, { duration: draft.duration });
    setDraft(null);
  };

  return (
    <div className="timeline">
      <div className="tl-bar">
        <span className="tl-title">時間軸</span>
        <span className="hint">拖色塊改出現時間，拖右緣改長度；點空白處跳到那一秒</span>
        <span className="zoom">
          {[1, 2, 4, 8].map((z) => <button key={z} className={zoom === z ? "on" : ""} onClick={() => setZoom(z)}>{z}×</button>)}
        </span>
      </div>
      <div className="tl-scroll" ref={wrap}>
        <div className="tl-inner" style={{ width: LABEL_W + laneW }}>
          <div className="tl-row ruler">
            <div className="tl-label" />
            <div className="tl-lane" style={{ width: laneW }} onClick={seekFromEvent}>
              {ticks.map((t) => <span key={t} className="tick" style={{ left: t * pps }}>{fmt(t).replace(".0", "")}</span>)}
            </div>
          </div>
          <div className="tl-row">
            <div className="tl-label">主畫面</div>
            <div className="tl-lane" style={{ width: laneW }} onClick={seekFromEvent}>
              {st.segments.map((s, i) => (
                <div key={s.id} className={`seg ${i % 2 ? "alt" : ""}`} title={s.text} style={{ left: s.start * pps, width: Math.max(1, (s.end - s.start) * pps - 1) }} />
              ))}
            </div>
          </div>
          {st.layers.map((l) => {
            const d = draft && draft.id === l.id ? draft : l;
            return (
              <div key={l.id} className="tl-row">
                <div className="tl-label" title={l.note}>{l.label}</div>
                <div className="tl-lane" style={{ width: laneW }} onClick={seekFromEvent}>
                  <div className={`block ${selected === l.id ? "sel" : ""} ${l.missing ? "missing" : ""}`} title={l.note}
                    style={{ left: d.start * pps, width: Math.max(6, d.duration * pps) }}
                    onPointerDown={(e) => down(e, l, "move")} onPointerMove={move} onPointerUp={up} onClick={(e) => e.stopPropagation()}>
                    <span className="block-text">{fmt(d.start)}</span>
                    <span className="grip" onPointerDown={(e) => down(e, l, "resize")} onPointerMove={move} onPointerUp={up} />
                  </div>
                </div>
              </div>
            );
          })}
          <div className="tl-overlay" style={{ left: LABEL_W, width: laneW }}><Playhead fps={st.fps} pxPerSec={pps} /></div>
        </div>
      </div>
    </div>
  );
};

// ---------- 選取的疊加層：用數字微調 ----------
const LayerPanel: React.FC<{ layer: Layer; busy: boolean; onLayer: (id: string, patch: { start?: number; duration?: number }) => void; onSeek: (t: number) => void }> = ({ layer, busy, onLayer, onSeek }) => {
  const [start, setStart] = useState(String(layer.start));
  const [dur, setDur] = useState(String(layer.duration));
  useEffect(() => { setStart(String(layer.start)); setDur(String(layer.duration)); }, [layer.start, layer.duration, layer.id]);
  const commitStart = (v: number) => { if (Number.isFinite(v) && v >= 0 && v !== layer.start) onLayer(layer.id, { start: Math.round(v * 100) / 100 }); };
  const commitDur = (v: number) => { if (Number.isFinite(v) && v > 0 && v !== layer.duration) onLayer(layer.id, { duration: Math.round(v * 100) / 100 }); };
  return (
    <div className="layer-panel">
      <div className="lp-id">
        <div className="lp-name">{layer.label}{layer.missing && <span className="tag external">找不到素材檔</span>}</div>
        {layer.note && <div className="lp-note" title={layer.note}>{layer.note}</div>}
      </div>
      <div className="lp-fields">
        <label>出現時間（秒）
          <span className="num">
            <button disabled={busy} onClick={() => commitStart(layer.start - 0.1)}>−0.1</button>
            <input value={start} disabled={busy} onChange={(e) => setStart(e.target.value)} onBlur={() => commitStart(parseFloat(start))}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
            <button disabled={busy} onClick={() => commitStart(layer.start + 0.1)}>+0.1</button>
          </span>
        </label>
        <label>長度（秒）
          <span className="num">
            <button disabled={busy} onClick={() => commitDur(layer.duration - 0.1)}>−0.1</button>
            <input value={dur} disabled={busy} onChange={(e) => setDur(e.target.value)} onBlur={() => commitDur(parseFloat(dur))}
              onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
            <button disabled={busy} onClick={() => commitDur(layer.duration + 0.1)}>+0.1</button>
          </span>
        </label>
        <button className="ghost" onClick={() => onSeek(layer.start)}>跳到這一層</button>
      </div>
    </div>
  );
};

// ---------- 主畫面 ----------
const App: React.FC = () => {
  const [st, setSt] = useState<SurfaceState | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"sentences" | "cues" | "log">("sentences");
  const [selected, setSelected] = useState<string | null>(null);
  const player = useRef<PlayerRef>(null);
  const ver = useRef(0);

  const accept = useCallback((s: SurfaceState) => { ver.current = s.version; setSt(s); }, []);
  const load = useCallback(async () => {
    try { accept(await (await fetch("/api/state")).json()); } catch { setErr("連不到操作面伺服器"); }
  }, [accept]);

  useEffect(() => {
    load();
    const id = window.setInterval(async () => {
      try {
        const v = (await (await fetch("/api/version")).json()).version;
        if (v !== ver.current) load();
      } catch { /* 伺服器暫時沒回應，下一輪再試 */ }
    }, 1000);
    return () => window.clearInterval(id);
  }, [load]);

  useEffect(() => {
    const p = player.current;
    if (!p) return;
    const fn = (e: { detail: { frame: number } }) => frameStore.set(e.detail.frame);
    p.addEventListener("frameupdate", fn);
    return () => p.removeEventListener("frameupdate", fn);
  }, [st === null]);

  const send = useCallback(async (op: Op) => {
    setBusy(true); setErr("");
    try {
      const r = await (await fetch("/api/op", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(op) })).json();
      if (r.ok) accept(r.state); else setErr(r.error || "操作失敗");
    } catch { setErr("操作沒有送出，請再試一次"); }
    setBusy(false);
  }, [accept]);

  const fps = st?.fps ?? 30;
  const seek = useCallback((t: number) => { player.current?.seekTo(Math.max(0, Math.round(t * fps))); }, [fps]);
  const onToggle = useCallback((s: Sentence) => send({ op: s.state === "kept" ? "sentence.drop" : "sentence.restore", file: s.file, start: s.start, end: s.end, text: s.text }), [send]);
  const onCue = useCallback((index: number, text: string) => send({ op: "cue.update", index, text }), [send]);
  const onLayer = useCallback((id: string, patch: { start?: number; duration?: number }) => send({ op: "layer.update", id, ...patch }), [send]);

  if (!st) return <div className="boot">{err || "載入中…"}</div>;
  const layer = st.layers.find((l) => l.id === selected) ?? null;
  const frames = Math.max(1, Math.round(st.durationSec * st.fps));

  return (
    <div className="app">
      <header>
        <strong>{st.project}</strong>
        <span className="meta">{st.kind === "talkcut" ? "口播" : "多軌時間軸"}</span>
        <Clock fps={st.fps} total={st.durationSec} />
        <span className={`status ${busy ? "busy" : ""}`}>{busy ? "套用中…" : "已同步"}</span>
        {st.cutChanged && <span className="pill warn">剪接已改：定案前要重新算圖、驗剪點、對齊字幕</span>}
        {st.cuesStale && <span className="pill warn">字幕時間與目前剪法不符</span>}
        {st.notice && !st.cutChanged && <span className="pill warn">{st.notice}</span>}
        {err && <span className="pill err" role="alert">{err}</span>}
      </header>
      <main>
        <section className="stage">
          <Player ref={player} component={MasterComposition as unknown as React.FC<Record<string, unknown>>}
            inputProps={st.props as unknown as Record<string, unknown>} durationInFrames={frames} fps={st.fps}
            compositionWidth={1080} compositionHeight={1920} controls acknowledgeRemotionLicense
            style={{ height: "100%", aspectRatio: "9 / 16" }} />
        </section>
        <section className="side">
          <nav role="tablist">
            <button role="tab" aria-selected={tab === "sentences"} className={tab === "sentences" ? "on" : ""} onClick={() => setTab("sentences")}>句子</button>
            <button role="tab" aria-selected={tab === "cues"} className={tab === "cues" ? "on" : ""} onClick={() => setTab("cues")}>字幕</button>
            <button role="tab" aria-selected={tab === "log"} className={tab === "log" ? "on" : ""} onClick={() => setTab("log")}>改動紀錄</button>
          </nav>
          <div className="panel">
            {tab === "sentences" && <SentenceList items={st.sentences} busy={busy} onToggle={onToggle} onSeek={seek} />}
            {tab === "cues" && <CueList cues={st.cues} editable={st.canEditCues} limit={st.maxCharsPerLine} busy={busy} onSave={onCue} onSeek={seek} />}
            {tab === "log" && <LogList log={st.log} />}
          </div>
        </section>
      </main>
      <footer>
        <Timeline st={st} busy={busy} selected={selected} onSelect={setSelected} onSeek={seek} onLayer={onLayer} />
        {layer && <LayerPanel layer={layer} busy={busy} onLayer={onLayer} onSeek={seek} />}
      </footer>
    </div>
  );
};

createRoot(document.getElementById("root") as HTMLElement).render(<App />);
