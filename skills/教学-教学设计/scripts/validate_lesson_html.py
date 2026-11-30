#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""教学设计 HTML 交付前检查。

检查结构、占位符、外部依赖、五源卡片、目标数量、环节字段和课时合计。
不替代内容质量判断；内容是否具体、是否有依据仍需按 quality-checklist.md 人工核。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup
except ImportError as exc:  # pragma: no cover
    print("缺少依赖 beautifulsoup4，请先安装：python -m pip install beautifulsoup4", file=sys.stderr)
    raise exc


REQUIRED_SECTIONS = {
    "basis": "基本信息与设计依据",
    "analysis": "教材与学情分析",
    "objectives": "教学目标",
    "keypoints": "教学重点、难点与突破思路",
    "model": "教学模式与整体思路",
    "process": "教学过程",
    "board": "板书设计",
    "assessment": "作业与评价",
    "reflection": "教学反思",
    "appendix": "附录",
}

STAGE_LABELS = {
    "教学内容与关键问题",
    "教师活动",
    "学生活动与预期回应",
    "设计意图",
    "评价与反馈",
}

SOURCE_KEYS = {"textbook", "criterion", "research", "students", "model"}
STATUS_WORDS = {"已核验", "用户提供", "推断", "待核对"}
BAD_PLACEHOLDERS = ["待填", "TODO", "TBD", "此处填写", "占位"]


def text_of(node) -> str:
    return node.get_text(" ", strip=True) if node else ""


def main() -> int:
    parser = argparse.ArgumentParser(description="教学设计 HTML 检查")
    parser.add_argument("html", help="待检查 HTML 文件")
    args = parser.parse_args()

    path = Path(args.html).expanduser().resolve()
    errors: list[str] = []
    warnings: list[str] = []

    if not path.exists():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2
    if path.suffix.lower() not in {".html", ".htm"}:
        print("输入文件不是 .html/.htm。", file=sys.stderr)
        return 2

    raw = path.read_text(encoding="utf-8")
    if len(raw) < 3000:
        errors.append(f"文件过小（{len(raw)} 字符），可能不是完整教学设计。")

    soup = BeautifulSoup(raw, "html.parser")
    html_tag = soup.find("html")
    if not html_tag:
        errors.append("缺少 <html> 根元素。")
    else:
        lang = (html_tag.get("lang") or "").lower()
        if not lang.startswith("zh"):
            errors.append("html lang 不是中文（建议 lang=\"zh-CN\"）。")

    if not soup.find("meta", attrs={"charset": True}):
        errors.append("缺少 <meta charset=\"utf-8\">。")

    style_text = " ".join(style.get_text(" ", strip=True) for style in soup.find_all("style"))
    if "@media print" not in style_text:
        errors.append("缺少打印样式 @media print。")
    if "@page" not in style_text:
        warnings.append("打印样式未设置 @page（A4 页边距）。")

    # 外部依赖
    for link in soup.find_all("link", href=True):
        rel = " ".join(link.get("rel") or []).lower()
        href = link.get("href", "")
        if "stylesheet" in rel or href.startswith("http"):
            errors.append(f"存在外部样式依赖：{href}。HTML 必须单文件可打开。")
    for script in soup.find_all("script"):
        if script.get("src"):
            errors.append(f"存在外部脚本依赖：{script.get('src')}。")
        else:
            warnings.append("HTML 含内联脚本；教学设计通常不需要，确认是否有必要。")
    for img in soup.find_all("img", src=True):
        src = img.get("src", "")
        if src.startswith("http://") or src.startswith("https://"):
            errors.append(f"存在远程图片：{src}。请改为本地图片或移除。")

    # 占位符
    if re.search(r"\{\{.*?\}\}", raw, re.S):
        errors.append("仍有 {{...}} 占位符未替换。")
    for word in BAD_PLACEHOLDERS:
        if word in raw:
            warnings.append(f"疑似占位/空壳文字：{word}。请确认已替换为实质内容。")
    if "```mermaid" in raw.lower() or 'class="mermaid"' in raw.lower():
        errors.append("HTML 中出现 Mermaid 源码；图形必须先渲染为图片。")

    h1 = soup.find("h1")
    if not h1 or len(text_of(h1)) < 2:
        errors.append("缺少有效 h1 课题标题。")
    title = soup.find("title")
    if not title or "教学设计" not in text_of(title):
        warnings.append("title 未包含“教学设计”，确认文件标题是否正确。")

    body = soup.body
    if not body:
        errors.append("缺少 <body>。")
        print_report(path, errors, warnings)
        return 1

    body_text = text_of(body)
    if len(body_text) < 1200:
        errors.append(f"正文过短（{len(body_text)} 字符），可能缺章节或内容。")

    # 必填章节
    for sid, label in REQUIRED_SECTIONS.items():
        section = soup.find("section", id=sid)
        if not section:
            errors.append(f"缺少章节：#{sid}（{label}）。")
            continue
        if len(text_of(section)) < 30:
            errors.append(f"章节内容过短：#{sid}（{label}）。")

    # 总时长
    total_raw = (body.get("data-total-minutes") or "").strip()
    total = None
    if not total_raw:
        errors.append("body 缺少 data-total-minutes。")
    else:
        try:
            total = int(total_raw)
            if total <= 0:
                errors.append("data-total-minutes 必须为正整数。")
        except ValueError:
            errors.append(f"data-total-minutes 不是整数：{total_raw}")

    stages = soup.find_all("article", class_="stage")
    if not 3 <= len(stages) <= 8:
        errors.append(f"教学过程环节数为 {len(stages)}，应在 3–8 之间。")
    stage_sum = 0
    for index, stage in enumerate(stages, start=1):
        minutes_raw = (stage.get("data-minutes") or "").strip()
        if not minutes_raw:
            errors.append(f"环节 {index} 缺少 data-minutes。")
            continue
        try:
            minutes = int(minutes_raw)
        except ValueError:
            errors.append(f"环节 {index} 的 data-minutes 不是整数：{minutes_raw}")
            continue
        if minutes <= 0:
            errors.append(f"环节 {index} 的 data-minutes 必须为正整数。")
        stage_sum += minutes

        labels = set()
        for field in stage.find_all("div", class_="field"):
            label = field.find(class_="label")
            if label:
                labels.add(text_of(label))
        missing = STAGE_LABELS - labels
        if missing:
            errors.append(f"环节 {index} 缺少字段：{'、'.join(sorted(missing))}。")
        extra = labels - STAGE_LABELS
        if extra:
            warnings.append(f"环节 {index} 有额外字段：{'、'.join(sorted(extra))}。")

    if total and stage_sum and total != stage_sum:
        errors.append(f"课时合计不一致：data-total-minutes={total}，环节合计={stage_sum}。")

    flow_rows = soup.select("table.flow tbody tr")
    if flow_rows and stages and len(flow_rows) != len(stages):
        warnings.append(f"流程一览表 {len(flow_rows)} 行，环节卡片 {len(stages)} 个；确认是否一致。")

    # 目标
    objectives = soup.find_all("article", class_="objective")
    if not 3 <= len(objectives) <= 5:
        errors.append(f"教学目标数为 {len(objectives)}，应在 3–5 条之间。")
    objective_ids = set()
    for index, objective in enumerate(objectives, start=1):
        oid = (objective.get("data-id") or "").strip()
        if not oid:
            errors.append(f"目标 {index} 缺少 data-id。")
        else:
            if oid in objective_ids:
                errors.append(f"目标编号重复：{oid}。")
            objective_ids.add(oid)
        text = text_of(objective)
        if "目标" not in text:
            errors.append(f"目标 {index} 缺少“目标”字段。")
        if "达成证据" not in text:
            errors.append(f"目标 {index} 缺少“达成证据”字段。")

    # 五源
    sources = soup.find_all("article", class_="source")
    source_keys = {(source.get("data-source") or "").strip() for source in sources}
    missing_sources = SOURCE_KEYS - source_keys
    if missing_sources:
        errors.append(f"五源卡片缺少：{'、'.join(sorted(missing_sources))}。")
    for source in sources:
        key = (source.get("data-source") or "").strip()
        if not source.find(class_="status"):
            errors.append(f"来源卡片 {key or '未命名'} 缺少证据状态标签。")

    status_hits = {word for word in STATUS_WORDS if word in body_text}
    if not status_hits:
        errors.append("全文没有证据状态（已核验/用户提供/推断/待核对）。")

    # 表格
    for index, table in enumerate(soup.find_all("table"), start=1):
        header_cells = table.select("thead tr th")
        if not header_cells:
            errors.append(f"表格 {index} 缺少 thead/th。")
            continue
        if len(header_cells) > 4:
            errors.append(f"表格 {index} 有 {len(header_cells)} 列，超过 4 列；请改为卡片/分条。")

    # 附录工具记录
    appendix = soup.find("section", id="appendix")
    if appendix:
        appendix_text = text_of(appendix)
        for tool in ["textbook-tool", "edu-criterion-tool"]:
            if tool not in appendix_text:
                warnings.append(f"附录未记录 {tool} 查询状态。")

    print_report(path, errors, warnings)
    return 1 if errors else 0


def print_report(path: Path, errors: list[str], warnings: list[str]) -> None:
    print(f"检查文件：{path}")
    print(f"错误：{len(errors)}；警告：{len(warnings)}")
    if errors:
        print("\n错误（必须修复）：")
        for item in errors:
            print(f"- {item}")
    if warnings:
        print("\n警告（逐条判断）：")
        for item in warnings:
            print(f"- {item}")
    if not errors:
        print("\n结构检查通过。继续按 quality-checklist.md 核对内容质量。")


if __name__ == "__main__":
    raise SystemExit(main())