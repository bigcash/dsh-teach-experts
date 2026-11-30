#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把教学设计 HTML 转成 docx Skill 可用的 Markdown。

只做结构转换，不生成 Word。HTML 是唯一内容源；转换后由本地 docx Skill
按 create 流程生成 DOCX。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup, NavigableString, Tag
except ImportError as exc:  # pragma: no cover
    print("缺少依赖 beautifulsoup4，请先安装：python -m pip install beautifulsoup4", file=sys.stderr)
    raise exc


SKIP_TAGS = {"script", "style", "head", "title", "meta", "link"}
INLINE_TAGS = {"strong", "b", "em", "i", "span", "a", "code", "sup", "sub", "br"}
# docx create 约定：总题目写 YAML title，章节从 H1 开始。
# HTML 的 h1 是文档题目，h2/h3/h4 依次降一级。
DEMOTE_HEADINGS = True


def clean(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def inline_text(node) -> str:
    if isinstance(node, NavigableString):
        return clean(str(node))
    if not isinstance(node, Tag):
        return ""
    name = node.name.lower()
    if name in SKIP_TAGS:
        return ""
    if name == "br":
        return "  " + chr(10)
    if name in {"strong", "b"}:
        inner = inline_text_children(node)
        return f"**{inner}**" if inner else ""
    if name in {"em", "i"}:
        inner = inline_text_children(node)
        return f"*{inner}*" if inner else ""
    if name == "code":
        inner = inline_text_children(node)
        return f"`{inner}`" if inner else ""
    if name == "a":
        inner = inline_text_children(node)
        href = node.get("href", "").strip()
        if href and not href.startswith("#"):
            return f"[{inner}]({href})" if inner else href
        return inner
    if name == "span" and "status" in (node.get("class") or []):
        inner = inline_text_children(node)
        if not inner:
            return ""
        # 输出为行文状态，不用方括号包住状态词，避免被读成占位符。
        if inner == "待确认":
            inner = "待核对"
        return f"依据状态：{inner}。"
    return inline_text_children(node)


def inline_text_children(node) -> str:
    parts = [inline_text(child) for child in node.children]
    return clean("".join(parts).replace("** **", " "))


def text_of(node) -> str:
    return clean(inline_text(node))


def render_children(node, out: list[str]) -> None:
    for child in node.children:
        render_node(child, out)


def render_node(node, out: list[str]) -> None:
    if isinstance(node, NavigableString):
        text = clean(str(node))
        if text:
            out.append(text)
        return
    if not isinstance(node, Tag):
        return
    name = node.name.lower()
    if name in SKIP_TAGS:
        return

    classes = set(node.get("class") or [])

    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = int(name[1])
        if DEMOTE_HEADINGS:
            # h1 是文档题目（已写入 YAML）；h2→H1；h3 及以下统一压到 H2，
            # 避免 H1→H3 跳级，符合 docx create 的标题层级约定。
            level = 1 if level <= 2 else 2
        text = text_of(node)
        if text:
            out.append("#" * level + " " + text)
            out.append("")
        return

    if "stage" in classes:
        render_stage(node, out)
        return
    if "objective" in classes:
        render_objective(node, out)
        return
    if "source" in classes:
        render_source(node, out)
        return
    if "field" in classes:
        render_field(node, out)
        return
    if "board" in classes:
        render_board(node, out)
        return
    if "homework-item" in classes or "pending-item" in classes:
        render_item(node, out)
        return
    if "decision" in classes:
        for p in node.find_all("p", recursive=False):
            text = text_of(p)
            if text:
                out.append(text)
                out.append("")
        return

    if name == "p":
        text = text_of(node)
        if text:
            out.append(text)
            out.append("")
        return

    if name in {"ul", "ol"}:
        render_list(node, out)
        return

    if name == "table":
        render_table(node, out)
        return

    if name == "header" and "doc-head" in classes:
        render_header(node, out)
        return

    if name == "footer":
        text = text_of(node)
        if text:
            out.append(text)
            out.append("")
        return

    render_children(node, out)


def render_header(node, out: list[str]) -> None:
    # h1 已作为 YAML title 提取，这里不重复输出。
    subtitle = node.find("p", class_="subtitle")
    if subtitle:
        text = text_of(subtitle)
        if text:
            out.append(text)
            out.append("")
    meta = node.find("div", class_="meta-grid")
    if meta:
        for item in meta.find_all("div", recursive=False):
            span = item.find("span")
            strong = item.find("strong")
            if span and strong:
                out.append(f"- **{text_of(span)}**：{text_of(strong)}")
        out.append("")


def render_source(node, out: list[str]) -> None:
    h4 = node.find(["h4", "h3"])
    if h4:
        out.append("## " + text_of(h4))
        out.append("")
    for p in node.find_all("p", recursive=False):
        text = text_of(p)
        if text:
            out.append(text)
            out.append("")
    out.append("")


def render_objective(node, out: list[str]) -> None:
    h3 = node.find(["h3", "h4"])
    if h3:
        out.append("## " + text_of(h3))
        out.append("")
    for p in node.find_all("p", recursive=False):
        text = text_of(p)
        if text:
            out.append(text)
            out.append("")
    out.append("")


def render_field(node, out: list[str]) -> None:
    label = node.find(class_="label")
    value = node.find(class_="value")
    if not label:
        return
    label_text = text_of(label)
    value_text = text_of(value) if value else ""
    if value_text:
        out.append(f"**{label_text}**：{value_text}")
        out.append("")


def render_stage(node, out: list[str]) -> None:
    h3 = node.find(["h3", "h4"])
    if h3:
        out.append("## " + text_of(h3))
        out.append("")
    for field in node.find_all("div", class_="field"):
        render_field(field, out)
    out.append("")


def render_board(node, out: list[str]) -> None:
    title = node.find(class_="board-title")
    if title:
        out.append("**板书题目：**" + text_of(title))
        out.append("")
    main = node.find(class_="board-main")
    if main:
        for item in main.find_all("div", recursive=False):
            text = text_of(item)
            if text:
                out.append("- " + text)
        out.append("")


def render_item(node, out: list[str]) -> None:
    paragraphs = node.find_all("p", recursive=False)
    for index, p in enumerate(paragraphs):
        text = text_of(p)
        if not text:
            continue
        if index == 0:
            out.append(text)
        else:
            out.append(text)
        out.append("")
    out.append("")


def render_list(node, out: list[str]) -> None:
    ordered = node.name.lower() == "ol"
    for index, li in enumerate(node.find_all("li", recursive=False), start=1):
        text = text_of(li)
        if not text:
            continue
        prefix = f"{index}. " if ordered else "- "
        out.append(prefix + text)
    out.append("")


def render_table(node, out: list[str]) -> None:
    rows = node.find_all("tr")
    if not rows:
        return
    matrix: list[list[str]] = []
    for row in rows:
        cells = row.find_all(["th", "td"])
        if not cells:
            continue
        values = []
        for cell in cells:
            text = text_of(cell).replace("|", "\\|")
            values.append(text.replace("\n", " / "))
        matrix.append(values)
    if not matrix:
        return
    width = max(len(row) for row in matrix)
    if width > 4:
        print(f"警告：表格有 {width} 列，超过 4 列；建议在 HTML 中改为卡片/分条。", file=sys.stderr)
    matrix = [row + [""] * (width - len(row)) for row in matrix]
    header = matrix[0]
    out.append("| " + " | ".join(header) + " |")
    out.append("| " + " | ".join(["---"] * width) + " |")
    for row in matrix[1:]:
        out.append("| " + " | ".join(row) + " |")
    out.append("")


def yaml_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def convert(html_path: Path) -> str:
    raw = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.body
    if body is None:
        raise ValueError("HTML 中没有 <body>，无法转换。")

    h1 = soup.find("h1")
    title = text_of(h1) if h1 else html_path.stem
    if title and "教学设计" not in title:
        title = title + "教学设计"

    out: list[str] = ["---", f"title: {yaml_quote(title)}", "---", ""]
    render_children(body, out)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="教学设计 HTML → Markdown")
    parser.add_argument("html", help="输入 HTML 文件")
    parser.add_argument("markdown", help="输出 Markdown 文件")
    args = parser.parse_args()

    html_path = Path(args.html).expanduser().resolve()
    md_path = Path(args.markdown).expanduser().resolve()
    if not html_path.exists():
        print(f"找不到 HTML：{html_path}", file=sys.stderr)
        return 2
    if html_path.suffix.lower() not in {".html", ".htm"}:
        print("输入文件不是 .html/.htm。", file=sys.stderr)
        return 2

    md = convert(html_path)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")

    headings = sum(1 for line in md.splitlines() if line.startswith("#"))
    tables = sum(1 for line in md.splitlines() if line.startswith("| ---"))
    stages = sum(1 for line in md.splitlines() if line.startswith("## 环节"))
    print(f"已生成：{md_path}")
    print(f"标题 {headings} 个，表格 {tables} 个，环节 {stages} 个，约 {len(md)} 字符。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
