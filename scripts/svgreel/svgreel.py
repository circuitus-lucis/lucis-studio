#!/usr/bin/env python3
"""svgreel：把《SVG 動畫圖鑑》的場景錄成 IG Reels 直式片段（1080x1920）。

子指令
  index                    下載場景目錄，建立 _library/svg-scenes/index.tsv
  fetch   SC-72            下載場景（純插畫版），安全掃描通過才存檔
  inspect SC-72 [--act ...] 列出控制項、產生座標格線總覽圖與動作時間軸縮圖
  render  shot.json [--dry-run]  依鏡頭規格逐幀錄製並合成 MP4

流程與規格說明見 .claude/skills/svg-scene-reel/SKILL.md
依賴：gh（下載）、gstack browse（headless 瀏覽器）、ffmpeg/ffprobe。
"""
import argparse, base64, json, os, pathlib, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
CACHE = ROOT / '_library' / 'svg-scenes'
INDEX = CACHE / 'index.tsv'
REPO = 'erwin50331/svg-scene-atlas'
SITE = 'https://svg-scene-atlas.pages.dev/'
CREDIT = f'場景出自「SVG 動畫圖鑑」{SITE}（CC BY 4.0）'
BROWSE = os.environ.get('BROWSE_BIN', str(pathlib.Path.home() / '.claude/skills/gstack/browse/dist/browse'))
SW, SH = 1600, 600          # 場景座標（viewBox 固定 0 0 1600 600）
W, H = 1080, 1920           # Reels 輸出
EASE = {'linear': lambda u: u, 'inout': lambda u: u * u * (3 - 2 * u),
        'in': lambda u: u * u, 'out': lambda u: 1 - (1 - u) ** 2}
# 場景必須自包含：出現網路、外部資源或儲存存取就拒收
RISKY = re.compile(r'fetch\(|XMLHttpRequest|WebSocket|sendBeacon|import\(|<script[^>]+src|<link[^>]+href|<iframe'
                   r'|eval\(|new Function|localStorage|sessionStorage|document\.cookie|window\.open|postMessage'
                   r'|navigator\.(clipboard|geolocation|mediaDevices)|https?://(?!www\.w3\.org/)')

# 虛擬時鐘：接管 rAF / performance.now / Date.now / 計時器，改成逐幀推進（必須最先執行）
VCLOCK = r"""(()=>{let t=0,id=0,tid=0;const q=new Map(),timers=[];
const d0=Date.now();performance.now=()=>t;Date.now=()=>d0+t;
window.requestAnimationFrame=cb=>{q.set(++id,cb);return id};window.cancelAnimationFrame=i=>q.delete(i);
const add=(fn,ms,rep,a)=>{ms=Math.max(0,+ms||0);timers.push({id:++tid,fn,at:t+ms,ms:Math.max(1,ms),rep,a});return tid};
window.setTimeout=(fn,ms,...a)=>add(fn,ms,false,a);window.setInterval=(fn,ms,...a)=>add(fn,ms,true,a);
window.clearTimeout=window.clearInterval=i=>{const k=timers.findIndex(x=>x.id===i);if(k>=0)timers.splice(k,1)};
window.__step=dt=>{t+=dt;for(let g=0;g<1000;g++){timers.sort((a,b)=>a.at-b.at);const x=timers[0];if(!x||x.at>t)break;
if(x.rep)x.at+=x.ms;else timers.shift();try{if(typeof x.fn==='function')x.fn(...x.a)}catch(e){console.error(e)}}
const c=[...q.values()];q.clear();c.forEach(f=>{try{f(t)}catch(e){console.error(e)}});};
window.__run=(n,dt)=>{for(let i=0;i<n;i++)__step(dt);return t};})();"""

# 版面：藏掉控制列，讓 svg 以固定位置鋪在視窗上；__cam(left, top, scale) 移動鏡頭
SETUP = r"""(()=>{const st=document.createElement('style');st.textContent=`html,body{margin:0!important;padding:0!important;background:#000!important;overflow:hidden!important}
.panel,.hint{display:none!important}.wrap,.stage{transform:none!important;overflow:visible!important;max-width:none!important;padding:0!important;margin:0!important;border:0!important}
#scene{position:fixed!important;max-width:none!important;max-height:none!important;border-radius:0!important}`;
document.head.appendChild(st);const s=document.getElementById('scene');
window.__cam=(l,t,k)=>{s.style.left=l+'px';s.style.top=t+'px';s.style.width=(1600*k)+'px';s.style.height=(600*k)+'px'};
__cam(0,0,1);return 'setup'})()"""

GRID = r"""(()=>{const NS='http://www.w3.org/2000/svg',svg=document.getElementById('scene'),g=document.createElementNS(NS,'g');
g.setAttribute('pointer-events','none');const mk=(n,a)=>{const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);g.appendChild(e);return e};
for(let x=0;x<=1600;x+=100){mk('line',{x1:x,x2:x,y1:0,y2:600,stroke:x%500?'rgba(255,0,80,.35)':'rgba(255,0,80,.85)','stroke-width':x%500?1:2});
mk('text',{x:x+3,y:14,'font-size':13,fill:'#ff0050','font-family':'monospace'}).textContent=x}
for(let y=100;y<600;y+=100){mk('line',{x1:0,x2:1600,y1:y,y2:y,stroke:'rgba(0,120,255,.35)'});
mk('text',{x:3,y:y-3,'font-size':13,fill:'#0060ff','font-family':'monospace'}).textContent=y}
svg.appendChild(g);return 'grid'})()"""

CONTROLS = r"""JSON.stringify({title:document.title,viewBox:(document.getElementById('scene')||{}).getAttribute?.('viewBox'),
controls:[...document.querySelectorAll('button[id],input[id],select[id]')].map(e=>({id:e.id,tag:e.tagName.toLowerCase(),
type:e.type||'',text:(e.textContent||'').trim().slice(0,40),pressed:e.getAttribute('aria-pressed'),
min:e.min||undefined,max:e.max||undefined,step:e.step||undefined,value:e.tagName==='INPUT'?e.value:undefined}))})"""


def die(msg):
    print('錯誤：' + msg, file=sys.stderr); sys.exit(1)


def gh_file(path):
    r = subprocess.run(['gh', 'api', f'repos/{REPO}/contents/{path}', '--jq', '.content'], capture_output=True, text=True)
    if r.returncode:
        die(f'下載 {path} 失敗：{r.stderr.strip()}')
    return base64.b64decode(r.stdout).decode('utf-8')


def norm_id(s):
    m = re.fullmatch(r'(?i)(?:sc-?)?(\d+)', s.strip())
    return f'SC-{int(m.group(1)):02d}' if m else s


# ---------------- index / fetch ----------------
def cmd_index(_a=None):
    js = gh_file('data/scenes.js')
    rows = []
    for blk in re.split(r'\n\s*\{\s*\n', js):
        m = re.search(r'\bid:\s*"(SC-\d+)"', blk)
        if not m:
            continue
        def f(k):
            mm = re.search(r'\b' + k + r':\s*"((?:[^"\\]|\\.)*)"', blk)
            return mm.group(1).replace('\t', ' ') if mm else ''
        tg = re.search(r'\btags:\s*\[([^\]]*)\]', blk)
        it = re.search(r'\binteract:\s*\[(.*?)"\s*\]', blk, re.S)
        shows = list(dict.fromkeys(re.findall(r'按「([^」]+)」', it.group(1)))) if it else []
        rows.append([m.group(1), f('title'), f('region'), f('style'),
                     ','.join(re.findall(r'"([^"]+)"', tg.group(1))) if tg else '',
                     f('file'), '／'.join(shows), f('summary')])
    rows.sort(key=lambda r: int(r[0][3:]))
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(INDEX, 'w', encoding='utf-8') as fh:
        fh.write('id\ttitle\tregion\tstyle\ttags\tfile\tshows\tsummary\n')
        for r in rows:
            fh.write('\t'.join(r) + '\n')
    print(f'索引完成：{len(rows)} 組場景 → {INDEX.relative_to(ROOT)}')


def lookup(sid):
    if not INDEX.exists():
        cmd_index()
    sid = norm_id(sid)
    with open(INDEX, encoding='utf-8') as fh:
        head = fh.readline().rstrip('\n').split('\t')
        for line in fh:
            r = dict(zip(head, line.rstrip('\n').split('\t')))
            if r['id'] == sid:
                return r
    die(f'索引裡沒有 {sid}')


def scene_path(scene):
    if scene.endswith('.html'):
        p = (ROOT / scene) if not os.path.isabs(scene) else pathlib.Path(scene)
        if not p.exists():
            die(f'找不到場景檔 {p}')
        return p
    row = lookup(scene)
    p = CACHE / 'scenes' / row['file']
    return p if p.exists() else cmd_fetch(argparse.Namespace(id=scene, full=False))


def cmd_fetch(a):
    row = lookup(a.id)
    html = gh_file(('scenes/' if a.full else 'scenes/pure/') + row['file'])
    hits = sorted({m.group(0) for m in RISKY.finditer(html)})
    if hits:
        die('安全掃描未通過，未存檔。可疑片段：' + ', '.join(hits))
    if 'viewBox="0 0 1600 600"' not in html:
        print('警告：viewBox 不是 0 0 1600 600，座標換算可能不準')
    out = CACHE / 'scenes' / row['file']
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding='utf-8')
    print(f'已下載並通過安全掃描：{row["id"]} {row["title"]} → {out.relative_to(ROOT)}')
    return out


# ---------------- 瀏覽器 ----------------
def workdir(prefix):
    return pathlib.Path(tempfile.mkdtemp(prefix=f'svgreel-{prefix}-', dir='/private/tmp'))


def prepare_page(src, wd):
    s = src.read_text(encoding='utf-8')
    i = s.index('<head>') + len('<head>')
    page = wd / 'page.html'
    page.write_text(s[:i] + '\n<script id="vclock">' + VCLOCK + '</script>\n' + s[i:], encoding='utf-8')
    (wd / 'setup.js').write_text(SETUP, encoding='utf-8')
    (wd / 'grid.js').write_text(GRID, encoding='utf-8')
    return page


def run_chain(cmds, wd, label):
    (wd / f'{label}.chain.json').write_text(json.dumps(cmds, ensure_ascii=False), encoding='utf-8')
    r = subprocess.run([BROWSE, 'chain'], input=json.dumps(cmds), capture_output=True, text=True)
    out = r.stdout + r.stderr
    (wd / f'{label}.log').write_text(out, encoding='utf-8')
    if r.returncode:
        die(f'browse chain 失敗（log：{wd / (label + ".log")}）\n' + out[-800:])
    return out


def action_js(act):
    if 'click' in act:
        i = json.dumps(act['click'])
        return f"(()=>{{const e=document.getElementById({i});if(!e)throw new Error('找不到按鈕 '+{i});e.click();return 'click '+{i}}})()"
    if 'set' in act:
        i, v = json.dumps(act['set']), json.dumps(str(act['value']))
        return (f"(()=>{{const e=document.getElementById({i});if(!e)throw new Error('找不到控制項 '+{i});e.value={v};"
                f"e.dispatchEvent(new Event('input',{{bubbles:true}}));e.dispatchEvent(new Event('change',{{bubbles:true}}));return 'set '+{i}}})()")
    die(f'不支援的動作：{act}（只支援 click / set）')


def timeline(fps, warmup, n_frames, actions, frame_cmds):
    """回傳 chain 指令：暖機 → 依時間觸發動作 → 每幀 frame_cmds(k)。動作的 at 以錄製起點為 0，可為負（暖機中觸發）。"""
    dt = 1000 / fps
    acts = sorted(actions, key=lambda a: a['at'])
    cmds, ai, pend = [], 0, 0
    def flush():
        nonlocal pend
        if pend:
            cmds.append(['js', f'__run({pend},{dt})']); pend = 0
    for k in range(-round(warmup * fps), n_frames):
        while ai < len(acts) and acts[ai]['at'] <= k / fps + 1e-9:
            flush(); cmds.append(['js', action_js(acts[ai])]); ai += 1
        if k < 0:
            pend += 1
        else:
            flush(); cmds.extend(frame_cmds(k))
    flush()
    if ai < len(acts):
        print(f'警告：{len(acts) - ai} 個動作的時間超出片長，沒有觸發')
    return cmds


# ---------------- inspect ----------------
def cmd_inspect(a):
    src = scene_path(a.scene)
    wd = workdir('inspect')
    page = prepare_page(src, wd)
    acts = json.loads(a.act) if a.act else []
    base = [['viewport', f'{SW}x{SH}'], ['goto', 'file://' + str(page)], ['eval', str(wd / 'setup.js')],
            ['eval', str(wd / 'grid.js')], ['js', f'__run({round(a.warmup * 30)},{1000 / 30})'],
            ['js', CONTROLS], ['screenshot', '--viewport', str(wd / 'overview.png')]]
    times = [float(x) for x in a.times.split(',')] if acts else []
    strip = []
    if acts:
        n = round(max(times) * 30) + 1
        want = {round(t * 30): t for t in times}
        def fc(k):
            c = [['js', f'__step({1000 / 30})']]
            if k in want:
                p = wd / f'act_{len(strip):03d}.png'; strip.append((want[k], p))
                c.append(['screenshot', '--viewport', str(p)])
            return c
        base += timeline(30, 0, n, acts, fc)
    base.append(['console', '--errors'])
    out = run_chain(base, wd, 'inspect')
    m = re.search(r'\{"title".*\}', out)
    info = json.loads(m.group(0)) if m else {}
    print(f'場景：{info.get("title")}　viewBox：{info.get("viewBox")}')
    print('控制項（id／文字／狀態）：')
    for c in info.get('controls', []):
        extra = ' '.join(f'{k}={c[k]}' for k in ('type', 'pressed', 'min', 'max', 'step', 'value') if c.get(k) not in (None, ''))
        print(f'  {c["id"]:<14} {c["text"]:<24} {extra}')
    print(f'座標格線總覽（暖機 {a.warmup}s 後）：{wd / "overview.png"}')
    if strip:
        sheet = wd / 'actions.png'
        cols = 3
        rows = -(-len(strip) // cols)
        for j in range(len(strip), rows * cols):   # 補滿最後一列（重複最後一格）
            (wd / f'act_{j:03d}.png').write_bytes(strip[-1][1].read_bytes())
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(wd / 'act_%03d.png'), '-vf',
                        f'scale=800:-1,tile={cols}x{rows}:padding=6:color=white', '-frames:v', '1', str(sheet)], check=True)
        print(f'動作時間軸縮圖（{cols} 欄，由左到右、由上到下）：{sheet}')
        print('  ' + '、'.join(f'第{i + 1}格={t:g}s' for i, (t, _) in enumerate(strip)))
    errs = out[out.rfind('[console]'):] if '[console]' in out else ''
    if errs and 'no console errors' not in errs:
        print('console 錯誤：\n' + errs[-600:])


# ---------------- render ----------------
def cam_at(keys, t):
    if t <= keys[0]['t']:
        k = keys[0]; return k['cx'], k.get('cy', SH / 2), k.get('zoom', 1)
    for k0, k1 in zip(keys, keys[1:]):
        if t <= k1['t']:
            u = (t - k0['t']) / max(1e-9, k1['t'] - k0['t'])
            e = EASE[k1.get('ease', 'inout')](u)
            lerp = lambda a, b: a + (b - a) * e
            return (lerp(k0['cx'], k1['cx']), lerp(k0.get('cy', SH / 2), k1.get('cy', SH / 2)),
                    lerp(k0.get('zoom', 1), k1.get('zoom', 1)))
    k = keys[-1]; return k['cx'], k.get('cy', SH / 2), k.get('zoom', 1)


def place(cx, cy, z):
    """場景座標的鏡頭中心＋縮放 → svg 的 left/top/scale；超出畫面時夾回邊界（不留黑邊）。"""
    s = H / SH * max(1, z)
    hw, hh = W / 2 / s, H / 2 / s
    ccx, ccy = min(max(cx, hw), SW - hw), min(max(cy, hh), SH - hh)
    return W / 2 - ccx * s, H / 2 - ccy * s, s, (abs(ccx - cx) > .5 or abs(ccy - cy) > .5 or z < 1)


def load_spec(path):
    spec = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    for k in ('scene', 'out', 'duration', 'camera'):
        if k not in spec:
            die(f'規格缺少欄位 {k}')
    keys = sorted(spec['camera'], key=lambda k: k['t'])
    if not keys or any('cx' not in k for k in keys):
        die('camera 每個關鍵格都要有 t 與 cx')
    for k in keys:
        if k.get('ease', 'inout') not in EASE:
            die(f'ease 只能是 {list(EASE)}')
    spec['camera'] = keys
    spec.setdefault('fps', 30); spec.setdefault('warmup', 3); spec.setdefault('actions', [])
    return spec


def cmd_render(a):
    spec = load_spec(a.spec)
    fps, dur = spec['fps'], spec['duration']
    n = round(dur * fps)
    out = (ROOT / spec['out']).resolve()
    clamped = [k / fps for k in range(n) if place(*cam_at(spec['camera'], k / fps))[3]]
    if clamped:
        print(f'警告：{len(clamped)} 幀的鏡頭超出場景邊界，已夾回（{clamped[0]:.2f}s～{clamped[-1]:.2f}s）')
    if a.dry_run:
        for t in sorted({0, dur / 2, max(0, dur - 1 / fps)}):
            l, tp, s, _ = place(*cam_at(spec['camera'], t))
            print(f'  t={t:.2f}s  可見範圍 x={-l / s:.0f}～{(W - l) / s:.0f}  y={-tp / s:.0f}～{(H - tp) / s:.0f}  zoom={s / (H / SH):.2f}')
        print(f'dry-run：{n} 幀，動作 {len(spec["actions"])} 個，輸出 → {out}')
        return
    if out.exists():
        die(f'{out} 已存在，請換新的版本號（不覆蓋舊版）')
    src = scene_path(spec['scene'])
    wd = workdir('render')
    page = prepare_page(src, wd)
    (wd / 'frames').mkdir()
    dt = 1000 / fps
    def fc(k):
        l, tp, s, _ = place(*cam_at(spec['camera'], k / fps))
        return [['js', f'__step({dt});__cam({l:.3f},{tp:.3f},{s:.5f});{k}'],
                ['screenshot', '--viewport', str(wd / 'frames' / f'f{k:05d}.png')]]
    cmds = [['viewport', f'{W}x{H}'], ['goto', 'file://' + str(page)], ['eval', str(wd / 'setup.js')]]
    cmds += timeline(fps, spec['warmup'], n, spec['actions'], fc)
    cmds.append(['console', '--errors'])
    log = run_chain(cmds, wd, 'render')
    got = len(list((wd / 'frames').glob('f*.png')))
    if got != n:
        die(f'只錄到 {got}/{n} 幀（log：{wd / "render.log"}）')
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-n', '-framerate', str(fps), '-i', str(wd / 'frames' / 'f%05d.png'),
                    '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-shortest', '-c:v', 'libx264', '-preset', 'slow',
                    '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(out)], check=True)
    probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_name,width,height,r_frame_rate',
                            '-of', 'compact=p=0', str(out)], capture_output=True, text=True).stdout.strip().replace('\n', ' | ')
    tiles = min(8, max(2, round(dur)))
    sheet = wd / 'contact.png'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(out), '-vf', f'fps={tiles}/{dur},scale=270:-1,tile={tiles}x1',
                    '-frames:v', '1', str(sheet)], check=True)
    print(f'完成：{out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}')
    print(f'規格：{probe}')
    print(f'縮圖總覽（{tiles} 格平均分布）：{sheet}')
    if '[console]' in log and 'no console errors' not in log[log.rfind('[console]'):]:
        print('console 錯誤：\n' + log[log.rfind('[console]'):][-600:])
    print(f'上架標註：{CREDIT}')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = p.add_subparsers(dest='cmd', required=True)
    sp.add_parser('index').set_defaults(fn=cmd_index)
    f = sp.add_parser('fetch'); f.add_argument('id'); f.add_argument('--full', action='store_true', help='下載完整版（預設純插畫版）')
    f.set_defaults(fn=cmd_fetch)
    i = sp.add_parser('inspect'); i.add_argument('scene', help='SC 編號或 .html 路徑')
    i.add_argument('--act', help='動作 JSON 陣列，例如 \'[{"at":0,"click":"btnBridge"}]\'')
    i.add_argument('--times', default='0,2,4,6,8,10,12,14,16,18,20,22', help='動作後要截圖的秒數')
    i.add_argument('--warmup', type=float, default=3)
    i.set_defaults(fn=cmd_inspect)
    r = sp.add_parser('render'); r.add_argument('spec'); r.add_argument('--dry-run', action='store_true')
    r.set_defaults(fn=cmd_render)
    a = p.parse_args(); a.fn(a)


if __name__ == '__main__':
    main()
