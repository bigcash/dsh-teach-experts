#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""校验 slides-brief.md 的结构与底线要求。

不评价内容好不好，只检查页数、字段、密度、占位符和常见空页。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


REQUIRED_SECTIONS = ["生成参数", "叙事主线", "逐页方案", "专有名词表", "本地素材"]
BANNED_TITLES = {"概述", "背景", "其他", "谢谢", "感谢", "谢谢观看", "谢谢大家"}
BAD_WORDS = ["{{", "TODO", "TBD", "待填", "此处填写"]


def section_text(text: str, name: str) -> str:
    pattern = re.compile(rf"^##\s*{re.escape(name)}\s*$", re.M)
    m = pattern.search(text)
    if not m:
        return ""
    start = m.end()
    nxt = re.search(r"^##\s+", text[start:], re.M)
    end = start + nxt.start() if nxt else len(text)
    return text[start:end].strip()


def field_value(body: str, field: str) -> str:
    pattern = re.compile(rf"^\s*[-*]\s*{re.escape(field)}\s*[：:]\s*(.*)$", re.M)
    m = pattern.search(body)
    return m.group(1).strip() if m else ""


def support_points(body: str) -> list[str]:
    m = re.search(
        r"^\s*[-*]\s*支撑要点\s*[：:]\s*(.*?)(?=\n\s*[-*]\s*(?:证据|出处|视觉建议|演讲备注|页面任务)\s*[：:]|\Z)",
        body,
        re.S | re.M,
    )
    if not m:
        return []
    chunk = m.group(1)
    inline = chunk.split("\n", 1)[0].strip()
    bullets = [line.strip() for line in chunk.splitlines() if re.match(r"^\s*[-*]\s+\S", line)]
    if inline and not bullets:
        return [inline]
    return bullets


def main() -> int:
    parser = argparse.ArgumentParser(description="校验 slides-brief.md")
    parser.add_argument("brief", help="slides-brief.md 路径")
    args = parser.parse_args()

    path = Path(args.brief).expanduser().resolve()
    if not path.exists():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2
    text = path.read_text(encoding="utf-8")
    errors: list[str] = []
    warnings: list[str] = []

    if len(text) < 600:
        errors.append(f"文件过短（{len(text)} 字符），可能不是完整 brief。")
    for word in BAD_WORDS:
        if word in text:
            errors.append(f"存在占位符/未填内容：{word}")

    for name in REQUIRED_SECTIONS:
        content = section_text(text, name)
        if not content:
            errors.append(f"缺少章节或章节为空：## {name}")

    params = section_text(text, "生成参数")
    for required in ["目的", "受众/场景", "页数"]:
        if not re.search(rf"\|\s*{re.escape(required)}\s*\|", params):
            errors.append(f"生成参数缺少字段：{required}")

    page_count_text = ""
    m = re.search(r"\|\s*页数\s*\|\s*([^|]+)\|", params)
    if m:
        page_count_text = m.group(1).strip()

    story = section_text(text, "叙事主线")
    if len(story) < 20:
        warnings.append("叙事主线过短，确认是否说明了整份 PPT 的推进逻辑。")

    page_matches = list(re.finditer(r"^###\s*P(\d+)\s*(.*)$", text, re.M))
    if not page_matches:
        errors.append("逐页方案中没有找到 ### P1、P2… 页面。")
        slide_count = 0
    else:
        slide_count = len(page_matches)
        numbers = [int(m.group(1)) for m in page_matches]
        if numbers != list(range(1, slide_count + 1)):
            errors.append(f"页面编号不连续：{numbers}")
        if slide_count < 3:
            errors.append(f"页面数为 {slide_count}，至少应有封面、内容、总结/行动。")

    for idx, match in enumerate(page_matches, start=1):
        start = match.end()
        nxt = re.search(r"^###\s*P\d+", text[start:], re.M)
        end = start + nxt.start() if nxt else len(text)
        body = text[start:end]

        title = field_value(body, "标题")
        if not title:
            errors.append(f"P{idx} 缺少“标题”。")
        elif re.sub(r"[\s。！？!?]", "", title) in BANNED_TITLES:
            errors.append(f"P{idx} 标题是空泛词：{title}")

        core = field_value(body, "核心信息")
        if not core:
            warnings.append(f"P{idx} 缺少“核心信息”。")

        points = support_points(body)
        if len(points) < 2:
            errors.append(f"P{idx} 支撑要点少于 2 条。")
        elif len(points) > 5:
            warnings.append(f"P{idx} 支撑要点 {len(points)} 条，建议拆页或删次要信息。")

        source = field_value(body, "出处")
        if not source:
            warnings.append(f"P{idx} 缺少“出处”；数据/事实页应写来源或“待核对”。")

        note = field_value(body, "演讲备注")
        if not note:
            warnings.append(f"P{idx} 缺少“演讲备注”。")

        if not field_value(body, "视觉建议"):
            warnings.append(f"P{idx} 缺少“视觉建议”。")

        compact_len = len(re.sub(r"\s+", "", body))
        if compact_len > 500:
            warnings.append(f"P{idx} 正文偏长（约 {compact_len} 字），考虑拆页。")

        if "谢谢" in title and compact_len < 80:
            errors.append(f"P{idx} 是只有“谢谢”的空页；结束页应写行动/下一步/讨论问题。")

        if idx == slide_count:
            compact_title = re.sub(r"[\s。！？!?]", "", title)
            if compact_title in {"总结", "总结与行动", "谢谢", "感谢", "谢谢观看", "谢谢大家"} and compact_len < 120:
                errors.append(f"末页标题偏空泛（{title}）且正文过短；结束页应写具体行动/下一步/讨论问题。")

    if page_count_text and re.search(r"\d+", page_count_text):
        requested = int(re.search(r"\d+", page_count_text).group(0))
        if requested != slide_count:
            errors.append(f"参数页数 {requested} 与实际页面数 {slide_count} 不一致。")

    print(f"检查文件：{path}")
    print(f"页面数：{slide_count}；错误：{len(errors)}；警告：{len(warnings)}")
    if errors:
        print("\n错误（必须修复）：")
        for item in errors:
            print(f"- {item}")
    if warnings:
        print("\n警告（逐条判断）：")
        for item in warnings:
            print(f"- {item}")
    if not errors:
        print("\n结构校验通过。继续按 quality-checklist.md 核对内容。")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())