#!/usr/bin/env python3
"""核算分层作业总时长、分层比例，并对照学段红线给出超时提示。

用法：
  python homework_time_check.py --grade 小学三年级 --file items.json
  python homework_time_check.py --grade 初中 --limit 90 --json < items.json

items.json 可以是 {"items": [...]} 或直接是数组：
  [{"name": "练习册 1-5 题", "subject": "数学", "layer": "基础",
    "minutes": 15, "required": true}]

layer 取值：基础 / 发展 / 拓展（也接受 未分层）。
required=false 表示自愿选做，不计入必做时长，但仍计入总时长参考。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import OrderedDict

LAYERS = ("基础", "发展", "拓展", "未分层")
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6,
          "七": 7, "八": 8, "九": 9, "十": 10}


def parse_limit(grade: str) -> tuple[int | None, str]:
    """返回 (书面作业时长上限, 说明)。上限 None 表示无统一红线。"""
    g = grade.strip()
    if "幼儿园" in g:
        return 0, "幼儿园不布置书面家庭作业"
    if "小学" in g:
        for word, num in CN_NUM.items():
            if word in g:
                if num <= 2:
                    return 0, "小学一二年级不布置书面家庭作业"
                return 60, "小学其他年级每天书面作业平均完成时间不超过 60 分钟"
        return 60, "小学默认按其他年级 60 分钟核算"
    if "初" in g:
        return 90, "初中每天书面作业平均完成时间不超过 90 分钟"
    if "高" in g or "中职" in g:
        return None, "高中/中职无全国统一时长红线，按学校规定核算"
    return None, "未识别学段，请用 --limit 指定上限"


def load_items(path: str | None) -> list[dict]:
    if path:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    else:
        data = json.load(sys.stdin)
    if isinstance(data, dict):
        data = data.get("items", [])
    if not isinstance(data, list):
        raise ValueError("输入应为数组，或包含 items 数组的对象")
    return data


def normalize(items: list[dict]) -> list[dict]:
    out = []
    for i, raw in enumerate(items, 1):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {i} 项不是对象")
        minutes = raw.get("minutes")
        if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or minutes < 0:
            raise ValueError(f"第 {i} 项 minutes 必须是非负数")
        layer = str(raw.get("layer", "未分层")).strip()
        if layer not in LAYERS:
            raise ValueError(f"第 {i} 项 layer 必须是 {LAYERS} 之一")
        out.append({
            "name": str(raw.get("name", f"题目{i}")),
            "subject": str(raw.get("subject", "")),
            "layer": layer,
            "minutes": float(minutes),
            "required": bool(raw.get("required", layer != "拓展")),
        })
    return out


def summarize(items: list[dict]) -> OrderedDict:
    total = sum(x["minutes"] for x in items)
    required = sum(x["minutes"] for x in items if x["required"])
    by_layer = OrderedDict((layer, {"minutes": 0.0, "count": 0}) for layer in LAYERS)
    for x in items:
        by_layer[x["layer"]]["minutes"] += x["minutes"]
        by_layer[x["layer"]]["count"] += 1
    return OrderedDict([
        ("total_minutes", round(total, 1)),
        ("required_minutes", round(required, 1)),
        ("optional_minutes", round(total - required, 1)),
        ("by_layer", by_layer),
    ])


def suggest_cuts(items: list[dict], limit: float) -> list[dict]:
    """优先削减自愿选做的拓展、发展任务，直到总时长进入上限。"""
    total = sum(x["minutes"] for x in items)
    if total <= limit:
        return []
    order = {"拓展": 0, "发展": 1, "未分层": 2, "基础": 3}
    candidates = sorted(
        [x for x in items if not x["required"] or x["layer"] != "基础"],
        key=lambda x: (order.get(x["layer"], 9), -x["minutes"]),
    )
    cuts, saved = [], 0.0
    for x in candidates:
        if total - saved <= limit:
            break
        cuts.append(x)
        saved += x["minutes"]
    return cuts


def render(grade: str, items: list[dict], limit: int | None, note: str) -> str:
    s = summarize(items)
    lines = [
        f"学段：{grade}",
        f"红线：{str(limit) + ' 分钟' if limit is not None else '无统一红线'}（{note}）",
        f"总时长：{s['total_minutes']} 分钟；必做：{s['required_minutes']} 分钟；"
        f"自愿选做：{s['optional_minutes']} 分钟",
        "",
        "分层统计：",
    ]
    for layer, v in s["by_layer"].items():
        if v["count"] == 0:
            continue
        pct = (v["minutes"] / s["total_minutes"] * 100) if s["total_minutes"] else 0
        lines.append(f"  {layer}：{v['count']} 题，{round(v['minutes'], 1)} 分钟（{pct:.1f}%）")

    if limit is not None:
        if s["total_minutes"] <= limit:
            lines.append(f"\n结论：未超红线，余量 {round(limit - s['total_minutes'], 1)} 分钟。")
        elif s["required_minutes"] > limit:
            lines.append(
                f"\n结论：必做任务已超红线 {round(s['required_minutes'] - limit, 1)} 分钟，"
                "仅删选做题不够，需要精简基础题或调整作业设计。"
            )
        else:
            lines.append(
                f"\n结论：超红线 {round(s['total_minutes'] - limit, 1)} 分钟，"
                "可通过删减选做/发展题回到红线内。"
            )

    longest = sorted(items, key=lambda x: x["minutes"], reverse=True)[:3]
    if longest and longest[0]["minutes"] > 0:
        lines.append("\n最长任务：")
        for x in longest:
            lines.append(f"  {x['name']}（{x['layer']}，{x['minutes']} 分钟）")

    if limit is not None and s["required_minutes"] <= limit < s["total_minutes"]:
        cuts = suggest_cuts(items, limit)
        if cuts:
            lines.append("\n建议优先删减：")
            for x in cuts:
                flag = "" if not x["required"] else "，必做"
                lines.append(f"  - {x['name']}（{x['layer']}{flag}，{x['minutes']} 分钟）")
        else:
            lines.append("\n建议：没有可删的选做题，需回到核心目标覆盖矩阵精简基础题。")
    elif limit is not None and s["required_minutes"] > limit:
        lines.append("\n建议：必做部分已超红线，删选做题无法解决；请按核心目标覆盖矩阵合并同类题、"
                     "降低机械重复题量，或调整作业分层。")

    if any(x["layer"] == "未分层" for x in items):
        lines.append("\n提示：存在未标注层级的题目，建议标注【基础/发展/拓展 | 预计用时】。")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="分层作业时长核算")
    parser.add_argument("--grade", required=True, help="学段，如 小学三年级、初中、高中")
    parser.add_argument("--file", help="JSON 文件；省略则从标准输入读取")
    parser.add_argument("--limit", type=int, help="覆盖默认时长上限（分钟）")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args()

    default_limit, note = parse_limit(args.grade)
    limit = args.limit if args.limit is not None else default_limit

    try:
        items = normalize(load_items(args.file))
    except (ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    if args.json:
        result = summarize(items)
        result.update({"grade": args.grade, "limit": limit, "note": note,
                       "over_limit": limit is not None and result["total_minutes"] > limit,
                       "cuts": suggest_cuts(items, limit) if limit is not None else []})
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render(args.grade, items, limit, note))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())