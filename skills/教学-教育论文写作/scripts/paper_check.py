#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""教育论文文本自检。

只做机械筛查：占位符、绝对化表述、引用对应、摘要关键词、重复句、
模板腔、段落长度、匿名信息等。不判断学术质量、事实真假与学科对错。

用法：
    python paper_check.py 论文.md --type paper
    python paper_check.py 开题报告.md --type proposal
    python paper_check.py 结题报告.md --type report --anonymous
    python paper_check.py 论文.md --type paper --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
SEVERITY_LABEL = {"high": "高", "medium": "中", "low": "低"}


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def find_reference_index(text: str) -> int:
    """只认独立成行的“参考文献”标题，避免把正文里的“参考文献[1]”当成文末文献表。"""
    pattern = r"^\s*#{0,6}\s*参考文献(?:\s*[（(][^）)\n]*[）)])?\s*[:：]?\s*$"
    m = re.search(pattern, text, re.M)
    return m.start() if m else -1


class Report:
    def __init__(self) -> None:
        self.issues: list[dict] = []

    def add(
        self,
        severity: str,
        category: str,
        message: str,
        lines: list[int] | None = None,
        detail: list[str] | None = None,
    ) -> None:
        self.issues.append(
            {
                "severity": severity,
                "category": category,
                "message": message,
                "lines": lines or [],
                "detail": detail or [],
            }
        )

    def sorted(self) -> list[dict]:
        return sorted(
            self.issues,
            key=lambda x: (SEVERITY_ORDER.get(x["severity"], 9), x["category"]),
        )

    def count(self, severity: str) -> int:
        return sum(1 for x in self.issues if x["severity"] == severity)


def check_placeholders(text: str, report: Report) -> None:
    high_patterns = {
        "待补": r"待补",
        "待填": r"待填",
        "TODO/TBD": r"\b(?:TODO|TBD)\b",
        "XXX": r"(?<![A-Za-z])XXX(?![A-Za-z])|×××",
        "此处插入": r"此处(?:插入|补充|绘图|放图)",
        "示例数据": r"示例数据|模拟数据|mock\s*data|PLANNING\s*DATA",
    }
    for name, pattern in high_patterns.items():
        matches = list(re.finditer(pattern, text, re.I))
        if matches:
            report.add(
                "high",
                "占位符",
                f"发现 {len(matches)} 处“{name}”残留",
                sorted({line_of(text, m.start()) for m in matches}),
            )
    low_matches = list(re.finditer(r"待核|待确认|待定", text))
    if low_matches:
        report.add(
            "low",
            "占位符",
            f"发现 {len(low_matches)} 处“待核/待确认/待定”，交付前请落实或说明",
            sorted({line_of(text, m.start()) for m in low_matches}),
        )


def check_markdown(text: str, report: Report) -> None:
    patterns = [
        ("加粗标记 **", r"\*\*[^*\n]+\*\*", "high"),
        ("下划线标记 __", r"__[^_\n]+__", "high"),
        ("HTML 标签", r"</?(?:sub|sup|br|span|div|p|font)\b[^>]*>", "high"),
        ("行内代码标记", r"`[^`\n]+`", "low"),
        ("emoji", r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "medium"),
        ("HTML 实体", r"&[a-zA-Z]+;", "low"),
    ]
    for name, pattern, severity in patterns:
        matches = list(re.finditer(pattern, text))
        if matches:
            report.add(
                severity,
                "排版残留",
                f"发现 {len(matches)} 处{name}",
                sorted({line_of(text, m.start()) for m in matches})[:10],
            )


def check_absolute(text: str, report: Report) -> None:
    has_test = bool(
        re.search(r"p\s*[<>=＝]|p\s*值|t\s*[=＝]|F\s*[=＝]|检验|置信区间|效应量", text)
    )
    patterns = [
        (r"显著(?:提升|提高|改善|增强|优于|好于|下降|降低)", "显著+效果词"),
        (r"极大(?:地)?(?:提升|提高|改善|增强)", "极大+效果词"),
        (r"完全(?:解决|消除|避免|杜绝|掌握)", "完全+结果词"),
        (r"(?:必然|一定会|必定)", "必然性表述"),
        (r"所有学生(?:都|均)", "所有学生都"),
        (r"彻底(?:解决|改变|消除)", "彻底+结果词"),
        (r"100%", "100%"),
        (r"效果(?:显著|很好|特别好|明显)", "效果显著类"),
        (r"非常有效", "非常有效"),
        (r"(?:证明了|充分说明|足以说明)", "过强证明"),
    ]
    for pattern, name in patterns:
        matches = list(re.finditer(pattern, text))
        if not matches:
            continue
        severity = "low" if ("显著" in name and has_test) else "medium"
        lines = sorted({line_of(text, m.start()) for m in matches})
        note = ""
        if "显著" in name and not has_test:
            note = "；未检测到 p 值、检验或置信区间，建议补统计依据或改为“有提高”"
        report.add(
            severity,
            "绝对化表述",
            f"发现 {len(matches)} 处“{name}”{note}",
            lines[:10],
        )
    feelings = list(
        re.finditer(
            r"我觉得|我认为|我感觉|(?<!学生)很喜欢|挺喜欢|挺好的|很不错|非常好",
            text,
        )
    )
    if feelings:
        report.add(
            "medium",
            "口语/感受",
            f"发现 {len(feelings)} 处主观感受或口语表达，建议补证据或改写",
            sorted({line_of(text, m.start()) for m in feelings})[:10],
        )


def parse_citation_numbers(raw: str) -> set[int]:
    numbers: set[int] = set()
    for part in re.split(r"[,，、]", raw):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if 0 <= b - a <= 50:
                numbers.update(range(a, b + 1))
        elif part.isdigit():
            numbers.add(int(part))
    return numbers


def check_citations(text: str, report: Report, doc_type: str) -> None:
    ref_index = find_reference_index(text)
    body = text[:ref_index] if ref_index >= 0 else text
    citations: set[int] = set()
    citation_lines: list[int] = []
    for m in re.finditer(r"\[(\d+(?:\s*[-–—,，、]\s*\d+)*)\]", body):
        citations.update(parse_citation_numbers(m.group(1)))
        citation_lines.append(line_of(text, m.start()))

    ref_entries: dict[int, int] = {}
    if ref_index >= 0:
        ref_text = text[ref_index:]
        for m in re.finditer(r"^\s*\[(\d+)\]", ref_text, re.M):
            num = int(m.group(1))
            line = line_of(text, ref_index + m.start())
            ref_entries[num] = line

    if citations and ref_index < 0:
        report.add(
            "high",
            "引用对应",
            "正文出现编号引用，但未找到“参考文献”部分",
            sorted(set(citation_lines))[:10],
        )
        return
    if ref_entries and not citations:
        report.add(
            "medium",
            "引用对应",
            "有参考文献列表，但正文未见 [n] 形式的编号引用",
            sorted(set(ref_entries.values()))[:10],
        )
        return
    missing = sorted(citations - set(ref_entries))
    if missing:
        report.add(
            "high",
            "引用对应",
            f"文内引用了 {len(missing)} 个编号，但文末没有对应条目：{missing[:20]}",
            sorted(set(citation_lines))[:10],
        )
    uncited = sorted(set(ref_entries) - citations)
    if uncited:
        report.add(
            "low",
            "引用对应",
            f"文末有 {len(uncited)} 条文献未在正文引用：{uncited[:20]}",
            sorted(ref_entries[n] for n in uncited)[:10],
        )
    duplicate = [
        n
        for n in set(ref_entries)
        if sum(1 for m in re.finditer(rf"^\s*\[{n}\]", text[ref_index:], re.M)) > 1
    ]
    if duplicate:
        report.add(
            "high",
            "引用对应",
            f"参考文献编号重复：{sorted(duplicate)[:20]}",
        )
    if doc_type == "paper" and ref_index < 0:
        report.add("medium", "引用对应", "论文未见“参考文献”部分，请确认目标期刊是否要求")


def check_title(text: str, report: Report) -> None:
    title = ""
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        title = re.sub(r"^#{1,6}\s*", "", stripped).strip()
        break
    if not title:
        report.add("high", "题目", "未找到题目")
        return
    length = len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", title))
    if length > 60:
        report.add("high", "题目", f"题目约 {length} 字，明显偏长，建议压缩到 30 字以内", [1])
    elif length > 40:
        report.add("medium", "题目", f"题目约 {length} 字，建议压缩到 30 字以内", [1])
    weak = re.search(r"浅谈|初探|略论|小议|探析|漫谈", title)
    if weak:
        report.add("low", "题目", f"题目含弱化词“{weak.group(0)}”，研究论文建议删去", [1])
    if re.search(r"[？?]$", title):
        report.add("low", "题目", "题目以问句结尾，建议改为陈述式研究题目", [1])


def check_abstract(text: str, report: Report, doc_type: str) -> None:
    if "摘要" not in text:
        if doc_type == "paper":
            report.add("medium", "摘要", "论文未找到“摘要”，请确认目标期刊是否要求")
        return
    start = text.find("摘要")
    kw = text.find("关键词", start)
    end = kw if kw > start else min(len(text), start + 2000)
    abstract = text[start + 2 : end]
    abstract = re.sub(r"\s+", "", abstract)
    abstract = re.sub(r"^[:：]+", "", abstract)
    chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", abstract))
    if chinese_chars == 0:
        report.add("medium", "摘要", "摘要部分没有检测到中文内容", [line_of(text, start)])
        return
    if chinese_chars < 150:
        report.add(
            "medium",
            "摘要",
            f"摘要约 {chinese_chars} 个汉字，偏短；一般 150—300 字",
            [line_of(text, start)],
        )
    elif chinese_chars > 400:
        report.add(
            "medium",
            "摘要",
            f"摘要约 {chinese_chars} 个汉字，偏长；一般 150—300 字",
            [line_of(text, start)],
        )
    if kw < 0:
        report.add("low", "关键词", "未找到“关键词”，请确认是否遗漏", [line_of(text, start)])
        return
    line_end = text.find("\n", kw)
    kw_line = text[kw:line_end if line_end >= 0 else len(text)]
    kw_line = re.sub(r"^关键词[:：]?", "", kw_line)
    keywords = [x for x in re.split(r"[；;，,、]", kw_line) if x.strip()]
    if len(keywords) < 3:
        report.add("low", "关键词", f"关键词只有 {len(keywords)} 个，一般 3—5 个", [line_of(text, kw)])
    elif len(keywords) > 5:
        report.add("low", "关键词", f"关键词有 {len(keywords)} 个，一般 3—5 个", [line_of(text, kw)])


def check_repetition(text: str, report: Report) -> None:
    ref_index = find_reference_index(text)
    body = text[:ref_index] if ref_index >= 0 else text
    body = "\n".join(
        line for line in body.splitlines() if not re.match(r"^\s*\[\d+\]", line)
    )
    sentences = re.split(r"[。！？!?；;\n]", body)
    counts: dict[str, int] = {}
    first_line: dict[str, int] = {}
    cursor = 0
    for sentence in sentences:
        normalized = re.sub(r"[\s，。！？!?；;、“”‘’（）()《》·\-—…]", "", sentence)
        pos = body.find(sentence, cursor)
        if pos >= 0:
            cursor = pos + len(sentence)
        if len(normalized) >= 20:
            counts[normalized] = counts.get(normalized, 0) + 1
            if normalized not in first_line and pos >= 0:
                first_line[normalized] = line_of(body, pos)
    duplicates = sorted(
        ((k, v) for k, v in counts.items() if v > 1),
        key=lambda x: (-x[1], -len(x[0])),
    )
    if duplicates:
        detail = [f"{v} 次：{k[:40]}…" for k, v in duplicates[:5]]
        report.add(
            "medium",
            "重复句",
            f"发现 {len(duplicates)} 组重复句（长度≥20 字），请合并或改写",
            sorted({first_line[k] for k, _ in duplicates[:10] if k in first_line}),
            detail,
        )


def check_paragraphs(text: str, report: Report) -> None:
    ref_index = find_reference_index(text)
    body = text[:ref_index] if ref_index >= 0 else text
    body = re.sub(r"```.*?```", "", body, flags=re.S)
    long_paras = []
    for block in re.split(r"\n\s*\n", body):
        lines = [ln for ln in block.splitlines() if not ln.strip().startswith("|")]
        para = "".join(lines).strip()
        if not para or re.match(r"^#{1,6}\s", para):
            continue
        if re.match(r"^\s*\[\d+\]", para):
            continue
        count = len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", para))
        if count >= 600:
            long_paras.append((count, para[:30]))
    if long_paras:
        report.add(
            "medium",
            "段落",
            f"发现 {len(long_paras)} 个超长段落（≥600 字），建议拆分",
            [],
            [f"{n} 字：{pre}…" for n, pre in long_paras[:5]],
        )


def check_template_phrases(text: str, report: Report) -> None:
    phrases = {
        "随着……的发展/深入": r"随着[^。\n]{0,30}(?:发展|深入|推进)",
        "在当今社会": r"在当今社会|在当前社会",
        "众所周知": r"众所周知",
        "综上所述": r"综上所述",
        "值得注意的是": r"值得注意的是",
        "不难发现": r"不难发现",
        "显而易见": r"显而易见",
        "不仅……而且": r"不仅[^。\n]{0,40}而且",
        "赋能": r"赋能",
        "抓手": r"抓手",
        "闭环": r"闭环",
        "底层逻辑": r"底层逻辑",
        "全方位": r"全方位",
        "多维度": r"多维度",
        "深度融合": r"深度融合",
        "具有重要意义": r"具有重要意义",
        "提供了有力支撑": r"提供了?有力(?:的)?支撑",
        "本文将": r"本文将|本文旨在",
    }
    found = []
    total = 0
    for name, pattern in phrases.items():
        n = len(re.findall(pattern, text))
        if n:
            total += n
            found.append(f"{name}（{n}）")
    if found:
        severity = "medium" if total >= 5 else "low"
        report.add(
            severity,
            "模板腔",
            f"发现 {total} 处常见模板/AI 腔表达",
            [],
            found,
        )
    binary = len(re.findall(r"首先[^。\n]{0,60}其次|一方面[^。\n]{0,60}另一方面", text))
    if binary >= 3:
        report.add(
            "low",
            "模板腔",
            f"发现 {binary} 处“首先……其次……／一方面……另一方面”式结构，检查是否只是编号而非逻辑",
        )


def check_first_person(text: str, report: Report, doc_type: str) -> None:
    matches = list(re.finditer(r"我们|本人|笔者认为|我觉得|我认为", text))
    if not matches:
        return
    severity = "medium" if (doc_type == "paper" and len(matches) > 5) else "low"
    report.add(
        severity,
        "人称",
        f"发现 {len(matches)} 处第一人称，确认是否符合目标期刊与体例（行动研究可适当使用“我们”）",
        sorted({line_of(text, m.start()) for m in matches})[:10],
    )


def check_anonymity(text: str, report: Report) -> None:
    patterns = {
        "作者信息": r"^\s*(?:作者|作者姓名|姓名)\s*[:：]",
        "单位信息": r"^\s*(?:单位|工作单位|学校)\s*[:：]",
        "基金项目": r"基金项目|课题编号|项目编号",
        "联系方式": r"通讯作者|作者邮箱|E-?mail|@[A-Za-z0-9.-]+",
        "致谢": r"^\s*致谢",
    }
    found = []
    for i, line in enumerate(text.splitlines()[:40], 1):
        for name, pattern in patterns.items():
            if re.search(pattern, line, re.I):
                found.append(f"{name}：第 {i} 行")
                break
    if found:
        report.add("high", "匿名信息", "匿名稿中检测到可能暴露身份的信息", [], found)


def check_reference_format(text: str, report: Report) -> None:
    ref_index = find_reference_index(text)
    if ref_index < 0:
        return
    ref_text = text[ref_index:]
    entries = [
        ln.strip()
        for ln in ref_text.splitlines()
        if re.match(r"^\s*\[\d+\]", ln)
    ]
    if not entries:
        report.add("medium", "参考文献", "“参考文献”部分没有识别到 [n] 开头的条目")
        return
    type_marks = re.findall(r"\[(?:M|J|C|D|N|R|S|P|G|A|Z|EB/OL|DB/OL|J/OL|M/OL|C/OL)\]", ref_text)
    if len(type_marks) < len(entries) * 0.6:
        report.add(
            "low",
            "参考文献",
            f"{len(entries)} 条文献中仅识别到 {len(type_marks)} 个文献类型标识，检查著录格式",
        )
    no_year = [ln for ln in entries if not re.search(r"(?:19|20)\d{2}", ln)]
    if no_year:
        report.add(
            "medium",
            "参考文献",
            f"有 {len(no_year)} 条文献未识别到年份",
            [],
            [ln[:60] for ln in no_year[:5]],
        )


def check_headings(text: str, report: Report) -> None:
    levels = []
    for i, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^(#{1,6})\s+\S", line)
        if m:
            levels.append((i, len(m.group(1))))
    if not levels:
        report.add("low", "标题层级", "未检测到 Markdown 标题，确认是否使用模板层级")
        return
    for (prev_line, prev), (cur_line, cur) in zip(levels, levels[1:]):
        if cur > prev + 1:
            report.add(
                "medium",
                "标题层级",
                f"标题层级从 H{prev} 跳到 H{cur}",
                [cur_line],
            )
            break
    h1 = [ln for ln, lv in levels if lv == 1]
    if len(h1) > 1:
        report.add("low", "标题层级", f"出现 {len(h1)} 个一级标题，确认是否应合并", h1[:10])


def check_sentence_length(text: str, report: Report) -> None:
    ref_index = find_reference_index(text)
    body = text[:ref_index] if ref_index >= 0 else text
    long_sentences = []
    for m in re.finditer(r"[^。！？!?\n]{100,}[。！？!?]", body):
        sentence = m.group(0)
        if sentence.count("|") > 1:
            continue
        long_sentences.append((len(sentence), sentence[:40], line_of(body, m.start())))
    if long_sentences:
        long_sentences.sort(reverse=True)
        report.add(
            "low",
            "长句",
            f"发现 {len(long_sentences)} 个超过 100 字的句子，建议拆分",
            sorted({x[2] for x in long_sentences[:10]}),
            [f"第 {ln} 行：{pre}…" for _, pre, ln in long_sentences[:3]],
        )


def check_tables_figures(text: str, report: Report) -> None:
    table_blocks = len(re.findall(r"^\s*\|.*\|\s*$\n\s*\|[\s:|-]+\|\s*$", text, re.M))
    if table_blocks and not re.search(r"表\s*\d", text):
        report.add("low", "图表", f"有 {table_blocks} 个表格，但正文未出现“表 1”式引述")
    images = len(re.findall(r"!\[[^\]]*\]\([^)]+\)", text))
    if images and not re.search(r"图\s*\d", text):
        report.add("low", "图表", f"有 {images} 张图片，但正文未出现“图 1”式引述")


def run_checks(text: str, doc_type: str, anonymous: bool) -> Report:
    report = Report()
    check_placeholders(text, report)
    check_markdown(text, report)
    check_absolute(text, report)
    check_citations(text, report, doc_type)
    check_title(text, report)
    check_abstract(text, report, doc_type)
    check_repetition(text, report)
    check_paragraphs(text, report)
    check_template_phrases(text, report)
    check_first_person(text, report, doc_type)
    if anonymous:
        check_anonymity(text, report)
    check_reference_format(text, report)
    check_headings(text, report)
    check_sentence_length(text, report)
    check_tables_figures(text, report)
    return report


def print_report(path: Path, doc_type: str, report: Report) -> None:
    print(f"文件：{path}")
    print(f"类型：{doc_type}")
    print("")
    issues = report.sorted()
    if not issues:
        print("未发现明显的机械问题。仍建议按清单人工复核学术质量与事实。")
        return
    for severity in ("high", "medium", "low"):
        group = [x for x in issues if x["severity"] == severity]
        if not group:
            continue
        print(f"【{SEVERITY_LABEL[severity]}】{len(group)} 项")
        for idx, issue in enumerate(group, 1):
            line_text = ""
            if issue["lines"]:
                line_text = "（第 " + "、".join(str(x) for x in issue["lines"][:10]) + " 行）"
            print(f"{idx}. [{issue['category']}] {issue['message']}{line_text}")
            for detail in issue["detail"]:
                print(f"   - {detail}")
        print("")
    print(f"合计：高 {report.count('high')} / 中 {report.count('medium')} / 低 {report.count('low')}")
    print("说明：脚本只做机械筛查，不判断学术质量、事实真假与学科对错；最终由作者复核。")


def main() -> int:
    parser = argparse.ArgumentParser(description="教育论文文本机械自检")
    parser.add_argument("file", help="待检查的 Markdown 或纯文本文件")
    parser.add_argument(
        "--type",
        choices=["paper", "proposal", "report", "any"],
        default="any",
        help="文档类型：paper 论文 / proposal 开题报告 / report 中期结题报告 / any 通用",
    )
    parser.add_argument("--anonymous", action="store_true", help="检查匿名稿是否残留身份信息")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    parser.add_argument("--no-fail", action="store_true", help="即使有高严重度问题也返回 0")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.exists():
        print(f"文件不存在：{path}", file=sys.stderr)
        return 2
    text = read_text(path)
    report = run_checks(text, args.type, args.anonymous)

    if args.json:
        payload = {
            "file": str(path),
            "type": args.type,
            "counts": {
                "high": report.count("high"),
                "medium": report.count("medium"),
                "low": report.count("low"),
            },
            "issues": report.sorted(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print_report(path, args.type, report)

    if report.count("high") and not args.no_fail:
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    sys.exit(main())
