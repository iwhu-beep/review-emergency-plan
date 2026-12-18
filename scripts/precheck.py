#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""precheck.py — 突发环境事件应急预案审核初筛（法规时效 + Q值核算 + 关键口径扫描）。

用法：
    python precheck.py extracted.md [--date 2026-12-18] [--format md|json] [--out precheck.md]

说明：本脚本只做“初筛”，输出均为线索，必须回原文/官网复核后方可写入审核意见。
"""
import argparse
import datetime as _dt
import json
import os
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA = BASE.parent / "data"

STD_RE = re.compile(r"(?:GB/T|GB/Z|GB|HJ/T|HJ|DB\d+(?:/T)?|AQ|SH|JGJ)\s*\d+(?:\.\d+)?(?:\s*-\s*\d{4})?")
DOCNO_RE = re.compile(r"[〔\[（(]\s*(?:19|20)\d{2}\s*[〕\]）)]\s*\d+\s*号")


def load_json(name):
    with open(DATA / name, "r", encoding="utf-8") as f:
        return json.load(f)


def _lines(text):
    return text.splitlines()


def _ctx(text, start, end, pad=28):
    a = max(0, start - pad)
    b = min(len(text), end + pad)
    s = text[a:b].replace("\n", " ")
    return re.sub(r"\s+", " ", s).strip()


def _lineno(text, pos):
    return text.count("\n", 0, pos) + 1


def add(findings, level, category, message, evidence="", advice="", line=0):
    findings.append({
        "level": level, "category": category, "message": message,
        "evidence": evidence, "advice": advice, "line": line,
    })


# --------------------------------------------------------------------------- #
# 1. 法规时效
# --------------------------------------------------------------------------- #
def check_regs(text, review_date, reg):
    findings = []
    lines = _lines(text)

    # 1.1 2026-08-15 后引用已废止的 10 部法律
    if review_date >= "2026-08-15":
        for law in reg["repealed_laws_by_code"]:
            spans = []
            for key in {law["name"], law["alias"]}:
                pat = re.compile(re.escape(key) + r"(?!律)")
                for m in pat.finditer(text):
                    spans.append((m.start(), m.end()))
            spans.sort()
            last_end = -1
            for s, e in spans:
                if s < last_end:
                    continue
                last_end = e
                add(findings, "高", "法规时效",
                    f"引用已废止的《{law['alias']}》（{law['repealed']} 起废止），应改引《{law['replaced_by']}》对应条款",
                    _ctx(text, s, e), "按《生态环境法典》对应编章条款改写编制依据；历史沿革说明除外",
                    _lineno(text, s))
    else:
        # 施行前：仅提示过渡
        for law in reg["repealed_laws_by_code"]:
            if law["alias"] in text:
                add(findings, "提示", "法规时效",
                    f"文中引用《{law['alias']}》，该法将于 {law['repealed']} 废止并由《生态环境法典》替代，建议提前衔接",
                    "", "", 0)

    # 1.2 已废止/被替代的文件、标准
    for rep in reg["replacements"]:
        old = rep["old"]
        if old in text:
            for m in re.finditer(re.escape(old), text):
                add(findings, rep.get("level", "中"), "法规时效",
                    f"引用已被替代/废止的“{old}”，现行为：{rep['new']}",
                    _ctx(text, m.start(), m.end()), "更新依据名称、文号或标准年号；若为历史说明请注明“已废止”",
                    _lineno(text, m.start()))

    # 1.3 法律年份核对
    for yc in reg["year_checks"]:
        law = yc["law"]
        for m in re.finditer(re.escape(law), text):
            win = text[max(0, m.start() - 40): m.end() + 40]
            for y in yc["old_years"]:
                if y in win:
                    add(findings, yc.get("level", "中"), "法规时效",
                        f"《{law}》版本年份疑似过期：文中出现“{y}”，现行为 {yc['current']}",
                        _ctx(text, m.start(), m.end(), pad=40), "核对并更新法律版本年份及对应条款", _lineno(text, m.start()))
                    break

    # 1.4 重复列示（标准号 / 文号）
    for m in STD_RE.finditer(text):
        pass
    std_counts = {}
    for m in STD_RE.finditer(text):
        key = re.sub(r"\s+", "", m.group(0)).upper()
        std_counts.setdefault(key, []).append(m.start())
    for key, poss in std_counts.items():
        if len(poss) >= 2 and not key.endswith(("年",)):
            add(findings, "提示", "引用规范",
                f"标准“{key}”在文中出现 {len(poss)} 次，请核对是否在同一依据清单内重复列示",
                _ctx(text, poss[0], poss[0] + len(key)), "同一依据只列一次；正文引用处可简称标准号", _lineno(text, poss[0]))
    doc_counts = {}
    for i, ln in enumerate(lines):
        if re.search(r"依据|法规|文件|办法|通知|指南|标准|规范", ln):
            for m in DOCNO_RE.finditer(ln):
                key = re.sub(r"\s+", "", m.group(0))
                doc_counts.setdefault(key, []).append((i + 1, ln.strip()[:60]))
    for key, occ in doc_counts.items():
        if len(occ) >= 2:
            add(findings, "提示", "引用规范",
                f"文号“{key}”在依据类段落中出现 {len(occ)} 次，请核对是否重复列示",
                occ[0][1], "删除重复列示", occ[0][0])

    # 1.5 标准缺年号
    for m in re.finditer(r"(?<![A-Za-z])(HJ|GB|DB\d+|GB/T|HJ/T)\s*\d+(?:\.\d+)?(?!\s*-\s*\d{4})(?![\d.])", text):
        s = m.group(0)
        if s.upper().startswith(("HJ", "GB")):
            add(findings, "提示", "引用规范",
                f"标准“{s.strip()}”未标注年号，建议补全为“标准号-年号”",
                _ctx(text, m.start(), m.end()), "补全年号并核对现行版本", _lineno(text, m.start()))

    # 1.6 技术标准混入法律法规段落
    sec_pat = re.compile(r"(法律法规|政策法规|法律依据|法规依据|规范性文件|编制依据)")
    for i, ln in enumerate(lines):
        if sec_pat.search(ln) and not STD_RE.search(ln):
            block = "\n".join(lines[i + 1: i + 22])
            m = STD_RE.search(block)
            if m:
                add(findings, "提示", "引用规范",
                    "“法律法规/政策法规”段落中混入技术标准（GB/HJ/DB 等），建议将政策法规与技术标准分列",
                    m.group(0), "按“法律法规—部门规章/规范性文件—技术标准/规范”分层列示", i + 1)
                break

    # 1.7 关键依据是否缺失
    region = "江苏" if ("江苏" in text or "苏环" in text or "苏政" in text) else ""
    for exp in reg.get("expected_basis", []):
        if exp.get("region") and exp["region"] != region:
            continue
        hit = any(a in text for a in exp["aliases"]) or exp["name"] in text
        if not hit:
            add(findings, "提示", "引用规范",
                f"未检索到“{exp['name']}”（{exp['hint']}），请核对编制依据是否缺项",
                "", "在依据中补充引用并核对现行版本", 0)

    # 1.8 错写地方标准号、未来/错误标准年号与法名漏字
    for m in re.finditer(r"GB\s*32/\d+(?:\.\d+)?(?:\s*-\s*\d{4})?", text, re.I):
        add(findings, "中", "引用规范",
            f"疑似将地方标准“DB32/...”错写为“{m.group(0).strip()}”",
            _ctx(text, m.start(), m.end()), "核对并更正为 DB32/...", _lineno(text, m.start()))

    try:
        rev_year = int(review_date[:4])
    except Exception:
        rev_year = 2026
    for m in STD_RE.finditer(text):
        ym = re.search(r"-(\d{4})$", m.group(0).replace(" ", ""))
        if ym and int(ym.group(1)) > rev_year:
            add(findings, "高", "法规时效",
                f"标准“{m.group(0).strip()}”年号晚于审核年份 {rev_year}，疑似年号笔误",
                _ctx(text, m.start(), m.end()), "核对现行有效标准年号（如 GB 3095-2012）", _lineno(text, m.start()))
    for m in re.finditer(r"GB\s*3095\s*-\s*2026", text, re.I):
        if rev_year >= 2026:
            add(findings, "高", "法规时效",
                f"标准“{m.group(0).strip()}”疑似年号错误，现行《环境空气质量标准》为 GB 3095-2012（含2018年修改单）",
                _ctx(text, m.start(), m.end()), "核对并更正为 GB 3095-2012", _lineno(text, m.start()))
    for m in re.finditer(r"主席令\s*[\[〔（(]\s*(\d{4})\s*[\]〕）)]\s*\d+\s*号", text):
        if int(m.group(1)) > rev_year:
            add(findings, "高", "法规时效",
                f"引用的“{m.group(0).strip()}”年份晚于审核年份 {rev_year}，疑似虚假或笔误文号",
                _ctx(text, m.start(), m.end()), "核实法律修正案主席令文号", _lineno(text, m.start()))
    for m in re.finditer(r"《(?:中华人民共和国)?安全法》", text):
        add(findings, "中", "引用规范",
            f"法律名称疑似漏字：“{m.group(0)}”（应为《安全生产法》或《国家安全法》）",
            _ctx(text, m.start(), m.end()), "核对并补全法律名称", _lineno(text, m.start()))

    return findings


# --------------------------------------------------------------------------- #
# 2. Q 值核算
# --------------------------------------------------------------------------- #
ALIASES = {
    "液氨": 28, "氨水": 180, "盐酸": 145, "烧碱": None, "氢氧化钠": None, "片碱": None, "液碱": None,
    "双氧水": None, "过氧化氢": None, "天然气": None, "液化石油气": None,
    "柴油": 392, "汽油": 392, "机油": 392, "废机油": 392, "润滑油": 392, "矿物油": 392,
    "燃料油": 392, "原油": 392, "煤气": 34, "乙炔": 52, "丙烷": 53, "甲烷": 49,
}
COMMON_KEYWORDS = [
    "硫酸", "盐酸", "硝酸", "磷酸", "氢氟酸", "氨水", "液氨", "氨气", "氯气", "次氯酸钠", "双氧水",
    "过氧化氢", "甲醇", "乙醇", "丙酮", "乙酸乙酯", "甲苯", "二甲苯", "苯", "苯酚", "甲醛", "乙炔",
    "丙烷", "天然气", "煤气", "柴油", "汽油", "机油", "废机油", "润滑油", "燃料油", "氢氧化钠",
    "烧碱", "液碱", "片碱", "硫化钠", "丙烯腈", "氰化钠", "氰化钾",
]


def _norm(s):
    s = s.replace("（", "(").replace("）", ")").replace("，", ",").replace(" ", "").replace("\u3000", "")
    return s.strip()


def _parse_tables(text):
    """解析 Markdown 管道表，返回 [[{line, cells}, ...], ...]。"""
    tables = []
    cur = []
    for i, ln in enumerate(text.splitlines()):
        s = ln.strip()
        if s.startswith("|") and s.endswith("|") and s.count("|") >= 2:
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells):
                continue
            cur.append({"line": i + 1, "cells": cells})
        else:
            if cur:
                tables.append(cur)
                cur = []
    if cur:
        tables.append(cur)
    return tables


def _header_map(cells):
    """识别表头列：序号/数量/临界量/Q值列。"""
    h = {"seq": None, "qty": None, "crit": None, "ratio": None}
    for i, c in enumerate(cells):
        cc = c.replace(" ", "")
        if any(k in cc for k in ("序号", "编号")) or cc in ("#", "No.", "No"):
            h["seq"] = i
        elif "临界量" in cc:
            h["crit"] = i
        elif any(k in cc for k in ("存在量", "最大", "数量", "储量", "用量", "总量")):
            h["qty"] = i
        elif re.search(r"Q|比值", cc) and "临界" not in cc:
            h["ratio"] = i
    return h


def _is_header(cells):
    joined = "".join(cells)
    return ("序号" in joined or "物质" in joined or "临界量" in joined) and any(
        k in joined for k in ("临界量", "存在量", "数量", "物质名称", "物质")
    )


def _num(s):
    s = s.replace(",", "").replace("，", "").strip()
    s = re.sub(r"(?i)(t/a|t|吨|kg|千克)$", "", s).strip()
    if re.fullmatch(r"-?\d+(?:\.\d+)?", s):
        return float(s)
    return None


def _kw_no(kw, db):
    """把常见物质关键词映射到附录A条目序号；未列入附录A返回 None。"""
    if kw in ALIASES:
        return ALIASES[kw]
    for e in db:
        if _norm(e["name"]) == _norm(kw):
            return e["no"]
    return None


def _match_substance(cells, db):
    """在表格行中匹配附录A物质，返回 (entry, matched_text, via_alias)。"""
    best = None
    for cell in cells:
        c = _norm(cell)
        if not c or len(c) > 40:
            continue
        if _num(cell) is not None or re.fullmatch(r"\d{2,7}-\d{2}-\d", c):
            continue
        for e in db:
            name = _norm(e["name"])
            if c == name:
                score = 1000 + len(name)
            elif name in c:
                score = 500 + len(name)
            elif len(c) >= 2 and c in name:
                score = len(c)
            else:
                continue
            if best is None or score > best[0]:
                best = (score, e, cell, False)
        for alias, no in ALIASES.items():
            if alias in c:
                if no is None:
                    continue
                e = next((x for x in db if x["no"] == no), None)
                if e is not None:
                    score = len(alias) + 0.5
                    if best is None or score > best[0]:
                        best = (score, e, cell, True)
    if best is None:
        return None, "", False
    return best[1], best[2], best[3]


def _is_non_q_table(tbl):
    """跳过敏感目标/受体表、设备表等非风险物质/Q值表，避免将距离(m)等数值误算入 Q 值。"""
    if not tbl:
        return False
    first = "".join(tbl[0]["cells"]).replace(" ", "")
    if any(k in first for k in ("临界量", "Q值", "比值")):
        return False
    if any(k in first for k in ("敏感目标", "环境保护目标", "环境保护对象", "距离", "方位", "环境要素")):
        return True
    if any(k in first for k in ("设备名称", "规格型号", "规格/型号")):
        return True
    return False


def check_q(text, db):
    res = {"rows": [], "computed_q": None, "declared_q": [], "issues": [], "omission_candidates": [], "table_found": False}
    tables = _parse_tables(text)
    matched_nos = set()
    any_table = False
    for tbl in tables:
        if _is_non_q_table(tbl):
            continue
        hdr = None
        for r in tbl:
            cells = r["cells"]
            if _is_header(cells):
                hdr = _header_map(cells)
                continue
            e, matched_text, via_alias = _match_substance(cells, db)
            if e is None:
                continue
            any_table = True
            res["table_found"] = True
            W = float(e["qty"])
            rec = {
                "line": r["line"], "name": e["name"], "no": e["no"], "part": e["part"],
                "critical_db": W, "matched_text": matched_text, "via_alias": via_alias,
                "quantity": None, "critical_declared": None, "ratio": None,
            }
            qty = crit = None
            if hdr and hdr.get("qty") is not None and hdr["qty"] < len(cells):
                qty = _num(cells[hdr["qty"]])
            if hdr and hdr.get("crit") is not None and hdr["crit"] < len(cells):
                crit = _num(cells[hdr["crit"]])
            if qty is None or crit is None:
                nums = []
                for idx, c in enumerate(cells):
                    if hdr and hdr.get("seq") is not None and idx == hdr["seq"]:
                        continue
                    if "%" in c or "浓度" in c:
                        continue
                    v = _num(c)
                    if v is not None:
                        nums.append((idx, v))
                # 无表头兜底：首列为小整数序号时剔除
                if hdr is None and len(nums) >= 3 and nums[0][0] == 0 and float(nums[0][1]).is_integer() and nums[0][1] <= 999:
                    nums = nums[1:]
                if len(nums) >= 2:
                    v1, v2 = nums[0][1], nums[1][1]
                    if abs(v2 - W) <= max(0.01 * W, 0.001):
                        qty, crit = v1, v2
                    elif abs(v1 - W) <= max(0.01 * W, 0.001):
                        qty, crit = v2, v1
                    else:
                        qty, crit = v1, v2
                elif len(nums) == 1:
                    qty = nums[0][1]
            if qty is not None:
                rec["quantity"] = qty
            if crit is not None:
                rec["critical_declared"] = crit
                if abs(crit - W) > max(0.01 * W, 0.001):
                    res["issues"].append({
                        "level": "中", "line": r["line"],
                        "message": f"“{e['name']}”临界量填写为 {crit:g} t，与 HJ 941-2018 附录A 的 {W:g} t 不一致",
                    })
            if qty is None:
                res["issues"].append({"level": "提示", "line": r["line"], "message": f"“{e['name']}”所在行未识别到数量数值，请人工核对"})
            else:
                rec["ratio"] = qty / W
                matched_nos.add(e["no"])
                # 行内 Q 值列核对
                if hdr and hdr.get("ratio") is not None and hdr["ratio"] < len(cells):
                    rr = _num(cells[hdr["ratio"]])
                    if rr is not None and abs(rr - rec["ratio"]) > max(0.05 * abs(rec["ratio"]), 1e-5):
                        res["issues"].append({
                            "level": "中", "line": r["line"],
                            "message": f"“{e['name']}”行内 Q 值 {rr:g} 与 wi/Wi={qty:g}/{W:g}={rec['ratio']:.6g} 不一致",
                        })
            if via_alias:
                res["issues"].append({
                    "level": "提示", "line": r["line"],
                    "message": f"“{matched_text}”按别名匹配为附录A“{e['name']}”（临界量 {W:g} t），请核对浓度/组分等适用条件",
                })
            res["rows"].append(rec)

    if res["rows"]:
        ratios = [r["ratio"] for r in res["rows"] if r["ratio"] is not None]
        if ratios:
            res["computed_q"] = round(sum(ratios), 8)

    # 声明的 Q 值
    decl = []
    for m in re.finditer(r"Q\s*(?:值)?\s*(?:[=＝≈]|为|等于)\s*([0-9]+(?:\.[0-9]+)?)", text):
        try:
            decl.append(float(m.group(1)))
        except ValueError:
            pass
    for m in re.finditer(r"Q\s*[<＜]\s*([0-9]+(?:\.[0-9]+)?)", text):
        try:
            decl.append(float(m.group(1)))
        except ValueError:
            pass
    # 去重保序
    seen = set()
    res["declared_q"] = [x for x in decl if not (x in seen or seen.add(x))]

    says_lt1 = bool(re.search(r"Q\s*(?:值)?\s*(?:[<＜]|小于)\s*1|Q0", text))
    says_ge1 = bool(re.search(r"Q\s*(?:值)?\s*(?:[≥>＞]=?|不小于|大于等于)\s*1", text))
    cq = res["computed_q"]
    if cq is not None:
        if cq >= 1 and says_lt1:
            res["issues"].append({"level": "高", "line": 0, "message": f"复算 Q≈{cq:.6g}（≥1），但文中判定为 Q<1（低环境风险），Q 值或风险物质识别可能错误"})
        if cq < 1 and says_ge1:
            res["issues"].append({"level": "中", "line": 0, "message": f"复算 Q≈{cq:.6g}（<1），但文中按 Q≥1 表述，请核对"})
        if res["declared_q"]:
            ok = any(abs(cq - d) <= max(0.05 * max(abs(d), 1e-12), 1e-6) for d in res["declared_q"])
            if not ok:
                res["issues"].append({
                    "level": "中", "line": 0,
                    "message": f"复算 Q≈{cq:.6g} 与文中声明值 {', '.join(f'{d:g}' for d in res['declared_q'])} 不一致（偏差>5%），请逐项核对最大存在量与临界量",
                })
        elif says_lt1:
            res["issues"].append({"level": "提示", "line": 0, "message": "文中仅作 Q<1 的定性表述，未给出 Q 计算值，建议列明计算过程与结果"})

    # 遗漏候选
    if not any_table:
        res["issues"].append({"level": "提示", "line": 0, "message": "未识别到 Q 值计算表格（需为 Markdown 管道表或可解析表格），请人工核对 Q 值计算过程"})
    found_kw = set()
    for kw in COMMON_KEYWORDS:
        if kw in found_kw:
            continue
        for m in re.finditer(re.escape(kw), text):
            # 跳过匹配到的更长词（如“废机油”命中“机油”）
            if kw == "机油" and "废机油" in _ctx(text, m.start(), m.end(), pad=3):
                continue
            found_kw.add(kw)
            no = _kw_no(kw, db)
            if no is not None:
                if no in matched_nos:
                    break
                e = next((x for x in db if x["no"] == no), None)
                res["omission_candidates"].append({
                    "line": _lineno(text, m.start()), "keyword": kw,
                    "message": f"文中出现“{kw}”，Q 值计算表未见对应物质“{e['name']}”（临界量 {e['qty']:g} t），请核对原辅材料表/最大存在量后补算",
                    "snippet": _ctx(text, m.start(), m.end()),
                })
            else:
                res["omission_candidates"].append({
                    "line": _lineno(text, m.start()), "keyword": kw,
                    "message": f"文中出现“{kw}”，HJ 941-2018 附录A 未列入该物质（不纳入 Q 值计算）；请核实是否需在风险物质识别中说明或按危害特性判定",
                    "snippet": _ctx(text, m.start(), m.end()),
                })
            break
    return res


# --------------------------------------------------------------------------- #
# 3. 关键口径扫描 / 结构完整性
# --------------------------------------------------------------------------- #
TEMPLATE_CLUE_KWS = [
    "喷射雾状碱液", "抗溶性泡沫", "安全生产调度中心", "环保应急组",
    "应急消防组", "疏散警戒组", "通讯联络组", "向估算应急指挥部",
]


def scan_consistency(text):
    out = {"report_time": [], "risk_level": [], "q_mentions": [], "template_clues": [], "unit_counts": {}}
    for m in re.finditer(r"[^\n。；;]{0,30}[0-9一二三四五六七八九十]+\s*(?:小时|分钟)\s*内[^\n。；;]{0,30}", text):
        out["report_time"].append({"line": _lineno(text, m.start()), "text": re.sub(r"\s+", " ", m.group(0)).strip()})
    for m in re.finditer(r"[^\n。；;]{0,25}(?:一般|较大|重大|低)[-—－]?(?:大气|水)?(?:环境)?风险[^\n。；;]{0,25}", text):
        out["risk_level"].append({"line": _lineno(text, m.start()), "text": re.sub(r"\s+", " ", m.group(0)).strip()})
    for m in re.finditer(r"[^\n。；;]{0,20}Q\s*(?:值)?[^\n。；;]{0,35}", text):
        out["q_mentions"].append({"line": _lineno(text, m.start()), "text": re.sub(r"\s+", " ", m.group(0)).strip()})
    for kw in TEMPLATE_CLUE_KWS:
        m = re.search(re.escape(kw), text)
        if m:
            out["template_clues"].append({"line": _lineno(text, m.start()), "keyword": kw, "text": _ctx(text, m.start(), m.end())})
    out["report_time"] = out["report_time"][:15]
    out["risk_level"] = out["risk_level"][:15]
    out["q_mentions"] = out["q_mentions"][:15]
    return out


STRUCT_KEYS = {
    "风险评估报告": ["风险评估", "风险分级", "Q 值", "Q值"],
    "环境应急资源调查报告": ["资源调查", "应急物资", "应急资源"],
    "应急预案/现场处置预案": ["现场处置预案", "综合预案", "专项预案", "应急处置卡"],
    "编制说明": ["编制说明", "编制过程"],
    "一图两单两卡": ["一图两单两卡", "一张图", "风险辨识清单", "应急处置卡"],
    "附图附件": ["附图", "附件"],
}


def scan_structure(text):
    missing = []
    for k, kws in STRUCT_KEYS.items():
        if not any(kw in text for kw in kws):
            missing.append(k)
    return {"missing": missing}


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #
def render_md(res, src, review_date):
    L = []
    L.append("# 应急预案审核初筛报告")
    L.append("")
    L.append(f"- 源文件：`{src}`")
    L.append(f"- 初筛日期：{review_date}")
    L.append("- 说明：以下为规则初筛结果，均为线索，必须回原文/官网复核后再写入审核意见。")
    L.append("")

    L.append("## 一、法规标准时效初筛")
    if not res["regs"]:
        L.append("")
        L.append("未发现明显时效问题。")
    else:
        L.append("")
        L.append("| 级别 | 类别 | 问题 | 原文线索 | 建议 | 行号 |")
        L.append("|---|---|---|---|---|---|")
        for f in res["regs"]:
            ev = (f["evidence"] or "").replace("|", "／")[:60]
            L.append(f"| {f['level']} | {f['category']} | {f['message']} | {ev} | {f['advice']} | {f['line'] or ''} |")
    L.append("")

    q = res["q"]
    L.append("## 二、Q 值核算初筛（HJ 941-2018 附录A）")
    L.append("")
    if q["rows"]:
        L.append("| 行号 | 物质 | 附录A临界量(t) | 表中数量(t) | 表中临界量(t) | wi/Wi | 备注 |")
        L.append("|---|---|---|---|---|---|---|")
        for r in q["rows"]:
            ratio = f"{r['ratio']:.6g}" if r["ratio"] is not None else "—"
            note = "别名匹配" if r["via_alias"] else ""
            L.append(f"| {r['line']} | {r['name']} | {r['critical_db']:g} | {r['quantity'] if r['quantity'] is not None else '—'} | {r['critical_declared'] if r['critical_declared'] is not None else '—'} | {ratio} | {note} |")
        L.append("")
        L.append(f"- 复算 Q 合计：**{q['computed_q'] if q['computed_q'] is not None else '—'}**")
        L.append(f"- 文中声明 Q：{', '.join(f'{x:g}' for x in q['declared_q']) if q['declared_q'] else '未识别到'}")
    else:
        L.append("未识别到可解析的 Q 值计算表。")
    L.append("")
    if q["issues"]:
        L.append("**Q 值疑点：**")
        for it in q["issues"]:
            L.append(f"- [{it['level']}] {it['message']}" + (f"（行 {it['line']}）" if it["line"] else ""))
        L.append("")
    if q["omission_candidates"]:
        L.append("**疑似遗漏/需说明的风险物质（需回原辅材料表、工艺、三废核对）：**")
        for c in q["omission_candidates"]:
            L.append(f"- {c['message']}（行 {c['line']}）")
        L.append("")

    L.append("## 三、关键口径扫描（供人工核对一致性）")
    c = res["consistency"]
    L.append("")
    L.append("**报告时限类表述：**")
    for x in c["report_time"]:
        L.append(f"- 行 {x['line']}：{x['text']}")
    if not c["report_time"]:
        L.append("- 未识别")
    L.append("")
    L.append("**风险等级类表述：**")
    for x in c["risk_level"]:
        L.append(f"- 行 {x['line']}：{x['text']}")
    if not c["risk_level"]:
        L.append("- 未识别")
    L.append("")
    L.append("**Q 值相关表述：**")
    for x in c["q_mentions"]:
        L.append(f"- 行 {x['line']}：{x['text']}")
    if not c["q_mentions"]:
        L.append("- 未识别")
    L.append("")
    if c.get("template_clues"):
        L.append("**模板残留/虚构机构线索（需核实企业实际是否涉及）：**")
        for x in c["template_clues"]:
            L.append(f"- 行 {x['line']}（{x['keyword']}）：{x['text']}")
        L.append("")

    L.append("## 四、结构完整性初筛")
    L.append("")
    if res["structure"]["missing"]:
        L.append("未检索到以下模块关键词（可能是文本缺失，也可能仅为表述不同）：" + "、".join(res["structure"]["missing"]))
    else:
        L.append("主要模块关键词均可检索到。")
    L.append("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="应急预案审核初筛（法规时效 + Q值 + 口径扫描）")
    ap.add_argument("path", help="已提取的 Markdown/TXT 文本")
    ap.add_argument("--date", default=_dt.date.today().isoformat(), help="审核日期 YYYY-MM-DD")
    ap.add_argument("--format", choices=["md", "json"], default="md")
    ap.add_argument("--out", help="输出文件路径（缺省打印到标准输出）")
    args = ap.parse_args()

    if not os.path.isfile(args.path):
        raise SystemExit(f"文件不存在：{args.path}")
    with open(args.path, "r", encoding="utf-8") as f:
        text = f.read()
    reg = load_json("regulation_status.json")
    db = load_json("hj941_substances.json")

    res = {
        "meta": {"source": args.path, "review_date": args.date},
        "regs": check_regs(text, args.date, reg),
        "q": check_q(text, db),
        "consistency": scan_consistency(text),
        "structure": scan_structure(text),
    }
    out = render_md(res, args.path, args.date) if args.format == "md" else json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(out)
        sys.stderr.write(f"[OK] 已写入 {args.out}\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(out)


if __name__ == "__main__":
    main()
