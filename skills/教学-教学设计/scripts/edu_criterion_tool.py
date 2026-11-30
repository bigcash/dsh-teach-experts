#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""课程标准查询辅助工具。

本工具不直接“返回课标全文”，而是：
  1. 按学科把请求定位到 references/criterion/ 下的唯一课标文件；
  2. 预扫描与课题、关键词相关的条目号和行号，生成极简候选清单；
  3. 生成可直接交给子代理的任务提示（--prompt），由子代理局部读取原文、
     抽取课标要求并以短结论返回主代理。

这样主代理上下文里只保留几十行候选与最终结论，不会装入十几万字的课标全文。

用法：

  python scripts/edu_criterion_tool.py --list
  python scripts/edu_criterion_tool.py --stage 初中 --grade 八年级 --subject 物理 \
      --topic "凸透镜成像的规律" --need "目标要对应课标内容要求和学业质量" --prompt
  python scripts/edu_criterion_tool.py --subject 物理 --topic "凸透镜成像" --brief
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

SKILL_ROOT = Path(__file__).resolve().parent.parent
CRITERION_DIR = SKILL_ROOT / "references" / "criterion"
PROMPT_TEMPLATE = SKILL_ROOT / "references" / "edu-criterion-subagent.md"

# 义务教育阶段学科 -> 文件。顺序用于最长别名优先匹配。
SUBJECTS = [
    (["道德与法治", "道法", "道德", "法治", "思想政治", "政治"], "01-moral-and-rule-of-law.md", "道德与法治"),
    (["语文"], "02-chinese.md", "语文"),
    (["数学"], "03-math.md", "数学"),
    (["英语"], "04-english.md", "英语"),
    (["历史"], "05-history.md", "历史"),
    (["地理"], "06-geography.md", "地理"),
    (["物理"], "07-physics.md", "物理"),
    (["化学"], "08-chemistry.md", "化学"),
    (["信息科技", "信息技术", "信息"], "09-information-technology.md", "信息科技"),
    (["科学"], "10-science.md", "科学"),
    (["生物学", "生物"], "11-biology.md", "生物学"),
]

NON_COMPULSORY_STAGES = {"高中", "中职", "高职", "本科", "大学"}
ITEM_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\s+\S")
HEADING_RE = re.compile(r"^##\s+(.+?)\s*$")
TOC_RE = re.compile(r"(…{2,}|\.{3,}|\s\d+\s*$)")
STOP_BIGRAMS = {"的规", "规律", "及其", "以及", "中的", "一课", "课时"}


def list_subjects() -> None:
    print("学科\t文件\t大小(KB)")
    for _, filename, canonical in SUBJECTS:
        path = CRITERION_DIR / filename
        size = round(path.stat().st_size / 1024) if path.exists() else "缺失"
        print(f"{canonical}\t{filename}\t{size}")


def normalize_subject(subject: str) -> tuple[str, str] | None:
    subject = (subject or "").strip()
    if not subject:
        return None
    for aliases, filename, canonical in SUBJECTS:
        for alias in sorted(aliases, key=len, reverse=True):
            if alias in subject:
                return canonical, filename
    return None


def keyword_terms(topic: str, keywords: list[str]) -> list[str]:
    terms: list[str] = []
    for keyword in keywords:
        keyword = keyword.strip()
        if keyword and keyword not in terms:
            terms.append(keyword)
    topic = (topic or "").strip()
    if topic:
        if topic not in terms:
            terms.insert(0, topic)
        for segment in re.split(r"[的与和及、，,；;\s]+", topic):
            segment = segment.strip()
            if len(segment) >= 2 and segment not in terms:
                terms.append(segment)
            if len(segment) >= 4:
                for index in range(len(segment) - 1):
                    bigram = segment[index:index + 2]
                    if bigram not in STOP_BIGRAMS and bigram not in terms:
                        terms.append(bigram)
    # 去掉互相包含的冗余词，最长保留
    unique: list[str] = []
    for term in sorted(set(terms), key=len, reverse=True):
        if not any(term in longer for longer in unique):
            unique.append(term)
    return unique[:40]


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def is_toc_heading(text: str) -> bool:
    return bool(TOC_RE.search(text))


def document_title(path: Path, canonical: str, head: list[str]) -> str:
    joined = " ".join(line.strip("# ") for line in head[:20])
    year = re.search(r"(20\d{2})\s*年版", joined)
    revision = re.search(r"(20\d{2})\s*年修订", joined)
    title = f"义务教育{canonical}课程标准"
    if year:
        title += f"（{year.group(1)}年版"
        if revision:
            title += f"{revision.group(1)}年修订"
        title += "）"
    return title


def score(text: str, terms: list[str]) -> int:
    total = 0
    for index, term in enumerate(terms):
        if term and term in text:
            total += 8 if index == 0 else max(2, min(5, len(term)))
    return total


def collect_items(lines: list[str], terms: list[str]) -> list[dict]:
    items = []
    for index, line in enumerate(lines):
        match = ITEM_RE.match(line)
        if not match:
            continue
        block = [line.strip()]
        for follower in lines[index + 1:index + 13]:
            if ITEM_RE.match(follower) or HEADING_RE.match(follower):
                break
            if follower.strip():
                block.append(follower.strip())
        text = " ".join(block)
        value = score(text, terms)
        if value:
            items.append({
                "code": match.group(1),
                "line": index + 1,
                "score": value,
                "text": text[:600],
            })
    items.sort(key=lambda item: (-item["score"], item["line"]))
    return items


def region_bounds(lines: list[str], start_word: str, end_words: tuple[str, ...]) -> tuple[int, int] | None:
    start = None
    for index, line in enumerate(lines):
        heading = HEADING_RE.match(line)
        if heading and start_word in heading.group(1) and not is_toc_heading(heading.group(1)):
            start = index
            break
    if start is None:
        return None
    for index in range(start + 1, len(lines)):
        heading = HEADING_RE.match(lines[index])
        if heading and any(word in heading.group(1) for word in end_words) \
                and not is_toc_heading(heading.group(1)):
            return start, index
    return start, len(lines)


def collect_region(lines: list[str], bounds: tuple[int, int] | None,
                   terms: list[str], label: str, limit: int = 3) -> list[dict]:
    if not bounds:
        return []
    start, end = bounds
    chunks: list[dict] = []
    current: list[str] = []
    current_line = start + 1

    def flush() -> None:
        nonlocal current
        text = " ".join(current).strip()
        current = []
        if len(text) < 25:
            return
        value = score(text, terms)
        if value:
            chunks.append({"section": label, "line": current_line, "score": value, "text": text[:500]})

    for index in range(start + 1, end):
        line = lines[index]
        if HEADING_RE.match(line):
            flush()
            current_line = index + 1
            continue
        if not current:
            current_line = index + 1
        current.append(line.strip())
        if sum(len(part) for part in current) > 400:
            flush()
    flush()
    chunks.sort(key=lambda item: (-item["score"], item["line"]))
    return chunks[:limit]


def build_brief(path: Path, canonical: str, terms: list[str], max_chars: int = 6000) -> dict:
    lines = read_lines(path)
    items = collect_items(lines, terms)
    course_goal = collect_region(lines, region_bounds(lines, "课程目标", ("课程内容",)), terms, "课程目标")
    quality = collect_region(lines, region_bounds(lines, "学业质量", ("课程实施", "附录")), terms, "学业质量")
    implementation = collect_region(lines, region_bounds(lines, "课程实施", ("附录",)), terms, "课程实施")
    sections = course_goal + quality + implementation

    parts = []
    if items:
        parts.append("【内容要求候选】")
        for item in items[:8]:
            parts.append(f"{item['code']}（第{item['line']}行）：{item['text']}")
    for section in sections[:6]:
        parts.append(f"【{section['section']}·第{section['line']}行】{section['text']}")
    brief = "\n".join(parts)[:max_chars]

    return {
        "status": "ok" if (items or sections) else "not_found",
        "subject": canonical,
        "file": f"references/criterion/{path.name}",
        "path": str(path),
        "document_title": document_title(path, canonical, lines),
        "total_lines": len(lines),
        "keywords": terms,
        "candidates": [
            {"code": item["code"], "line": item["line"], "text": item["text"][:80]}
            for item in items[:10]
        ],
        "sections": [{"section": item["section"], "line": item["line"], "text": item["text"][:160]}
                     for item in sections[:6]],
        "brief_text": brief,
        "note": "候选条目由关键词预扫描得出，引用前必须在原文核对条目号与上下文。",
    }


def build_prompt(args: argparse.Namespace, lookup: dict) -> str:
    template = PROMPT_TEMPLATE.read_text(encoding="utf-8")
    candidates = "\n".join(
        f"- {item['code']}（第{item['line']}行）：{item['text']}"
        for item in lookup.get("candidates", [])
    ) or "无（请直接在原文用 Grep 检索关键词）"
    values = {
        "STAGE": args.stage or "未提供",
        "GRADE": args.grade or "未提供",
        "SUBJECT": args.subject,
        "EDITION": args.textbook_version or "未提供",
        "TOPIC": args.topic or "未提供",
        "USER_NEED": args.need or "按一节课教学设计需要，取目标、重难点与评价可直接引用的课标要求",
        "COURSE_INFO": args.course_info or "未提供，按课题与关键词判断",
        "KEYWORDS": "、".join(lookup.get("keywords", [])),
        "CRITERION_FILE": lookup.get("path", "未匹配"),
        "SKILL_ROOT": str(SKILL_ROOT),
        "CANDIDATES": candidates,
        "MAX_CHARS": str(args.max_chars),
    }
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    return template


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按学科定位课标文件并生成子代理任务。")
    parser.add_argument("--list", action="store_true", help="列出学科与文件映射")
    parser.add_argument("--stage", default="", help="学段")
    parser.add_argument("--grade", default="", help="年级")
    parser.add_argument("--subject", default="", help="学科")
    parser.add_argument("--textbook-version", default="", help="教材版本")
    parser.add_argument("--topic", default="", help="课题")
    parser.add_argument("--need", default="", help="用户需求")
    parser.add_argument("--course-info", default="", help="教材位置、内容结构、学情等课程信息")
    parser.add_argument("--keywords", default="", help="补充关键词，逗号分隔")
    parser.add_argument("--max-chars", type=int, default=800, help="子代理结论字数上限")
    parser.add_argument("--brief-chars", type=int, default=6000, help="本地摘录上限")
    parser.add_argument("--prompt", action="store_true", help="输出子代理任务提示")
    parser.add_argument("--brief", action="store_true", help="输出本地摘录")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--out", default="", help="写入文件")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.list:
        list_subjects()
        return 0

    if not args.subject:
        print("缺少 --subject；可先用 --list 查看学科映射。", file=sys.stderr)
        return 2

    matched = normalize_subject(args.subject)
    if not matched:
        print(f"未识别的学科：{args.subject}；请用 --list 校对。", file=sys.stderr)
        return 2
    canonical, filename = matched
    path = CRITERION_DIR / filename

    if args.stage in NON_COMPULSORY_STAGES:
        result = {
            "status": "not_covered",
            "subject": canonical,
            "file": f"references/criterion/{filename}",
            "note": f"references/criterion/ 只收录义务教育课程标准，未覆盖“{args.stage}”学段；不要套用义务教育条目，改用教师材料或联网检索对应学段课标并标注待核对。",
        }
        output = json.dumps(result, ensure_ascii=False, indent=2)
        print(output)
        return 1

    if not path.exists():
        print(f"课标文件缺失：{path}", file=sys.stderr)
        return 2

    keywords = [part.strip() for part in re.split(r"[,，、;；]", args.keywords) if part.strip()]
    terms = keyword_terms(args.topic, keywords)
    lookup = build_brief(path, canonical, terms, args.brief_chars)

    if args.prompt:
        output = build_prompt(args, lookup)
    elif args.brief:
        output = lookup["brief_text"] or "未命中直接相关条目；请在原文用关键词检索，或标注“未核对到具体条目号”。"
    else:
        output = json.dumps(lookup, ensure_ascii=False, indent=2)

    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(output)
    print(output)
    return 0 if lookup.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())