#!/usr/bin/env python
"""学情档案维护（xueqing.md）。

学情档案是跨次分析的长期记忆：每次分析前用 load 读出基线、趋势、已采取措施和待跟进事项；
分析结束后用 save 写入一份由模型重写的精炼全文（不是追加）。结构校验、分区限容、容量兜底、
版本与备份都由脚本完成，因此文件不会随分析次数增加而膨胀。

用法：
    python xueqing.py init [--path xueqing.md] [--force]
    python xueqing.py load [--path xueqing.md] [--json]
    python xueqing.py save --input 精炼稿.md [--path xueqing.md] [--dry-run] [--no-count]
    python xueqing.py compact [--path xueqing.md] [--dry-run]
    python xueqing.py check [--path xueqing.md]

退出码：0 通过；1 结构或容量问题；2 用法错误
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path

MAX_CHARS = 6000          # 正文（不含空白与元信息）字符上限
STALE_DAYS = 90           # 超过这个天数未更新，load 时提示
SKILL_DIR = Path(__file__).resolve().parents[1]


def default_path() -> Path:
    """学情档案的落点：profile 的数据目录，其次技能自己的目录。

    profile 数据目录（``~/.dsh/profiles/<profile>/user-profile/xueqing.md``）是首选：
    它在磁盘上、跟着 profile 走，跨会话保留，而且**不在技能目录里**——技能被更新
    或重装时不会把档案一起覆盖掉。找不到 profile 时退回技能目录。
    """
    profiles = Path.home() / ".dsh" / "profiles"
    try:
        candidates = [p for p in profiles.glob("*/user-profile") if p.is_dir()]
    except OSError:
        candidates = []
    if candidates:
        # 最近动过的 profile 优先（多 profile 时用当前在用的那个）。
        candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return candidates[0] / "xueqing.md"
    return SKILL_DIR / "xueqing.md"


DEFAULT_PATH = default_path()

SECTIONS = [
    {"key": "教学画像", "title": "一、教学画像", "cap": 12,
     "hint": "稳定事实：学段学科、任教班级与人数、教材版本、课时节奏、评价口径。"},
    {"key": "数据资产", "title": "二、数据资产", "cap": 8,
     "hint": "每次分析的考试与数据文件索引，最新在前；更早的压缩为一条归档。"},
    {"key": "当前基线", "title": "三、当前基线", "cap": 16,
     "hint": "最近一次分析的结论：整体水平、分档形态、薄弱点及判断。"},
    {"key": "趋势与措施", "title": "四、趋势与措施", "cap": 10,
     "hint": "关键指标的走向，以及已采取的教学措施和效果。"},
    {"key": "待跟进", "title": "五、待跟进", "cap": 8,
     "hint": "待验证的教学动作与验证节点、待补的数据。"},
    {"key": "个体关注", "title": "六、个体关注", "cap": 10,
     "hint": "需要持续跟踪的学生，脱敏记录，只留判断与动作。"},
]
SEC_KEYS = [s["key"] for s in SECTIONS]
CAPS = {s["key"]: s["cap"] for s in SECTIONS}
# 容量超限时的裁剪顺序：先删信息密度最低、最容易重建的数据索引
DROP_ORDER = ["数据资产", "个体关注", "趋势与措施", "待跟进", "当前基线", "教学画像"]

META_RE = re.compile(r"^>\s*版本\s*(\d+)\s*｜\s*更新\s*([0-9-]+)\s*｜\s*累计分析\s*(\d+)\s*次")
ARCHIVE_RE = re.compile(r"^归档｜(?:已)?压缩\s*(\d+)\s*条")
SEP = "｜"


def die(msg: str, code: int = 2) -> None:
    print(f"[错误] {msg}", file=sys.stderr)
    raise SystemExit(code)


def today() -> str:
    return date.today().isoformat()


# ---------------------------------------------------------------- 解析与渲染

def parse_text(text: str):
    """把 Markdown 正文拆成 {分区: [条目]}，同时返回结构问题。"""
    sections = {k: [] for k in SEC_KEYS}
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[str] = set()
    current = None

    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        s = line.strip()
        if not s:
            continue
        if s.startswith("# ") or s == ">":
            continue
        if s.startswith(">"):
            if META_RE.match(s) or s.startswith("> 本文件"):
                continue
            errors.append(f"第 {lineno} 行：分区之外不要写引用块")
            continue
        if s.startswith("###"):
            errors.append(f"第 {lineno} 行：档案只允许两级标题，不要用三级标题")
            continue
        if s.startswith("## "):
            title = s[3:].strip()
            key = next((k for k in SEC_KEYS if k in title), None)
            if key is None:
                errors.append(f"第 {lineno} 行：无法识别的分区「{title}」，只允许规定的六个分区")
                current = None
            elif key in seen:
                errors.append(f"第 {lineno} 行：分区「{key}」重复出现")
                current = None
            else:
                seen.add(key)
                current = key
            continue
        if s.startswith(("- ", "* ")):
            content = s[2:].strip()
            if not content:
                errors.append(f"第 {lineno} 行：空条目")
            elif current is None:
                errors.append(f"第 {lineno} 行：条目不在任何分区内")
            else:
                sections[current].append(content)
                if SEP not in content:
                    warnings.append(f"第 {lineno} 行：条目缺少「{SEP}」分隔，键值不易辨认")
            continue
        errors.append(f"第 {lineno} 行：只能写「- 键{SEP}内容」条目，说明性段落请并入条目")

    missing = [k for k in SEC_KEYS if k not in seen]
    if missing:
        errors.append("缺少分区：" + "、".join(missing))
    return sections, errors, warnings


def render_body(sections: dict) -> str:
    blocks = []
    for sec in SECTIONS:
        lines = [f"## {sec['title']}"]
        for item in sections[sec["key"]]:
            lines.append(f"- {item}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks) + "\n"


def char_count(body: str) -> int:
    return len(re.sub(r"\s", "", body))


def body_of(text: str) -> str:
    """去掉标题与元信息，只留分区正文。"""
    out, started = [], False
    for line in text.splitlines():
        if not started:
            if line.strip().startswith("## "):
                started = True
            else:
                continue
        out.append(line)
    return "\n".join(out).strip()


def parse_meta(text: str) -> tuple[int, str, int]:
    version, updated, runs = 0, "", 0
    for line in text.splitlines():
        m = META_RE.match(line.strip())
        if m:
            version, updated, runs = int(m.group(1)), m.group(2), int(m.group(3))
            break
    return version, updated, runs


def days_since(updated: str) -> int | None:
    if not updated:
        return None
    try:
        return (date.today() - datetime.fromisoformat(updated).date()).days
    except ValueError:
        return None


# ---------------------------------------------------------------- 压缩

def dedupe(items: list[str]) -> tuple[list[str], int]:
    seen, out = set(), []
    for item in items:
        key = re.sub(r"\s", "", item)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out, len(items) - len(out)


def trim_section(items: list[str], cap: int) -> tuple[list[str], int]:
    """保留前 cap 条（分区按新→旧排列），被删条数并入一条归档记录。"""
    real = [x for x in items if not ARCHIVE_RE.match(x)]
    dropped = max(0, len(real) - cap)
    if dropped:
        real = real[:cap]
        real.append(f"归档{SEP}压缩 {dropped} 条较早记录")
    return real, dropped


def apply_limits(sections: dict) -> tuple[dict, dict]:
    """执行去重、分区限容、总容量兜底，返回 (结果, 统计)。"""
    stats = {"deduped": 0, "trimmed": 0, "budget_dropped": 0}
    for key in SEC_KEYS:
        items, removed = dedupe(sections[key])
        stats["deduped"] += removed
        items, dropped = trim_section(items, CAPS[key])
        stats["trimmed"] += dropped
        sections[key] = items

    while char_count(render_body(sections)) > MAX_CHARS:
        victim = next((k for k in DROP_ORDER if len([x for x in sections[k] if not ARCHIVE_RE.match(x)]) > 1), None)
        if victim is None:
            break
        items = sections[victim]
        real = [x for x in items if not ARCHIVE_RE.match(x)]
        real.pop()
        arch = [x for x in items if ARCHIVE_RE.match(x)]
        prev = int(ARCHIVE_RE.match(arch[0]).group(1)) if arch else 0
        real.append(f"归档{SEP}压缩 {prev + 1} 条较早记录")
        sections[victim] = real
        stats["budget_dropped"] += 1
    return sections, stats


# ---------------------------------------------------------------- 读写

def build_document(body: str, version: int, runs: int, updated: str | None = None) -> str:
    updated = updated or today()
    size = char_count(body)
    head = (
        "# 学情档案\n\n"
        f"> 版本 {version} {SEP} 更新 {updated} {SEP} 累计分析 {runs} 次 {SEP} 容量 {size}/{MAX_CHARS} 字\n"
        f"> 本文件由「教学-学情分析」维护：每次分析后整体重写，不追加；写法见 references/xueqing-spec.md。\n\n"
    )
    return head + body


def read_file(path: Path) -> str:
    if not path.exists():
        die(f"找不到学情档案：{path}。先运行 init 创建。", 1)
    return path.read_text(encoding="utf-8-sig")


def write_file(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    bak = path.with_name("xueqing.bak.md")
    bak.write_text(path.read_text(encoding="utf-8-sig"), encoding="utf-8")
    return bak


# ---------------------------------------------------------------- 子命令

def cmd_init(args) -> int:
    path: Path = args.path
    if path.exists() and not args.force:
        print(f"档案已存在，未覆盖：{path}")
        return 0
    sections = {k: [] for k in SEC_KEYS}
    body = render_body(sections)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_file(path, build_document(body, 1, 0))
    print(f"已创建：{path}")
    print("接着用 save 写入第一次分析的精炼稿；分区写法见 references/xueqing-spec.md。")
    return 0


def cmd_load(args) -> int:
    path: Path = args.path
    text = read_file(path)
    version, updated, runs = parse_meta(text)
    body = body_of(text)
    sections, errors, _ = parse_text(text)
    age = days_since(updated)
    size = char_count(render_body(sections))

    if args.json:
        print(json.dumps({
            "path": str(path), "version": version, "updated": updated, "runs": runs,
            "chars": size, "max_chars": MAX_CHARS, "age_days": age,
            "sections": sections, "errors": errors,
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"档案：{path}")
    print(f"版本 {version} {SEP} 更新 {updated or '未记录'}"
          f"{'' if age is None else f'（{age} 天前）'} {SEP} 累计分析 {runs} 次 {SEP} 容量 {size}/{MAX_CHARS} 字")
    if age is not None and age > STALE_DAYS:
        print(f"[提示] 档案已 {age} 天未更新，先确认上次分析之后是否还有考试或教学调整。")
    if errors:
        print(f"[提示] 档案存在 {len(errors)} 处结构问题，运行 check 查看；写入前需先修复。")
    print("─" * 48)
    print(body.strip())
    return 0


def cmd_save(args) -> int:
    path: Path = args.path
    draft = Path(args.input)
    if not draft.exists():
        die(f"找不到精炼稿：{draft}", 1)
    incoming = draft.read_text(encoding="utf-8-sig")

    sections, errors, warnings = parse_text(incoming)
    for w in warnings:
        print(f"[提示] {w}")
    if errors:
        print("[未写入] 精炼稿结构不符合要求：", file=sys.stderr)
        for e in errors:
            print(f"  - {e}", file=sys.stderr)
        return 1

    before = 0
    version, _, runs = 0, "", 0
    if path.exists():
        old_text = path.read_text(encoding="utf-8-sig")
        version, _, runs = parse_meta(old_text)
        old_sections, _, _ = parse_text(old_text)
        before = len([x for k in SEC_KEYS for x in old_sections[k]])

    sections, stats = apply_limits(sections)
    body = render_body(sections)
    if char_count(body) > MAX_CHARS:
        print(f"[未写入] 压缩后仍超出容量上限 {MAX_CHARS} 字，请先合并条目。", file=sys.stderr)
        return 1

    after = sum(len(sections[k]) for k in SEC_KEYS)
    # 空骨架的首次写入仍记为第 1 版
    new_version = 1 if (version <= 1 and runs == 0 and before == 0) else version + 1
    new_runs = runs if args.no_count else runs + 1
    document = build_document(body, new_version, new_runs)

    if args.dry_run:
        print(f"[试运行] 校验通过，将写入 {new_version} 版；条目 {before} → {after}；"
              f"容量 {char_count(body)}/{MAX_CHARS} 字。")
        print(f"去重 {stats['deduped']} 条，分区限容 {stats['trimmed']} 条，"
              f"容量兜底 {stats['budget_dropped']} 条。")
        return 0

    path.parent.mkdir(parents=True, exist_ok=True)
    bak = backup(path)
    try:
        write_file(path, document)
    except PermissionError:
        die(f"没有写入权限：{path}。用 --path 指向可写位置，或把档案目录挂载为可写。", 1)

    print(f"已写入 {path}")
    print(f"版本 {new_version} {SEP} 累计分析 {new_runs} 次 {SEP} 条目 {before} → {after} {SEP} "
          f"容量 {char_count(body)}/{MAX_CHARS} 字")
    if stats["deduped"] or stats["trimmed"] or stats["budget_dropped"]:
        print(f"本轮压缩：去重 {stats['deduped']} 条，分区限容 {stats['trimmed']} 条，"
              f"容量兜底 {stats['budget_dropped']} 条。")
    if bak:
        print(f"上一版备份：{bak}")
    return 0


def cmd_compact(args) -> int:
    path: Path = args.path
    text = read_file(path)
    sections, errors, _ = parse_text(text)
    if errors:
        for e in errors:
            print(f"[错误] {e}", file=sys.stderr)
        return 1
    sections, stats = apply_limits(sections)
    body = render_body(sections)
    if char_count(body) > MAX_CHARS:
        print(f"[错误] 压缩后仍超出 {MAX_CHARS} 字。", file=sys.stderr)
        return 1

    old_body = render_body(parse_text(text)[0])
    if old_body == body:
        print("档案已在容量与分区上限内，无需压缩。")
        return 0

    version, updated, runs = parse_meta(text)
    if args.dry_run:
        print(f"[试运行] 将压缩：去重 {stats['deduped']} 条，限容 {stats['trimmed']} 条，"
              f"容量兜底 {stats['budget_dropped']} 条；{char_count(old_body)} → {char_count(body)} 字。")
        return 0
    bak = backup(path)
    write_file(path, build_document(body, version + 1, runs, updated or today()))
    print(f"已压缩：{char_count(old_body)} → {char_count(body)} 字；"
          f"去重 {stats['deduped']} 条，限容 {stats['trimmed']} 条，容量兜底 {stats['budget_dropped']} 条。")
    if bak:
        print(f"上一版备份：{bak}")
    return 0


def cmd_check(args) -> int:
    path: Path = args.path
    text = read_file(path)
    sections, errors, warnings = parse_text(text)
    version, updated, runs = parse_meta(text)
    body = render_body(sections)
    size = char_count(body)

    print(f"档案：{path}")
    print(f"版本 {version} {SEP} 更新 {updated or '未记录'} {SEP} 累计分析 {runs} 次")

    problems = list(errors)
    for sec in SECTIONS:
        items = [x for x in sections[sec["key"]] if not ARCHIVE_RE.match(x)]
        flag = "超限" if len(items) > sec["cap"] else "ok"
        print(f"  {sec['key']}：{len(items)}/{sec['cap']} 条（{flag}）")
        if len(items) > sec["cap"]:
            problems.append(f"分区「{sec['key']}」超出上限 {sec['cap']} 条，运行 compact 压缩")
        if not items:
            warnings.append(f"分区「{sec['key']}」为空")
    print(f"  容量：{size}/{MAX_CHARS} 字")
    if size > MAX_CHARS:
        problems.append(f"容量超出 {MAX_CHARS} 字，运行 compact 压缩")

    age = days_since(updated)
    if age is None:
        warnings.append("版本信息缺失，save 时会重新生成")
    elif age > STALE_DAYS:
        warnings.append(f"档案已 {age} 天未更新")

    for w in warnings:
        print(f"[提示] {w}")
    if problems:
        for p in problems:
            print(f"[问题] {p}", file=sys.stderr)
        return 1
    print("结构、分区与容量均通过。")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="学情档案（xueqing.md）维护")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--path", type=Path, default=DEFAULT_PATH)
        p.set_defaults(func=fn)
        return p

    p = add("init", cmd_init, "创建档案骨架")
    p.add_argument("--force", action="store_true", help="覆盖已有档案")

    p = add("load", cmd_load, "读取档案（分析前用）")
    p.add_argument("--json", action="store_true", help="输出 JSON")

    p = add("save", cmd_save, "写入精炼稿（分析后用）")
    p.add_argument("--input", required=True, help="本轮重写的完整档案正文")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-count", action="store_true", help="不计入累计分析次数")

    p = add("compact", cmd_compact, "按分区与容量上限压缩")
    p.add_argument("--dry-run", action="store_true")

    add("check", cmd_check, "校验结构与容量")

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())