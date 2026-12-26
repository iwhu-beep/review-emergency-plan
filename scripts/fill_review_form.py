#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fill_review_form.py — 把审核结果 JSON 填入《突发环境事件应急预案评审意见表》Word 模板。

用法：
    python fill_review_form.py --review review.json --out 评审意见表.docx
    python fill_review_form.py --review review.json --template 自定义模板.docx --out out.docx
    python fill_review_form.py --template 模板.docx --inspect     # 只查看模板字段

设计要点：
- 只改文字，不重建文档：沿用模板原有段落样式、字体、表格与合并单元格；
- 修改意见和建议按“小标题 + 1、2、3、…”逐段写入，段落格式克隆模板正文段落；
- 复选框段落（评审方式/评审结论/不予通过项）按选项重写，☑□ 使用 Segoe UI Emoji 字体；
- 生成文件不带页眉横线：输出前移除 Header 样式下边框与页眉段落直接边框；
- 不覆盖模板：默认输出到新文件。
"""
import argparse
import copy
import json
import os
import re
import sys
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

BASE = Path(__file__).resolve().parent
DEFAULT_TEMPLATE = BASE.parent / "assets" / "低风险企业预案评审意见表-模板.docx"

METHODS = ["函审", "会议评审", "函审、会议评审结合", "其他"]
CONCLUSIONS = ["通过评审", "原则通过但需进行修改复核", "未通过评审"]
REJECT_ITEMS = [
    "无单独的环境风险评估报告和环境应急资源调查报告（表）",
    "环境风险评估报告缺少等级判断或判断错误（Q 值小于1 判断不正确）",
    "现行环境风险评估及环境应急资源调查报告中提出的需整改项目未完成闭环整改",
    "报告内容与现场查勘情况存在应急池、雨水闸控建设等严重不符情形",
    "未从可能的突发环境事件情景出发编制或典型突发环境事件情景缺失",
    "应急响应内容中关于污染切断、控制、消除、监测等关键步骤缺失",
    "预案附图、附件未编制或有重大遗漏",
    "其他突出的编制质量问题情形，具体包括：",
]


# --------------------------------------------------------------------------- #
# 基础写入工具
# --------------------------------------------------------------------------- #
def set_text(p, text):
    """整段改字，保留首个 run 的字符格式。"""
    runs = p.runs
    if not runs:
        p.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r._element.getparent().remove(r._element)


def set_checkbox_text(p, text):
    """重写含 ☑/□ 的段落：复选框字符单独成 run 并指定 Segoe UI Emoji 字体。"""
    for r in list(p.runs):
        r._element.getparent().remove(r._element)
    for seg in re.split(r"([☑□])", text):
        if not seg:
            continue
        run = p.add_run(seg)
        if seg in "☑□":
            run.font.name = "Segoe UI Emoji"


def make_para_like(proto_p, text):
    """以 proto_p 为格式原型，生成只含 text 的新段落 XML 元素。"""
    el = copy.deepcopy(proto_p._element)
    for r in el.findall(qn("w:r")):
        el.remove(r)
    new_r = OxmlElement("w:r")
    proto_runs = proto_p.runs
    if proto_runs and proto_runs[0]._element.rPr is not None:
        new_r.append(copy.deepcopy(proto_runs[0]._element.rPr))
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    new_r.append(t)
    el.append(new_r)
    return el


def fmt_date_cn(date_str):
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", (date_str or "").strip())
    if not m:
        return date_str or ""
    return f"{m.group(1)}年{int(m.group(2))}月{int(m.group(3))}日"


def strip_leading_number(item):
    return re.sub(r"^\s*(?:\d+、|[（(]\d+[)）])\s*", "", item).strip()


def _strip_para_borders(p_element):
    pPr = p_element.find(qn("w:pPr"))
    if pPr is None:
        return
    for bdr in pPr.findall(qn("w:pBdr")):
        pPr.remove(bdr)


def remove_header_borders(doc):
    """去掉页眉横线：移除 Header 样式下边框与各节页眉段落的直接边框。"""
    for style in doc.styles:
        name = (style.name or "").lower()
        if name == "header" or name.startswith("header "):
            _strip_para_borders(style.element)
    for section in doc.sections:
        for part in (section.header, section.first_page_header, section.even_page_header):
            for p in part.paragraphs:
                _strip_para_borders(p._element)


# --------------------------------------------------------------------------- #
# 各字段写入
# --------------------------------------------------------------------------- #
def fill_title(doc, review):
    company = review["company"].strip()
    form_title = (review.get("meta") or {}).get("form_title") or ""
    title_p = None
    for p in doc.paragraphs:
        if "突发环境事件应急预案评审意见表" in p.text and "低环境风险" not in p.text:
            title_p = p
            break
    if title_p is None:
        raise SystemExit("模板中未找到标题段“×××突发环境事件应急预案评审意见表”")
    set_text(title_p, f"{company}突发环境事件应急预案评审意见表")

    if form_title:
        for p in doc.paragraphs:
            if "低环境风险" in p.text and "评审意见表" in p.text:
                set_text(p, form_title)
                break


def fill_header_cells(table, review):
    meeting = review.get("meeting") or {}
    # R0 评审时间 / 地点
    p = table.rows[0].cells[0].paragraphs[0]
    date_cn = fmt_date_cn(meeting.get("date", ""))
    loc = (meeting.get("location") or "").strip()
    set_text(p, f"评审时间：{date_cn}，地点：{loc}")

    # R1 评审方式
    method = meeting.get("method") or "函审"
    other = (meeting.get("method_other") or "").strip()

    def box(opt, selected):
        return ("☑" if selected else "□") + opt

    text = "评审方式： " + box("函审", method == "函审") + "， " + box("会议评审", method == "会议评审") \
        + "，" + box("函审、会议评审结合", method == "函审、会议评审结合") + "，" + box("其他", method == "其他") \
        + "：" + (other if method == "其他" else "")
    set_checkbox_text(table.rows[1].cells[0].paragraphs[0], text)

    # R2 评审结论
    conclusion = review.get("conclusion") or "原则通过但需进行修改复核"
    text = "评审结论： " + box("通过评审", conclusion == "通过评审") + "， " \
        + box("原则通过但需进行修改复核", conclusion == "原则通过但需进行修改复核") + "， " \
        + box("未通过评审", conclusion == "未通过评审")
    set_checkbox_text(table.rows[2].cells[0].paragraphs[0], text)


def fill_reject_items(table, review):
    items = review.get("reject_items") or []
    by_no = {int(it["no"]): it for it in items}
    cell = table.rows[3].cells[1]
    boxes = [p for p in cell.paragraphs if ("是" in p.text and "否" in p.text and ("□" in p.text or "☑" in p.text))]
    if len(boxes) != 8:
        raise SystemExit(f"模板“不予通过项”勾选段应为 8 个，实际找到 {len(boxes)} 个，请检查模板结构")
    for i in range(1, 9):
        it = by_no.get(i, {"is_reject": False, "detail": ""})
        flag = bool(it.get("is_reject"))
        set_checkbox_text(boxes[i - 1], "☑是□否" if flag else "□是☑否")

    # 第 8 项补充具体情形
    detail = (by_no.get(8, {}).get("detail") or "").strip()
    if by_no.get(8, {}).get("is_reject") and detail:
        left = table.rows[3].cells[0]
        for p in left.paragraphs:
            if "具体包括" in p.text:
                base = p.text.rstrip("：: ")
                set_text(p, base + "：" + detail)
                break


def fill_process_and_overall(table, review):
    cell = table.rows[4].cells[0]
    paras = cell.paragraphs
    idx_proc = next((i for i, p in enumerate(paras) if p.text.strip().startswith("评审过程")), None)
    idx_eval = next((i for i, p in enumerate(paras) if p.text.strip().startswith("总体评价")), None)
    if idx_proc is None or idx_eval is None:
        raise SystemExit("模板“评审过程/总体评价”段落结构异常")
    if idx_proc + 1 < len(paras):
        set_text(paras[idx_proc + 1], review.get("process", "").strip())
    if idx_eval + 1 < len(paras):
        set_text(paras[idx_eval + 1], review.get("overall", "").strip())


def fill_issue_list(table, review):
    cell = table.rows[5].cells[0]
    paras = cell.paragraphs
    idx = next((i for i, p in enumerate(paras) if p.text.strip().startswith("问题清单")), None)
    if idx is None:
        return
    val = review.get("issue_list") or "见修改意见和建议"
    if isinstance(val, list):
        val = "；".join(str(x) for x in val)
    if idx + 1 < len(paras):
        set_text(paras[idx + 1], str(val))


def fill_comments(table, review):
    cell = table.rows[6].cells[0]
    paras = cell.paragraphs
    if not paras or not paras[0].text.strip().startswith("修改意见和建议"):
        raise SystemExit("模板“修改意见和建议”单元格结构异常")
    note_p = paras[1] if len(paras) > 1 else None
    proto = note_p if note_p is not None else paras[0]
    general = review.get("general_note")
    if general is not None and note_p is not None:
        set_text(note_p, general)
    # 删除模板中示例性正文（保留标签段和通用提示段）
    for p in paras[2:]:
        p._element.getparent().remove(p._element)
    cursor = (note_p if note_p is not None else paras[0])._element

    sections = review.get("comments") or []
    for sec in sections:
        heading = (sec.get("heading") or "").strip()
        if not heading:
            continue
        el = make_para_like(proto, heading)
        cursor.addnext(el)
        cursor = el
        for i, raw in enumerate(sec.get("items") or [], 1):
            text = strip_leading_number(str(raw))
            if not text:
                continue
            el = make_para_like(proto, f"{i}、{text}")
            cursor.addnext(el)
            cursor = el


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def fill(template, review, out):
    doc = Document(template)
    if len(doc.tables) < 1:
        raise SystemExit("模板中未找到评审意见表")
    table = doc.tables[0]
    fill_title(doc, review)
    fill_header_cells(table, review)
    fill_reject_items(table, review)
    fill_process_and_overall(table, review)
    fill_issue_list(table, review)
    fill_comments(table, review)
    remove_header_borders(doc)
    doc.save(out)
    return out


def verify(out):
    doc = Document(out)
    table = doc.tables[0]
    print("=== 填表结果校验 ===")
    print("标题：", next((p.text for p in doc.paragraphs if "评审意见表" in p.text and "低环境风险" not in p.text), ""))
    for r in (0, 1, 2):
        print(f"R{r}：", table.rows[r].cells[0].paragraphs[0].text)
    print("R5：", " / ".join(p.text for p in table.rows[5].cells[0].paragraphs if p.text.strip()))
    boxes = [p.text for p in table.rows[3].cells[1].paragraphs if "是" in p.text and "否" in p.text]
    print("不予通过项：", " | ".join(f"{i+1}.{b}" for i, b in enumerate(boxes)))
    r4 = table.rows[4].cells[0].paragraphs
    print("评审过程：", r4[1].text[:60], "...")
    print("总体评价：", r4[3].text[:60], "...")
    r6 = table.rows[6].cells[0].paragraphs
    print(f"修改意见和建议：共 {len(r6)} 段（含标签段、通用提示段、小标题与条目）")
    for p in r6[:6]:
        print("   ", p.text[:70])


def inspect(template):
    doc = Document(template)
    print("段落：")
    for i, p in enumerate(doc.paragraphs):
        if p.text.strip():
            print(f"  P{i}: {p.text!r}")
    for ti, t in enumerate(doc.tables):
        print(f"表格 {ti}: {len(t.rows)} 行")
        for ri, row in enumerate(t.rows):
            seen = []
            for c in row.cells:
                if c._tc in seen:
                    continue
                seen.append(c._tc)
                print(f"  R{ri}: " + " / ".join(p.text for p in c.paragraphs if p.text.strip())[:120])


def main():
    ap = argparse.ArgumentParser(description="把审核结果 JSON 填入评审意见表 Word 模板")
    ap.add_argument("--template", default=str(DEFAULT_TEMPLATE), help="模板 docx 路径（默认使用内置模板）")
    ap.add_argument("--review", help="审核结果 JSON 路径")
    ap.add_argument("--out", help="输出 docx 路径（必填，除非 --inspect）")
    ap.add_argument("--inspect", action="store_true", help="仅查看模板结构")
    args = ap.parse_args()

    if args.inspect:
        inspect(args.template)
        return
    if not args.review:
        raise SystemExit("请提供 --review review.json")
    if not args.out:
        raise SystemExit("请提供 --out 输出路径")
    if not os.path.isfile(args.template):
        raise SystemExit(f"模板不存在：{args.template}")
    with open(args.review, "r", encoding="utf-8") as f:
        review = json.load(f)
    out = os.path.abspath(args.out)
    if os.path.abspath(args.template) == out:
        raise SystemExit("输出路径不能与模板相同（避免覆盖模板）")
    fill(args.template, review, out)
    sys.stderr.write(f"[OK] 已生成：{out}\n")
    verify(out)


if __name__ == "__main__":
    main()
