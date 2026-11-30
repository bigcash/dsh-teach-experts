#!/usr/bin/env python3
"""把评语清单导出为 Word、Excel 或 CSV。

用法：
    python export_comments.py 评语.csv --format docx --output 期末评语.docx
    python export_comments.py 评语.csv --format xlsx --output 期末评语.xlsx
    python export_comments.py 评语.csv --format csv --output 期末评语.csv
    python export_comments.py 评语.csv --format docx --output 期末评语.docx --encoding big5

CSV 至少需要 `学生` 和 `评语` 两列。导出文件默认不覆盖已有文件，
确需覆盖时加 --force；含未替换占位符时拒绝导出，空评语会跳过并提示。
"""

from __future__ import annotations

import argparse
import csv
import math
import re
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from comment_check import Record, read_csv


def check_output(path: Path, force: bool) -> None:
    if path.exists() and not force:
        raise SystemExit(f"文件已存在：{path}\n换一个文件名，或加 --force 覆盖。")


def subtitle(class_name: str, teacher: str, date: str) -> str:
    parts = []
    if class_name:
        parts.append(f"班级：{class_name}")
    if teacher:
        parts.append(f"教师：{teacher}")
    if date:
        parts.append(f"日期：{date}")
    return "    ".join(parts)


def set_run_font(run, name: str, size: float, bold: bool = False) -> None:
    from docx.oxml.ns import qn
    from docx.shared import Pt

    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), name)


def set_cell_text(cell, text: str, font: str, size: float, bold: bool = False, align: str = "left") -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    paragraph = cell.paragraphs[0]
    for old_run in list(paragraph.runs):
        old_run._element.getparent().remove(old_run._element)
    paragraph.alignment = {
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "center": WD_ALIGN_PARAGRAPH.CENTER,
    }.get(align, WD_ALIGN_PARAGRAPH.LEFT)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.35
    run = paragraph.add_run(text)
    set_run_font(run, font, size, bold)


def shade_cell(cell, fill: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_repeat_header(row) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tr_pr = row._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def set_fixed_layout(table) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)


def add_page_number(paragraph) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    paragraph.alignment = 1
    run = paragraph.add_run()
    set_run_font(run, "宋体", 9)
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)


def export_docx(records: list[Record], output: Path, title: str, class_name: str, teacher: str, date: str) -> None:
    try:
        from docx import Document
        from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Cm, Pt
    except ImportError:
        raise SystemExit("缺少 python-docx，无法导出 Word。可先导出 CSV，或运行：python -m pip install python-docx")

    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = "宋体"
    normal.font.size = Pt(11)

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(4)
    run = p.add_run(title)
    set_run_font(run, "黑体", 18, bold=True)

    sub = subtitle(class_name, teacher, date)
    if sub:
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after = Pt(10)
        run = p.add_run(sub)
        set_run_font(run, "宋体", 10.5)

    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_fixed_layout(table)

    widths = [Cm(1.2), Cm(2.5), Cm(12.8)]
    for i, width in enumerate(widths):
        table.columns[i].width = width

    headers = ["序号", "学生", "评语"]
    for i, text in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.width = widths[i]
        set_cell_text(cell, text, "黑体", 10.5, bold=True, align="center")
        shade_cell(cell, "DCE6F1")
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    set_repeat_header(table.rows[0])

    for index, record in enumerate(records, 1):
        row = table.add_row()
        values = [str(index), record.student, record.comment]
        for i, text in enumerate(values):
            cell = row.cells[i]
            cell.width = widths[i]
            set_cell_text(cell, text, "宋体", 11, align="center" if i < 2 else "left")
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER if i < 2 else WD_ALIGN_VERTICAL.TOP
        if index % 2 == 0:
            for cell in row.cells:
                shade_cell(cell, "F5F7FA")

    footer_p = section.footer.paragraphs[0]
    add_page_number(footer_p)

    doc.core_properties.title = title
    doc.core_properties.author = teacher or ""
    output.parent.mkdir(parents=True, exist_ok=True)
    doc.save(output)


def export_xlsx(records: list[Record], output: Path, title: str, class_name: str, teacher: str, date: str) -> None:
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.worksheet.properties import PageSetupProperties
    except ImportError:
        raise SystemExit("缺少 openpyxl，无法导出 Excel。可先导出 CSV，或运行：python -m pip install openpyxl")

    wb = Workbook()
    ws = wb.active
    ws.title = "学生评语"
    ws.sheet_view.showGridLines = False

    headers = ["序号", "学生", "评语"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(name="微软雅黑", size=11, bold=True)
        cell.fill = PatternFill("solid", fgColor="DCE6F1")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(
            left=Side(style="thin", color="B7C6D9"),
            right=Side(style="thin", color="B7C6D9"),
            top=Side(style="thin", color="B7C6D9"),
            bottom=Side(style="thin", color="B7C6D9"),
        )

    for index, record in enumerate(records, 1):
        ws.append([index, record.student, record.comment])
        row = ws.max_row
        for col in range(1, 4):
            cell = ws.cell(row=row, column=col)
            cell.font = Font(name="宋体", size=11)
            cell.alignment = Alignment(
                horizontal="center" if col < 3 else "left",
                vertical="center" if col < 3 else "top",
                wrap_text=True,
            )
            cell.border = Border(
                left=Side(style="thin", color="D9E1EC"),
                right=Side(style="thin", color="D9E1EC"),
                top=Side(style="thin", color="D9E1EC"),
                bottom=Side(style="thin", color="D9E1EC"),
            )
        if index % 2 == 0:
            for col in range(1, 4):
                ws.cell(row=row, column=col).fill = PatternFill("solid", fgColor="F5F7FA")
        lines = max(1, math.ceil(len(record.comment) / 38))
        ws.row_dimensions[row].height = min(180, max(30, lines * 15 + 8))

    ws.column_dimensions["A"].width = 6
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 78
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.print_title_rows = "1:1"
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0

    wb.properties.title = title
    wb.properties.creator = teacher or ""
    output.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output)


def export_csv(records: list[Record], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["序号", "学生", "评语"])
        for index, record in enumerate(records, 1):
            writer.writerow([index, record.student, record.comment])


def main() -> int:
    parser = argparse.ArgumentParser(description="把评语清单导出为 Word、Excel 或 CSV")
    parser.add_argument("input", type=Path, help="评语 CSV 路径")
    parser.add_argument("--format", choices=["docx", "xlsx", "csv"], help="导出格式，默认按输出后缀判断")
    parser.add_argument("--encoding", help="指定输入文件编码，如 utf-8、gb18030、big5、utf-16")
    parser.add_argument("--output", type=Path, required=True, help="输出文件路径")
    parser.add_argument("--title", default="学生评语", help="文档标题")
    parser.add_argument("--class-name", default="", help="班级")
    parser.add_argument("--teacher", default="", help="教师")
    parser.add_argument("--date", default="", help="日期，默认今天")
    parser.add_argument("--force", action="store_true", help="覆盖已有文件")
    args = parser.parse_args()

    if not args.input.is_file():
        print(f"找不到文件：{args.input}", file=sys.stderr)
        return 2

    fmt = args.format or args.output.suffix.lower().lstrip(".")
    if fmt not in ("docx", "xlsx", "csv"):
        print("输出格式只支持 docx、xlsx、csv；请用 --format 指定或改后缀。", file=sys.stderr)
        return 2

    check_output(args.output, args.force)

    try:
        records = read_csv(args.input, args.encoding)
    except Exception as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 2

    empty = [r for r in records if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", r.comment)]
    records = [r for r in records if re.search(r"[\u4e00-\u9fffA-Za-z0-9]", r.comment)]
    if not records:
        print("没有读到可用评语。", file=sys.stderr)
        return 2
    if empty:
        names = "、".join(r.student for r in empty[:10])
        print(f"已跳过 {len(empty)} 条空评语：{names}。请确认名单是否缺人。", file=sys.stderr)

    placeholders = [r for r in records if re.search(r"【[^】]*】", r.comment)]
    if placeholders:
        names = "、".join(r.student for r in placeholders[:10])
        print(f"以下评语含未替换占位符，先处理再导出：{names}", file=sys.stderr)
        return 2

    names = [r.student for r in records]
    repeated = sorted({name for name in names if names.count(name) > 1})
    if repeated:
        print(f"注意：名单中有重复姓名：{'、'.join(repeated[:10])}。导出前请确认是否同一人。", file=sys.stderr)

    date = args.date or datetime.now().strftime("%Y-%m-%d")
    if fmt == "docx":
        export_docx(records, args.output, args.title, args.class_name, args.teacher, date)
    elif fmt == "xlsx":
        export_xlsx(records, args.output, args.title, args.class_name, args.teacher, date)
    else:
        export_csv(records, args.output)

    print(f"已导出 {len(records)} 条评语：{args.output}")
    print("交付前请核对名单、称呼、篇幅和隐私。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())