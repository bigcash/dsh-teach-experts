#!/usr/bin/env python3
"""学生评语检查。

用法：
    python comment_check.py 评语.csv
    python comment_check.py 评语.csv --stage 初中 --report 检查报告.md
    python comment_check.py 评语.csv --encoding big5
    python comment_check.py --text "这学期你……" --stage 小学中段

检查项：篇幅、套话、标签词、绝对化、同伴比较、分数排名、隐私、
占位符、具体场景、下一步、批量相似度与重复片段。脚本只做机械筛查，
事实真假、语气是否得体、师生关系是否适合仍需教师判断。
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

STAGE_RANGES = {
    "小学低段": (60, 120),
    "小学中段": (100, 160),
    "小学高段": (120, 180),
    "小学": (100, 180),
    "初中": (120, 250),
    "高中": (150, 300),
    "通用": (80, 300),
}

STAGE_ALIASES = {
    "小学低段": "小学低段", "小学低年级": "小学低段", "低年级": "小学低段",
    "小学中段": "小学中段", "小学中年级": "小学中段", "中年级": "小学中段",
    "小学高段": "小学高段", "小学高年级": "小学高段", "高年级": "小学高段",
    "小学": "小学", "初中": "初中", "七年级": "初中", "八年级": "初中",
    "九年级": "初中", "初一": "初中", "初二": "初中", "初三": "初中",
    "高中": "高中", "高一": "高中", "高二": "高中", "高三": "高中",
    "通用": "通用",
}

HEADER_ALIASES = {
    "student": ("学生", "學生", "姓名", "student", "name"),
    "comment": ("评语", "評語", "评语内容", "評語內容", "comment", "feedback"),
    "stage": ("学段", "學段", "年级", "年級", "stage"),
    "purpose": ("用途", "类型", "類型", "type"),
    "reader": ("主读者", "主讀者", "读者", "讀者", "reader"),
}

CLICHE = [
    (r"表现(?:良好|优秀|突出|不错)", "空泛评价"),
    (r"望(?:你)?(?:继续|今后)?(?:努力|加油|再接再厉)", "空泛勉励"),
    (r"再接再厉", "空泛勉励"),
    (r"更上一层楼", "空泛勉励"),
    (r"该生", "鉴定式称呼"),
    (r"尊敬师长", "套话"),
    (r"团结同学", "套话"),
    (r"热爱劳动", "套话"),
    (r"品学兼优", "套话"),
    (r"成绩(?:优秀|优良|优异)", "结果性评价"),
    (r"希望(?:你)?今后", "空泛勉励"),
    (r"戒骄戒躁", "套话"),
    (r"全面发展", "套话"),
]

LABELS = [
    "懒惰", "懒散", "粗心", "马虎", "不认真", "态度不端正", "态度差",
    "笨", "差生", "后进生", "问题学生", "内向", "胆小", "多动",
    "自私", "骄傲", "自大", "固执", "叛逆", "捣蛋", "调皮",
]

ABSOLUTES = ["总是", "从不", "永远", "从来", "每次", "一直", "完全", "根本", "丝毫没有", "一点都不"]

COMPARISONS = [
    r"不如", r"比不上",
    r"比[^，。；！？]{1,8}(?:强|好|优秀|认真|主动|积极|更(?:早|快|高|多|好|强))",
    r"倒数", r"第一名", r"最后一名", r"别人家的孩子", r"你看看",
]

SELF_COMPARE_MARKS = re.compile(
    r"比赛|评比|评分|分数|效率|上学期|上次|以前|过去|之前|自己|去年|开学|上一次|平时|平常|以往|原来"
)

SCORE_RANK = [
    r"第\s*\d+\s*名", r"排名", r"名次", r"年级\s*\d+\s*名", r"班级\s*\d+\s*名",
    r"\d+(?:\.\d+)?\s*分(?!钟|之)",
]

SCENE_WORDS = [
    "这学期", "上学期", "本学期", "这周", "本周", "上周", "今天", "昨天", "刚才",
    "课堂上", "课上", "上课", "课间", "早读", "午休", "放学", "作业", "试卷",
    "实验", "小组", "运动会", "值日", "阅读", "社团", "比赛", "劳动",
    "项目", "单元", "考试", "订正", "发言", "提问", "帮助", "整理",
    "记录", "准备", "讲题", "朗读", "写作", "作文", "作品", "报告", "计算", "测量", "观察",
    "查资料", "排练", "训练", "志愿服务", "班会", "家访", "黑板", "图书角",
]

ACTION_WORDS = [
    "主动", "坚持", "提前", "反复", "对比", "记录", "修改", "检查",
    "追问", "解释", "分工", "帮助", "整理", "完成", "尝试", "选择",
    "调整", "提醒", "承担", "演示", "订正", "标注", "举手", "发言",
    "复述", "画", "列", "问", "找", "计划", "对照", "圈出", "打勾",
    "写", "说", "分", "读",
]

NEXT_WORDS = [
    "下次", "接下来", "下一步", "可以试着", "不妨", "试着", "建议",
    "每天", "每节课", "这一周", "下周", "以后", "今后", "打勾", "圈出",
]
NEXT_PATTERN = re.compile(r"先[^。！？]{1,30}再")
NUM_RE = re.compile(r"\d|[一二两三四五六七八九十半]\s*(?:次|周|天|遍|段|页|行|人|组|个|分)")
PLACEHOLDER_RE = re.compile(r"【[^】]*】")

PRIVACY = [
    ("身份证号", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("固定电话", re.compile(r"(?<!\d)0\d{2,3}[-— ]?\d{7,8}(?!\d)")),
    ("邮箱", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("即时通讯账号", re.compile(r"(?:QQ|微信|wechat|vx)\s*[:：]?\s*[A-Za-z0-9_-]{5,}", re.I)),
    ("具体生日", re.compile(r"(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")),
    ("详细地址", re.compile(
        r"(?:[\u4e00-\u9fff]{2,}(?:省|市)[\u4e00-\u9fff]{2,}(?:区|县|镇|乡|街道)[\u4e00-\u9fff]{2,}(?:路|街|道|小区|村|号)"
        r"|[\u4e00-\u9fff]{2,}(?:小区|花园|公寓|苑|村|里)[\u4e00-\u9fff0-9]{0,6}(?:栋|幢|号楼|单元|室)"
        r"|(?:住|家住|住在|地址)[^，。；！？]{0,20}(?:路|街|道|小区|村|号|栋|幢|单元|室))"
    )),
]

ADVICE_MARKS = ["但", "不过", "如果", "希望", "建议", "需要", "改进", "不足", "注意"]


@dataclass
class Record:
    student: str
    comment: str
    stage_raw: str = ""
    purpose: str = ""
    reader: str = ""
    index: int = 0
    stage: str = ""
    chars: int = 0
    hanzi: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class Result:
    records: list[Record]
    batch: dict
    errors: int = 0
    warnings: int = 0
    batch_warnings: int = 0
    source: str = ""


def normalize_stage(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    if text in STAGE_ALIASES:
        return STAGE_ALIASES[text]
    compact = re.sub(r"\s+", "", text)
    for key, value in STAGE_ALIASES.items():
        if key in ("小学", "初中", "高中", "通用"):
            continue
        if key in compact:
            return value
    if "初中" in compact:
        return "初中"
    if "高中" in compact:
        return "高中"
    if re.search(r"(?:一年级|二年级|1年级|2年级|一、二年级|1-2年级|1—2年级)", compact):
        return "小学低段"
    if re.search(r"(?:三年级|四年级|3年级|4年级|三、四年级|3-4年级|3—4年级)", compact):
        return "小学中段"
    if re.search(r"(?:五年级|六年级|5年级|6年级|五、六年级|5-6年级|5—6年级)", compact):
        return "小学高段"
    if "小学" in compact:
        return "小学"
    return ""


def decode_bytes(data: bytes, encoding: str | None = None) -> str:
    if encoding:
        name = "utf-8-sig" if encoding.lower().replace("_", "-") in ("utf-8", "utf8") else encoding
        try:
            return data.decode(name)
        except LookupError:
            raise ValueError(f"不支持的编码：{encoding}")
        except UnicodeDecodeError:
            raise ValueError(f"按 {encoding} 读取失败，请确认文件编码或另存为 UTF-8")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            pass
    if data.count(b"\x00") > max(2, len(data) // 20):
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                text = data.decode(encoding)
                if "\x00" not in text:
                    return text
            except UnicodeDecodeError:
                continue
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        controls = sum(1 for ch in text if ord(ch) < 32 and ch not in "\n\r\t")
        if controls > max(2, len(text) // 50):
            continue
        return text
    raise ValueError("无法识别文件编码，请另存为 UTF-8 或 CSV")


def header_map(row: list[str]) -> dict[str, int] | None:
    cells = [c.strip().replace("\ufeff", "") for c in row]
    mapping: dict[str, int] = {}
    for key, aliases in HEADER_ALIASES.items():
        for i, cell in enumerate(cells):
            if cell in aliases:
                mapping[key] = i
                break
    if "student" in mapping and "comment" in mapping:
        return mapping
    if any(cell in ("学生", "學生", "姓名", "评语", "評語", "评语内容", "評語內容", "student", "comment") for cell in cells):
        raise ValueError("表头缺少“学生”或“评语”列，至少需要两列：学生,评语")
    return None


def read_csv(path: Path, encoding: str | None = None) -> list[Record]:
    text = decode_bytes(path.read_bytes(), encoding)
    rows = list(csv.reader(io.StringIO(text, newline="")))
    if not rows:
        return []

    records: list[Record] = []
    mapping = header_map(rows[0])
    start = 1 if mapping else 0
    if mapping is None:
        mapping = {"student": 0, "comment": 1}

    for lineno, row in enumerate(rows[start:], start=start + 1):
        if not row or all(not str(c).strip() for c in row):
            continue
        def get(key: str) -> str:
            i = mapping.get(key)
            return str(row[i]).strip() if i is not None and i < len(row) else ""
        student = get("student") or f"第 {lineno} 行"
        comment = get("comment").replace("\r\n", "\n").replace("\r", "\n")
        records.append(
            Record(
                student=student,
                comment=comment,
                stage_raw=get("stage"),
                purpose=get("purpose"),
                reader=get("reader"),
                index=len(records) + 1,
            )
        )
    return records


def read_text(text: str) -> list[Record]:
    return [Record(student="（未命名）", comment=text.strip(), index=1)]


def add_warning(record: Record, message: str) -> None:
    if message not in record.warnings:
        record.warnings.append(message)


def add_error(record: Record, message: str) -> None:
    if message not in record.errors:
        record.errors.append(message)


def check_placeholder(record: Record) -> None:
    match = PLACEHOLDER_RE.search(record.comment)
    if match:
        add_error(record, f"占位符未替换：“{match.group(0)}”。成文前必须换成真实细节，或删除整句")


def check_privacy(record: Record) -> None:
    for label, pattern in PRIVACY:
        match = pattern.search(record.comment)
        if match:
            add_error(record, f"疑似隐私（{label}）：“{match.group(0)}”。评语不写身份证、电话、住址、邮箱、具体生日等个人信息")


def check_cliche(record: Record) -> None:
    hits: list[str] = []
    for pattern, label in CLICHE:
        match = re.search(pattern, record.comment)
        if match:
            hits.append(f"“{match.group(0)}”（{label}）")
    if hits:
        add_warning(record, "套话：" + "、".join(hits[:3]) + "。换成具体场景、动作或下一步")


def check_labels(record: Record) -> None:
    hits = [word for word in LABELS if word in record.comment]
    if hits:
        add_warning(record, "标签词：" + "、".join(hits) + "。改成具体行为、频率和场景，不评价人本身")


def check_absolutes(record: Record) -> None:
    hits = [word for word in ABSOLUTES if word in record.comment]
    if hits:
        add_warning(record, "绝对化：" + "、".join(hits) + "。一次表现不要写成永远，改用“这次/有时/在……时”")


def check_comparisons(record: Record) -> None:
    hits: list[str] = []
    for pattern in COMPARISONS:
        for match in re.finditer(pattern, record.comment):
            context = record.comment[match.start():match.start() + 10]
            if SELF_COMPARE_MARKS.search(context):
                continue
            hits.append(f"“{match.group(0)}”")
            break
    if hits:
        add_warning(record, "同伴比较：" + "、".join(hits[:3]) + "。只和学生自己的过去比")


def check_scores(record: Record) -> None:
    hits: list[str] = []
    for pattern in SCORE_RANK:
        for match in re.finditer(pattern, record.comment):
            prefix = record.comment[max(0, match.start() - 6):match.start()]
            if re.search(r"[不没非无别]", prefix):
                continue
            hits.append(f"“{match.group(0)}”")
    if hits:
        add_warning(record, "分数/排名：" + "、".join(dict.fromkeys(hits)) + "。分数可作为变化证据，但不要成为评语主轴")


def check_detail(record: Record) -> None:
    text = record.comment
    scene = [w for w in SCENE_WORDS if w in text]
    action = [w for w in ACTION_WORDS if w in text]
    has_number = bool(NUM_RE.search(text))
    enough = (bool(scene) and bool(action)) or len(action) >= 2 or (bool(scene) and has_number)
    if not enough:
        add_warning(record, "缺具体场景：看不出时间、地点或学生做了什么。补一个“什么时候 + 他做了什么”的镜头")


def check_next_step(record: Record) -> None:
    if not any(word in record.comment for word in NEXT_WORDS) and not NEXT_PATTERN.search(record.comment):
        add_warning(record, "缺下一步：没有“下次/接下来/可以试着/每天”等可执行动作。补一个学生下周能做的小台阶")


def check_advice_count(record: Record) -> None:
    sentences = [s.strip() for s in re.split(r"[。！？!?；;\n]+", record.comment) if s.strip()]
    count = sum(1 for s in sentences if any(mark in s for mark in ADVICE_MARKS))
    if count > 3:
        add_warning(record, f"改进点可能过多（{count} 句含转折或建议）。一条评语只留一个最值得先改的点")


def check_length(record: Record, stage_override: str, min_override: int | None, max_override: int | None) -> None:
    raw_stage = record.stage_raw or stage_override
    stage = normalize_stage(raw_stage)
    if not stage:
        stage = "通用"
        if raw_stage:
            add_warning(record, f"学段“{raw_stage}”未识别，按通用区间 {STAGE_RANGES['通用'][0]}—{STAGE_RANGES['通用'][1]} 字检查")
    record.stage = stage
    record.chars = len(re.sub(r"\s+", "", record.comment))
    record.hanzi = len(re.findall(r"[\u4e00-\u9fff]", record.comment))

    low, high = STAGE_RANGES[stage]
    range_name = stage
    purpose = record.purpose.strip()
    if re.search(r"课堂|即时", purpose):
        low, high = 20, 60
        range_name = "课堂即时反馈"
    elif re.search(r"作业|作品", purpose):
        low, high = 30, 100
        range_name = "作业/作品评语"
    if min_override is not None:
        low = min_override
    if max_override is not None:
        high = max_override
    if low >= high:
        add_error(record, "检查区间设置有误：下限必须小于上限")
        return
    if record.chars == 0:
        return
    if record.chars < low:
        add_warning(record, f"篇幅 {record.chars} 字，低于{range_name}建议下限 {low} 字，确认是否缺少镜头或台阶")
    elif record.chars > high:
        if record.chars > high * 1.5:
            add_warning(record, f"篇幅 {record.chars} 字，明显超长（{range_name}建议上限 {high} 字），确认是否罗列过多或写成流水账")
        else:
            add_warning(record, f"篇幅 {record.chars} 字，高于{range_name}建议上限 {high} 字，确认是否罗列过多")


def normalize_for_similarity(text: str) -> str:
    return re.sub(r"[^\u4e00-\u9fffA-Za-z]", "", text)


def bigrams(text: str) -> set[str]:
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i + 2] for i in range(len(text) - 1)}


def jaccard(a: str, b: str) -> float:
    sa, sb = bigrams(a), bigrams(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def batch_check(records: list[Record], threshold: float) -> dict:
    if len(records) < 2:
        return {"pairs": [], "openings": [], "endings": [], "sentences": [], "fragments": []}

    norm = [(r.student, normalize_for_similarity(r.comment)) for r in records]
    pairs = []
    for i in range(len(norm)):
        for j in range(i + 1, len(norm)):
            score = jaccard(norm[i][1], norm[j][1])
            if score >= threshold:
                pairs.append({
                    "a": norm[i][0],
                    "b": norm[j][0],
                    "score": round(score, 3),
                    "level": "high" if score >= 0.75 else "similar",
                })
    pairs.sort(key=lambda p: p["score"], reverse=True)

    def repeated(values: list[str], min_len: int, min_count: int) -> list[dict]:
        counts = Counter(v for v in values if len(v) >= min_len)
        return [
            {"text": text, "count": count}
            for text, count in counts.most_common()
            if count >= min_count
        ]

    openings = repeated([n[:8] for _, n in norm], 8, 3)
    endings = repeated([n[-10:] for _, n in norm], 10, 3)

    sentence_map: dict[str, set[int]] = {}
    for idx, r in enumerate(records):
        for sentence in re.split(r"[。！？!?；;\n]+", r.comment):
            s = normalize_for_similarity(sentence)
            if len(s) >= 12:
                sentence_map.setdefault(s, set()).add(idx)
    sentences = [
        {"text": text, "count": len(indices)}
        for text, indices in sorted(sentence_map.items(), key=lambda item: len(item[1]), reverse=True)
        if len(indices) >= 2
    ][:8]

    fragments = []
    if len(records) >= 3:
        gram_counts: Counter[str] = Counter()
        for _, n in norm:
            gram_counts.update({n[i:i + 8] for i in range(len(n) - 7)})
        cutoff = max(3, math.ceil(len(records) * 0.5))
        fragments = [
            {"text": text, "count": count}
            for text, count in gram_counts.most_common()
            if count >= cutoff
        ][:5]

    return {
        "pairs": pairs[:10],
        "openings": openings[:5],
        "endings": endings[:5],
        "sentences": sentences[:8],
        "fragments": fragments,
    }


def run(records: list[Record], stage: str, min_override: int | None, max_override: int | None, threshold: float, source: str) -> Result:
    seen: dict[str, int] = {}
    for record in records:
        if record.student in seen:
            add_error(record, f"名单重复：与第 {seen[record.student]} 条是同一个学生")
        else:
            seen[record.student] = record.index

        if not record.comment.strip() or not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", record.comment):
            add_error(record, "评语为空或只有标点")
            continue

        check_length(record, stage, min_override, max_override)
        check_placeholder(record)
        check_privacy(record)
        check_cliche(record)
        check_labels(record)
        check_absolutes(record)
        check_comparisons(record)
        check_scores(record)
        check_detail(record)
        check_next_step(record)
        check_advice_count(record)

    batch = batch_check(records, threshold)
    result = Result(records=records, batch=batch, source=source)
    result.errors = sum(len(r.errors) for r in records)
    result.warnings = sum(len(r.warnings) for r in records)
    result.batch_warnings = sum(len(batch[key]) for key in ("pairs", "openings", "endings", "sentences", "fragments"))
    return result


def render_console(result: Result) -> str:
    lines = [
        "学生评语检查",
        f"来源：{result.source} / 条数：{len(result.records)} / 错误：{result.errors} / 逐条提示：{result.warnings} / 批量重复：{result.batch_warnings}",
        "",
    ]
    for record in result.records:
        if not record.errors and not record.warnings:
            continue
        lines.append(f"{record.index}. {record.student}（{record.stage or '未填学段'}，{record.chars} 字 / 汉字 {record.hanzi}）")
        for message in record.errors:
            lines.append(f"  [错误] {message}")
        for message in record.warnings:
            lines.append(f"  [提示] {message}")
        lines.append("")

    batch = result.batch
    if batch["pairs"] or batch["openings"] or batch["endings"] or batch["sentences"] or batch["fragments"]:
        lines.append("全班重复检查：")
        for pair in batch["pairs"]:
            label = "高度相似" if pair.get("level") == "high" else "相似度"
            lines.append(f"  [提示] {label} {pair['score']:.2f}：{pair['a']} / {pair['b']}")
        for item in batch["openings"]:
            lines.append(f"  [提示] 重复开头“{item['text']}”出现 {item['count']} 次")
        for item in batch["endings"]:
            lines.append(f"  [提示] 重复结尾“{item['text']}”出现 {item['count']} 次")
        for item in batch["sentences"]:
            lines.append(f"  [提示] 重复长句“{item['text']}”出现 {item['count']} 次")
        for item in batch["fragments"]:
            lines.append(f"  [提示] 高频片段“{item['text']}”出现 {item['count']} 次")
        lines.append("")

    if not result.errors and not result.warnings and not any(batch.values()):
        lines.append("未发现需要处理的问题。仍请完整通读一遍，确认事实、语气和读者都合适。")
    else:
        lines.append("脚本只做机械筛查；事实真假、语气是否得体、师生关系是否适合，请教师最后判断。")
    return "\n".join(lines)


def render_markdown(result: Result) -> str:
    lines = [
        "# 学生评语检查报告",
        "",
        f"- 检查时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}",
        f"- 来源：{result.source}",
        f"- 条数：{len(result.records)}",
        f"- 错误：{result.errors}",
        f"- 逐条提示：{result.warnings}",
        f"- 批量重复：{result.batch_warnings}",
        "",
    ]

    error_records = [r for r in result.records if r.errors]
    lines.append("## 一、必须处理")
    if error_records:
        for record in error_records:
            lines.append(f"### {record.index}. {record.student}")
            for message in record.errors:
                lines.append(f"- {message}")
        lines.append("")
    else:
        lines.append("未发现硬错误。")
        lines.append("")

    warning_records = [r for r in result.records if r.warnings]
    lines.append("## 二、建议修改")
    if warning_records:
        for record in warning_records:
            lines.append(f"### {record.index}. {record.student}（{record.stage or '未填学段'}，{record.chars} 字 / 汉字 {record.hanzi}）")
            for message in record.warnings:
                lines.append(f"- {message}")
            lines.append("")
    else:
        lines.append("未发现需要提示的问题。")
        lines.append("")

    batch = result.batch
    lines.append("## 三、全班重复检查")
    if any(batch.values()):
        for pair in batch["pairs"]:
            label = "高度相似" if pair.get("level") == "high" else "相似度"
            lines.append(f"- {label} {pair['score']:.2f}：{pair['a']} / {pair['b']}")
        for item in batch["openings"]:
            lines.append(f"- 重复开头“{item['text']}”出现 {item['count']} 次")
        for item in batch["endings"]:
            lines.append(f"- 重复结尾“{item['text']}”出现 {item['count']} 次")
        for item in batch["sentences"]:
            lines.append(f"- 重复长句“{item['text']}”出现 {item['count']} 次")
        for item in batch["fragments"]:
            lines.append(f"- 高频片段“{item['text']}”出现 {item['count']} 次")
    else:
        lines.append("未发现明显的批量重复。")
    lines.append("")

    lines.extend([
        "## 四、说明",
        "脚本只做机械筛查，不判断事实真假、语气是否得体、师生关系是否适合。",
        "隐私、空评语、名单重复必须处理；其他提示请按实际情况判断，不为“全绿”改坏评语。",
    ])
    return "\n".join(lines)


def to_json(result: Result) -> dict:
    return {
        "source": result.source,
        "summary": {
            "records": len(result.records),
            "errors": result.errors,
            "warnings": result.warnings,
            "batch_warnings": result.batch_warnings,
        },
        "records": [
            {
                "index": r.index,
                "student": r.student,
                "stage": r.stage,
                "purpose": r.purpose,
                "reader": r.reader,
                "chars": r.chars,
                "hanzi": r.hanzi,
                "errors": r.errors,
                "warnings": r.warnings,
            }
            for r in result.records
        ],
        "batch": result.batch,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="学生评语检查")
    parser.add_argument("input", nargs="?", type=Path, help="评语 CSV 路径")
    parser.add_argument("--text", help="直接检查一段评语")
    parser.add_argument("--stage", default="", help="默认学段：小学低段/小学中段/小学高段/小学/初中/高中")
    parser.add_argument("--encoding", help="指定文件编码，如 utf-8、gb18030、big5、utf-16")
    parser.add_argument("--min", type=int, dest="min_chars", help="覆盖篇幅下限")
    parser.add_argument("--max", type=int, dest="max_chars", help="覆盖篇幅上限")
    parser.add_argument("--similarity", type=float, default=0.62, help="批量相似度阈值，默认 0.62")
    parser.add_argument("--report", type=Path, help="另存 Markdown 报告")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出")
    args = parser.parse_args()

    if args.input and args.text:
        print("请只提供 CSV 路径或 --text 之一。", file=sys.stderr)
        return 2
    if not args.input and not args.text:
        parser.error("需要提供评语 CSV 路径或 --text")

    try:
        if args.text:
            records = read_text(args.text)
            source = "命令行文本"
        else:
            if not args.input.is_file():
                print(f"找不到文件：{args.input}", file=sys.stderr)
                return 2
            records = read_csv(args.input, args.encoding)
            source = str(args.input)
    except Exception as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2

    if not records:
        print("没有读到评语。CSV 至少需要两列：学生,评语。", file=sys.stderr)
        return 2

    result = run(records, args.stage, args.min_chars, args.max_chars, args.similarity, source)

    if args.json:
        print(json.dumps(to_json(result), ensure_ascii=False, indent=2))
    else:
        print(render_console(result))

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(render_markdown(result), encoding="utf-8")
        if not args.json:
            print(f"\n报告已保存：{args.report}")

    return 1 if result.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())