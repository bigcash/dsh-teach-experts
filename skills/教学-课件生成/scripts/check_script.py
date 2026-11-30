#!/usr/bin/env python3
"""课件脚本检查。

用法：
    python check_script.py 课件脚本.md
    python check_script.py 课件脚本.md --json

检查项：页编号与页职能、必填字段、页数预算、停留时间合计与均值、
必读/可读字数上限、答问分页、标题写法、投影最小字号、任务时长与页面停留是否打架。
题干与主图是否保留、结论能否追溯、图示是否正确不在本脚本范围，需人工核对。
脚本格式见 assets/page-script-template.md，格式不对会直接报字段缺失。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

FUNCS = ["锚定", "给料", "设问", "推演", "动手", "收束"]

FUNC_ALIAS = {
    "锚定": "锚定", "开场": "锚定", "导入": "锚定",
    "给料": "给料", "材料": "给料", "呈现": "给料",
    "设问": "设问", "问题": "设问", "提问": "设问",
    "推演": "推演", "推导": "推演", "验证": "推演", "过程": "推演",
    "动手": "动手", "练习": "动手", "任务": "动手", "活动": "动手",
    "收束": "收束", "归纳": "收束", "总结": "收束", "小结": "收束",
}

PAGE_RE = re.compile(
    r"^###\s*(P\d{1,3})\s*[·•・\-–—|｜:：]\s*([^\s·•・\-–—|｜:：]+)"
    r"\s*[·•・\-–—|｜:：]\s*(\d+(?:\.\d+)?)\s*(?:min|分钟)?\s*$",
    re.M,
)

LABELS = ["屏幕标题", "必读", "可读", "备查", "教师", "备注"]
LABEL_RE = re.compile(r"\*\*(" + "|".join(LABELS) + r")\*\*\s*[：:]\s*")

ANSWER_MARKS = ("答案", "答：", "答:", "正确答案", "结论是", "解析：", "解析:")

LIMITS = {"必读字": 40, "必读条": 4, "可读字": 120, "标题字": 24, "教师字": 120}
MIN_FONT = 24


def split_fields(block: str) -> tuple[dict[str, str], list[str]]:
    marks = [(m.start(), m.end(), m.group(1)) for m in LABEL_RE.finditer(block)]
    fields: dict[str, str] = {}
    dups: list[str] = []
    for i, (_start, end, name) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else len(block)
        if name in fields:
            dups.append(name)
        fields[name] = block[end:stop].strip()
    return fields, dups


def bullets(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        m = re.match(r"^\s*(?:[-*·]|\d+[.、)])\s*(.+)$", line)
        if m:
            items.append(m.group(1).strip())
        elif line.strip():
            items.append(line.strip())
    return [i for i in items if i]


def plain_len(items) -> int:
    return sum(len(re.sub(r"\s+", "", i)) for i in items)


def ends_question(title: str) -> bool:
    return title.strip().rstrip("。.！!").endswith(("？", "?", "吗", "呢"))


def has_interrogative(title: str) -> bool:
    marks = ("？", "?", "哪", "什么", "为什么", "怎么", "多少", "是否", "还是", "吗", "呢", "谁")
    return any(mark in title for mark in marks)


def table_value(text: str, key: str) -> str:
    m = re.search(r"^\|\s*" + re.escape(key) + r"\s*\|\s*([^|]*)\|", text, re.M)
    return m.group(1).strip() if m else ""


def parse_minutes(value: str) -> tuple[float | None, bool]:
    """返回 (总分钟数, 是否按每课时 40 分钟估算)。"""
    if not value:
        return None, False
    nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", value)]
    if not nums:
        return None, False
    if "每课时" in value and len(nums) >= 2:
        return nums[0] * nums[1], False
    mins = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*分钟", value)]
    if mins:
        return max(mins), False
    if "课时" in value and nums[0] < 20:
        return nums[0] * 40, True
    return nums[0], False


def run(path: Path) -> dict:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
    errors: list[str] = []
    warns: list[str] = []

    def err(msg: str) -> None:
        errors.append(msg)

    def warn(msg: str) -> None:
        warns.append(msg)

    course = table_value(text, "课题")
    duration, estimated = parse_minutes(table_value(text, "课时"))
    font_raw = table_value(text, "最小字号")

    if not course:
        warn("基本信息未填课题")
    if duration is None:
        err("基本信息未填课时，无法核对页数预算")
    elif estimated:
        warn(f"课时按每课时 40 分钟估算为 {duration:g} 分钟，请确认")

    blocks = list(PAGE_RE.finditer(text))
    pages = []
    for i, m in enumerate(blocks):
        stop = blocks[i + 1].start() if i + 1 < len(blocks) else len(text)
        fields, dups = split_fields(text[m.end():stop])
        pages.append(
            {
                "id": m.group(1),
                "func_raw": m.group(2),
                "min": float(m.group(3)),
                "fields": fields,
                "dups": dups,
            }
        )

    if not pages:
        err("未找到页面脚本。页面标题须写成 `### P01 · 页职能 · 3 min`")
        return summarise(path, course, duration, font_raw, pages, errors, warns)

    if duration:
        low, high = duration / 2.5, duration / 1.7
        base = duration / 2
        if not (low <= len(pages) <= high):
            warn(
                f"页数 {len(pages)} 超出课时预算（基准 {base:.0f} 页，常见 {low:.0f}–{high:.0f} 页）"
            )

    total = sum(p["min"] for p in pages)
    if duration:
        avg = total / len(pages)
        if not (1.5 <= avg <= 3):
            warn(f"页均停留 {avg:.1f} 分钟，偏离 1.7–2.5 分钟常规区间")
    if duration:
        if total > duration * 1.05:
            err(f"停留时间合计 {total:g} 分钟，超出课时 {duration:g} 分钟")
        elif total < duration * 0.9:
            warn(f"停留时间合计 {total:g} 分钟，比课时 {duration:g} 分钟少一截，确认是否为弹性时间")

    for i, p in enumerate(pages, 1):
        if p["id"] != f"P{i:02d}":
            err(f"第 {i} 页编号为 {p['id']}，应按 P{i:02d} 连续编号")
        func = FUNC_ALIAS.get(p["func_raw"])
        if func is None:
            err(f"{p['id']} 页职能“{p['func_raw']}”不在六类之内（{ '、'.join(FUNCS) }）")
        p["func"] = func

    titles = []
    prev_func = None
    run_len = 0
    for p in pages:
        f = p["fields"]
        for name in dict.fromkeys(p["dups"]):
            warn(f"{p['id']} 字段“{name}”写了两次，后一处会覆盖前一处，合并成一条")
        title = f.get("屏幕标题", "").strip()
        need = bullets(f.get("必读", ""))
        read = bullets(f.get("可读", ""))
        teacher = f.get("教师", "").strip()
        note = f.get("备注", "").strip()

        if not title:
            err(f"{p['id']} 缺屏幕标题")
        else:
            titles.append(title)
            if len(title) > LIMITS["标题字"]:
                warn(f"{p['id']} 标题 {len(title)} 字，超过 {LIMITS['标题字']} 字")
            if p.get("func") in {"给料", "推演", "收束"} and ends_question(title):
                warn(f"{p['id']} 标题是问句，但页职能是{p['func']}，确认这页是否该改为设问页")
            if p.get("func") == "设问" and not has_interrogative(title):
                warn(f"{p['id']} 是设问页，标题看不出要回答什么")

        if not need:
            warn(f"{p['id']} 必读为空，确认是否为纯图页或纯材料页")
        elif len(need) > LIMITS["必读条"] or plain_len(need) > LIMITS["必读字"]:
            warn(
                f"{p['id']} 必读 {len(need)} 条 / {plain_len(need)} 字，"
                f"上限 {LIMITS['必读条']} 条 / {LIMITS['必读字']} 字"
            )

        if plain_len(read) > LIMITS["可读字"]:
            warn(f"{p['id']} 可读 {plain_len(read)} 字，超过 {LIMITS['可读字']} 字")

        if not teacher:
            err(f"{p['id']} 缺教师动作")
        elif len(teacher) > LIMITS["教师字"]:
            warn(f"{p['id']} 教师栏 {len(teacher)} 字，像逐字稿，压到动作与追问")

        if not note:
            err(f"{p['id']} 缺备注")
        elif not re.search(r"\d", note):
            warn(f"{p['id']} 备注没写停留时间")

        if p.get("func") == "动手":
            stated = [
                float(x)
                for x in re.findall(r"(\d+(?:\.\d+)?)\s*分钟", " ".join(need + read))
            ]
            if stated and all(abs(x - p["min"]) > 0.6 for x in stated):
                warn(
                    f"{p['id']} 任务写 {stated[0]:g} 分钟，本页停留 {p['min']:g} 分钟，先对齐再定"
                )

        if p.get("func") == "设问":
            screen = " ".join(need + read)
            if any(mark in screen for mark in ANSWER_MARKS):
                warn(f"{p['id']} 是设问页，屏幕内容出现答案字样，改为下一页")
            if prev_func == "设问":
                warn(f"{p['id']} 前一页也是设问页，两问之间没有给答案或补充材料")

        if abs(p["min"] * 2 - round(p["min"] * 2)) > 1e-9:
            warn(f"{p['id']} 停留 {p['min']:g} 分钟，按 0.5 分钟记（如 2.5）")
        if p["min"] < 1:
            warn(f"{p['id']} 停留 {p['min']:g} 分钟，低于 1 分钟，属于赶页")
        elif p["min"] > 4.5:
            warn(f"{p['id']} 停留 {p['min']:g} 分钟，超过 4.5 分钟，考虑拆页")

        if p.get("func") == "给料":
            run_len += 1
        else:
            run_len = 0
        if run_len >= 3:
            warn(f"{p['id']} 起连续三个材料页，中间插一次设问或动手")

        prev_func = p.get("func")

    seen = set()
    for t in titles:
        if t in seen:
            err(f"标题重复：“{t}”")
        seen.add(t)

    if not any(p.get("func") == "收束" for p in pages):
        warn("没有收束页，本课结论落不下来")
    elif pages[-1].get("func") != "收束":
        warn(f"最后一页是{pages[-1].get('func')}页，确认收束页是否放错位置")

    if font_raw:
        m = re.search(r"(\d+(?:\.\d+)?)", font_raw)
        if m and float(m.group(1)) < MIN_FONT:
            err(f"最小字号 {m.group(1)} pt 低于 {MIN_FONT} pt")
    else:
        warn("视觉参数未填最小字号")

    return summarise(path, course, duration, font_raw, pages, errors, warns)


def summarise(path, course, duration, font_raw, pages, errors, warns) -> dict:
    total = sum(p["min"] for p in pages)
    return {
        "file": str(path),
        "course": course,
        "duration_min": duration,
        "pages": len(pages),
        "total_min": total,
        "min_font": font_raw,
        "errors": errors,
        "warnings": warns,
        "ok": not errors,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="课件脚本检查")
    ap.add_argument("script", type=Path, help="课件脚本 .md 路径")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    args = ap.parse_args()

    if not args.script.is_file():
        print(f"找不到文件：{args.script}", file=sys.stderr)
        return 2

    result = run(args.script)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"课件脚本：{result['course'] or '（未填课题）'}")
        if result["duration_min"]:
            print(
                f"课时 {result['duration_min']:g} 分钟 / 页数 {result['pages']} / "
                f"停留合计 {result['total_min']:g} 分钟"
            )
        else:
            print(f"页数 {result['pages']} / 停留合计 {result['total_min']:g} 分钟")
        print()
        for msg in result["errors"]:
            print(f"[错误] {msg}")
        for msg in result["warnings"]:
            print(f"[提示] {msg}")
        print()
        print(f"错误 {len(result['errors'])} 项，提示 {len(result['warnings'])} 项")

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())