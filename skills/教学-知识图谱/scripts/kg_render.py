"""绘制指令 → SVG / 交互式 HTML 序列化。"""
from __future__ import annotations

import html
import json

FONT = '"Microsoft YaHei","PingFang SC","Hiragino Sans GB","Source Han Sans SC",sans-serif'
FONT_SVG = "'Microsoft YaHei','PingFang SC','Hiragino Sans GB','Source Han Sans SC',sans-serif"


def _esc(s) -> str:
    return html.escape(str(s), quote=True)


def _attrs(a: dict, extra: str = "") -> str:
    out = []
    if a.get("fill") and a["fill"] != "none":
        out.append(f'fill="{a["fill"]}"')
    elif a.get("fill") == "none":
        out.append('fill="none"')
    if a.get("stroke") and a["stroke"] != "none":
        out.append(f'stroke="{a["stroke"]}"')
        out.append(f'stroke-width="{a.get("sw", 1)}"')
    if a.get("rx"):
        out.append(f'rx="{a["rx"]}"')
    if a.get("dash"):
        out.append(f'stroke-dasharray="{a["dash"]}"')
    if a.get("opacity") is not None:
        out.append(f'opacity="{a["opacity"]}"')
    return " ".join(out) + (" " + extra if extra else "")


def to_svg(ops, width, height, pal, title="知识图谱", svg_id="kg-svg") -> str:
    """把绘制指令序列化为独立 SVG 文档字符串。"""
    arrows = {}
    for op in ops:
        if op[0] == "polyline" and op[2].get("arrow"):
            arrows.setdefault(op[2]["stroke"], f"arw{len(arrows)}")

    head = [
        f'<svg xmlns="http://www.w3.org/2000/svg" id="{svg_id}" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{_esc(title)}">',
        "<defs>",
    ]
    for color, mid in arrows.items():
        head.append(
            f'<marker id="{mid}" viewBox="0 0 10 10" refX="9.5" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>'
        )
    head.append("</defs>")
    head.append(f'<rect width="{width}" height="{height}" fill="{pal["paper"]}"/>')
    body = []

    for op in ops:
        k = op[0]
        if k == "rect":
            _, x, y, w, h, a = op
            body.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" {_attrs(a)}/>')
        elif k == "text":
            _, x, y, s, a = op
            weight = ' font-weight="700"' if a.get("weight", 400) >= 600 else ""
            opa = f' opacity="{a["opacity"]}"' if a.get("opacity") is not None else ""
            body.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_SVG}" font-size="{a["size"]}" '
                f'fill="{a["fill"]}" text-anchor="{a["anchor"]}"{weight}{opa}>{_esc(s)}</text>'
            )
        elif k == "ml":
            _, x, y, lines, a = op
            weight = ' font-weight="700"' if a.get("weight", 400) >= 600 else ""
            spans = "".join(
                f'<tspan x="{x:.1f}" dy="{0 if i == 0 else a["lh"]:.1f}">{_esc(t)}</tspan>'
                for i, t in enumerate(lines)
            )
            body.append(
                f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_SVG}" font-size="{a["size"]}" '
                f'fill="{a["fill"]}" text-anchor="{a["anchor"]}"{weight}>{spans}</text>'
            )
        elif k == "polyline":
            _, pts, a = op
            d = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
            mk = f' marker-end="url(#{arrows[a["stroke"]]})"' if a.get("arrow") else ""
            dash = f' stroke-dasharray="{a["dash"]}"' if a.get("dash") else ""
            body.append(
                f'<polyline points="{d}" fill="none" stroke="{a["stroke"]}" stroke-width="{a["sw"]}" '
                f'stroke-linejoin="round" stroke-linecap="round"{dash}{mk}/>'
            )
        elif k == "circle":
            _, cx, cy, r, a = op
            body.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" {_attrs(a)}/>')
        elif k == "open":
            body.append(f'<g class="kg-node" data-node="{_esc(op[1])}">')
        elif k == "close":
            body.append("</g>")

    return "\n".join(head + body + ["</svg>"])


def to_html(cfg, svg_full, svg_lite, width, height, title, nodes_meta) -> str:
    """生成单文件交互式浏览页面（缩放 / 平移 / 说明开关 / 节点详情）。"""
    pal = cfg["palette"]
    subtitle = cfg["meta"].get("subtitle") or ""
    data = json.dumps(nodes_meta, ensure_ascii=False).replace("</", "<\\/")
    css = f"""
:root{{--paper:{pal["paper"]};--bg:{pal["bg"]};--ink:{pal["ink"]};--mid:{pal["mid"]};
--soft:{pal["soft"]};--line:{pal["line"]};--focal:{pal["focal"]};--accent:{pal["cats"][0]};}}
*{{box-sizing:border-box}}
html,body{{margin:0;height:100%;background:var(--bg);color:var(--ink);
font-family:{FONT};overflow:hidden}}
.kg-bar{{display:flex;align-items:center;gap:16px;padding:10px 18px;
background:var(--paper);border-bottom:1px solid var(--line);height:56px}}
.kg-title{{display:flex;align-items:baseline;gap:10px;min-width:0}}
.kg-title b{{font-size:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.kg-title span{{font-size:12px;color:var(--soft);white-space:nowrap}}
.kg-tools{{margin-left:auto;display:flex;gap:6px;flex:0 0 auto}}
.kg-tools button{{font:inherit;font-size:12.5px;padding:6px 12px;border:1px solid var(--line);
border-radius:7px;background:var(--paper);color:var(--mid);cursor:pointer}}
.kg-tools button:hover{{border-color:var(--accent);color:var(--accent)}}
.kg-tools button[aria-pressed="true"]{{background:var(--accent);border-color:var(--accent);color:#fff}}
.kg-stage{{position:absolute;inset:56px 0 0 0;overflow:hidden;cursor:grab}}
.kg-stage.dragging{{cursor:grabbing}}
.kg-canvas{{position:absolute;left:0;top:0;transform-origin:0 0;will-change:transform}}
.kg-stage.has-active .kg-node:not(.is-active){{opacity:.3}}
.kg-node{{cursor:pointer}}
.kg-panel{{position:absolute;left:18px;bottom:16px;max-width:min(420px,calc(100% - 36px));
background:var(--paper);border:1px solid var(--line);border-left:4px solid var(--accent);
border-radius:10px;padding:12px 14px;box-shadow:0 6px 22px rgba(0,0,0,.12);display:none}}
.kg-panel.show{{display:block}}
.kg-panel h3{{margin:0 0 6px;font-size:15px}}
.kg-panel .tags{{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}}
.kg-panel .tag{{font-size:11px;padding:2px 7px;border-radius:4px;background:var(--bg);
color:var(--mid);border:1px solid var(--line)}}
.kg-panel p{{margin:0;font-size:12.5px;line-height:1.65;color:var(--mid)}}
.kg-panel .src{{margin-top:8px;font-size:11px;color:var(--soft)}}
.kg-hint{{position:absolute;right:16px;bottom:14px;font-size:11px;color:var(--soft);
background:var(--paper);border:1px solid var(--line);border-radius:6px;padding:5px 9px}}
"""
    js = """
const KG_NODES = __DATA__;
const stage = document.getElementById('stage');
const canvas = document.getElementById('canvas');
const full = document.getElementById('layer-full');
const lite = document.getElementById('layer-lite');
const panel = document.getElementById('panel');
let cur = full, state = {x: 0, y: 0, s: 1};

function activeSvg(){ return cur.querySelector('svg'); }
function apply(){ canvas.style.transform = `translate(${state.x}px,${state.y}px) scale(${state.s})`; }
function clamp(v,a,b){ return Math.min(b, Math.max(a, v)); }

function fit(){
  const svg = activeSvg();
  const w = +svg.getAttribute('width'), h = +svg.getAttribute('height');
  const r = stage.getBoundingClientRect();
  const s = clamp(Math.min((r.width - 48) / w, (r.height - 48) / h), 0.15, 2.2);
  state = {s, x: (r.width - w * s) / 2, y: (r.height - h * s) / 2};
  apply();
}
function zoomAt(f, cx, cy){
  const r = stage.getBoundingClientRect();
  const px = cx - r.left, py = cy - r.top;
  const ns = clamp(state.s * f, 0.15, 5);
  state.x = px - (px - state.x) * (ns / state.s);
  state.y = py - (py - state.y) * (ns / state.s);
  state.s = ns; apply();
}

stage.addEventListener('wheel', e => { e.preventDefault(); zoomAt(e.deltaY < 0 ? 1.12 : 1/1.12, e.clientX, e.clientY); }, {passive:false});
let drag = null;
stage.addEventListener('pointerdown', e => {
  if (e.target.closest('.kg-panel')) return;
  drag = {x: e.clientX, y: e.clientY, ox: state.x, oy: state.y};
  stage.classList.add('dragging'); stage.setPointerCapture(e.pointerId);
});
stage.addEventListener('pointermove', e => {
  if (!drag) return;
  state.x = drag.ox + (e.clientX - drag.x);
  state.y = drag.oy + (e.clientY - drag.y);
  apply();
});
stage.addEventListener('pointerup', e => { drag = null; stage.classList.remove('dragging'); });

document.querySelectorAll('.kg-tools button').forEach(b => b.addEventListener('click', () => {
  const act = b.dataset.act;
  if (act === 'in') zoomAt(1.2, stage.getBoundingClientRect().left + stage.clientWidth/2, stage.getBoundingClientRect().top + stage.clientHeight/2);
  if (act === 'out') zoomAt(1/1.2, stage.getBoundingClientRect().left + stage.clientWidth/2, stage.getBoundingClientRect().top + stage.clientHeight/2);
  if (act === 'fit') fit();
  if (act === 'detail') {
    const showDetail = b.getAttribute('aria-pressed') !== 'true';
    b.setAttribute('aria-pressed', String(showDetail));
    b.textContent = showDetail ? '显示说明' : '精简视图';
    full.hidden = !showDetail; lite.hidden = showDetail;
    cur = showDetail ? full : lite;
    clearActive(); fit();
  }
}));

function clearActive(){
  stage.classList.remove('has-active');
  document.querySelectorAll('.kg-node.is-active').forEach(n => n.classList.remove('is-active'));
  panel.classList.remove('show');
}

stage.addEventListener('click', e => {
  const g = e.target.closest('.kg-node');
  if (!g) { clearActive(); return; }
  const id = g.dataset.node;
  const info = KG_NODES[id];
  if (!info) return;
  stage.classList.add('has-active');
  document.querySelectorAll('.kg-node').forEach(n => n.classList.toggle('is-active', n.dataset.node === id));
  const tags = [info.type, info.importance, info.difficulty].filter(Boolean)
    .map(t => `<span class="tag">${t}</span>`).join('');
  panel.innerHTML = `<h3>${info.name}</h3><div class="tags">${tags}</div>` +
    (info.explain ? `<p>${info.explain}</p>` : '') +
    (info.source ? `<div class="src">来源：${info.source}</div>` : '');
  panel.classList.add('show');
});

window.addEventListener('resize', fit);
document.addEventListener('keydown', e => {
  if (e.key === '+' || e.key === '=') zoomAt(1.2, window.innerWidth/2, window.innerHeight/2);
  if (e.key === '-') zoomAt(1/1.2, window.innerWidth/2, window.innerHeight/2);
  if (e.key === '0') fit();
  if (e.key === 'Escape') clearActive();
});
fit();
""".replace("__DATA__", data)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{_esc(title)} · 知识图谱</title>
<style>{css}</style>
</head>
<body>
<header class="kg-bar">
  <div class="kg-title"><b>{_esc(title)}</b><span>{_esc(subtitle)}</span></div>
  <div class="kg-tools">
    <button data-act="out" title="缩小">−</button>
    <button data-act="in" title="放大">+</button>
    <button data-act="fit">适应窗口</button>
    <button data-act="detail" aria-pressed="true">显示说明</button>
  </div>
</header>
<main class="kg-stage" id="stage">
  <div class="kg-canvas" id="canvas">
    <div id="layer-full">{svg_full}</div>
    <div id="layer-lite" hidden>{svg_lite}</div>
  </div>
  <aside class="kg-panel" id="panel"></aside>
  <div class="kg-hint">滚轮缩放 · 拖动平移 · 点击节点看说明</div>
</main>
<script>{js}</script>
</body>
</html>"""