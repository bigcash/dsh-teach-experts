#!/usr/bin/env python
"""教学知识图谱生成器（单一入口）。

用法：
    python kg.py check <图谱.json>              只做校验，打印错误与提示
    python kg.py build <图谱.json> [-o 目录]     校验并生成 HTML / SVG / PNG
                      [--no-png] [--scale 2] [--md]

图谱数据结构见 references/graph-schema.md。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kg_layout  # noqa: E402
import kg_render  # noqa: E402

LAYOUTS = kg_layout.LAYOUTS
PALETTES = kg_layout.PALETTES
LAYOUT_NAMES = kg_layout.LAYOUT_NAMES
RELS = ("前置", "归纳", "细化", "对比", "应用", "工具")
IMPS = ("core", "key", "extra")
IMP_CN = {"core": "核心", "key": "重要", "extra": "补充"}
DIFFS = ("基础", "进阶", "高级")

# 各版式在三种深度下的篇幅区间（E 统计单元格数，其余统计节点数）
RANGES = {
    "A": {"skim": (12, 20), "guided": (25, 40), "deep": (45, 70)},
    "B": {"skim": (12, 20), "guided": (25, 40), "deep": (45, 70)},
    "C": {"skim": (12, 20), "guided": (25, 40), "deep": (45, 70)},
    "D": {"skim": (12, 20), "guided": (25, 40), "deep": (45, 70)},
    "F": {"skim": (12, 20), "guided": (25, 40), "deep": (45, 70)},
    "E": {"skim": (12, 20), "guided": (21, 40), "deep": (41, 60)},
}


# ------------------------------------------------------------------ 读取与归一化
def load(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8-sig")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise SystemExit(f"JSON 解析失败：{path}\n  {e.msg}（第 {e.lineno} 行第 {e.colno} 列）")
    if not isinstance(data, dict):
        raise SystemExit("图谱文件顶层必须是 JSON 对象")
    return data


def _resolve_layout(cfg: dict) -> str:
    meta = cfg["meta"]
    lid = str(meta.get("layout") or "auto").upper()
    if lid in LAYOUTS:
        return lid
    nodes = cfg["nodes"]
    if cfg.get("grid"):
        return "E"
    if cfg.get("phases"):
        return "D"
    if cfg["edges"] and len(cfg["edges"]) >= 0.6 * max(1, len(nodes)):
        return "C"
    if any(n.get("parent") for n in nodes):
        return "B"
    cats = cfg["categories"]
    if len(cats) >= 3 and nodes and all(
        sum(1 for n in nodes if n.get("cat") == c["id"]) >= 3 for c in cats
    ):
        return "A"
    if len(cats) >= 2:
        return "F"
    return "A"


def normalize(cfg: dict) -> dict:
    meta = cfg.setdefault("meta", {})
    meta["title"] = (meta.get("title") or "知识图谱").strip()
    meta.setdefault("subtitle", "")
    meta.setdefault("summary", "")
    meta.setdefault("basis", "")
    meta.setdefault("source", "")
    meta.setdefault("audience", "")
    meta.setdefault("depth", "skim")

    pal_name = str(meta.get("palette") or "academic").lower()
    cfg["palette_name"] = pal_name
    cfg["palette"] = PALETTES.get(pal_name, PALETTES["academic"])

    cats = cfg.get("categories") or []
    for i, c in enumerate(cats):
        if not isinstance(c, dict):
            c = {"name": str(c)}
            cats[i] = c
        c.setdefault("id", f"c{i + 1}")
        c.setdefault("name", f"分类{i + 1}")
        c.setdefault("note", "")
    cfg["categories"] = cats

    nodes = cfg.get("nodes") or []
    known_ids = set()
    for i, n in enumerate(nodes):
        if not isinstance(n, dict):
            raise SystemExit(f"nodes[{i}] 必须是对象")
        if not n.get("id"):
            n["id"] = f"n{i + 1}"
        while n["id"] in known_ids:
            n["id"] = n["id"] + "_"
        known_ids.add(n["id"])
        n["name"] = str(n.get("name") or "").strip()
        n.setdefault("importance", "key")
        n.setdefault("type", "")
        n.setdefault("difficulty", "")
        n.setdefault("explain", "")
        n.setdefault("source", "")
        n.setdefault("parent", None)
        n.setdefault("cat", None)
        n.setdefault("focal", False)
        n.setdefault("inferred", False)
        if not n["cat"] and cats:
            n["cat"] = cats[0]["id"]
    cfg["nodes"] = nodes
    by_id = {n["id"]: n for n in nodes}

    cat_ids = {c["id"] for c in cats}
    for n in nodes:
        if n.get("cat") and n["cat"] not in cat_ids:
            n["cat"] = cats[0]["id"] if cats else None
        if n.get("parent") and n["parent"] not in by_id:
            n["parent"] = None

    edges = cfg.get("edges") or []
    for e in edges:
        e.setdefault("rel", "前置")
        e.setdefault("confidence", "中")
        e.setdefault("why", "")
    cfg["edges"] = edges

    phases = cfg.get("phases") or []
    for i, ph in enumerate(phases):
        ph.setdefault("name", f"阶段{i + 1}")
        ph.setdefault("range", "")
        ph.setdefault("nodes", [])
    cfg["phases"] = phases

    grid = cfg.get("grid")
    if isinstance(grid, dict):
        grid.setdefault("columns", [])
        grid.setdefault("rows", [])
        for col in grid["columns"]:
            if not isinstance(col, dict):
                grid["columns"][grid["columns"].index(col)] = {"label": str(col)}
        # 统一列为对象
        grid["columns"] = [
            c if isinstance(c, dict) else {"label": str(c)} for c in grid["columns"]
        ]
        for r in grid["rows"]:
            r.setdefault("label", "")
            r.setdefault("cells", [])
    cfg["grid"] = grid

    cfg["layout"] = _resolve_layout(cfg)
    cfg["has_inferred"] = bool(meta.get("inferred")) or any(
        n.get("inferred") for n in nodes
    )
    return cfg


# ------------------------------------------------------------------ 校验
class Report:
    def __init__(self):
        self.errors = []
        self.warns = []

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warns.append(msg)

    @property
    def ok(self):
        return not self.errors

    def render(self) -> str:
        out = []
        for m in self.errors:
            out.append(f"  ✗ {m}")
        for m in self.warns:
            out.append(f"  ! {m}")
        if self.ok:
            tail = f"通过" + (f"（{len(self.warns)} 项提示）" if self.warns else "")
        else:
            tail = f"未通过：{len(self.errors)} 个错误"
            if self.warns:
                tail += f" / {len(self.warns)} 项提示"
        out.append(f"结果：{tail}")
        return "\n".join(out)


def _count_nodes(cfg, lid) -> int:
    if lid == "E":
        grid = cfg.get("grid") or {}
        return sum(len(r.get("cells") or []) for r in grid.get("rows") or [])
    if lid == "D":
        ids = {i for ph in cfg["phases"] for i in ph.get("nodes", [])}
        return len(ids)
    return len(cfg["nodes"])


def validate(cfg: dict) -> Report:
    r = Report()
    lid = cfg["layout"]
    meta = cfg["meta"]
    nodes = cfg["nodes"]
    by_id = {n["id"]: n for n in nodes}
    cats = cfg["categories"]

    if not meta["title"]:
        r.err("[meta] 缺少 title（图谱标题）")
    if cfg["palette_name"] not in PALETTES:
        r.err(f"[meta] palette 取值须为 {'/'.join(PALETTES)}，当前为 {cfg['palette_name']}")
    if meta.get("depth") not in ("skim", "guided", "deep"):
        r.err("[meta] depth 取值须为 skim / guided / deep")
    if len(meta.get("summary") or "") > 60:
        r.warn(f"[meta] summary 超过 60 字（{len(meta['summary'])} 字），渲染时会被截断")
    if len(meta.get("basis") or "") > 60:
        r.warn(f"[meta] basis 超过 60 字（{len(meta['basis'])} 字），建议压缩为一句选型依据")
    if not meta.get("source"):
        r.warn("[meta] 未填写 source（教材 / 文件出处），溯源信息缺失")

    # ---- 各版式的前置数据
    if lid == "E":
        grid = cfg.get("grid")
        if not grid:
            r.err("[版式 E] 缺少 grid 数据块（对照网格只读取 grid，不读取 nodes/edges）")
        else:
            cols, rows = grid["columns"], grid["rows"]
            if not (2 <= len(cols) <= 4):
                r.err(f"[grid] 列数须为 2-4，当前 {len(cols)}")
            if len(rows) < 3:
                r.err(f"[grid] 行数至少 3，当前 {len(rows)}")
            mode = str(meta.get("mode") or "matrix").lower()
            need = {"duo": 2, "triple": 3}.get(mode)
            if mode not in ("matrix", "duo", "triple"):
                r.err("[meta] mode 取值须为 matrix / duo / triple")
            elif need and len(cols) != need:
                r.err(f"[grid] mode={mode} 要求 {need} 列，当前 {len(cols)} 列")
            for i, row in enumerate(rows):
                cells = row.get("cells") or []
                if len(cells) != len(cols):
                    r.err(f"[grid] 第 {i + 1} 行有 {len(cells)} 个单元格，与列数 {len(cols)} 不一致")
                for j, cell in enumerate(cells):
                    if isinstance(cell, dict) and not str(cell.get("t") or "").strip():
                        r.err(f"[grid] 第 {i + 1} 行第 {j + 1} 列缺少 t（单元格标题）")
    elif lid == "D":
        if not cfg["phases"]:
            r.err("[版式 D] 缺少 phases（时间线按阶段组织内容）")
        assigned = []
        for ph in cfg["phases"]:
            if not ph.get("nodes"):
                r.warn(f"[phases] 阶段「{ph['name']}」没有挂载任何节点")
            for nid in ph.get("nodes", []):
                if nid not in by_id:
                    r.err(f"[phases] 阶段「{ph['name']}」引用了不存在的节点 {nid}")
                elif nid in assigned:
                    r.warn(f"[phases] 节点 {nid} 被重复挂到多个阶段")
                else:
                    assigned.append(nid)
        for n in nodes:
            if n["id"] not in assigned:
                r.warn(f"[phases] 节点「{n['name']}」未挂到任何阶段，不会出现在图中")
    else:
        if lid in ("A", "F") and len(cats) < 2:
            r.err(f"[版式 {lid}] 至少需要 2 个分类（categories），用于分栏 / 分层")
        if lid == "A" and len(cats) > 8:
            r.warn(f"[版式 A] 分类数 {len(cats)} 超过 8，建议合并同类或拆图")
        if lid == "C" and len(cfg["edges"]) < 3:
            r.err("[版式 C] 有向依赖图至少需要 3 条依赖关系（edges），否则改用 B 或 A")
        if lid == "B" and not any(n.get("parent") for n in nodes):
            r.err("[版式 B] 所有节点都没有 parent，无法构成层级，请标注父节点或改用 A")
        if not nodes:
            r.err("[nodes] 至少需要 1 个节点")

    # ---- 节点字段
    for n in nodes:
        label = f"节点「{n['name'] or n['id']}」"
        if not n["name"]:
            r.err(f"[nodes] {n['id']} 缺少 name")
            continue
        ln = len(n["name"])
        if ln > 20:
            r.err(f"[nodes] {label} 名称 {ln} 字，超过 20 字上限")
        elif ln > 12:
            r.warn(f"[nodes] {label} 名称 {ln} 字，建议压缩到 12 字内")
        if n["importance"] not in IMPS:
            r.err(f"[nodes] {label} importance 须为 core / key / extra")
        if n.get("difficulty") and n["difficulty"] not in DIFFS:
            r.err(f"[nodes] {label} difficulty 须为 基础 / 进阶 / 高级")
        exp = n.get("explain") or ""
        if n["importance"] == "extra" and exp:
            r.warn(f"[nodes] {label} 为补充档，图内不显示说明，已忽略")
        if n["importance"] != "extra":
            cap = 30 if n["importance"] == "core" else 18
            if not exp:
                (r.err if n["importance"] == "core" else r.warn)(
                    f"[nodes] {label} 为{IMP_CN[n['importance']]}档但缺少 explain（上限 {cap} 字）"
                )
            elif len(exp) > cap:
                r.err(f"[nodes] {label} 说明 {len(exp)} 字，超过{IMP_CN[n['importance']]}档上限 {cap} 字")

    core = [n for n in nodes if n["importance"] == "core"]
    if nodes and len(core) > max(1, len(nodes) * 0.25):
        r.warn(f"[nodes] 核心节点 {len(core)} 个，占比超过 25%，重要度区分会被稀释")
    focal = [n for n in nodes if n.get("focal")]
    if len(focal) > 2:
        r.warn(f"[nodes] focal 标记 {len(focal)} 个，强调色全图最多用于 2 个元素")

    # ---- 层级
    if any(n.get("parent") for n in nodes):
        depth = {}

        def d_of(nid, seen=None):
            seen = seen or set()
            if nid in seen:
                return 99
            seen.add(nid)
            p = by_id[nid].get("parent")
            return 1 if not p else 1 + d_of(p, seen)

        for n in nodes:
            depth[n["id"]] = d_of(n["id"])
        if max(depth.values(), default=0) > 4:
            r.warn(f"[nodes] 层级深度 {max(depth.values())} 层，超过 4 层，建议合并中间层")
        leaves = [nid for nid in by_id if not any(x.get("parent") == nid for x in nodes)]
        if len(leaves) > 20:
            r.warn(f"[nodes] 叶节点 {len(leaves)} 个，超过 20 个，建议拆图")

    # ---- 关系
    for e in cfg["edges"]:
        if e["from"] not in by_id:
            r.err(f"[edges] 起点 {e['from']} 不存在")
        if e["to"] not in by_id:
            r.err(f"[edges] 终点 {e['to']} 不存在")
        if e["from"] == e["to"]:
            r.err("[edges] 存在自环关系")
        if e["rel"] not in RELS:
            r.err(f"[edges] 关系类型「{e['rel']}」不在 {'/'.join(RELS)} 之内")
        if e["confidence"] not in ("高", "中", "低"):
            r.warn(f"[edges] 置信度「{e['confidence']}」须为 高 / 中 / 低")
        if len(e.get("why") or "") > 30:
            r.warn("[edges] why 超过 30 字，建议压缩")

    if lid == "C" and cfg["edges"]:
        adj = {nid: [] for nid in by_id}
        for e in cfg["edges"]:
            if e["from"] in adj and e["to"] in by_id:
                adj[e["from"]].append(e["to"])
        color = {}

        def cyc(u):
            color[u] = 1
            for v in adj[u]:
                if color.get(v) == 1:
                    return True
                if color.get(v, 0) == 0 and cyc(v):
                    return True
            color[u] = 2
            return False

        if any(cyc(nid) for nid in adj if color.get(nid, 0) == 0):
            r.err("[edges] 依赖关系存在环，前置关系必须无环")

    # ---- 分类归属
    for c in cats:
        cnt = sum(1 for n in nodes if n.get("cat") == c["id"])
        if cnt == 0:
            r.warn(f"[categories] 分类「{c['name']}」下没有节点")
        elif cnt < 3 and lid in ("A", "F"):
            r.warn(f"[categories] 分类「{c['name']}」只有 {cnt} 个节点，建议合并或补足到 3 个")

    # ---- 篇幅
    cnt = _count_nodes(cfg, lid)
    lo, hi = RANGES[lid][meta["depth"]]
    if cnt == 0:
        r.err("[篇幅] 图中没有任何节点")
    elif cnt < lo or cnt > hi:
        r.warn(f"[篇幅] 当前 {cnt} 个{'单元格' if lid == 'E' else '节点'}，"
               f"{meta['depth']} 档区间为 {lo}-{hi}，可调整深度档或增删内容")
    return r


# ------------------------------------------------------------------ 导出
def _slug(title: str) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "", title).strip().replace(" ", "")
    return (s or "知识图谱")[:40]


def _browser() -> str | None:
    cands = [
        os.environ.get("KG_BROWSER"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]
    for c in cands:
        if c and Path(c).exists():
            return c
    for name in ("chrome", "msedge", "chromium"):
        p = shutil.which(name)
        if p:
            return p
    return None


def export_png(svg_path: Path, png_path: Path, width: int, height: int, scale: int = 2):
    exe = _browser()
    if not exe:
        return False, "未找到 Chrome / Edge / Chromium，PNG 未导出"
    profile = tempfile.mkdtemp(prefix="kgprofile")
    shotdir = tempfile.mkdtemp(prefix="kgshot")
    shot = Path(shotdir) / "shot.png"
    cmd = [
        exe,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--disable-extensions",
        f"--user-data-dir={profile}",
        f"--force-device-scale-factor={scale}",
        f"--window-size={width},{height}",
        f"--screenshot={shot}",
        svg_path.resolve().as_uri(),
    ]
    try:
        subprocess.run(cmd, capture_output=True, timeout=180)
    except Exception as e:                                    # noqa: BLE001
        return False, f"PNG 导出异常：{e}"
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not shot.exists() or shot.stat().st_size < 2048:
        return False, "PNG 导出失败（浏览器未产出截图），可改用浏览器打开 SVG 后手动截图"
    shutil.move(str(shot), str(png_path))
    shutil.rmtree(shotdir, ignore_errors=True)
    try:
        from PIL import Image
        with Image.open(png_path) as im:
            if im.width < width * scale * 0.9 or im.height < height * scale * 0.9:
                return False, f"PNG 尺寸异常：{im.width}×{im.height}，期望约 {width * scale}×{height * scale}"
    except Exception:                                         # noqa: BLE001
        pass
    return True, ""


def to_markdown(cfg, lid) -> str:
    meta = cfg["meta"]
    lines = [f"# {meta['title']} 知识图谱", ""]
    lines.append(f"> 版式：{LAYOUT_NAMES[lid]} · 深度：{meta.get('depth')} · "
                 f"配色：{cfg['palette']['label']} · 来源：{meta.get('source') or '未标注'}")
    if meta.get("summary"):
        lines += ["", f"**一句话结构**：{meta['summary']}"]
    if meta.get("basis"):
        lines += ["", f"**选型依据**：{meta['basis']}"]

    if lid == "E":
        grid = cfg["grid"]
        heads = [c["label"] for c in grid["columns"]]
        lines += ["", "## 对照网格", "", "| " + " | ".join(["维度"] + heads) + " |",
                  "|" + "---|" * (len(heads) + 1)]
        for row in grid["rows"]:
            cells = []
            for cell in row["cells"]:
                if isinstance(cell, dict):
                    cells.append(cell.get("t", "") + (f"（{cell['n']}）" if cell.get("n") else ""))
                else:
                    cells.append(str(cell))
            lines.append("| " + " | ".join([row.get("label", "")] + cells) + " |")
    else:
        by_id = {n["id"]: n for n in cfg["nodes"]}
        roots = [n for n in cfg["nodes"] if not n.get("parent")]
        if lid == "D":
            lines += ["", "## 时间线"]
            for ph in cfg["phases"]:
                lines.append(f"")
                lines.append(f"### {ph['name']}" + (f"（{ph['range']}）" if ph.get("range") else ""))
                for nid in ph.get("nodes", []):
                    n = by_id.get(nid)
                    if n:
                        lines.append(f"- **{n['name']}**{'：' + n['explain'] if n.get('explain') else ''}"
                                     + (f"（{n['source']}）" if n.get("source") else ""))
        else:
            lines += ["", "## 知识结构"]

            def walk(n, depth=1):
                lines.append("  " * (depth - 1) + f"- **{n['name']}**  "
                             f"`{IMP_CN.get(n['importance'], '')}`"
                             + (f" `{n['type']}`" if n.get("type") else "")
                             + (f" `{n['difficulty']}`" if n.get("difficulty") else ""))
                if n.get("explain"):
                    lines.append("  " * depth + f"- {n['explain']}")
                if n.get("source"):
                    lines.append("  " * depth + f"- 来源：{n['source']}")
                for k in cfg["nodes"]:
                    if k.get("parent") == n["id"]:
                        walk(k, depth + 1)

            for n in roots:
                walk(n)

        if cfg["edges"]:
            lines += ["", "## 概念依赖", "", "| 起点 | 关系 | 终点 | 置信度 | 理由 |", "|---|---|---|---|---|"]
            for e in cfg["edges"]:
                lines.append(f"| {by_id[e['from']]['name']} | {e['rel']} | "
                             f"{by_id[e['to']]['name']} | {e['confidence']} | {e.get('why', '')} |")

    missing = [n["name"] for n in cfg["nodes"] if n.get("inferred")]
    if missing:
        lines += ["", "> ⚠ 以下内容为 AI 推断，未在材料中直接找到依据：" + "、".join(missing)]
    return "\n".join(lines) + "\n"


def _nodes_meta(cfg) -> dict:
    out = {}
    for n in cfg["nodes"]:
        out[n["id"]] = {
            "name": n["name"],
            "type": n.get("type") or "",
            "importance": IMP_CN.get(n["importance"], ""),
            "difficulty": n.get("difficulty") or "",
            "explain": n.get("explain") or "",
            "source": n.get("source") or "",
        }
    grid = cfg.get("grid") or {}
    for ri, row in enumerate(grid.get("rows") or []):
        for ci, cell in enumerate(row.get("cells") or []):
            if isinstance(cell, dict):
                out[cell.get("node") or f"g{ri}-{ci}"] = {
                    "name": cell.get("t", ""),
                    "type": "",
                    "importance": "核心" if cell.get("core") else "",
                    "difficulty": "",
                    "explain": cell.get("n", ""),
                    "source": row.get("label", ""),
                }
    return out


# ------------------------------------------------------------------ 命令
def cmd_check(path: Path) -> int:
    cfg = normalize(load(path))
    print(f"校验：{path.name}")
    print(f"版式：{LAYOUT_NAMES[cfg['layout']]}（{cfg['layout']}） · "
          f"内容量：{_count_nodes(cfg, cfg['layout'])}")
    rep = validate(cfg)
    print(rep.render())
    return 0 if rep.ok else 1


def cmd_build(path: Path, outdir: Path, png=True, scale=2, md=False, force=False) -> int:
    cfg = normalize(load(path))
    rep = validate(cfg)
    print(f"校验：{path.name}")
    print(rep.render())
    if not rep.ok and not force:
        print("\n未生成文件。按上面的错误项修改图谱数据后重跑。")
        return 1

    outdir.mkdir(parents=True, exist_ok=True)
    slug = _slug(cfg["meta"]["title"])
    ops_full, w, h = kg_layout.build(cfg, detail=True)
    ops_lite, w2, h2 = kg_layout.build(cfg, detail=False)
    pal = cfg["palette"]
    svg_full = kg_render.to_svg(ops_full, w, h, pal, cfg["meta"]["title"], "kg-full")
    svg_lite = kg_render.to_svg(ops_lite, w2, h2, pal, cfg["meta"]["title"], "kg-lite")
    html_doc = kg_render.to_html(cfg, svg_full, svg_lite, w, h, cfg["meta"]["title"], _nodes_meta(cfg))

    svg_path = outdir / f"{slug}-知识图谱.svg"
    html_path = outdir / f"{slug}-知识图谱.html"
    svg_path.write_text(svg_full, encoding="utf-8")
    html_path.write_text(html_doc, encoding="utf-8")
    print(f"\n已生成：{html_path}")
    print(f"        {svg_path}（{w}×{h}）")

    if md:
        md_path = outdir / f"{slug}-知识图谱.md"
        md_path.write_text(to_markdown(cfg, cfg["layout"]), encoding="utf-8")
        print(f"        {md_path}")

    if png:
        png_path = outdir / f"{slug}-知识图谱.png"
        ok, msg = export_png(svg_path, png_path, w, h, scale)
        if ok:
            print(f"        {png_path}（{w * scale}×{h * scale}）")
        else:
            print(f"! PNG 未生成：{msg}")
            print("  可打开 SVG 用浏览器截图，或用 --no-png 跳过。")

    print(f"\n版式：{LAYOUT_NAMES[cfg['layout']]} · 配色：{pal['label']} · 节点：{_count_nodes(cfg, cfg['layout'])}")
    if cfg["has_inferred"]:
        print("提示：图中已标注含 AI 推断内容，交付时请提示教师与教材核对。")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="教学知识图谱：校验并生成 HTML / SVG / PNG")
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="只做校验")
    c.add_argument("data", type=Path)

    b = sub.add_parser("build", help="校验并生成")
    b.add_argument("data", type=Path)
    b.add_argument("-o", "--outdir", type=Path, default=Path("output"))
    b.add_argument("--no-png", action="store_true", help="不导出 PNG")
    b.add_argument("--scale", type=int, default=2, help="PNG 缩放倍数，默认 2")
    b.add_argument("--md", action="store_true", help="同时导出 Markdown 源稿")
    b.add_argument("--force", action="store_true", help="有错误也生成")

    args = ap.parse_args(argv)
    if not args.data.exists():
        raise SystemExit(f"文件不存在：{args.data}")
    if args.cmd == "check":
        return cmd_check(args.data)
    return cmd_build(args.data, args.outdir, not args.no_png, args.scale, args.md, args.force)


if __name__ == "__main__":
    sys.exit(main())