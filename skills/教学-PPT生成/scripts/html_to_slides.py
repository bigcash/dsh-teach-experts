#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""从 HTML 提取演示内容大纲，供「教学-PPT生成」规划页面。

只做内容提取，不生成 PPTX，也不决定最终版式。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup, NavigableString, Tag
except ImportError as exc:  # pragma: no cover
    print("缺少依赖 beautifulsoup4，请先安装：python -m pip install beautifulsoup4", file=sys.stderr)
    raise exc


SKIP_TAGS = {
    "script", "style", "head", "title", "meta", "link", "noscript",
    "iframe", "form", "button", "input", "select", "textarea",
    "canvas", "video", "audio", "nav", "aside", "footer",
}
GENERIC_TITLES = {"document", "untitled", "index", "home", "首页", "文档", "无标题"}
HEADINGS = {"h1", "h2", "h3", "h4"}
BLOCKS = {"p", "ul", "ol", "table", "img", "blockquote", "pre", "figure"}


def read_html(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "gbk", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def clean(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def plain_text(node) -> str:
    return clean(node.get_text(" ", strip=True))


def normalize_title(text: str) -> str:
    return re.sub(r"[\s\-—_·:：,，.。!！?？\"'“”‘’《》<>()（）\[\]【】]+", "", text).lower()


def is_generic_title(text: str) -> bool:
    return not text or normalize_title(text) in GENERIC_TITLES


def choose_root(soup: BeautifulSoup, selector: str | None, warnings: list[str]) -> Tag:
    if selector:
        try:
            found = soup.select_one(selector)
        except Exception as exc:
            warnings.append(f"选择器无效：{selector}（{exc}），改用自动回退。")
            found = None
        if found:
            return found
        warnings.append(f"选择器未匹配：{selector}，改用自动回退。")
    for candidate in ("main", "article", '[role="main"]', ".content", ".article"):
        found = soup.select_one(candidate)
        if found and len(plain_text(found)) >= 40:
            return found
    body = soup.body
    if body is None:
        raise ValueError("HTML 中没有 <body>，无法提取。")
    return body


def choose_title(soup: BeautifulSoup, root: Tag, override: str | None, stem: str) -> tuple[str, Tag | None]:
    h1 = root.find("h1")
    if override:
        title = override.strip()
    else:
        title_tag = soup.find("title")
        title = plain_text(title_tag) if title_tag else ""
        if is_generic_title(title):
            title = plain_text(h1) if h1 else ""
        if not title:
            title = stem
    title_node = None
    if h1:
        nt = normalize_title(title)
        nh = normalize_title(plain_text(h1))
        if nh and (nh == nt or nh in nt or nt in nh):
            title_node = h1
    return clean(title), title_node


def list_items(node) -> list[str]:
    items: list[str] = []

    def walk(list_node) -> None:
        for li in list_node.find_all("li", recursive=False):
            clone = BeautifulSoup(str(li), "html.parser").find("li")
            if clone is not None:
                for nested in clone.find_all(["ul", "ol"]):
                    nested.decompose()
                text = plain_text(clone)
            else:
                text = plain_text(li)
            if text:
                items.append(text)
            for nested in li.find_all(["ul", "ol"], recursive=False):
                walk(nested)

    walk(node)
    return items


def table_rows(node) -> list[list[str]]:
    rows = []
    for tr in node.find_all("tr"):
        cells = [clean(c.get_text(" ", strip=True)) for c in tr.find_all(["th", "td"])]
        if cells:
            rows.append(cells)
    return rows


def walk_blocks(node, sections: list[dict], current: dict | None, title_node: Tag | None, warnings: list[str]):
    for child in node.children:
        if not isinstance(child, Tag):
            continue
        name = child.name.lower()
        if name in SKIP_TAGS:
            continue
        if name in HEADINGS:
            if title_node is not None and child is title_node:
                continue
            heading = plain_text(child)
            if not heading:
                continue
            current = {"heading": heading, "level": int(name[1]), "blocks": []}
            sections.append(current)
            continue

        if name in BLOCKS:
            if current is None:
                current = {"heading": "开场", "level": 1, "blocks": []}
                sections.append(current)
            block = None
            if name == "p":
                text = plain_text(child)
                if text:
                    block = {"type": "paragraph", "text": text}
            elif name in {"ul", "ol"}:
                items = list_items(child)
                if items:
                    block = {"type": "list", "ordered": name == "ol", "items": items}
            elif name == "table":
                rows = table_rows(child)
                if rows:
                    width = max(len(r) for r in rows)
                    if width > 6:
                        warnings.append(f"表格有 {width} 列，建议拆页或只保留关键列。")
                    block = {"type": "table", "rows": rows}
            elif name == "img":
                src = (child.get("src") or "").strip()
                alt = clean(child.get("alt") or "")
                if src:
                    block = {"type": "image", "src": src, "alt": alt}
                    if src.lower().startswith(("http://", "https://")):
                        warnings.append(f"远程图片需先落地：{src}")
            elif name == "blockquote":
                text = plain_text(child)
                if text:
                    block = {"type": "quote", "text": text}
            elif name == "pre":
                text = child.get_text("\n", strip=False).strip("\n")
                if text:
                    block = {"type": "code", "text": text}
            elif name == "figure":
                images = []
                for img in child.find_all("img"):
                    src = (img.get("src") or "").strip()
                    if src:
                        images.append({"type": "image", "src": src, "alt": clean(img.get("alt") or "")})
                cap = child.find("figcaption")
                if cap and plain_text(cap):
                    caption = plain_text(cap)
                    images.append({"type": "paragraph", "text": caption if caption.startswith(("图", "表")) else "图：" + caption})
                if images:
                    current["blocks"].extend(images)
                continue
            if block:
                current["blocks"].append(block)
            continue

        # 容器递归
        if name in {"div", "section", "article", "main", "header", "body", "html"}:
            current = walk_blocks(child, sections, current, title_node, warnings)
        elif name in {"span", "a", "strong", "em", "code", "small"}:
            # 独立的行内元素放进当前节，避免丢失
            text = plain_text(child)
            if text and current is not None:
                current["blocks"].append({"type": "paragraph", "text": text})
    return current


def outline_markdown(title: str, source: str, sections: list[dict]) -> str:
    lines = [f"# {title}", "", f"来源：{source}", ""]
    for sec in sections:
        prefix = "#" * min(3, max(2, sec["level"]))
        lines.append(f"{prefix} {sec['heading']}")
        lines.append("")
        for block in sec["blocks"]:
            btype = block["type"]
            if btype == "paragraph":
                lines.append(block["text"])
            elif btype == "list":
                for i, item in enumerate(block["items"], start=1):
                    lines.append(f"{i}. {item}" if block.get("ordered") else f"- {item}")
            elif btype == "quote":
                lines.append("引用：" + block["text"])
            elif btype == "code":
                lines.append("```")
                lines.append(block["text"])
                lines.append("```")
            elif btype == "table":
                rows = block["rows"]
                if rows:
                    width = max(len(r) for r in rows)
                    rows = [r + [""] * (width - len(r)) for r in rows]
                    lines.append("| " + " | ".join(rows[0]) + " |")
                    lines.append("| " + " | ".join(["---"] * width) + " |")
                    for row in rows[1:]:
                        lines.append("| " + " | ".join(row) + " |")
            elif btype == "image":
                lines.append(f"![{block.get('alt') or '图片'}]({block['src']})")
            lines.append("")
    return "\n".join(lines).strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="HTML → 演示内容大纲")
    parser.add_argument("html", help="输入 HTML 文件")
    parser.add_argument("--outline", help="输出 Markdown 大纲；默认同目录 slides-outline.md")
    parser.add_argument("--json", help="输出 JSON 大纲；默认同目录 slides-outline.json")
    parser.add_argument("--selector", help="正文 CSS 选择器")
    parser.add_argument("--title", help="覆盖演示标题")
    args = parser.parse_args()

    html_path = Path(args.html).expanduser().resolve()
    if not html_path.exists():
        print(f"找不到 HTML：{html_path}", file=sys.stderr)
        return 2
    if html_path.suffix.lower() not in {".html", ".htm"}:
        print("输入文件不是 .html/.htm。", file=sys.stderr)
        return 2

    raw = read_html(html_path)
    soup = BeautifulSoup(raw, "html.parser")
    warnings: list[str] = []
    root = choose_root(soup, args.selector, warnings)
    title, title_node = choose_title(soup, root, args.title, html_path.stem)
    sections: list[dict] = []
    walk_blocks(root, sections, None, title_node, warnings)
    sections = [s for s in sections if s["blocks"] or s["heading"] not in {"开场"}]

    outline_path = Path(args.outline).expanduser().resolve() if args.outline else html_path.parent / "slides-outline.md"
    json_path = Path(args.json).expanduser().resolve() if args.json else html_path.parent / "slides-outline.json"
    outline_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.parent.mkdir(parents=True, exist_ok=True)

    data = {"title": title, "source": str(html_path), "sections": sections}
    outline_path.write_text(outline_markdown(title, str(html_path), sections), encoding="utf-8")
    json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"已生成大纲：{outline_path}")
    print(f"已生成 JSON：{json_path}")
    print(f"章节 {len(sections)} 个，内容块 {sum(len(s['blocks']) for s in sections)} 个。")
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())