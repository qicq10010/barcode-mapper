# -*- coding: utf-8 -*-
"""
极简 .xlsx 读取器: 只读第一个工作表的单元格值, 只用标准库。
.xlsx 本质是一个 zip, 里面是几份 XML, 没必要为此依赖 openpyxl。

Minimal first-sheet .xlsx reader, stdlib only.
"""

import io
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation


def _local(tag):
    """去掉命名空间, 兼容 WPS / 严格 OOXML 等不同写法"""
    return tag.rsplit("}", 1)[-1]


def _children(el, name):
    return [c for c in el if _local(c.tag) == name]


def _text(el):
    """<si>/<is> 的文字: 直接的 t + 富文本 r/t, 忽略注音 rPh"""
    out = []
    for c in el:
        n = _local(c.tag)
        if n == "t":
            out.append(c.text or "")
        elif n == "r":
            out.extend(t.text or "" for t in _children(c, "t"))
    return "".join(out)


def _number(s):
    """数字转成不带科学计数法的写法; 整数返回 int, 长条码不丢位"""
    try:
        d = Decimal(s)
    except InvalidOperation:
        return s
    if not d.is_finite():
        return s
    if d == d.to_integral_value():
        return int(d)
    return format(d, "f")


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]*", ref or "").group(0):
        n = n * 26 + ord(ch) - 64
    return n - 1


def _first_sheet(z):
    names = z.namelist()
    try:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = dict((r.get("Id"), r.get("Target")) for r in rels)
        for sheets in _children(wb, "sheets"):
            for sh in _children(sheets, "sheet"):
                rid = [v for k, v in sh.attrib.items() if _local(k) == "id"]
                t = target.get(rid[0]) if rid else None
                if t:
                    p = t[1:] if t.startswith("/") else posixpath.normpath("xl/" + t)
                    if p in names:
                        return p
    except (KeyError, ET.ParseError):
        pass
    found = sorted(n for n in names if re.match(r"xl/worksheets/[^/]+\.xml$", n))
    if not found:
        raise ValueError("no worksheet")
    return found[0]


def read_rows(data):
    """bytes -> [[值, ...], ...], 空单元格为 None, 空行保留以便行号对得上"""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            shared = [_text(si) for si in _children(root, "si")]
        sheet = ET.fromstring(z.read(_first_sheet(z)))

    rows = []
    for sd in _children(sheet, "sheetData"):
        for row in _children(sd, "row"):
            want = int(row.get("r") or len(rows) + 1)
            if len(rows) < want - 1 <= 1048576:
                rows.extend([] for _ in range(want - 1 - len(rows)))
            cells = []
            for c in _children(row, "c"):
                i = _col(c.get("r"))
                if i < 0:
                    i = len(cells)
                if i > 50:          # 只用得到前三列
                    break
                while len(cells) <= i:
                    cells.append(None)
                kind = c.get("t") or "n"
                if kind == "inlineStr":
                    cells[i] = "".join(_text(x) for x in _children(c, "is"))
                    continue
                v = _children(c, "v")
                if not v or v[0].text is None:
                    continue
                raw = v[0].text
                if kind == "s":
                    cells[i] = shared[int(raw)]
                elif kind == "n":
                    cells[i] = _number(raw)
                else:
                    cells[i] = raw
            rows.append(cells)
    return rows
