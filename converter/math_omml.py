from __future__ import annotations

import html
from lxml import etree

from .ooxml_reader import NS

M_NS = NS["m"]


def _local(el: etree._Element) -> str:
    return etree.QName(el).localname


def _get_val(el: etree._Element | None, default: str = "") -> str:
    if el is None:
        return default
    return el.get(f"{{{M_NS}}}val") or el.get("val") or default


def _convert_children(el: etree._Element) -> str:
    return "".join(omml_node_to_mathml(child) for child in el)


def _convert_run(el: etree._Element) -> str:
    texts = []
    for t in el.findall(f"{{{M_NS}}}t"):
        if t.text:
            texts.append(t.text)
    raw = "".join(texts)
    if not raw:
        return ""
    escaped = html.escape(raw)
    if raw.strip().isdigit() or (raw.replace(".", "", 1).isdigit()):
        return f"<mn>{escaped}</mn>"
    if len(raw.strip()) == 1 and raw.strip() in "+-*/=<>≤≥≠±×÷·(),[]{}∑∫∏√∞πθασβγ":
        return f"<mo>{escaped}</mo>"
    if len(raw.strip()) <= 2 and raw.strip().isalpha():
        return f"<mi>{escaped}</mi>"
    return f"<mtext>{escaped}</mtext>"


def omml_node_to_mathml(el: etree._Element) -> str:
    tag = _local(el)

    if tag in ("oMathPara",):
        inner = _convert_children(el)
        return f'<math xmlns="http://www.w3.org/1998/Math/MathML" display="block">{inner}</math>'

    if tag == "oMath":
        inner = _convert_children(el)
        return f'<math xmlns="http://www.w3.org/1998/Math/MathML">{inner}</math>'

    if tag == "r":
        return _convert_run(el)

    if tag == "f":
        num = el.find(f"{{{M_NS}}}num")
        den = el.find(f"{{{M_NS}}}den")
        num_html = f"<mrow>{_convert_children(num)}</mrow>" if num is not None else "<mrow></mrow>"
        den_html = f"<mrow>{_convert_children(den)}</mrow>" if den is not None else "<mrow></mrow>"
        return f"<mfrac>{num_html}{den_html}</mfrac>"

    if tag == "sSup":
        e = el.find(f"{{{M_NS}}}e")
        sup = el.find(f"{{{M_NS}}}sup")
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else "<mrow></mrow>"
        s_h = f"<mrow>{_convert_children(sup)}</mrow>" if sup is not None else "<mrow></mrow>"
        return f"<msup>{e_h}{s_h}</msup>"

    if tag == "sSub":
        e = el.find(f"{{{M_NS}}}e")
        sub = el.find(f"{{{M_NS}}}sub")
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else "<mrow></mrow>"
        s_h = f"<mrow>{_convert_children(sub)}</mrow>" if sub is not None else "<mrow></mrow>"
        return f"<msub>{e_h}{s_h}</msub>"

    if tag == "sSubSup":
        e = el.find(f"{{{M_NS}}}e")
        sub = el.find(f"{{{M_NS}}}sub")
        sup = el.find(f"{{{M_NS}}}sup")
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else "<mrow></mrow>"
        sub_h = f"<mrow>{_convert_children(sub)}</mrow>" if sub is not None else "<mrow></mrow>"
        sup_h = f"<mrow>{_convert_children(sup)}</mrow>" if sup is not None else "<mrow></mrow>"
        return f"<msubsup>{e_h}{sub_h}{sup_h}</msubsup>"

    if tag == "rad":
        deg = el.find(f"{{{M_NS}}}deg")
        e = el.find(f"{{{M_NS}}}e")
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else "<mrow></mrow>"
        deg_h = _convert_children(deg).strip() if deg is not None else ""
        if deg_h:
            return f"<mroot>{e_h}<mrow>{deg_h}</mrow></mroot>"
        return f"<msqrt>{e_h}</msqrt>"

    if tag == "nary":
        pr = el.find(f"{{{M_NS}}}naryPr")
        chr_el = pr.find(f"{{{M_NS}}}chr") if pr is not None else None
        op = html.escape(_get_val(chr_el, "∫"))
        sub = el.find(f"{{{M_NS}}}sub")
        sup = el.find(f"{{{M_NS}}}sup")
        e = el.find(f"{{{M_NS}}}e")
        sub_h = _convert_children(sub).strip() if sub is not None else ""
        sup_h = _convert_children(sup).strip() if sup is not None else ""
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else "<mrow></mrow>"
        if sub_h and sup_h:
            op_part = f"<msubsup><mo>{op}</mo><mrow>{sub_h}</mrow><mrow>{sup_h}</mrow></msubsup>"
        elif sub_h:
            op_part = f"<msub><mo>{op}</mo><mrow>{sub_h}</mrow></msub>"
        elif sup_h:
            op_part = f"<msup><mo>{op}</mo><mrow>{sup_h}</mrow></msup>"
        else:
            op_part = f"<mo>{op}</mo>"
        return f"<mrow>{op_part}{e_h}</mrow>"

    if tag == "d":
        pr = el.find(f"{{{M_NS}}}dPr")
        beg = html.escape(_get_val(pr.find(f"{{{M_NS}}}begChr") if pr is not None else None, "("))
        end = html.escape(_get_val(pr.find(f"{{{M_NS}}}endChr") if pr is not None else None, ")"))
        parts = []
        for child in el:
            if _local(child) == "e":
                parts.append(f"<mrow>{_convert_children(child)}</mrow>")
        inner = "<mo>,</mo>".join(parts)
        return f"<mrow><mo>{beg}</mo>{inner}<mo>{end}</mo></mrow>"

    if tag == "m":
        rows = []
        for mr in el.findall(f"{{{M_NS}}}mr"):
            cells = [f"<mtd>{_convert_children(e)}</mtd>" for e in mr.findall(f"{{{M_NS}}}e")]
            rows.append(f"<mtr>{''.join(cells)}</mtr>")
        return f"<mtable>{''.join(rows)}</mtable>"

    if tag == "eqArr":
        rows = [f"<mtr><mtd>{_convert_children(e)}</mtd></mtr>" for e in el.findall(f"{{{M_NS}}}e")]
        return f"<mtable>{''.join(rows)}</mtable>"

    if tag == "func":
        fname = el.find(f"{{{M_NS}}}fName")
        e = el.find(f"{{{M_NS}}}e")
        fn_h = f"<mrow>{_convert_children(fname)}</mrow>" if fname is not None else ""
        e_h = f"<mrow>{_convert_children(e)}</mrow>" if e is not None else ""
        return f"<mrow>{fn_h}{e_h}</mrow>"

    if tag in ("e", "num", "den", "sub", "sup", "deg", "fName"):
        return _convert_children(el)

    if tag in ("oMathParaPr", "rPr", "fPr", "sSupPr", "sSubPr", "sSubSupPr", "radPr", "dPr", "naryPr", "ctrlPr", "mPr"):
        return ""

    return _convert_children(el)
