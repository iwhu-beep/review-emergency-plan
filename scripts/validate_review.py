#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate_review.py — 审核结果 JSON 后置校验（填表前门禁）。

用法：
    python validate_review.py review.json [--strict]

退出码：0 通过（可能有警告）；1 存在错误。
"""
import argparse
import json
import re
import sys

METHODS = ["函审", "会议评审", "函审、会议评审结合", "其他"]
CONCLUSIONS = ["通过评审", "原则通过但需进行修改复核", "未通过评审"]
SEVERITIES = ["重大", "较大", "一般", "瑕疵", "major", "minor", "cosmetic", "fatal"]
REQUIRED_HEADINGS = ["风险", "资源", "预案", "编制说明"]


def validate(review, strict=False):
    errors, warnings = [], []

    def err(m):
        errors.append(m)

    def warn(m):
        (errors if strict else warnings).append(m)

    # ---- 基本信息 ----
    company = (review.get("company") or "").strip()
    if not company:
        err("company 不能为空（企业名称）")
    if "突发环境事件应急预案" not in company and len(company) < 2:
        err("company 名称过短，请填写企业全称")

    meta = review.get("meta") or {}
    review_date = meta.get("review_date", "")
    if review_date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", review_date):
        err(f"meta.review_date 格式应为 YYYY-MM-DD，当前：{review_date}")

    meeting = review.get("meeting") or {}
    mdate = meeting.get("date", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", mdate or ""):
        err(f"meeting.date 必填且格式为 YYYY-MM-DD，当前：{mdate!r}")
    method = meeting.get("method", "")
    if method not in METHODS:
        err(f"meeting.method 必须为 {METHODS} 之一，当前：{method!r}")
    if method == "其他" and not (meeting.get("method_other") or "").strip():
        err("meeting.method 为“其他”时必须填写 method_other")
    if method in ("会议评审", "函审、会议评审结合") and not (meeting.get("location") or "").strip():
        warn("会议评审/结合评审建议填写 meeting.location（评审地点）")

    conclusion = review.get("conclusion", "")
    if conclusion not in CONCLUSIONS:
        err(f"conclusion 必须为 {CONCLUSIONS} 之一，当前：{conclusion!r}")

    # ---- 不予通过项 ----
    items = review.get("reject_items")
    if not isinstance(items, list) or len(items) != 8:
        err(f"reject_items 必须为 8 项（对应评审表 1-8 项），当前 {len(items) if isinstance(items, list) else type(items).__name__}")
        items = items if isinstance(items, list) else []
    seen = set()
    for it in items:
        no = it.get("no")
        if not isinstance(no, int) or not (1 <= no <= 8):
            err(f"reject_items[].no 应为 1-8 的整数，当前：{no!r}")
            continue
        if no in seen:
            err(f"reject_items 序号重复：{no}")
        seen.add(no)
        if not isinstance(it.get("is_reject"), bool):
            err(f"不予通过项 {no} 的 is_reject 必须为 true/false")
        if no == 8 and it.get("is_reject") and not (it.get("detail") or "").strip():
            err("第 8 项判定为“是”时，必须在 detail 中写明具体情形")
    missing = sorted(set(range(1, 9)) - seen)
    if items and missing:
        err(f"reject_items 缺少序号：{missing}")

    any_reject = any(bool(it.get("is_reject")) for it in items if isinstance(it, dict))
    if any_reject and conclusion != "未通过评审":
        err("存在“不予通过项”判为“是”，conclusion 必须为“未通过评审”（江苏办法第十三条）")
    if conclusion == "未通过评审" and not any_reject:
        warn("conclusion 为“未通过评审”但 8 项不予通过项均为“否”，请确认是否漏勾或确有其他重大缺陷")

    # ---- 评审过程 / 总体评价 ----
    process = (review.get("process") or "").strip()
    overall = (review.get("overall") or "").strip()
    if len(process) < 15:
        err("process（评审过程）过短，应写明时间、组织单位、评审方式、专家人数及结论性描述")
    if company and company not in process:
        warn("process 中未出现企业名称，请核对评审过程表述")
    if len(overall) < 10:
        err("overall（总体评价）过短，应给出总体评价与后续处理意见")

    # ---- 修改意见和建议 ----
    comments = review.get("comments")
    if not isinstance(comments, list) or not comments:
        err("comments 必须为非空数组（小标题 + 条目）")
        comments = []
    total_items = 0
    for ci, sec in enumerate(comments):
        h = (sec.get("heading") or "").strip()
        its = sec.get("items") or []
        if not h:
            err(f"comments[{ci}].heading 不能为空")
        if not its:
            warn(f"comments[{ci}]（{h}）没有条目，填表时只出现小标题")
        for ii, item in enumerate(its):
            s = str(item).strip()
            total_items += 1
            if len(s) < 6:
                warn(f"comments[{ci}] 第 {ii + 1} 条过短：{s!r}")
            if len(s) > 400:
                warn(f"comments[{ci}] 第 {ii + 1} 条 {len(s)} 字，建议拆分或精简（评审表篇幅有限）")
    if conclusion in ("原则通过但需进行修改复核", "未通过评审") and total_items == 0:
        err(f"结论为“{conclusion}”时，comments 至少应有 1 条修改意见")
    if conclusion == "通过评审" and total_items > 0:
        warn("结论为“通过评审”但仍有修改意见和建议，建议改为“原则通过但需进行修改复核”")
    if total_items > 30:
        warn(f"修改意见共 {total_items} 条，表格会过长，建议合并同类项")

    # ---- 详细问题（可选，供审核留痕） ----
    findings = review.get("findings") or []
    if not isinstance(findings, list):
        err("findings 必须为数组")
        findings = []
    for fi, f in enumerate(findings):
        fid = f.get("id") or f"findings[{fi}]"
        if not f.get("issue"):
            err(f"{fid} 缺少 issue")
        sev = f.get("severity")
        if sev and sev not in SEVERITIES:
            warn(f"{fid} severity 建议使用 重大/较大/一般/瑕疵，当前：{sev!r}")
        rj = f.get("reject_item")
        if rj is not None and (not isinstance(rj, int) or not (1 <= rj <= 8)):
            err(f"{fid} reject_item 应为 1-8 或 null，当前：{rj!r}")
        if rj is not None and not (f.get("evidence_quote") or "").strip() and not f.get("needs_manual_review"):
            warn(f"{fid} 关联了不予通过项但缺少 evidence_quote（原文摘录），请补充或标 needs_manual_review=true")

    return errors, warnings


def main():
    ap = argparse.ArgumentParser(description="校验审核结果 JSON")
    ap.add_argument("path")
    ap.add_argument("--strict", action="store_true", help="把警告也视为错误")
    args = ap.parse_args()
    with open(args.path, "r", encoding="utf-8") as f:
        review = json.load(f)
    errors, warnings = validate(review, strict=args.strict)
    for w in warnings:
        print(f"[WARN] {w}")
    for e in errors:
        print(f"[ERROR] {e}")
    if errors:
        print(f"\n校验未通过：{len(errors)} 个错误，{len(warnings)} 个警告")
        sys.exit(1)
    print(f"[OK] 校验通过（警告 {len(warnings)} 个）")


if __name__ == "__main__":
    main()
