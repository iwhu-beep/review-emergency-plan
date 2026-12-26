#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_blank_template.py — 从已填写的样例评审意见表生成空白模板。

用法：
    python make_blank_template.py <样例.docx> --out assets/低风险企业预案评审意见表-模板.docx

只清理企业名称、时间地点、勾选状态、评审过程、总体评价、修改意见和建议等“内容字段”，
保留原文档的表格结构、样式、字体与段落格式。
"""
import argparse
import os
import sys

from docx import Document

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fill_review_form import remove_header_borders, set_checkbox_text, set_text  # noqa: E402


def build(src, out):
    doc = Document(src)
    # 标题
    for p in doc.paragraphs:
        if "突发环境事件应急预案评审意见表" in p.text and "低环境风险" not in p.text:
            set_text(p, "（企业事业单位名称）突发环境事件应急预案评审意见表")
            break
    t = doc.tables[0]
    # R0 时间地点
    set_text(t.rows[0].cells[0].paragraphs[0], "评审时间：      年    月    日 ，地点：")
    # R1 评审方式
    set_checkbox_text(t.rows[1].cells[0].paragraphs[0], "评审方式： □函审， □会议评审，□函审、会议评审结合，□其他：")
    # R2 评审结论
    set_checkbox_text(t.rows[2].cells[0].paragraphs[0], "评审结论： □通过评审， □原则通过但需进行修改复核， □未通过评审")
    # R3 第8项去掉示例冒号后的内容保持原样；勾选框统一为默认“否”
    for p in t.rows[3].cells[1].paragraphs:
        if "是" in p.text and "否" in p.text and ("□" in p.text or "☑" in p.text):
            set_checkbox_text(p, "□是☑否")
    # R4 评审过程/总体评价清空内容
    cell = t.rows[4].cells[0]
    paras = cell.paragraphs
    for i, p in enumerate(paras):
        if p.text.strip().startswith("评审过程") and i + 1 < len(paras):
            set_text(paras[i + 1], "")
        if p.text.strip().startswith("总体评价") and i + 1 < len(paras):
            set_text(paras[i + 1], "")
    # R5 问题清单
    cell = t.rows[5].cells[0]
    paras = cell.paragraphs
    for i, p in enumerate(paras):
        if p.text.strip().startswith("问题清单") and i + 1 < len(paras):
            set_text(paras[i + 1], "见修改意见和建议")
    # R6 修改意见和建议：只留标签段 + 通用提示段
    cell = t.rows[6].cells[0]
    paras = cell.paragraphs
    for p in paras[2:]:
        p._element.getparent().remove(p._element)
    if len(cell.paragraphs) > 1:
        set_text(cell.paragraphs[1], "全面核实预案内容，注意专业性、时效性，删除与项目无关的依据。")
    remove_header_borders(doc)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    doc.save(out)
    print(f"[OK] 空白模板已生成：{out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    build(args.src, args.out)


if __name__ == "__main__":
    main()
