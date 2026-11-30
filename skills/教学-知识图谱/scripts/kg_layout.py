"""教学知识图谱几何布局引擎。

把校验后的图谱数据排版为与渲染后端无关的绘制指令（rect / text / ml / polyline / circle），
供 kg_render.py 序列化为 SVG 与交互式 HTML。

六种版式：A 分组卡片网格 / B 树形层级 / C 有向依赖图 / D 时间线 / E 对照网格 / F 空间层级。
"""
from __future__ import annotations

import unicodedata

M = 44                      # 画布左右外边距
MIN_W = 760                 # 最小画布宽度

PADX, PADY = 14, 11         # 节点卡内边距
NAME_FS, NAME_LH = 15, 20   # 节点名称字号 / 行高
EXP_FS, EXP_LH = 12.5, 18   # 节点说明字号 / 行高
DIFF_FS = 9.5               # 难度角标字号
GAP_CARD = 12               # 同一栏内卡片间距

PALETTES = {
    "academic": dict(
        label="学术蓝", scene="高校 / 研究生 / 论文",
        cats=["#2b6cb0", "#2f855a", "#b7791f", "#805ad5", "#c05621", "#2c7a7b"],
        ink="#1a202c", mid="#4a5568", soft="#a0aec0", line="#e2e8f0",
        bg="#f7fafc", paper="#ffffff", focal="#c53030", dark=False),
    "warm": dict(
        label="教材暖", scene="中小学 / 科普",
        cats=["#a85148", "#b0813f", "#5d8a68", "#4f7d9e", "#7c6898", "#a86a82"],
        ink="#33302b", mid="#5c5348", soft="#988e7f", line="#e5ddd0",
        bg="#faf5ea", paper="#fffdf8", focal="#9c3b32", dark=False),
    "tech": dict(
        label="理工青", scene="数理化 / 工程 / 信息科技",
        cats=["#0987a0", "#2c5282", "#276749", "#744210", "#553c9a", "#9b2c2c"],
        ink="#1a202c", mid="#2d3748", soft="#718096", line="#d7e1e8",
        bg="#edf2f7", paper="#ffffff", focal="#dd6b20", dark=False),
    "human": dict(
        label="人文棕", scene="语文 / 历史 / 哲学",
        cats=["#975a16", "#276749", "#2a4365", "#702459", "#44337a", "#822727"],
        ink="#1a1a1a", mid="#44403c", soft="#8a8578", line="#e3ddd2",
        bg="#faf8f3", paper="#ffffff", focal="#9c4221", dark=False),
    "mono": dict(
        label="单色灰", scene="打印 / 黑白复印 / 教务提交",
        cats=["#1a202c", "#2d3748", "#4a5568", "#718096", "#a0aec0", "#5a6b80"],
        ink="#000000", mid="#2d3748", soft="#718096", line="#e2e8f0",
        bg="#f7fafc", paper="#ffffff", focal="#000000", dark=False),
    "dark": dict(
        label="深色投屏", scene="课堂投影 / 暗光环境",
        cats=["#8fb0c7", "#8fb59f", "#c2a67c", "#a79cc4", "#c09a9a", "#86b3af"],
        ink="#f7fafc", mid="#cbd5e0", soft="#718096", line="#2d3748",
        bg="#1a202c", paper="#171923", focal="#e0c48f", dark=True),
}

_ASCII_WIDE = set("mwMW@%&")
_ASCII_NARROW = set("ilj.,:;|!()[]'`")


# ---------------------------------------------------------------- 颜色工具
def hex2rgb(h: str):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb2hex(t) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in t)


def mix(a: str, b: str, p: float) -> str:
    """a 向 b 混合 p（0-1）。"""
    A, B = hex2rgb(a), hex2rgb(b)
    return rgb2hex(tuple(A[i] * (1 - p) + B[i] * p for i in range(3)))


def tint(color: str, pal: dict, p: float = 0.92) -> str:
    return mix(color, pal["paper"], p)


# ---------------------------------------------------------------- 文本度量
def char_w(ch: str, fs: float) -> float:
    if ch == " ":
        return 0.30 * fs
    if ch == "\t":
        return 1.0 * fs
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 1.0 * fs
    if ch in _ASCII_NARROW:
        return 0.32 * fs
    if ch in _ASCII_WIDE:
        return 0.86 * fs
    return 0.58 * fs


def measure(s: str, fs: float) -> float:
    return sum(char_w(c, fs) for c in s)


_NO_HEAD = "、。，；：？！）》」』”’%·～"
_NO_TAIL = "（《「『“‘"


def wrap(text: str, maxw: float, fs: float) -> list:
    """按字符贪心折行，避免行首出现收尾标点。"""
    text = (text or "").strip()
    if not text:
        return []
    lines, cur, curw = [], "", 0.0
    for ch in text:
        cw = char_w(ch, fs)
        if curw + cw > maxw and cur:
            if ch in _NO_HEAD:                      # 标点跟随上一行
                cur += ch
                curw += cw
                lines.append(cur)
                cur, curw = "", 0.0
                continue
            if cur[-1] in _NO_TAIL:                 # 开引号不留行尾
                cur, curw = cur[:-1], curw - char_w(cur[-1], fs)
                if cur:
                    lines.append(cur)
                cur, curw = cur[-1] + ch if cur else ch, cw
                continue
            lines.append(cur)
            cur, curw = ch, cw
        else:
            cur += ch
            curw += cw
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- 绘制指令
class Canvas:
    """ops 中每条指令：("rect"|"text"|"ml"|"polyline"|"circle"|"open"|"close", ...)"""

    def __init__(self):
        self.ops = []

    def rect(self, x, y, w, h, fill="none", stroke="none", sw=1, rx=0, dash=None, opacity=None):
        a = {"fill": fill, "stroke": stroke, "sw": sw, "rx": rx}
        if dash:
            a["dash"] = dash
        if opacity is not None:
            a["opacity"] = opacity
        self.ops.append(("rect", x, y, w, h, a))

    def text(self, x, y, s, size=13, fill="#000", weight=400, anchor="start", opacity=None):
        a = {"size": size, "fill": fill, "weight": weight, "anchor": anchor}
        if opacity is not None:
            a["opacity"] = opacity
        self.ops.append(("text", x, y, s, a))

    def ml(self, x, y, lines, size=13, lh=None, fill="#000", weight=400, anchor="start"):
        a = {"size": size, "lh": lh or size * 1.45, "fill": fill, "weight": weight, "anchor": anchor}
        self.ops.append(("ml", x, y, list(lines), a))

    def polyline(self, pts, stroke="#888", sw=1.2, arrow=False, dash=None):
        a = {"stroke": stroke, "sw": sw, "arrow": arrow}
        if dash:
            a["dash"] = dash
        self.ops.append(("polyline", [tuple(p) for p in pts], a))

    def circle(self, cx, cy, r, fill="#888", stroke="none", sw=1):
        self.ops.append(("circle", cx, cy, r, {"fill": fill, "stroke": stroke, "sw": sw}))

    def open(self, node_id):
        self.ops.append(("open", node_id))

    def close(self):
        self.ops.append(("close",))

    def replay(self, ops, dx=0, dy=0):
        for op in ops:
            k = op[0]
            if k == "rect":
                _, x, y, w, h, a = op
                self.ops.append(("rect", x + dx, y + dy, w, h, a))
            elif k == "text":
                _, x, y, s, a = op
                self.ops.append(("text", x + dx, y + dy, s, a))
            elif k == "ml":
                _, x, y, lines, a = op
                self.ops.append(("ml", x + dx, y + dy, lines, a))
            elif k == "polyline":
                _, pts, a = op
                self.ops.append(("polyline", [(px + dx, py + dy) for px, py in pts], a))
            elif k == "circle":
                _, cx, cy, r, a = op
                self.ops.append(("circle", cx + dx, cy + dy, r, a))
            else:
                self.ops.append(op)


# ---------------------------------------------------------------- 节点卡
def node_color(node, cfg, pal):
    cats = cfg["categories"]
    idx = {c["id"]: i for i, c in enumerate(cats)}
    i = idx.get(node.get("cat"), 0)
    return pal["cats"][i % len(pal["cats"])]


def node_style(node, color, pal):
    imp = node.get("importance", "key")
    if node.get("focal"):
        return dict(fill=mix(pal["focal"], pal["paper"], 0.90), stroke=pal["focal"], sw=2.0)
    if imp == "core":
        return dict(fill=tint(color, pal, 0.90), stroke=color, sw=1.6)
    if imp == "key":
        return dict(fill=pal["paper"], stroke=pal["line"], sw=1.1)
    return dict(fill="none", stroke="none", sw=0)


def _diff_label(node):
    d = node.get("difficulty")
    if d in ("进阶", "高级"):
        return "★" if d == "高级" else "◆"
    return ""


def node_height(node, w, detail=True):
    if node.get("importance") == "extra":
        return 22
    name_lines, exp_lines, mark = _metrics(node, w, detail)
    h = PADY * 2 + len(name_lines) * NAME_LH
    if exp_lines:
        h += 5 + len(exp_lines) * EXP_LH
    return int(h)


def _metrics(node, w, detail):
    mark = _diff_label(node)
    reserve = 22 if mark else 0
    name_lines = wrap(node["name"], max(60, w - 2 * PADX - reserve), NAME_FS)
    exp = (node.get("explain") or "") if detail else ""
    exp_lines = wrap(exp, w - 2 * PADX, EXP_FS)[:2] if exp else []
    return name_lines, exp_lines, mark


def draw_node(c: Canvas, x, y, w, node, cfg, pal, detail=True, indent=False):
    h = node_height(node, w, detail)
    color = node_color(node, cfg, pal)

    if node.get("importance") == "extra":
        c.circle(x + 4, y + 11, 2.6, fill=pal["soft"])
        lines = wrap(node["name"], w - 18, 13.5)[:1]
        c.ml(x + 14, y + 15, lines, size=13.5, fill=pal["mid"])
        return h

    st = node_style(node, color, pal)
    c.open(node["id"])
    c.rect(x, y, w, h, fill=st["fill"], stroke=st["stroke"], sw=st["sw"], rx=8)
    if node.get("importance") == "core" or node.get("focal"):
        c.rect(x, y, 4.5, h, fill=color if not node.get("focal") else pal["focal"], rx=2)

    name_lines, exp_lines, mark = _metrics(node, w, detail)
    ty = y + PADY + NAME_FS * 0.95
    c.ml(x + PADX, ty, name_lines, size=NAME_FS, lh=NAME_LH, fill=pal["ink"], weight=700)
    if mark:
        c.text(x + w - PADX, ty, mark, size=DIFF_FS + 2.5, fill=color, weight=700,
               anchor="end")
    if exp_lines:
        ey = ty + (len(name_lines) - 1) * NAME_LH + 5 + EXP_FS * 0.95
        c.ml(x + PADX, ey, exp_lines, size=EXP_FS, lh=EXP_LH, fill=pal["mid"])
    c.close()
    return h


# ---------------------------------------------------------------- 版式 A：分组卡片网格
def lay_a(cfg, detail=True):
    cats, nodes, pal = cfg["categories"], cfg["nodes"], cfg["palette"]
    colw, gap, band_gap = 322, 26, 30
    per_row = min(len(cats), 4)
    c = Canvas()

    buckets = {cat["id"]: [] for cat in cats}
    for n in nodes:
        buckets.setdefault(n.get("cat") or cats[0]["id"], []).append(n)

    y = 0
    for start in range(0, len(cats), per_row):
        row_cats = cats[start:start + per_row]
        col_heights = []
        for cat in row_cats:
            items = buckets.get(cat["id"], [])
            hh = 0
            for n in items:
                hh += node_height(n, colw - 20, detail) + GAP_CARD
            col_heights.append(64 + hh + 14)
        row_h = max(col_heights) if col_heights else 0

        for i, cat in enumerate(row_cats):
            x = i * (colw + gap)
            color = pal["cats"][(start + i) % len(pal["cats"])]
            # 栏头
            head_txt = wrap(cat.get("name", ""), colw - 58, 15.5)
            note_lines = wrap(cat.get("note", ""), colw - 32, 11.5)[:2] if cat.get("note") else []
            head_h = 34 + len(head_txt) * 21 + (len(note_lines) * 16 + 6 if note_lines else 0)
            c.rect(x, y, colw, head_h, fill=color, rx=10)
            c.rect(x + 12, y + 12, 24, 24, fill=pal["paper"], rx=6)
            c.text(x + 24, y + 29, str(start + i + 1), size=12.5, fill=color, weight=700, anchor="middle")
            c.ml(x + 44, y + 28, head_txt, size=15.5, lh=21, fill="#ffffff", weight=700)
            if note_lines:
                c.ml(x + 16, y + 34 + len(head_txt) * 21 + 4, note_lines, size=11.5, lh=16, fill="#ffffff")
            # 栏内条目
            iy = y + head_h
            c.rect(x, iy, colw, row_h - head_h, fill=tint(color, pal, 0.96), stroke=pal["line"], rx=10)
            iy += 14
            for n in buckets.get(cat["id"], []):
                draw_node(c, x + 10, iy, colw - 20, n, cfg, pal, detail)
                iy += node_height(n, colw - 20, detail) + GAP_CARD
        y += row_h + band_gap

    bw = per_row * colw + (per_row - 1) * gap
    return c.ops, bw, max(0, y - band_gap)


# ---------------------------------------------------------------- 版式 B：树形层级
def lay_b(cfg, detail=True):
    nodes, pal = cfg["nodes"], cfg["palette"]
    by_id = {n["id"]: n for n in nodes}
    children = {n["id"]: [] for n in nodes}
    roots = []
    for n in nodes:
        p = n.get("parent")
        if p and p in children:
            children[p].append(n["id"])
        else:
            roots.append(n["id"])

    def depth_of(nid, guard=0):
        d = 0
        cur = by_id[nid].get("parent")
        seen = set()
        while cur in by_id and cur not in seen and guard < 20:
            seen.add(cur)
            d += 1
            cur = by_id[cur].get("parent")
        return d

    levels = max([depth_of(n) for n in by_id] + [0]) + 1
    avail = 1700
    gap_x = 50
    level_w = int(min(258, max(192, (avail - (levels - 1) * gap_x) / levels)))
    x_of = lambda d: d * (level_w + gap_x)

    pos = {}
    cursor = [0]

    def place(nid, d):
        kids = children[nid]
        h = node_height(by_id[nid], level_w, detail)
        if kids:
            for k in kids:
                place(k, d + 1)
            top = pos[kids[0]][1]
            bottom = max(pos[k][1] + pos[k][2] for k in kids)
            center = (top + bottom) / 2
            y = center - h / 2
        else:
            y = cursor[0]
        pos[nid] = (x_of(d), y, h)
        cursor[0] = max(cursor[0], y + h + 8)
        return y

    c = Canvas()
    for r in roots:
        place(r, 0)
        cursor[0] += 30

    # 连线先画，节点后画盖住线端
    for nid, kids in children.items():
        if not kids:
            continue
        px, py, ph = pos[nid]
        x1, y1 = px + level_w, py + ph / 2
        midx = px + level_w + gap_x / 2
        for k in kids:
            kx, ky, kh = pos[k]
            y2 = ky + kh / 2
            c.polyline([(x1, y1), (midx, y1), (midx, y2), (kx, y2)],
                       stroke=pal["line"] if pal["dark"] else mix(pal["soft"], pal["paper"], 0.35),
                       sw=1.2)

    for n in nodes:
        x, y, h = pos[n["id"]]
        draw_node(c, x, y, level_w, n, cfg, pal, detail)

    bh = max((y + h for _, y, h in pos.values()), default=0)
    bw = levels * level_w + (levels - 1) * gap_x
    return c.ops, bw, bh


# ---------------------------------------------------------------- 版式 C：有向依赖图
def lay_c(cfg, detail=True):
    nodes, edges, pal = cfg["nodes"], cfg["edges"], cfg["palette"]
    by_id = {n["id"]: n for n in nodes}
    out = {n["id"]: [] for n in nodes}
    inc = {n["id"]: 0 for n in nodes}
    for e in edges:
        if e["from"] in out and e["to"] in by_id:
            out[e["from"]].append(e["to"])
            inc[e["to"]] += 1

    # 拓扑分层（最长路径）
    layer = {n["id"]: 0 for n in nodes}
    deg = dict(inc)
    queue = [nid for nid in layer if deg[nid] == 0]
    order = []
    while queue:
        nid = queue.pop(0)
        order.append(nid)
        for t in out[nid]:
            layer[t] = max(layer[t], layer[nid] + 1)
            deg[t] -= 1
            if deg[t] == 0:
                queue.append(t)
    if len(order) < len(nodes):                     # 存在环时降级：按列表顺序分层
        for i, n in enumerate(nodes):
            layer.setdefault(n["id"], i // 6)

    layers = max(layer.values()) + 1 if layer else 1
    if layers <= 3:
        col_w, gap_x, gap_y = 262, 130, 26
    elif layers == 4:
        col_w, gap_x, gap_y = 244, 108, 30
    else:
        col_w = max(196, min(244, int((1700 - (layers - 1) * 84) / layers)))
        gap_x, gap_y = 84, 34
    groups = {i: [] for i in range(layers)}
    for n in nodes:
        groups[layer[n["id"]]].append(n)

    pos = {}
    y_by_layer = {}
    for li in range(layers):
        y = 0
        for n in groups[li]:
            h = node_height(n, col_w, detail)
            pos[n["id"]] = (li * (col_w + gap_x), y, h)
            y += h + gap_y
        y_by_layer[li] = max(0, y - gap_y)

    body_h = max(y_by_layer.values(), default=0)
    c = Canvas()

    for e in edges:
        if e["from"] not in pos or e["to"] not in pos:
            continue
        fx, fy, fh = pos[e["from"]]
        tx, ty, th = pos[e["to"]]
        sx, sy = fx + col_w, fy + fh / 2
        ex, ey = tx, ty + th / 2
        lf, lt = layer[e["from"]], layer[e["to"]]
        if lt <= lf:                                # 回指不画连线
            continue
        if lt == lf + 1:
            mx = sx + gap_x / 2
            pts = [(sx, sy), (mx, sy), (mx, ey), (ex - 8, ey)]
        else:
            mx = (lf + 1) * (col_w + gap_x) - gap_x / 2
            pts = [(sx, sy), (mx, sy), (mx, ey), (ex - 8, ey)]
        strong = e.get("confidence") == "高"
        c.polyline(pts, stroke=pal["soft"] if not strong else pal["mid"],
                   sw=1.6 if strong else 1.1, arrow=True, dash=None if strong else "5 4")

    for n in nodes:
        x, y, _ = pos[n["id"]]
        draw_node(c, x, y, col_w, n, cfg, pal, detail)

    bw = layers * col_w + (layers - 1) * gap_x
    return c.ops, bw, body_h


# ---------------------------------------------------------------- 版式 D：时间线
def lay_d(cfg, detail=True):
    pal, by_id = cfg["palette"], {n["id"]: n for n in cfg["nodes"]}
    phases = cfg["phases"]
    axis_x, card_w, card_x = 148, 560, 186
    c = Canvas()

    # 预先计算每个阶段高度
    blocks = []
    for ph in phases:
        ids = [i for i in ph.get("nodes", []) if i in by_id]
        hs = [max(58, node_height(by_id[i], card_w, detail)) for i in ids]
        blocks.append((ph, ids, hs, sum(hs) + max(0, len(hs) - 1) * 14 + 22))

    total = sum(b[3] for b in blocks) + 24 * (len(blocks) - 1)
    c.polyline([(axis_x, 6), (axis_x, total - 6)], stroke=pal["line"], sw=2.4)

    y = 0
    for pi, (ph, ids, hs, bh) in enumerate(blocks):
        color = pal["cats"][pi % len(pal["cats"])]
        c.rect(0, y, 126, bh - 8 if bh > 60 else 46, fill=tint(color, pal, 0.88), rx=9)
        c.rect(0, y, 4.5, max(46, bh - 8), fill=color, rx=2)
        pname = wrap(ph.get("name", ""), 100, 14)[:2]
        c.ml(12, y + 24, pname, size=14, lh=18, fill=color, weight=700)
        if ph.get("range"):
            c.ml(12, y + 26 + len(pname) * 18, wrap(ph["range"], 100, 11)[:2], size=11, lh=15, fill=pal["mid"])

        ey = y + 12
        for (nid, h) in zip(ids, hs):
            node = by_id[nid]
            c.circle(axis_x, ey + h / 2, 5.5, fill=pal["paper"], stroke=color, sw=2.4)
            c.polyline([(axis_x + 6, ey + h / 2), (card_x - 6, ey + h / 2)], stroke=pal["line"], sw=1.1)
            draw_node(c, card_x, ey, card_w, node, cfg, pal, detail)
            ey += h + 14
        y += bh + 24

    return c.ops, card_x + card_w, max(total, y - 24)


# ---------------------------------------------------------------- 版式 E：对照网格
def lay_e(cfg, detail=True):
    pal, grid = cfg["palette"], cfg["grid"]
    cols, rows = grid["columns"], grid["rows"]
    n = len(cols)
    label_w = 118 if n <= 2 else 148
    if n == 2:
        col_w = 350
    elif n == 3:
        col_w = 306
    else:
        col_w = 268
    head_h = 56
    c = Canvas()
    bw = label_w + n * col_w

    # 列头
    c.rect(0, 0, label_w, head_h, fill=tint(pal["cats"][0], pal, 0.94), stroke=pal["line"])
    c.text(label_w / 2, head_h / 2 + 5, "对照维度", size=12, fill=pal["mid"], weight=600, anchor="middle")
    for i, col in enumerate(cols):
        color = pal["cats"][i % len(pal["cats"])]
        x = label_w + i * col_w
        c.rect(x, 0, col_w, head_h, fill=color, stroke=color)
        label = col["label"] if isinstance(col, dict) else str(col)
        lines = wrap(label, col_w - 26, 14.5)[:2]
        c.ml(x + col_w / 2, 22, lines, size=14.5, lh=20, fill="#ffffff", weight=700, anchor="middle")

    y = head_h
    for ri, row in enumerate(rows):
        cells = row["cells"]
        heights = []
        for ci, cell in enumerate(cells):
            cell = cell if isinstance(cell, dict) else {"t": str(cell)}
            tl = wrap(cell.get("t", ""), col_w - 30, 14.5)[:2]
            nl = wrap(cell.get("n", ""), col_w - 30, 11.8)[:2] if cell.get("n") else []
            heights.append(26 + len(tl) * 20 + (len(nl) * 16 + 5 if nl else 0))
        rh = max(max(heights, default=0), 62)

        zebra = pal["bg"] if ri % 2 == 0 else pal["paper"]
        c.rect(0, y, label_w, rh, fill=zebra, stroke=pal["line"])
        rl = wrap(row.get("label", ""), label_w - 22, 13)[:3]
        c.ml(label_w / 2, y + rh / 2 - (len(rl) - 1) * 9 + 4, rl, size=13, lh=18,
             fill=pal["ink"], weight=700, anchor="middle")

        for ci, cell in enumerate(cells):
            cell = cell if isinstance(cell, dict) else {"t": str(cell)}
            x = label_w + ci * col_w
            focal = bool(cell.get("core"))
            fill = tint(pal["focal"], pal, 0.92) if focal else zebra
            stroke = pal["focal"] if focal else pal["line"]
            c.open(cell.get("node") or f"g{ri}-{ci}")
            c.rect(x, y, col_w, rh, fill=fill, stroke=stroke, sw=1.5 if focal else 1)
            tl = wrap(cell.get("t", ""), col_w - 30, 14.5)[:2]
            c.ml(x + 15, y + 24, tl, size=14.5, lh=20,
                 fill=pal["focal"] if focal else pal["ink"], weight=700)
            if cell.get("n"):
                nl = wrap(cell["n"], col_w - 30, 11.8)[:2]
                c.ml(x + 15, y + 26 + len(tl) * 20, nl, size=11.8, lh=16, fill=pal["mid"])
            c.close()
        y += rh

    c.rect(0, 0, bw, y, fill="none", stroke=pal["line"], sw=1.2)
    return c.ops, bw, y


# ---------------------------------------------------------------- 版式 F：空间层级
def lay_f(cfg, detail=True):
    pal, cats, nodes = cfg["palette"], cfg["categories"], cfg["nodes"]
    band_w = 1080
    inner = 22
    gap = 16
    per_row = 3
    chip_w = (band_w - inner * 2 - gap * (per_row - 1)) / per_row
    c = Canvas()
    buckets = {cat["id"]: [] for cat in cats}
    for n in nodes:
        buckets.setdefault(n.get("cat") or cats[0]["id"], []).append(n)

    y = 0
    for i, cat in enumerate(cats):
        color = pal["cats"][i % len(pal["cats"])]
        items = buckets.get(cat["id"], [])
        rows = (len(items) + per_row - 1) // per_row
        chip_h = max([node_height(n, chip_w, detail) for n in items] + [56])
        bh = 48 + 12 + rows * (chip_h + gap) + 10

        c.rect(0, y, band_w, bh, fill=tint(color, pal, 0.955), stroke=pal["line"], rx=12)
        c.rect(0, y, band_w, 44, fill=color, rx=12)
        c.rect(0, y + 30, band_w, 14, fill=color)
        head = f"第{i + 1}层 · {cat.get('name', '')}"
        c.text(inner, y + 28, head, size=15, fill="#ffffff", weight=700)
        note = cat.get("note") or ""
        if note and measure(head, 15) + measure(note, 11.5) < band_w - inner * 2 - 24:
            c.text(band_w - inner, y + 28, note, size=11.5, fill="#ffffff", anchor="end")

        for j, n in enumerate(items):
            r, col = divmod(j, per_row)
            x = inner + col * (chip_w + gap)
            cy = y + 48 + 12 + r * (chip_h + gap)
            draw_node(c, x, cy, chip_w, n, cfg, pal, detail)

        if i < len(cats) - 1:
            c.polyline([(band_w / 2, y + bh + 2), (band_w / 2, y + bh + 20)],
                       stroke=pal["mid"], sw=1.8, arrow=True)
        y += bh + 24

    return c.ops, band_w, max(0, y - 24)


LAYOUTS = {"A": lay_a, "B": lay_b, "C": lay_c, "D": lay_d, "E": lay_e, "F": lay_f}
LAYOUT_NAMES = {
    "A": "分组卡片网格", "B": "树形层级", "C": "有向依赖图",
    "D": "时间线", "E": "对照网格", "F": "空间层级",
}


# ---------------------------------------------------------------- 页头、页脚与整体合成
def _draw_header(c: Canvas, cfg, W):
    meta, pal = cfg["meta"], cfg["palette"]
    cats = cfg["categories"]
    # 顶部色带：按分类色依次排列
    n = max(1, min(len(cats), len(pal["cats"])))
    seg = W / n
    for i in range(n):
        w_seg = (W - i * seg) if i == n - 1 else seg
        c.rect(i * seg, 0, w_seg, 7, fill=pal["cats"][i % len(pal["cats"])])

    c.text(W / 2, 62, meta["title"], size=32, fill=pal["ink"], weight=700, anchor="middle")
    y = 62
    if meta.get("subtitle"):
        y += 28
        c.text(W / 2, y, meta["subtitle"], size=13.5, fill=pal["mid"], anchor="middle")

    y += 24
    summary = meta.get("summary") or ""
    if summary:
        lines = wrap(summary, W - 2 * M - 56, 14.5)[:2]
        bh = 24 + len(lines) * 22
        c.rect(M, y, W - 2 * M, bh, fill=tint(pal["cats"][0], pal, 0.94),
               stroke=mix(pal["cats"][0], pal["paper"], 0.55), rx=9, dash="6 4")
        c.ml(W / 2, y + 14 + 11, lines, size=14.5, lh=22, fill=pal["ink"], weight=600, anchor="middle")
        y += bh
    return y + 32


def _draw_footer(c: Canvas, cfg, W, y):
    meta, pal = cfg["meta"], cfg["palette"]
    x0 = M
    c.polyline([(x0, y), (W - x0, y)], stroke=pal["line"], sw=1)
    y += 26

    # 图例：重要度
    c.text(x0, y, "重要度", size=11, fill=pal["soft"], weight=600)
    lx = x0 + 44
    for label, kind in (("核心", "core"), ("重要", "key"), ("补充", "extra")):
        if kind == "core":
            c.rect(lx, y - 9, 16, 12, fill=tint(pal["cats"][0], pal, 0.90), stroke=pal["cats"][0], sw=1.4, rx=3)
        elif kind == "key":
            c.rect(lx, y - 9, 16, 12, fill=pal["paper"], stroke=pal["line"], sw=1.1, rx=3)
        else:
            c.circle(lx + 8, y - 3, 3, fill=pal["soft"])
        c.text(lx + 22, y, label, size=11.5, fill=pal["mid"])
        lx += 66
    c.text(lx + 6, y, "★ 高级　◆ 进阶", size=11, fill=pal["soft"])

    y += 24
    basis = meta.get("basis") or ""
    if basis:
        lines = wrap("版式依据：" + basis, W - 2 * M, 11.5)[:2]
        c.ml(x0, y, lines, size=11.5, lh=17, fill=pal["mid"])
        y += len(lines) * 17 + 6

    tail = f"来源：{meta.get('source') or '未标注'}"
    if meta.get("depth"):
        tail += f" · 深度：{meta['depth']}"
    if meta.get("audience"):
        tail += f" · 适用：{meta['audience']}"
    c.text(x0, y + 10, tail, size=10.8, fill=pal["soft"])
    if cfg.get("has_inferred") or meta.get("inferred"):
        c.text(W - x0, y + 10, "⚠ 含 AI 推断内容，请与教材核对", size=10.8, fill=pal["focal"], anchor="end")
    return y + 26


def build(cfg, detail=True):
    """返回 (ops, width, height)。cfg 需已完成 normalize 与校验。"""
    lid = cfg["layout"]
    body_ops, bw, bh = LAYOUTS[lid](cfg, detail)
    W = int(max(MIN_W, bw + 2 * M))
    dx = (W - bw) / 2
    c = Canvas()
    header_h = _draw_header(c, cfg, W)
    c.replay(body_ops, dx, header_h)
    fy = header_h + bh + 26
    bottom = _draw_footer(c, cfg, W, fy)
    return c.ops, W, int(bottom + 12)