#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""通用 HTML → Markdown，供本地 docx 技能生成 Word。

只做内容与结构转换，不生成 DOCX。CSS 视觉布局、交互组件不做像素复刻。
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


SKIP_TAGS = {
    "script", "style", "head", "title", "meta", "link", "noscript",
    "iframe", "form", "button", "input", "select", "textarea",
    "canvas", "video", "audio", "object", "embed",
}
GENERIC_TITLES = {"document", "untitled", "index", "home", "首页", "文档", "无标题"}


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
        href = (node.get("href") or "").strip()
        if href and not href.startswith("#"):
            return f"[{inner}]({href})" if inner else href
        return inner
    if name == "img":
        alt = clean(node.get("alt") or "图片")
        src = (node.get("src") or "").strip()
        return f"![{alt}]({src})" if src else alt
    if name == "span" and "status" in (node.get("class") or []):
        inner = inline_text_children(node)
        if not inner:
            return ""
        if inner == "待确认":
            inner = "待核对"
        return f"依据状态：{inner}。"
    if name in {"sup", "sub", "mark", "small", "time", "abbr", "cite", "q"}:
        return inline_text_children(node)
    return inline_text_children(node)


def inline_text_children(node) -> str:
    parts = [inline_text(child) for child in node.children]
    return clean("".join(parts).replace("** **", " "))


def text_of(node) -> str:
    return clean(inline_text(node))


def plain_text(node) -> str:
    return clean(node.get_text(" ", strip=True))


def looks_like_code(text: str) -> bool:
    """判断 <pre> 内容是否真的是代码；中文行动清单不应套 Code 样式。"""
    sample = text.strip()
    if not sample:
        return False
    tokens = [
        "{", "}", ";", "=>", "==", "!=", "&&", "||", "</", "/>",
        "def ", "class ", "function ", "import ", "return ", "for ",
        "if ", "else:", "print(", "#include", "#!", "SELECT ", "select ",
        "curl ", "pip ", "python ", "npm ", "git ", "docker ",
    ]
    lower = sample.lower()
    if any(token.lower() in lower for token in tokens):
        return True
    chinese = len(re.findall(r"[\u4e00-\u9fff]", sample))
    if chinese / max(len(sample), 1) > 0.2:
        return False
    return "\n" in sample and any(ch in sample for ch in "=:<>[]{}")


def normalize_title(text: str) -> str:
    return re.sub(r"[\s\-—_·:：,，.。!！?？\"'“”‘’《》<>()（）\[\]【】]+", "", text).lower()


def is_generic_title(text: str) -> bool:
    return not text or normalize_title(text) in GENERIC_TITLES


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
        norm_title = normalize_title(title)
        norm_h1 = normalize_title(plain_text(h1))
        if norm_h1 and (norm_h1 == norm_title or norm_h1 in norm_title or norm_title in norm_h1):
            title_node = h1
    return clean(title), title_node


def build_heading_levels(root: Tag) -> dict[int, int]:
    """按原始标题层级压平为连续 H1..H6，保留同级关系。"""
    levels: dict[int, int] = {}
    stack: list[int] = []
    for node in root.find_all(["h1", "h2", "h3", "h4", "h5", "h6"]):
        orig = int(node.name[1])
        if not stack:
            stack = [orig]
        elif orig > stack[-1]:
            stack.append(orig)
        elif orig < stack[-1]:
            while stack and stack[-1] > orig:
                stack.pop()
            if not stack or stack[-1] != orig:
                stack.append(orig)
        levels[id(node)] = min(6, len(stack))
    return levels


def render_children(node, out: list[str], levels: dict[int, int]) -> None:
    for child in node.children:
        render_node(child, out, levels)


def render_node(node, out: list[str], levels: dict[int, int]) -> None:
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
    if "ad" in classes or "ads" in classes or "advertisement" in classes:
        return

    if name in {"h1", "h2", "h3", "h4", "h5", "h6"}:
        level = levels.get(id(node), 1)
        text = text_of(node)
        if text:
            out.append("#" * level + " " + text)
            out.append("")
        return

    if name == "p":
        text = text_of(node)
        if text:
            out.append(text)
            out.append("")
        return

    if name in {"ul", "ol"}:
        render_list(node, out, levels)
        return

    if name == "table":
        render_table(node, out, levels)
        return

    if name == "blockquote":
        text = text_of(node)
        if text:
            out.append("引用：" + text)
            out.append("")
        return

    if name == "pre":
        text = node.get_text("\n", strip=False).strip("\n")
        if text:
            if looks_like_code(text):
                lang = ""
                for cls in node.get("class") or []:
                    if cls.startswith("language-"):
                        lang = cls.replace("language-", "", 1)
                        break
                out.append("```" + lang)
                out.append(text)
                out.append("```")
                out.append("")
            else:
                for line in text.splitlines():
                    line = clean(line)
                    if line:
                        out.append(line)
                        out.append("")
        return

    if name == "figure":
        for img in node.find_all("img"):
            render_node(img, out, levels)
        for cap in node.find_all("figcaption", recursive=False):
            text = text_of(cap)
            if text:
                out.append(text if text.startswith(("图", "表")) else "图：" + text)
                out.append("")
        return

    if name == "img":
        alt = clean(node.get("alt") or "图片")
        src = (node.get("src") or "").strip()
        if src:
            out.append(f"![{alt}]({src})")
            out.append("")
        elif alt:
            out.append(alt)
            out.append("")
        return

    if name == "dl":
        for child in node.children:
            if isinstance(child, Tag) and child.name == "dt":
                text = text_of(child)
                if text:
                    out.append("**" + text + "**")
                    out.append("")
            elif isinstance(child, Tag) and child.name == "dd":
                text = text_of(child)
                if text:
                    out.append(text)
                    out.append("")
        return

    if name == "details":
        summary = node.find("summary")
        if summary:
            text = text_of(summary)
            if text:
                out.append("**" + text + "**")
                out.append("")
        for child in node.children:
            if isinstance(child, Tag) and child.name != "summary":
                render_node(child, out, levels)
        return

    if name == "hr":
        return

    if name in {"nav", "aside"}:
        return

    if name == "header" and node.find(["nav", "menu"]):
        # 站点导航型 header 跳过；文章 header 仍按普通容器处理。
        nav_text = " ".join(text_of(n) for n in node.find_all(["nav", "menu"]))
        rest = clean(plain_text(node).replace(nav_text, ""))
        if not rest:
            return

    render_children(node, out, levels)


def render_list(node, out: list[str], levels: dict[int, int]) -> None:
    def walk(list_node, depth: int) -> None:
        ordered = list_node.name.lower() == "ol"
        for index, li in enumerate(list_node.find_all("li", recursive=False), start=1):
            clone = BeautifulSoup(str(li), "html.parser").find("li")
            if clone is not None:
                for nested in clone.find_all(["ul", "ol"]):
                    nested.decompose()
                text = text_of(clone)
            else:
                text = text_of(li)
            prefix = f"{index}. " if ordered and depth == 0 else "- "
            if text:
                out.append(prefix + text)
            for nested in li.find_all(["ul", "ol"], recursive=False):
                walk(nested, depth + 1)

    walk(node, 0)
    out.append("")


def render_table(node, out: list[str], levels: dict[int, int]) -> None:
    caption = node.find("caption")
    if caption:
        text = text_of(caption)
        if text:
            out.append("**" + text + "**")
            out.append("")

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
            text = text_of(cell).replace("|", "｜")
            values.append(text.replace("\n", " / "))
        matrix.append(values)
    if not matrix:
        return
    width = max(len(row) for row in matrix)
    matrix = [row + [""] * (width - len(row)) for row in matrix]
    if width < 2:
        for row in matrix:
            text = row[0] if row else ""
            if text:
                out.append(text)
                out.append("")
        return
    if width > 4:
        print(f"警告：表格有 {width} 列，超过 4 列；建议拆表/减列/改分条。", file=sys.stderr)
    header = matrix[0]
    out.append("| " + " | ".join(header) + " |")
    out.append("| " + " | ".join(["---"] * width) + " |")
    for row in matrix[1:]:
        out.append("| " + " | ".join(row) + " |")
    out.append("")


def yaml_quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def select_root(soup: BeautifulSoup, selector: str | None, warnings: list[str]) -> Tag:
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
        raise ValueError("HTML 中没有 <body>，无法转换。")
    return body


def convert(html_path: Path, selector: str | None = None, title_override: str | None = None) -> tuple[str, list[str]]:
    raw = read_html(html_path)
    soup = BeautifulSoup(raw, "html.parser")
    warnings: list[str] = []
    root = select_root(soup, selector, warnings)
    # 本地图片先转绝对路径，prepare_images 才能从 input.md 的工作目录找到源图。
    for img in root.find_all("img"):
        src = (img.get("src") or "").strip()
        if not src or src.startswith(("http://", "https://", "//", "data:")):
            continue
        if not Path(src).is_absolute():
            img["src"] = str((html_path.parent / src).resolve())
    title, title_node = choose_title(soup, root, title_override, html_path.stem)
    if title_node is not None:
        title_node.decompose()
    levels = build_heading_levels(root)
    out: list[str] = ["---", f"title: {yaml_quote(title)}", "---", ""]
    render_children(root, out, levels)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip() + "\n", warnings


def main() -> int:
    parser = argparse.ArgumentParser(description="通用 HTML → Markdown（供 docx 生成 Word）")
    parser.add_argument("html", help="输入 HTML 文件")
    parser.add_argument("markdown", help="输出 Markdown 文件")
    parser.add_argument("--selector", help="正文 CSS 选择器，如 main、article、#content")
    parser.add_argument("--title", help="覆盖文档标题")
    args = parser.parse_args()

    html_path = Path(args.html).expanduser().resolve()
    md_path = Path(args.markdown).expanduser().resolve()
    if not html_path.exists():
        print(f"找不到 HTML：{html_path}", file=sys.stderr)
        return 2
    if html_path.suffix.lower() not in {".html", ".htm"}:
        print("输入文件不是 .html/.htm。", file=sys.stderr)
        return 2

    try:
        md, warnings = convert(html_path, args.selector, args.title)
    except Exception as exc:
        print(f"转换失败：{exc}", file=sys.stderr)
        return 1

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(md, encoding="utf-8")

    headings = sum(1 for line in md.splitlines() if line.startswith("#"))
    tables = sum(1 for line in md.splitlines() if line.startswith("| ---"))
    images = md.count("](")
    print(f"已生成：{md_path}")
    print(f"标题 {headings} 个，表格 {tables} 个，链接/图片引用 {images} 个，约 {len(md)} 字符。")
    for warning in warnings:
        print(f"警告：{warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())