#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""教师成长档案检查：成长规划、课堂反思、成长档案表。

用法：
    python growth_check.py 成长规划.md --type plan
    python growth_check.py 课堂反思.md --type reflection
    python growth_check.py 成长档案.csv --type log --report 检查报告.md

只做机械筛查，不判断学科内容与事实真假。
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

VAGUE = [
    "提升专业素养", "专业素养提升", "提升素养", "加强学习", "不断学习",
    "不断提高", "努力钻研", "全面提升", "增强意识", "积极探索",
    "更上一层楼", "自我加压", "认真备课", "深入研究", "大力提升",
]
LONG_SPAN = ["三年", "五年", "十年", "长期规划", "未来三年", "未来五年", "终身"]
PLACEHOLDER = re.compile(r"【[^】\n]{0,40}】|待补充|待填写|请补充|XXX+|TODO|TBD", re.I)
PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
ID_CARD = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")

# 任务三要素的动词／指标词
DOER = ["改成", "改", "调整", "替换", "压缩", "增加", "减少", "拆成", "设计",
        "尝试", "换成", "放到", "加入", "删除", "固定", "提前", "挪", "前置", "强化"]
CHANGE = ["变化", "提升", "下降", "减少", "增加", "达到", "稳定", "占比", "次数",
          "分钟", "人数", "人次", "正确率", "完成率", "比例", "错误", "份数", "率"]
VERIFY = ["记录", "统计", "复看", "对比", "录音", "录像", "作业", "听课", "前后测",
          "每周", "每月", "计数", "样本", "数一数", "测", "观察表", "问卷"]

# 反思类
EVIDENCE = re.compile(
    r"\d+\s*(?:人|人次|分钟|秒|次|份|道|组|个|页|字|%)|第\s*\d+\s*(?:组|排|节|分钟)"
    r"|录音|录像|作业|作品|举手|原话|样本|前后测|问卷"
)
NEXT_ACTION = ["下次", "下周", "下节", "下月", "接下来", "下一轮", "复看", "改进", "调整"]
EXTERNAL = ["学生不行", "学生太差", "学生基础差", "基础差", "不配合", "家长不管",
            "家长不配合", "班级风气", "生源差"]
ABSOLUTE = ["总是", "从不", "从来不", "永远", "一次都没", "从来没有", "所有学生都"]
MIN_WORDS = 80

TASK_HEAD = re.compile(
    r"^[ \t]{0,3}(?:#{1,6}[ \t]*|[-*+][ \t]+|\d+[.、)][ \t]*)?\*{0,2}[ \t]*任务[ \t]*"
    r"(?:[一二三四五1-5]|[:：])",
    re.M,
)
SECTION_HEAD = re.compile(r"^[ \t]{0,3}#{2,4}[ \t]+\S", re.M)


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    raise SystemExit(f"无法解码文件：{path}（请另存为 UTF-8）")


def non_space_len(text: str) -> int:
    return len(re.sub(r"\s", "", text))


def find_words(text: str, words) -> list[str]:
    return [w for w in words if w in text]


def privacy_hits(text: str) -> list[str]:
    hits = []
    if PHONE.search(text):
        hits.append("11 位手机号")
    if ID_CARD.search(text):
        hits.append("18 位身份证号")
    return hits


class Report:
    def __init__(self, target: str, kind: str):
        self.target = target
        self.kind = kind
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.passed: list[str] = []

    def error(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)

    def ok(self, msg: str):
        self.passed.append(msg)

    def as_dict(self) -> dict:
        return {
            "target": self.target,
            "kind": self.kind,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "passed": list(self.passed),
        }

    def render(self) -> str:
        lines = [f"检查对象：{self.target}（类型：{self.kind}）", ""]
        lines.append(f"问题 {len(self.errors)} 项，提示 {len(self.warnings)} 项，通过 {len(self.passed)} 项")
        lines.append("")
        for title, items in (("问题（需修改）", self.errors),
                             ("提示（请判断是否成立）", self.warnings),
                             ("通过", self.passed)):
            if not items:
                continue
            lines.append(f"## {title}")
            lines.extend(f"- {it}" for it in items)
            lines.append("")
        if self.errors:
            lines.append("结论：先改问题项，再重跑一次。")
        elif self.warnings:
            lines.append("结论：无必修问题；提示项由教师判断，误报可忽略。")
        else:
            lines.append("结论：机械检查通过。内容好坏仍由教师判断。")
        return "\n".join(lines)

    @property
    def exit_code(self) -> int:
        return 1 if self.errors else 0


def clean_title(raw: str) -> str:
    """去掉标题的 Markdown 标记与首尾符号，便于在报告里引用。"""
    return raw.strip().strip("#*-\uff1a: \t")


def check_plan(text: str, rep: Report) -> None:
    heads = [m for m in TASK_HEAD.finditer(text)]
    if len(heads) > 2:
        titles = [clean_title(text[m.start():m.end()]) for m in heads]
        rep.error(f"任务条目 {len(heads)} 个，超过 2 个：{'、'.join(titles)}；请合并或删减")
    elif heads:
        rep.ok(f"任务条目 {len(heads)} 个，在 2 个以内")
    else:
        rep.warn("没有识别到以“任务一／任务：”开头的条目，请确认规划里是否写出了具体任务")

    blocks = []
    for i, m in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        blocks.append((clean_title(text[m.start():m.end()]), text[m.start():end]))

    for title, block in blocks:
        missing = []
        if not find_words(block, DOER):
            missing.append("改什么做法")
        if not find_words(block, CHANGE):
            missing.append("看什么变化")
        if not find_words(block, VERIFY):
            missing.append("怎么知道变了")
        if missing:
            rep.error(f"{title} 缺：{'、'.join(missing)}")
        else:
            rep.ok(f"{title} 三项要素齐全")

    vague = find_words(text, VAGUE)
    if vague:
        rep.warn(f"出现空泛表述：{'、'.join(sorted(set(vague)))}；建议换成可采集的动作与指标")

    span = find_words(text, LONG_SPAN)
    if span:
        rep.warn(f"出现超出学期的跨度：{'、'.join(sorted(set(span)))}；方向可留，任务按学期写")

    if PLACEHOLDER.search(text):
        rep.error("仍留有占位符（【…】／待补充／XXX／TODO），交付前必须替换或删除")
    else:
        rep.ok("无占位符")

    pv = privacy_hits(text)
    if pv:
        rep.error(f"发现可能的隐私信息：{'、'.join(pv)}")


def split_sections(text: str) -> list[str]:
    marks = [m.start() for m in SECTION_HEAD.finditer(text)]
    if len(marks) <= 1:
        return [text]
    sections = []
    for i, start in enumerate(marks):
        end = marks[i + 1] if i + 1 < len(marks) else len(text)
        sections.append(text[start:end])
    return sections


def check_reflection(text: str, rep: Report) -> None:
    sections = split_sections(text)
    rep.ok(f"按标题识别出 {len(sections)} 条记录" if len(sections) > 1 else "按整篇 1 条记录检查")

    total_errors = 0
    for idx, sec in enumerate(sections, 1):
        label = f"第 {idx} 条"
        body = re.sub(r"^\s{0,3}#{2,4}\s+.*$", "", sec, flags=re.M)
        words = non_space_len(body)
        if words < MIN_WORDS:
            rep.warn(f"{label} 正文 {words} 字，低于 {MIN_WORDS} 字，可能缺少事实或证据")
        if not EVIDENCE.search(body):
            rep.warn(f"{label} 未见数字、人数、作品、录音一类可核证据")
        if not find_words(body, NEXT_ACTION):
            rep.error(f"{label} 没有“下次／下周／复看”一类后续动作")
            total_errors += 1
        ext = find_words(body, EXTERNAL)
        if ext:
            rep.warn(f"{label} 归因外推：{'、'.join(sorted(set(ext)))}；请回到设计与操作")
        ab = find_words(body, ABSOLUTE)
        if ab:
            rep.warn(f"{label} 绝对化表述：{'、'.join(sorted(set(ab)))}；学科术语可忽略")

    if total_errors == 0 and len(sections) >= 1:
        rep.ok("每条都有后续动作")

    if PLACEHOLDER.search(text):
        rep.error("仍留有占位符（【…】／待补充／XXX／TODO），交付前必须替换或删除")
    else:
        rep.ok("无占位符")

    pv = privacy_hits(text)
    if pv:
        rep.error(f"发现可能的隐私信息：{'、'.join(pv)}")


LOG_COLS = ["日期", "类型", "场景", "做法", "证据"]
DATE_RE = re.compile(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}$")


def check_log(path: Path, rep: Report) -> None:
    rows = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    if not rows:
        rep.error("档案表没有数据行")
        return

    header = list(rows[0].keys())
    missing_cols = [c for c in LOG_COLS if c not in header]
    if missing_cols:
        rep.error(f"缺少必需列：{'、'.join(missing_cols)}（现有列：{'、'.join(header)}）")
        return
    rep.ok("必需列齐全：" + "、".join(LOG_COLS))
    rep.ok(f"共 {len(rows)} 条记录")

    seen = Counter()
    for i, row in enumerate(rows, start=2):
        tag = f"第 {i} 行"
        date = (row.get("日期") or "").strip()
        if not DATE_RE.match(date):
            rep.error(f"{tag} 日期格式不规范：{date or '空'}（应为 2026-09-15 一类）")
        scene = (row.get("场景") or "").strip()
        action = (row.get("做法") or "").strip()
        evid = (row.get("证据") or "").strip()
        if not scene:
            rep.error(f"{tag} 场景为空")
        if not action:
            rep.error(f"{tag} 做法为空")
        if not evid:
            rep.error(f"{tag} 证据为空；未采集请写“本次未采集”")
        elif "未采集" in evid:
            rep.warn(f"{tag} 证据标为未采集，请补约采集方式")
        key = tuple((row.get(c) or "").strip() for c in LOG_COLS)
        seen[key] += 1
        if seen[key] > 1:
            rep.warn(f"{tag} 与前面某行完全相同，确认是否重复录入")

        line = " ".join((row.get(c) or "") for c in header)
        pv = privacy_hits(line)
        if pv:
            rep.error(f"{tag} 发现可能的隐私信息：{'、'.join(pv)}")

    types = Counter((row.get("类型") or "未填").strip() for row in rows)
    rep.ok("类型分布：" + "、".join(f"{k} {v} 条" for k, v in types.items()))
    if len(types) == 1:
        rep.warn("全部记录属于同一类型，确认是否漏记课堂反思、教研或带教")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="教师成长档案机械检查")
    parser.add_argument("path", help="待检查文件（.md/.txt/.csv）")
    parser.add_argument("--type", required=True, choices=["plan", "reflection", "log"],
                        help="plan=成长规划；reflection=反思记录；log=成长档案表")
    parser.add_argument("--report", help="把报告写入指定 .md 文件")
    args = parser.parse_args(argv)

    path = Path(args.path)
    if not path.exists():
        print(f"找不到文件：{path}", file=sys.stderr)
        return 2

    rep = Report(path.name, args.type)
    if args.type == "log":
        if path.suffix.lower() not in (".csv", ".tsv"):
            print("log 类型需要 .csv 文件", file=sys.stderr)
            return 2
        check_log(path, rep)
    else:
        text = read_text(path)
        if args.type == "plan":
            check_plan(text, rep)
        else:
            check_reflection(text, rep)

    out = rep.render()
    print(out)
    if args.report:
        Path(args.report).write_text(out + "\n", encoding="utf-8")
        print(f"报告已写入：{args.report}")
    return rep.exit_code


if __name__ == "__main__":
    raise SystemExit(main())