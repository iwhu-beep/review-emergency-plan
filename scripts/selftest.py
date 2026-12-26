#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""selftest.py — 本 skill 回归自检（不依赖网络）。

用法：python scripts/selftest.py
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
SKILL = BASE.parent
SCRIPTS = BASE
sys.path.insert(0, str(SCRIPTS))

import precheck  # noqa: E402
import validate_review  # noqa: E402
from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def test_precheck():
    print("1) precheck.py 初筛")
    text = (SKILL / "tests" / "golden" / "sample_plan_text.md").read_text(encoding="utf-8")
    reg = precheck.load_json("regulation_status.json")
    db = precheck.load_json("hj941_substances.json")
    regs = precheck.check_regs(text, "2026-12-18", reg)
    msgs = " || ".join(f["message"] for f in regs)
    for kw in ["环境保护法", "国办发〔2013〕101号", "国家突发公共事件总体应急预案", "苏政办发〔2012〕153号", "突发事件应对法", "消防法"]:
        check(f"法规时效命中：{kw}", kw in msgs)
    check("已废止法律不重复报", sum(1 for f in regs if "环境保护法" in f["message"]) == 1,
          str(sum(1 for f in regs if "环境保护法" in f["message"])))
    check("重复列示提示 HJ589-2021", "HJ589-2021" in msgs)
    q = precheck.check_q(text, db)
    check("Q 表识别 2 行", len(q["rows"]) == 2, str(len(q["rows"])))
    check("复算 Q≈0.05044", q["computed_q"] is not None and abs(q["computed_q"] - 0.05044) < 1e-6, str(q["computed_q"]))
    check("Q 与声明值不一致告警", any("不一致" in i["message"] for i in q["issues"]))
    om = " || ".join(c["keyword"] for c in q["omission_candidates"])
    check("遗漏候选含 盐酸/氨水", "盐酸" in om and "氨水" in om, om)
    check("非附录A物质提示含 氢氧化钠", "氢氧化钠" in om)
    c = precheck.scan_consistency(text)
    check("报告时限扫描≥2条", len(c["report_time"]) >= 2, str(len(c["report_time"])))

    # 回归测试：敏感目标表不触发 Q 值误报、错写标准号与未来年份检测
    extra = (
        "| 环境要素 | 环境保护对象名称 | 方位 | 最近距离（m） | 规模 |\n"
        "|---|---|---|---|---|\n"
        "| 水环境 | 条堆河 | E | 413 | 小型 |\n\n"
        "参考标准：《大气污染物综合排放标准》（GB32/4041-2021）、《环境空气质量标准》（GB3095-2026）、主席令[2028]6号、《安全法》。\n"
    )
    q_extra = precheck.check_q(extra, db)
    check("敏感目标表不误算入 Q 值", q_extra["computed_q"] is None and not q_extra["rows"], str(q_extra))
    r_extra = " || ".join(f["message"] for f in precheck.check_regs(extra, "2026-12-18", reg))
    check("识别 GB32 错写", "GB32/4041-2021" in r_extra, r_extra)
    check("识别 GB3095-2026 年号错误", "GB3095-2026" in r_extra, r_extra)
    check("识别未来主席令文号", "2028" in r_extra, r_extra)
    check("识别《安全法》漏字", "安全法" in r_extra, r_extra)


def test_validate():
    print("2) validate_review.py 校验")
    sample = json.loads((SKILL / "tests" / "golden" / "review_shangshan.json").read_text(encoding="utf-8"))
    e, w = validate_review.validate(sample)
    check("黄金样例通过", not e, "; ".join(e))

    bad = copy.deepcopy(sample)
    bad["reject_items"][1]["is_reject"] = True
    e, _ = validate_review.validate(bad)
    check("有不予通过项但结论非未通过 → 报错", any("未通过评审" in x for x in e))

    bad2 = copy.deepcopy(sample)
    bad2["reject_items"] = bad2["reject_items"][:7]
    e, _ = validate_review.validate(bad2)
    check("reject_items 少于8项 → 报错", any("8 项" in x for x in e))

    bad3 = copy.deepcopy(sample)
    bad3["meeting"]["method"] = "其他"
    bad3["meeting"]["method_other"] = ""
    e, _ = validate_review.validate(bad3)
    check("method=其他 缺 method_other → 报错", any("method_other" in x for x in e))

    bad4 = copy.deepcopy(sample)
    bad4["conclusion"] = "未通过评审"
    bad4["reject_items"][7] = {"no": 8, "is_reject": True, "detail": ""}
    e, _ = validate_review.validate(bad4)
    check("第8项为是但缺 detail → 报错", any("detail" in x for x in e))


def test_fill():
    print("3) fill_review_form.py 填表")
    sample = json.loads((SKILL / "tests" / "golden" / "review_shangshan.json").read_text(encoding="utf-8"))
    template = str(SKILL / "assets" / "低风险企业预案评审意见表-模板.docx")
    with tempfile.TemporaryDirectory() as td:
        rj = os.path.join(td, "review.json")
        out = os.path.join(td, "out.docx")
        with open(rj, "w", encoding="utf-8") as f:
            json.dump(sample, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, str(SCRIPTS / "fill_review_form.py"), "--template", template,
                            "--review", rj, "--out", out], capture_output=True, text=True, encoding="utf-8")
        check("填表脚本退出码0", r.returncode == 0, r.stderr[-300:])
        d = Document(out)
        t = d.tables[0]
        title = next((p.text for p in d.paragraphs if "评审意见表" in p.text and "低环境风险" not in p.text), "")
        check("标题写入企业名", title.startswith("江苏上善纸业有限公司"), title)
        header_style = next((s for s in d.styles if (s.name or "").lower() == "header"), None)
        header_pPr = header_style.element.find(qn("w:pPr")) if header_style is not None else None
        check("生成文件无页眉横线", header_pPr is None or header_pPr.find(qn("w:pBdr")) is None)
        check("评审时间写入", "2026年12月17日" in t.rows[0].cells[0].paragraphs[0].text)
        check("评审方式勾选函审", "☑函审" in t.rows[1].cells[0].paragraphs[0].text)
        check("评审结论勾选原则通过", "☑原则通过但需进行修改复核" in t.rows[2].cells[0].paragraphs[0].text)
        boxes = [p.text for p in t.rows[3].cells[1].paragraphs if "是" in p.text and "否" in p.text]
        check("8 项均为否", len(boxes) == 8 and all(b == "□是☑否" for b in boxes), str(boxes))
        r4 = t.rows[4].cells[0].paragraphs
        check("评审过程写入", "3位专家" in r4[1].text)
        check("总体评价写入", "上报备案" in r4[3].text)
        r6 = t.rows[6].cells[0].paragraphs
        check("修改意见共18段(2+5标题+11条)", len(r6) == 18, str(len(r6)))
        check("小标题与编号", r6[2].text == "一、风险评估报告" and r6[3].text.startswith("1、表3.4.3-1"))
        check("最后一段为第五节", r6[-2].text.startswith("五、") and r6[-1].text.startswith("1、"))

        # 不予通过 + 未通过评审 + 第8项补充
        s2 = copy.deepcopy(sample)
        s2["conclusion"] = "未通过评审"
        s2["reject_items"][1] = {"no": 2, "is_reject": True, "detail": "Q值判断错误"}
        s2["reject_items"][7] = {"no": 8, "is_reject": True, "detail": "风险评估报告与现场处置预案章节大量缺失"}
        s2["meeting"]["method"] = "其他"
        s2["meeting"]["method_other"] = "现场核查"
        rj2 = os.path.join(td, "review2.json")
        out2 = os.path.join(td, "out2.docx")
        with open(rj2, "w", encoding="utf-8") as f:
            json.dump(s2, f, ensure_ascii=False)
        r = subprocess.run([sys.executable, str(SCRIPTS / "fill_review_form.py"), "--template", template,
                            "--review", rj2, "--out", out2], capture_output=True, text=True, encoding="utf-8")
        check("填表脚本(未通过)退出码0", r.returncode == 0, r.stderr[-300:])
        d2 = Document(out2)
        t2 = d2.tables[0]
        boxes2 = [p.text for p in t2.rows[3].cells[1].paragraphs if "是" in p.text and "否" in p.text]
        check("第2项为是", boxes2[1] == "☑是□否", boxes2[1])
        check("第8项为是", boxes2[7] == "☑是□否", boxes2[7])
        left = " ".join(p.text for p in t2.rows[3].cells[0].paragraphs)
        check("第8项具体情形写入", "风险评估报告与现场处置预案章节大量缺失" in left)
        check("评审方式其他+说明", "☑其他：现场核查" in t2.rows[1].cells[0].paragraphs[0].text)
        check("评审结论未通过", "☑未通过评审" in t2.rows[2].cells[0].paragraphs[0].text)


def test_extract():
    print("4) extract_text.py 提取")
    src = str(SKILL / "assets" / "低风险企业预案评审意见表-模板.docx")
    r = subprocess.run([sys.executable, str(SCRIPTS / "extract_text.py"), src], capture_output=True, text=True, encoding="utf-8")
    check("docx 提取成功", r.returncode == 0 and "突发环境事件应急预案评审意见表" in r.stdout)
    check("表格提取为管道表", "|" in r.stdout and "不予通过项" in r.stdout)


def main():
    print("== review-emergency-plan 自检 ==")
    test_precheck()
    test_validate()
    test_fill()
    test_extract()
    print()
    if FAILS:
        print(f"FAILED: {len(FAILS)} 项未通过 -> {FAILS}")
        sys.exit(1)
    print("ALL PASS")


if __name__ == "__main__":
    main()
