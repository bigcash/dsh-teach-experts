#!/usr/bin/env python
"""学情数据计算：把成绩表算成可引用的指标，输出 metrics.json 与数据摘要。

用法：
    # 只有总分
    python analyze.py --scores 期中成绩.csv --full-score 120 --name 期中考试 --date 2026-11-05

    # 有逐题得分（推荐，能算知识点与区分度）
    python analyze.py --scores 期中成绩.csv --paper 试卷结构.csv --full-score 120 \
        --name 期中考试 --date 2026-11-05 --out 学情分析/2026-11-05-期中

    # 多科一张表
    python analyze.py --scores 月考成绩.csv --subject-full "语文:120,数学:120,英语:120" \
        --name 十月月考 --date 2026-10-28

选项：
    --history 上次/metrics.json   与上一次分析对比
    --mode auto|total|questions|subjects
    --anonymize                   输出名单用序号代替姓名
    --lines "pass=0.6,good=0.75,excellent=0.85,low=0.4"

退出码：0 成功；1 数据无法分析；2 参数或格式错误
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

NAME_KEYS = ("姓名", "学生姓名", "学生", "name")
CLASS_KEYS = ("班级", "班", "class")
ID_KEYS = ("考号", "学号", "编号", "student_id", "id")
TOTAL_KEYS = ("总分", "总成绩", "合计", "total")
SUBJECT_NAMES = ("语文", "数学", "英语", "物理", "化学", "生物", "生物学", "历史", "地理",
                 "政治", "道德与法治", "道法", "科学", "信息科技", "信息技术", "技术",
                 "体育", "音乐", "美术")
PAPER_KEYS = {
    "id": ("题号", "题目", "小题", "qid", "no", "id"),
    "max": ("满分", "分值", "max", "score"),
    "type": ("题型", "类型", "type"),
    "knowledge": ("知识点", "考点", "内容", "knowledge"),
    "level": ("认知层次", "能力层级", "层次", "level"),
}
DEFAULT_LINES = {"low": 0.4, "pass": 0.6, "good": 0.75, "excellent": 0.85}
BAND_NAMES = ["低分", "待及格", "及格", "良好", "优秀"]
MODE_CN = {"total": "总分", "questions": "逐题得分", "subjects": "分科得分"}


def die(msg: str, code: int = 2):
    print(f"[错误] {msg}", file=sys.stderr)
    raise SystemExit(code)


def to_num(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("％", "%")
    if not s or s in {"-", "—", "/", "\\", "缺考", "缺", "未考", "无"}:
        return None
    if s.endswith("%"):
        try:
            return float(s[:-1]) / 100
        except ValueError:
            return None
    s = s.replace("分", "")
    try:
        return float(s)
    except ValueError:
        return None


def read_table(path: Path):
    if not path.exists():
        die(f"找不到文件：{path}", 1)
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        try:
            import openpyxl  # type: ignore
        except ImportError:
            die("读取 xlsx 需要 openpyxl：python -m pip install openpyxl；或把表格另存为 CSV。", 2)
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            die(f"表格为空：{path}", 1)
        header = [str(c).strip() if c is not None else "" for c in rows[0]]
        out = [dict(zip(header, r)) for r in rows[1:] if any(v is not None and str(v).strip() for v in r)]
        return header, out

    for enc in ("utf-8-sig", "gb18030"):
        try:
            with open(path, newline="", encoding=enc) as f:
                reader = csv.DictReader(f)
                header = [(h or "").strip() for h in (reader.fieldnames or [])]
                out = []
                for row in reader:
                    item = {}
                    for k, v in row.items():
                        if k:
                            item[k.strip()] = v.strip() if isinstance(v, str) else v
                    out.append(item)
            return header, out
        except UnicodeDecodeError:
            continue
    die(f"无法识别编码：{path}（请另存为 UTF-8 或 GBK 的 CSV）", 2)


def find_col(header, keys, exclude=()):
    for key in keys:
        for h in header:
            if h and h not in exclude and h.lower() == key.lower():
                return h
    for key in keys:
        for h in header:
            if h and h not in exclude and key.lower() in h.lower():
                return h
    return None


def split_knowledge(v) -> list[str]:
    if v is None:
        return []
    s = str(v).strip()
    if not s:
        return []
    return [x.strip() for x in re.split(r"[、,，;；/|]", s) if x.strip()]


def read_paper(path: Path) -> dict:
    header, rows = read_table(path)
    qid_col = find_col(header, PAPER_KEYS["id"])
    max_col = find_col(header, PAPER_KEYS["max"])
    if not qid_col or not max_col:
        die("试卷结构表需要「题号」和「满分」两列", 2)
    type_col = find_col(header, PAPER_KEYS["type"])
    know_col = find_col(header, PAPER_KEYS["knowledge"])
    level_col = find_col(header, PAPER_KEYS["level"])
    paper = {}
    for r in rows:
        qid = str(r.get(qid_col) or "").strip()
        if not qid:
            continue
        max_score = to_num(r.get(max_col))
        if not max_score or max_score <= 0:
            die(f"试卷结构里「{qid}」的满分无效", 2)
        paper[qid] = {
            "max": max_score,
            "type": str(r.get(type_col) or "").strip() if type_col else "",
            "knowledge": split_knowledge(r.get(know_col)) if know_col else [],
            "level": str(r.get(level_col) or "").strip() if level_col else "",
        }
    if not paper:
        die("试卷结构表没有有效题目", 2)
    return paper


def parse_full_score(raw):
    """支持 120 或 语文:120,数学:120 两种写法。"""
    if raw is None:
        return None
    s = str(raw).strip()
    if ":" in s or "：" in s:
        out = {}
        for part in re.split(r"[,，;；]", s):
            if not part.strip():
                continue
            kv = re.split(r"[:：]", part, maxsplit=1)
            if len(kv) != 2:
                die(f"满分写法无法识别：{part}", 2)
            val = to_num(kv[1])
            if not val or val <= 0:
                die(f"满分写法无法识别：{part}", 2)
            out[kv[0].strip()] = val
        return out
    val = to_num(s)
    if not val or val <= 0:
        die(f"满分无法识别：{raw}", 2)
    return val


def parse_lines(raw: str) -> dict:
    if not raw:
        return dict(DEFAULT_LINES)
    lines = dict(DEFAULT_LINES)
    alias = {"低分": "low", "及格": "pass", "良好": "good", "优秀": "excellent"}
    for part in re.split(r"[,，;；]", raw):
        if not part.strip():
            continue
        if "=" not in part:
            die(f"分数线写法应为 pass=0.6，收到：{part}", 2)
        k, v = part.split("=", 1)
        key = k.strip()
        key = alias.get(key, key)
        if key not in lines:
            die(f"未知分数线：{k}", 2)
        val = to_num(v)
        if val is None or not 0 < val <= 1:
            die(f"分数线应为满分比例（0~1）：{part}", 2)
        lines[key] = val
    order = [lines["low"], lines["pass"], lines["good"], lines["excellent"]]
    if order != sorted(order):
        die("分数线顺序应为 low < pass < good < excellent", 2)
    return lines


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def median(xs):
    if not xs:
        return None
    s = sorted(xs)
    mid = len(s) // 2
    return s[mid] if len(s) % 2 else (s[mid - 1] + s[mid]) / 2


def pstd(xs):
    if len(xs) < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def f1(x, nd=1, suffix=""):
    if x is None:
        return "—"
    return f"{x:.{nd}f}{suffix}"


def pct(x, nd=1):
    return "—" if x is None else f"{x * 100:.{nd}f}%"


def pdiff(x):
    return "—" if x is None else f"{x * 100:+.1f} 个百分点"


def band_of(rate, lines):
    if rate < lines["low"]:
        return "低分"
    if rate < lines["pass"]:
        return "待及格"
    if rate < lines["good"]:
        return "及格"
    if rate < lines["excellent"]:
        return "良好"
    return "优秀"


def shape_of(overall, full):
    low, exc = overall["low_rate"], overall["excellent_rate"]
    if low >= 0.25 and exc >= 0.25:
        return "两端分化：高分与低分同时集中，中间层被挤压"
    if full and overall["std"] / full >= 0.18:
        return "离散偏大：班内水平差距明显，统一进度会顾此失彼"
    if overall["pass_rate"] < 0.5:
        return "重心偏低：过半学生未达及格线，先补基础再谈拔高"
    if low >= 0.3:
        return "低分面偏大：未达标群体是主要矛盾"
    if exc >= 0.35:
        return "高分偏厚：整体掌握较好，重点是拔高与个别补漏"
    mid = sum(b["pct"] for b in overall["bands"] if b["name"] in ("及格", "良好"))
    if mid >= 55:
        return "中段集中：多数学生处于及格到良好之间，提升空间在向上一层"
    return "分布较均衡：无明显断层"


def verdict_of(rate, d):
    if rate is None:
        return "数据不足"
    if rate < 0.5:
        if d is not None and d < 0.2:
            return "全班性缺口：需重讲并补前置"
        if d is not None and d >= 0.3:
            return "差异极大：先查方法与审题，再分层补"
        return "严重薄弱：安排专题课"
    if rate < 0.75:
        if d is not None and d >= 0.3:
            return "分层明显：分层推进，不齐步走"
        return "薄弱：专题讲评+变式练习"
    if d is not None and d < 0.2:
        return "多数已掌握：个别面批即可"
    return "基本掌握：随堂巩固"


def resolve_mode(args, numeric, total_col, paper):
    if args.mode != "auto":
        return args.mode
    if paper is not None:
        return "questions"
    if args.subject_full and isinstance(parse_full_score(args.subject_full), dict):
        return "subjects"
    if any(c in SUBJECT_NAMES for c in numeric):
        return "subjects"
    if total_col:
        return "total"
    if len(numeric) >= 2:
        return "questions"
    return "total"


def main() -> int:
    ap = argparse.ArgumentParser(description="学情数据计算")
    ap.add_argument("--scores", required=True, help="成绩表（CSV/XLSX）")
    ap.add_argument("--paper", help="试卷结构表（题号、满分、题型、知识点、认知层次）")
    ap.add_argument("--name", default="本次考试", help="考试名称")
    ap.add_argument("--date", default=date.today().isoformat(), help="考试日期 YYYY-MM-DD")
    ap.add_argument("--subject", default="", help="科目（单科）")
    ap.add_argument("--scope", default="", help="范围，如 九(2) 或 九年级")
    ap.add_argument("--full-score", dest="full_score", help="满分，或 科目:满分,科目:满分")
    ap.add_argument("--subject-full", dest="subject_full", help="多科满分，如 语文:120,数学:120")
    ap.add_argument("--mode", choices=["auto", "total", "questions", "subjects"], default="auto")
    ap.add_argument("--lines", default="", help="分数线，如 pass=0.6,excellent=0.85")
    ap.add_argument("--history", help="上一次的 metrics.json")
    ap.add_argument("--out", help="输出目录")
    ap.add_argument("--anonymize", action="store_true", help="名单用序号代替姓名")
    ap.add_argument("--min-n", dest="min_n", type=int, default=20, help="区分度可信的最小样本量")
    args = ap.parse_args()

    lines = parse_lines(args.lines)
    header, rows = read_table(Path(args.scores))
    if not rows:
        die("成绩表没有数据行", 1)

    name_col = find_col(header, NAME_KEYS)
    class_col = find_col(header, CLASS_KEYS)
    id_col = find_col(header, ID_KEYS)
    total_col = find_col(header, TOTAL_KEYS)
    if not name_col and not id_col:
        die("成绩表缺少「姓名」或「考号」列", 2)

    meta_cols = {c for c in (name_col, class_col, id_col, total_col) if c}
    numeric = [h for h in header if h and h not in meta_cols
               and any(to_num(r.get(h)) is not None for r in rows)]
    paper = read_paper(Path(args.paper)) if args.paper else None
    mode = resolve_mode(args, numeric, total_col, paper)

    warnings: list[str] = []

    if mode == "questions":
        if paper is None:
            die("逐题模式需要 --paper 提供每题满分；只有总分时用 --mode total", 2)
        item_ids = [c for c in numeric if c in paper]
        if not item_ids:
            die("成绩表没有可与试卷结构对应的题号列；只有总分时去掉 --paper 并加 --mode total", 1)
        unknown = [c for c in item_ids if c not in paper]
        if unknown:
            die("以下列没有对应的试卷结构：" + "、".join(unknown), 1)
        missing = [q for q in paper if q not in item_ids]
        if missing:
            warnings.append("试卷结构中有题目未出现在成绩表：" + "、".join(missing))
        max_map = {q: paper[q]["max"] for q in item_ids}
    elif mode == "subjects":
        full_map = parse_full_score(args.subject_full or args.full_score)
        if isinstance(full_map, dict):
            item_ids = [c for c in numeric if c in full_map]
            if not item_ids:
                die("成绩表的科目列与 --subject-full 的科目对不上", 1)
            max_map = {c: full_map[c] for c in item_ids}
        else:
            item_ids = numeric
            if not full_map:
                die("多科模式需要 --subject-full 给出各科满分", 2)
            if len(item_ids) > 1:
                die("多科模式需要 --subject-full 分别给出各科满分", 2)
            max_map = {c: full_map for c in item_ids}
    else:
        item_ids = []
        max_map = {}
        full_value = parse_full_score(args.full_score)
        if isinstance(full_value, dict):
            die("只有总分时 --full-score 应为一个数字", 2)
        if not full_value:
            die("只有总分时需要 --full-score 给出满分", 2)

    if mode == "questions":
        paper_sum = sum(max_map.values())
        given = parse_full_score(args.full_score)
        if isinstance(given, dict):
            die("逐题模式 --full-score 应为一个数字（或省略，按试卷结构求和）", 2)
        if given and abs(given - paper_sum) > 0.01:
            warnings.append(f"--full-score={given:g} 与试卷结构合计 {paper_sum:g} 不一致，按试卷结构计算")
        full = paper_sum
    elif mode == "subjects":
        full = sum(max_map.values())
    else:
        full = parse_full_score(args.full_score)

    students, skipped = [], 0
    for r in rows:
        name = str(r.get(name_col) or "").strip() if name_col else ""
        sid = str(r.get(id_col) or "").strip() if id_col else ""
        if not name and not sid:
            skipped += 1
            continue
        scores = {item: to_num(r.get(item)) for item in item_ids}
        given_total = to_num(r.get(total_col)) if total_col else None
        known = [v for v in scores.values() if v is not None]
        total = given_total if given_total is not None else (sum(known) if known else None)
        absent = total is None
        student = {
            "name": name or sid,
            "class": str(r.get(class_col) or "").strip() if class_col else "",
            "id": sid,
            "scores": scores,
            "total": total,
            "absent": absent,
            "rate": None,
            "band": "",
            "rank": None,
        }
        if absent:
            students.append(student)
            continue
        if known and total_col and abs(sum(known) - total) > 0.01 and mode != "total":
            warnings.append(f"{student['name']}：总分 {total:g} 与分项合计 {sum(known):g} 不一致")
        student["rate"] = total / full
        student["band"] = band_of(student["rate"], lines)
        students.append(student)

    valid = [s for s in students if not s["absent"]]
    absent = len(students) - len(valid)
    if not valid:
        die("没有可分析的成绩（全部缺考或分数为空）", 1)
    if skipped:
        warnings.append(f"跳过 {skipped} 行无姓名/考号的数据")

    totals = [s["total"] for s in valid]
    rates = [s["rate"] for s in valid]
    overall = {
        "n": len(valid),
        "absent": absent,
        "full_score": full,
        "mean": mean(totals),
        "median": median(totals),
        "std": pstd(totals),
        "max": max(totals),
        "min": min(totals),
        "score_rate": sum(totals) / (full * len(valid)),
        "pass_rate": sum(1 for r in rates if r >= lines["pass"]) / len(rates),
        "good_rate": sum(1 for r in rates if r >= lines["good"]) / len(rates),
        "excellent_rate": sum(1 for r in rates if r >= lines["excellent"]) / len(rates),
        "low_rate": sum(1 for r in rates if r < lines["low"]) / len(rates),
        "lines": dict(lines),
    }

    boundaries = [0, lines["low"], lines["pass"], lines["good"], lines["excellent"], 1.0]
    bands = []
    for i, name in enumerate(BAND_NAMES):
        lo, hi = boundaries[i], boundaries[i + 1]
        count = sum(1 for s in valid if band_of(s["rate"], lines) == name)
        bands.append({"name": name, "low": lo, "high": hi, "n": count, "pct": count / len(valid) * 100})
    overall["bands"] = bands
    overall["shape"] = shape_of(overall, full)

    # 排名（同分同名次）
    ranked = sorted(valid, key=lambda s: s["total"], reverse=True)
    prev, rank = None, 0
    for i, s in enumerate(ranked, 1):
        if prev is None or abs(s["total"] - prev) > 1e-9:
            rank = i
        s["rank"] = rank
        prev = s["total"]

    # 逐题 / 分科指标
    items = []
    for item in item_ids:
        mx = max_map[item]
        pairs = [(s["scores"].get(item), s["total"]) for s in valid if s["scores"].get(item) is not None]
        vals = [p[0] for p in pairs]
        answered = len(vals)
        item = {
            "id": item,
            "max": mx,
            "type": paper[item]["type"] if mode == "questions" else "",
            "level": paper[item]["level"] if mode == "questions" else "",
            "knowledge": paper[item]["knowledge"] if mode == "questions" else [item],
            "answered": answered,
            "mean": mean(vals),
            "rate": (sum(vals) / (mx * answered)) if answered else None,
            "zero_n": sum(1 for v in vals if v == 0),
            "full_n": sum(1 for v in vals if abs(v - mx) < 1e-9),
            "discrimination": None,
        }
        if answered < len(valid):
            item["missing_n"] = len(valid) - answered
        items.append(item)

    if mode == "questions" and len(valid) >= 6:
        k = max(1, int(round(len(valid) * 0.27)))
        top = ranked[:k]
        bottom = ranked[-k:]
        for item in items:
            tv = [s["scores"].get(item["id"]) for s in top if s["scores"].get(item["id"]) is not None]
            bv = [s["scores"].get(item["id"]) for s in bottom if s["scores"].get(item["id"]) is not None]
            if tv and bv:
                item["discrimination"] = (mean(tv) - mean(bv)) / item["max"]

    # 知识点
    knowledge = {}
    for item in items:
        for kp in item["knowledge"] or ["未标注"]:
            slot = knowledge.setdefault(kp, {"name": kp, "max": 0.0, "scored": 0.0, "items": [], "ds": []})
            if item["rate"] is None:
                continue
            slot["max"] += item["max"] * item["answered"]
            slot["scored"] += item["max"] * item["rate"] * item["answered"]
            slot["items"].append(item["id"])
            if item["discrimination"] is not None:
                slot["ds"].append(item["discrimination"])
    knowledge_list = []
    for kp, slot in knowledge.items():
        rate = slot["scored"] / slot["max"] if slot["max"] else None
        d = mean(slot["ds"]) if slot["ds"] else None
        knowledge_list.append({
            "name": kp, "items": slot["items"], "rate": rate,
            "avg_discrimination": d, "verdict": verdict_of(rate, d),
        })
    knowledge_list.sort(key=lambda x: (x["rate"] is None, x["rate"] if x["rate"] is not None else 1))

    # 临界生
    critical = {"pass": [], "excellent": []}
    margin = 0.05 * full
    for s in valid:
        for key, label in (("pass", "及格"), ("excellent", "优秀")):
            gap = lines[key] * full - s["total"]
            if 0 < gap <= margin:
                critical[key].append({"name": s["name"], "total": s["total"],
                                      "gap": gap, "label": label})
    for key in critical:
        critical[key].sort(key=lambda x: x["gap"])

    # 与上次对比
    history = None
    if args.history:
        hp = Path(args.history)
        if not hp.exists():
            warnings.append(f"找不到历史指标 {hp}，本次不做对比")
        else:
            old = json.loads(hp.read_text(encoding="utf-8-sig"))
            old_overall = old.get("overall", {})
            history = {
                "source": str(hp),
                "date": old.get("meta", {}).get("date", ""),
                "rate_diff": (overall["score_rate"] - old_overall["score_rate"])
                if old_overall.get("score_rate") is not None else None,
                "pass_diff": (overall["pass_rate"] - old_overall["pass_rate"])
                if old_overall.get("pass_rate") is not None else None,
                "low_diff": (overall["low_rate"] - old_overall["low_rate"])
                if old_overall.get("low_rate") is not None else None,
                "knowledge": [],
                "students": [],
            }
            old_kp = {x["name"]: x for x in old.get("knowledge", [])}
            for kp in knowledge_list:
                old_item = old_kp.get(kp["name"])
                if old_item and old_item.get("rate") is not None and kp["rate"] is not None:
                    history["knowledge"].append({
                        "name": kp["name"],
                        "diff": kp["rate"] - old_item["rate"],
                        "now": kp["rate"], "before": old_item["rate"],
                    })
            history["knowledge"].sort(key=lambda x: x["diff"])
            old_students = {s.get("id") or s.get("name"): s for s in old.get("students", [])}
            for s in valid:
                old_student = old_students.get(s["id"] or s["name"])
                if old_student and old_student.get("rate") is not None:
                    diff = s["rate"] - old_student["rate"]
                    if abs(diff) >= 0.1:
                        history["students"].append({"name": s["name"], "diff": diff, "now": s["rate"]})
            history["students"].sort(key=lambda x: x["diff"])

    if len(valid) < args.min_n:
        if mode == "questions":
            warnings.append(f"有效样本 {len(valid)} 人少于 {args.min_n} 人，区分度只作参考，不作结论依据")
        else:
            warnings.append(f"有效样本 {len(valid)} 人偏少，指标波动大，百分比只作参考")
    if mode == "total":
        warnings.append("只有总分：不能做知识点、题型、区分度分析")
    for item in items:
        if item.get("missing_n"):
            warnings.append(f"{item['id']} 有 {item['missing_n']} 人分数缺失，得分率按有效作答人数计算")

    if args.anonymize:
        for i, s in enumerate(students, 1):
            s["name"] = f"学生{i:02d}"
        for group in critical.values():
            for i, c in enumerate(group, 1):
                c["name"] = f"学生{i:02d}"

    classes = sorted({s["class"] for s in students if s["class"]})
    scope = args.scope or ("、".join(classes) if classes else "")

    metrics = {
        "meta": {
            "exam": args.name,
            "date": args.date,
            "subject": args.subject,
            "scope": scope,
            "mode": mode,
            "mode_cn": MODE_CN[mode],
            "scores_file": str(Path(args.scores).resolve()),
            "paper_file": str(Path(args.paper).resolve()) if args.paper else "",
            "generated_at": date.today().isoformat(),
            "anonymized": bool(args.anonymize),
        },
        "overall": overall,
        "items": items,
        "knowledge": knowledge_list,
        "students": students,
        "critical": critical,
        "history": history,
        "warnings": warnings,
    }

    out_dir = Path(args.out) if args.out else Path.cwd() / "学情分析" / f"{args.date}-{args.name}"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "-", args.name)
    json_path = out_dir / "metrics.json"
    md_path = out_dir / f"{safe}-数据摘要.md"
    json_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")

    lines_md = render_md(metrics)
    md_path.write_text(lines_md, encoding="utf-8")

    print(f"已输出：{json_path}")
    print(f"已输出：{md_path}")
    print(f"样本 {len(valid)} 人（缺考 {absent}）｜得分率 {pct(overall['score_rate'])}｜"
          f"及格率 {pct(overall['pass_rate'])}｜{overall['shape']}")
    if warnings:
        print(f"数据提示 {len(warnings)} 条，见 metrics.json 的 warnings")
    return 0


def render_md(m: dict) -> str:
    meta, o = m["meta"], m["overall"]
    title = f"# 学情数据摘要{('｜' + meta['exam']) if meta['exam'] else ''}"
    table_label = "题" if meta["mode"] == "questions" else "学科"
    out = [
        title, "",
        f"> 范围：{meta['scope'] or '—'}｜科目：{meta['subject'] or '—'}｜满分：{o['full_score']:g}｜"
        f"粒度：{meta['mode_cn']}｜生成：{meta['generated_at']}",
        "",
        "## 核心指标", "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| 参考人数 | {o['n']} 人（缺考 {o['absent']}） |",
        f"| 平均分 | {f1(o['mean'])} / {o['full_score']:g} |",
        f"| 中位数 | {f1(o['median'])} |",
        f"| 最高 / 最低 | {f1(o['max'])} / {f1(o['min'])} |",
        f"| 得分率 | {pct(o['score_rate'])} |",
        f"| 标准差 | {f1(o['std'])} |",
        f"| 及格率 | {pct(o['pass_rate'])} |",
        f"| 良好率 | {pct(o['good_rate'])} |",
        f"| 优秀率 | {pct(o['excellent_rate'])} |",
        f"| 低分率 | {pct(o['low_rate'])} |",
        "",
        f"形态判断：**{o['shape']}**", "",
        "## 分档结构", "",
        "| 档位 | 分数区间 | 人数 | 占比 |",
        "|---|---|---|---|",
    ]
    for b in o["bands"]:
        lo, hi = pct(b["low"], 0), pct(b["high"], 0)
        out.append(f"| {b['name']} | {lo}–{hi} | {b['n']} | {b['pct']:.1f}% |")

    if m["items"]:
        with_d = meta["mode"] == "questions"
        head = f"| {table_label} | 得分率 | 区分度 | 判断 |" if with_d else f"| {table_label} | 得分率 | 判断 |"
        out += ["", f"## 得分率最低的{table_label}", "", head,
                "|---|---|---|---|" if with_d else "|---|---|---|"]
        ranked_items = sorted([x for x in m["items"] if x["rate"] is not None], key=lambda x: x["rate"])
        for item in ranked_items[:12]:
            if with_d:
                out.append(f"| {item['id']} | {pct(item['rate'])} | {f1(item['discrimination'], 2)} | "
                           f"{verdict_of(item['rate'], item['discrimination'])} |")
            else:
                out.append(f"| {item['id']} | {pct(item['rate'])} | {verdict_of(item['rate'], None)} |")
        if len(ranked_items) > 12:
            out.append(f"\n其余 {len(ranked_items) - 12} 项见 metrics.json 的 items。")

    if meta["mode"] == "questions" and m["knowledge"]:
        out += ["", "## 知识点", "",
                "| 知识点 | 得分率 | 区分度 | 判断 |", "|---|---|---|---|"]
        for kp in m["knowledge"][:12]:
            out.append(f"| {kp['name']} | {pct(kp['rate'])} | {f1(kp['avg_discrimination'], 2)} | {kp['verdict']} |")

    if m["critical"]["pass"] or m["critical"]["excellent"]:
        out += ["", "## 临界生", ""]
        for key, label in (("pass", "及格"), ("excellent", "优秀")):
            group = m["critical"][key]
            if group:
                names = "、".join(f"{c['name']}（{f1(c['gap'])} 分）" for c in group[:10])
                more = f" 等 {len(group)} 人" if len(group) > 10 else ""
                out.append(f"- {label}临界：{names}{more}")

    h = m.get("history")
    if h:
        out += ["", "## 与上次对比", "",
                f"- 得分率：{pdiff(h['rate_diff'])}",
                f"- 及格率：{pdiff(h['pass_diff'])}",
                f"- 低分率：{pdiff(h['low_diff'])}"]
        if h["knowledge"]:
            down = [k for k in h["knowledge"] if k["diff"] < 0][:3]
            up = [k for k in h["knowledge"] if k["diff"] > 0][-3:]
            if down:
                out.append("- 下滑知识点：" + "、".join(f"{k['name']}（{pdiff(k['diff'])}）" for k in down))
            if up:
                out.append("- 上升知识点：" + "、".join(f"{k['name']}（{pdiff(k['diff'])}）" for k in up))
        if h["students"]:
            down = [s for s in h["students"] if s["diff"] < 0][:3]
            if down:
                out.append("- 明显下滑：" + "、".join(f"{s['name']}（{pdiff(s['diff'])}）" for s in down))

    if m["warnings"]:
        out += ["", "## 数据质量提示", ""]
        for w in m["warnings"]:
            out.append(f"- {w}")

    out += ["", "---", "",
            "数字以 metrics.json 为准；写报告时直接引用，不要另算。推断结论须标注证据来源。"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())