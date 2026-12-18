#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""extract_text.py — 将突发环境事件应急预案相关文本提取为 Markdown。

支持：.docx / .docm / .pdf / .txt / .md（.doc 请先另存为 .docx）
用法：
    python extract_text.py <文件路径> [--out extracted.md] [--max-chars 60000] [--force]

退出码：0 成功；2 参数/文件错误；4 疑似扫描件 PDF（需 OCR 后再审）。
"""
import argparse
import os
import re
import sys


def _clean(s: str) -> str:
    s = s.replace("\r", "").replace("\u3000", " ")
    s = re.sub(r"[ \t]+\n", "\n", s)
    return s.strip()


def _count_docx_images(path: str) -> int:
    import zipfile

    try:
        with zipfile.ZipFile(path) as z:
            return sum(1 for n in z.namelist() if n.startswith("word/media/"))
    except Exception:
        return 0


def _extract_docx_xml_fallback(path: str) -> str:
    """当 python-docx 因损坏关系（如 NULL）或 .docm 失败时，直接解析 word/document.xml。"""
    import zipfile
    import xml.etree.ElementTree as ET

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        xml_bytes = z.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{ns}body")
    if body is None:
        return ""
    out = []
    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            txt = _clean("".join(t.text for t in child.iter(f"{ns}t") if t.text))
            if not txt:
                continue
            pstyle = child.find(f".//{ns}pStyle")
            val = pstyle.attrib.get(f"{ns}val", "") if pstyle is not None else ""
            m = re.match(r"(?i)(?:heading\s*)?(\d)$", val or "")
            if m and (val.lower().startswith("heading") or val.isdigit()):
                out.append("#" * min(int(m.group(1)), 4) + " " + txt)
            else:
                out.append(txt)
        elif tag == "tbl":
            rows = []
            for tr in child.findall(f"{ns}tr"):
                cells = []
                for tc in tr.findall(f"{ns}tc"):
                    ps = []
                    for p in tc.findall(f"{ns}p"):
                        s = _clean("".join(t.text for t in p.iter(f"{ns}t") if t.text))
                        if s:
                            ps.append(s)
                    cells.append(" ".join(ps).replace("\n", " ").replace("|", "／"))
                if cells:
                    rows.append(cells)
            if not rows:
                continue
            width = max(len(r) for r in rows)
            rows = [r + [""] * (width - len(r)) for r in rows]
            out.append("")
            out.append("| " + " | ".join(rows[0]) + " |")
            out.append("|" + "|".join(["---"] * width) + "|")
            for r in rows[1:]:
                out.append("| " + " | ".join(r) + " |")
            out.append("")
    return "\n".join(out)


def extract_docx(path: str) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    img_count = _count_docx_images(path)
    try:
        doc = Document(path)
        out = []
        body = doc.element.body
        for child in body.iterchildren():
            tag = child.tag.split("}")[-1]
            if tag == "p":
                p = Paragraph(child, doc)
                text = _clean(p.text)
                if not text:
                    continue
                style = p.style.name if p.style is not None else ""
                m = re.match(r"(?i)heading\s*(\d)", style or "")
                if m:
                    out.append("#" * min(int(m.group(1)), 4) + " " + text)
                elif style and style.lower() == "title":
                    out.append("# " + text)
                else:
                    out.append(text)
            elif tag == "tbl":
                t = Table(child, doc)
                rows = []
                for row in t.rows:
                    cells = []
                    prev = None
                    for c in row.cells:
                        txt = _clean(c.text).replace("\n", " ").replace("|", "／")
                        # 合并单元格会重复返回同一 tc，去重相邻重复
                        if c._tc is prev:
                            continue
                        prev = c._tc
                        cells.append(txt)
                    rows.append(cells)
                if not rows:
                    continue
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                out.append("")
                out.append("| " + " | ".join(rows[0]) + " |")
                out.append("|" + "|".join(["---"] * width) + "|")
                for r in rows[1:]:
                    out.append("| " + " | ".join(r) + " |")
                out.append("")
        result = "\n".join(out)
    except Exception as exc:
        sys.stderr.write(f"[WARN] python-docx 解析失败（{exc}），改用 XML 兜底提取。\n")
        result = _extract_docx_xml_fallback(path)

    if img_count > 0:
        sys.stderr.write(f"[INFO] 检测到内嵌图片 {img_count} 张（word/media/）\n")
        result = f"<!-- embedded_images: {img_count} -->\n\n" + result
    return result


def extract_pdf(path: str, force: bool = False) -> str:
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            raise SystemExit("缺少 pymupdf：请先安装（pip install pymupdf）或改用粘贴文本方式。")
    doc = pymupdf.open(path)
    pages = []
    total_chars = 0
    for i, page in enumerate(doc):
        t = page.get_text("text") or ""
        total_chars += len(re.sub(r"\s", "", t))
        pages.append(f"\n<!-- page {i + 1} -->\n" + _clean(t))
    n = max(len(doc), 1)
    avg = total_chars / n
    if avg < 50 and not force:
        sys.stderr.write(
            f"[WARN] 疑似扫描件 PDF：共 {n} 页，平均每页 {avg:.1f} 个字符（<50）。\n"
            "       请先 OCR（如 ocrmypdf / WPS 文字识别）后再审，或加 --force 强行提取残缺文本。\n"
        )
        raise SystemExit(4)
    return "\n".join(pages)


def extract_plain(path: str) -> str:
    for enc in ("utf-8", "utf-8-sig", "gb18030", "gbk"):
        try:
            with open(path, "r", encoding=enc) as f:
                return _clean(f.read())
        except UnicodeDecodeError:
            continue
    raise SystemExit("无法识别文本编码，请转存为 UTF-8 后重试。")


def extract(path: str, force: bool = False) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".docx", ".docm"):
        return extract_docx(path)
    if ext == ".pdf":
        return extract_pdf(path, force=force)
    if ext in (".txt", ".md", ".markdown"):
        return extract_plain(path)
    if ext == ".doc":
        raise SystemExit("暂不支持旧版 .doc，请先用 Word/WPS 另存为 .docx，或直接粘贴文本。")
    raise SystemExit(f"不支持的文件类型：{ext}")


def main():
    ap = argparse.ArgumentParser(description="提取应急预案文本为 Markdown")
    ap.add_argument("path", help="输入文件路径（docx/docm/pdf/txt/md）")
    ap.add_argument("--out", help="输出 Markdown 文件路径（缺省打印到标准输出）")
    ap.add_argument("--max-chars", type=int, default=0, help="限制输出字符数（超长文档分块用）")
    ap.add_argument("--force", action="store_true", help="PDF 扫描件也强行提取")
    args = ap.parse_args()

    if not os.path.isfile(args.path):
        raise SystemExit(f"文件不存在：{args.path}")
    text = extract(args.path, force=args.force)
    if args.max_chars and len(text) > args.max_chars:
        text = text[: args.max_chars] + f"\n\n<!-- 已截断，原文共 {len(text)} 字符 -->\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        sys.stderr.write(f"[OK] 已写入 {args.out}（{len(text)} 字符）\n")
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        print(text)


if __name__ == "__main__":
    main()
