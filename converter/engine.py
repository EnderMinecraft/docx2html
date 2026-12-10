from __future__ import annotations

import html
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from lxml import etree

from .css_renderer import CssRenderer, TableCellData, TableData, TableRowData
from .math_omml import omml_node_to_mathml
from .media_handler import MediaAsset, MediaHandler
from .kntt_renderer import KnttStealthRenderer, StealthOptions
from .nocss_renderer import NoCssRenderer
from .ooxml_reader import DocxPackage, NS, qn, read_docx
from .style_resolver import BorderSpec, ParagraphStyle, StyleResolver, emu_to_px, twips_to_pt


@dataclass
class ConversionOptions:
    force_no_css: bool = False
    stealth_kntt: bool = False
    stealth_options: StealthOptions = field(default_factory=StealthOptions)
    image_mode: str = "base64"  # "base64" | "assets"
    include_headers_footers: bool = True
    title: Optional[str] = None


@dataclass
class ConversionResult:
    html: str
    assets: Dict[str, MediaAsset] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)


RendererType = Union[CssRenderer, NoCssRenderer, KnttStealthRenderer]


class _DocumentConverter:
    def __init__(self, pkg: DocxPackage, options: ConversionOptions) -> None:
        self.pkg = pkg
        self.options = options
        self.styles = StyleResolver(pkg)
        self.media = MediaHandler(mode=options.image_mode)
        if options.stealth_kntt:
            self.renderer = KnttStealthRenderer(force_no_css=options.force_no_css, stealth_options=options.stealth_options)
        elif options.force_no_css:
            self.renderer = NoCssRenderer()
        else:
            self.renderer = CssRenderer()
        self.warnings: List[str] = []
        self.stats: Dict[str, int] = {"paragraphs": 0, "tables": 0, "images": 0, "equations": 0}
        self._used_footnotes: List[str] = []
        self._used_endnotes: List[str] = []

    def _detect_dominant_font(self, body: etree._Element) -> Optional[str]:
        counts: Dict[str, int] = {}
        for p_el in body.findall(".//" + qn("w", "p")):
            p_style = self.styles.resolve_paragraph(p_el)
            for r_el in p_el.findall(".//" + qn("w", "r")):
                r_style = self.styles.resolve_run(r_el, p_style)
                if r_style.is_monospace:
                    continue
                txt = "".join(t.text or "" for t in r_el.findall(qn("w", "t")))
                if not txt.strip():
                    continue
                ff = r_style.font_family or self.styles.doc_run_default.font_family
                if ff:
                    counts[ff] = counts.get(ff, 0) + len(txt)
        if not counts:
            return self.styles.doc_run_default.font_family
        return max(counts.items(), key=lambda kv: kv[1])[0]

    def convert(self) -> ConversionResult:
        body = self.pkg.document_xml.find(qn("w", "body"))
        if body is None:
            raise ValueError("Document has no <w:body> element")

        dominant_font = self._detect_dominant_font(body)
        if dominant_font:
            self.styles.doc_run_default.font_family = dominant_font

        page_geom = self.styles.get_page_geometry()
        title = self.options.title or self.pkg.path.stem

        header_html = ""
        footer_html = ""
        if self.options.include_headers_footers:
            header_html, footer_html = self._convert_headers_footers(body)

        body_html = self._convert_block_container(body, "word/document.xml")
        footnotes_html = self._convert_notes(self.pkg.footnotes_xml, self._used_footnotes, "footnote", "Footnotes")
        endnotes_html = self._convert_notes(self.pkg.endnotes_xml, self._used_endnotes, "endnote", "Endnotes")

        full_html = self.renderer.render_document(
            title=title,
            page_geom=page_geom,
            header_html=header_html,
            body_html=body_html,
            footer_html=footer_html,
            footnotes_html=footnotes_html,
            endnotes_html=endnotes_html,
            doc_font_family=dominant_font,
            doc_font_size_pt=self.styles.doc_run_default.font_size_pt,
            doc_color=self.styles.doc_run_default.color,
        )

        all_warnings = self.warnings + self.media.warnings
        return ConversionResult(
            html=full_html,
            assets=self.media.assets,
            warnings=all_warnings,
            stats=self.stats,
        )

    def _convert_headers_footers(self, body: etree._Element) -> Tuple[str, str]:
        sectPr = body.find(qn("w", "sectPr"))
        if sectPr is None:
            all_sect = body.findall(".//" + qn("w", "sectPr"))
            if all_sect:
                sectPr = all_sect[-1]
        if sectPr is None:
            return "", ""

        header_parts: List[str] = []
        footer_parts: List[str] = []

        for ref in sectPr.findall(qn("w", "headerReference")):
            if ref.get(qn("w", "type"), "default") == "default":
                rid = ref.get(qn("r", "id"))
                if rid:
                    rel = self.pkg.get_rel("word/document.xml", rid)
                    if rel:
                        part = self.pkg.resolve_target("word/document.xml", rel.target)
                        xml_root = self.pkg.get_part_xml(part)
                        if xml_root is not None:
                            header_parts.append(self._convert_block_container(xml_root, part))

        for ref in sectPr.findall(qn("w", "footerReference")):
            if ref.get(qn("w", "type"), "default") == "default":
                rid = ref.get(qn("r", "id"))
                if rid:
                    rel = self.pkg.get_rel("word/document.xml", rid)
                    if rel:
                        part = self.pkg.resolve_target("word/document.xml", rel.target)
                        xml_root = self.pkg.get_part_xml(part)
                        if xml_root is not None:
                            footer_parts.append(self._convert_block_container(xml_root, part))

        return "\n".join(p for p in header_parts if p), "\n".join(p for p in footer_parts if p)

    def _convert_notes(
        self,
        notes_xml: Optional[etree._Element],
        used_ids: List[str],
        kind: str,
        heading: str,
    ) -> str:
        if notes_xml is None or not used_ids:
            return ""
        tag = qn("w", kind)
        notes_by_id: Dict[str, etree._Element] = {}
        for note in notes_xml.findall(tag):
            nid = note.get(qn("w", "id"))
            if nid:
                notes_by_id[nid] = note

        part_name = f"word/{kind}s.xml"
        items: List[str] = []
        for idx, nid in enumerate(used_ids, start=1):
            note_el = notes_by_id.get(nid)
            if note_el is None:
                continue
            inner = self._convert_block_container(note_el, part_name)
            items.append(f'<li id="{kind}-{nid}">{inner}</li>')

        if not items:
            return ""
        return f"<h4>{heading}</h4>\n<ol>\n" + "\n".join(items) + "\n</ol>"

    def _iter_block_elements(self, container: etree._Element):
        for child in container:
            local = etree.QName(child).localname
            if local in ("p", "tbl"):
                yield child
            elif local == "sdt":
                if self._is_sdt_form_control(child):
                    yield child
                else:
                    sdt_content = child.find(qn("w", "sdtContent"))
                    if sdt_content is not None:
                        yield from self._iter_block_elements(sdt_content)
            elif local == "oMathPara":
                yield child

    def _convert_block_container(self, container: etree._Element, part_path: str) -> str:
        blocks = list(self._iter_block_elements(container))
        out: List[str] = []
        list_stack: List[Tuple[bool, int]] = []  # (ordered, ilvl)
        code_buffer: List[str] = []
        code_style: Optional[ParagraphStyle] = None

        def flush_code() -> None:
            nonlocal code_buffer, code_style
            if code_buffer:
                out.append(self.renderer.render_code_block(code_buffer, code_style or ParagraphStyle()))
                code_buffer = []
                code_style = None

        def close_lists_to(target_level: int = -1) -> None:
            while list_stack and list_stack[-1][1] > target_level:
                ordered, _ = list_stack.pop()
                out.append(self.renderer.render_list_close(ordered))

        for el in blocks:
            local = etree.QName(el).localname

            if local == "oMathPara":
                flush_code()
                close_lists_to(-1)
                self.stats["equations"] += 1
                out.append(f"<p>{omml_node_to_mathml(el)}</p>")
                continue

            if local == "sdt":
                ctrl_html = self._extract_sdt_control(el)
                if ctrl_html is not None:
                    flush_code()
                    close_lists_to(-1)
                    out.append(f"<p>{ctrl_html}</p>")
                continue

            if local == "tbl":
                flush_code()
                close_lists_to(-1)
                out.append(self._convert_table(el, part_path))
                continue

            # Paragraph
            self.stats["paragraphs"] += 1
            p_style = self.styles.resolve_paragraph(el)
            if self.options.stealth_kntt and ((not self.options.force_no_css) or self.options.stealth_options.use_p_style_color):
                run_colors = []
                for r_el in el.findall(".//" + qn("w", "r")):
                    txt = "".join(t.text or "" for t in r_el.findall(qn("w", "t")))
                    if txt.strip():
                        rs = self.styles.resolve_run(r_el, p_style)
                        run_colors.append(rs.color or self.styles.doc_run_default.color)
                if run_colors and len(set(run_colors)) == 1 and run_colors[0]:
                    p_style.run_defaults.color = run_colors[0]
            inner_html, is_empty, has_page_break = self._convert_paragraph_runs(el, p_style, part_path)

            # Check if it's a horizontal divider paragraph (empty + bottom border)
            if is_empty and "bottom" in p_style.borders and p_style.borders["bottom"].style != "none":
                flush_code()
                close_lists_to(-1)
                out.append(self.renderer.render_hr())
                continue

            # Check if it's a pure page break paragraph
            if is_empty and has_page_break:
                flush_code()
                close_lists_to(-1)
                out.append(self.renderer.render_page_break())
                continue

            # Code block heuristic: monospace paragraph with shading or border
            is_code_para = (
                p_style.num_id is None
                and p_style.heading_level is None
                and (
                    (p_style.style_name and "code" in p_style.style_name.lower())
                    or (p_style.run_defaults.is_monospace and (p_style.background or p_style.borders))
                )
            )
            if is_code_para:
                close_lists_to(-1)
                code_buffer.append(inner_html)
                code_style = p_style
                continue
            else:
                flush_code()

            # List item?
            if p_style.num_id is not None:
                lvl = p_style.ilvl if p_style.ilvl is not None else 0
                num_lvl = self.styles.get_numbering_level(p_style.num_id, lvl)
                num_fmt = num_lvl.num_fmt if num_lvl else "bullet"
                ordered = num_fmt != "bullet"
                start = num_lvl.start if num_lvl else 1

                if not list_stack:
                    for lv in range(lvl + 1):
                        out.append(self.renderer.render_list_open(ordered, num_fmt, start, lv))
                        list_stack.append((ordered, lv))
                else:
                    curr_ordered, curr_lvl = list_stack[-1]
                    if lvl > curr_lvl:
                        for lv in range(curr_lvl + 1, lvl + 1):
                            out.append(self.renderer.render_list_open(ordered, num_fmt, start, lv))
                            list_stack.append((ordered, lv))
                    elif lvl < curr_lvl:
                        close_lists_to(lvl)
                        if not list_stack or list_stack[-1][0] != ordered:
                            if list_stack:
                                old_ord, _ = list_stack.pop()
                                out.append(self.renderer.render_list_close(old_ord))
                            out.append(self.renderer.render_list_open(ordered, num_fmt, start, lvl))
                            list_stack.append((ordered, lvl))
                    elif curr_ordered != ordered:
                        old_ord, _ = list_stack.pop()
                        out.append(self.renderer.render_list_close(old_ord))
                        out.append(self.renderer.render_list_open(ordered, num_fmt, start, lvl))
                        list_stack.append((ordered, lvl))

                out.append(self.renderer.render_list_item(p_style, inner_html))
                continue

            close_lists_to(-1)

            if p_style.heading_level is not None and not is_empty:
                out.append(self.renderer.render_heading(p_style.heading_level, p_style, inner_html))
            elif p_style.is_quote:
                out.append(self.renderer.render_blockquote(p_style, inner_html))
            else:
                out.append(self.renderer.render_paragraph(p_style, inner_html, is_empty))
                if has_page_break:
                    out.append(self.renderer.render_page_break())

        flush_code()
        close_lists_to(-1)
        return "\n".join(out)

    def _render_run_tokens(self, tokens: List[Tuple[str, object]], p_style: ParagraphStyle) -> str:
        eff_default = (
            self.styles.doc_run_default.merge(p_style.run_defaults)
            if (self.options.stealth_kntt and ((not self.options.force_no_css) or self.options.stealth_options.use_p_style_color))
            else self.styles.doc_run_default
        )

        # Coalesce adjacent text tokens with identical RunStyle (and absorb bridging whitespace)
        merged: List[Tuple[str, object]] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok[0] == "raw":
                merged.append(tok)
                i += 1
                continue

            _, text_val, r_style = tok  # type: ignore[misc]
            buf = [text_val]
            j = i + 1
            while j < len(tokens) and tokens[j][0] == "text":
                _, next_txt, next_style = tokens[j]  # type: ignore[misc]
                if next_style == r_style:
                    buf.append(next_txt)
                    j += 1
                elif (
                    isinstance(next_txt, str)
                    and next_txt.strip() == ""
                    and not getattr(next_style, "background", None)
                    and not getattr(next_style, "underline", None)
                    and not getattr(next_style, "strike", None)
                    and j + 1 < len(tokens)
                    and tokens[j + 1][0] == "text"
                    and tokens[j + 1][2] == r_style
                ):
                    buf.append(next_txt)
                    buf.append(tokens[j + 1][1])
                    j += 2
                else:
                    break
            merged.append(("text", "".join(buf), r_style))  # type: ignore[arg-type]
            i = j

        out: List[str] = []
        for tok in merged:
            if tok[0] == "raw":
                out.append(tok[1])  # type: ignore[arg-type]
            else:
                _, text_val, r_style = tok  # type: ignore[misc]
                out.append(self.renderer.render_run(text_val, r_style, eff_default))  # type: ignore[arg-type]
        return "".join(out)


    def _is_sdt_form_control(self, sdt_elem: etree._Element) -> bool:
        sdtPr = sdt_elem.find(qn("w", "sdtPr"))
        if sdtPr is None:
            return False
        return (
            sdtPr.find(qn("w14", "checkbox")) is not None
            or sdtPr.find(qn("w", "dropDownList")) is not None
            or sdtPr.find(qn("w", "comboBox")) is not None
            or sdtPr.find(qn("w", "text")) is not None
        )

    def _extract_sdt_control(self, sdt_elem: etree._Element) -> Optional[str]:
        sdtPr = sdt_elem.find(qn("w", "sdtPr"))
        if sdtPr is None:
            return None
        sdtContent = sdt_elem.find(qn("w", "sdtContent"))
        content_text = (
            "".join(t.text or "" for t in sdtContent.findall(".//" + qn("w", "t")))
            if sdtContent is not None
            else ""
        )
        is_placeholder = sdtPr.find(qn("w", "showingPlcHdr")) is not None

        cb = sdtPr.find(qn("w14", "checkbox"))
        if cb is not None:
            chk_el = cb.find(qn("w14", "checked"))
            val = chk_el.get(qn("w14", "val"), "1") if chk_el is not None else "0"
            checked = val.lower() in ("1", "true", "on")
            return self.renderer.render_checkbox(checked)

        dd = sdtPr.find(qn("w", "dropDownList"))
        if dd is None:
            dd = sdtPr.find(qn("w", "comboBox"))
        if dd is not None:
            selected_text = "" if is_placeholder else content_text.strip()
            opts: List[Tuple[str, str, bool]] = []
            for it in dd.findall(qn("w", "listItem")):
                disp = it.get(qn("w", "displayText")) or it.get(qn("w", "value")) or ""
                val = it.get(qn("w", "value")) or disp
                is_sel = bool(selected_text and (selected_text == disp or selected_text == val))
                opts.append((val, disp, is_sel))
            if not opts and selected_text:
                opts.append((selected_text, selected_text, True))
            return self.renderer.render_select(opts)

        if sdtPr.find(qn("w", "text")) is not None:
            val = "" if is_placeholder else content_text
            ph = content_text if is_placeholder else ""
            return self.renderer.render_text_input(val, ph)

        return None

    def _render_legacy_ffdata(self, ff_data: etree._Element, result_text: str) -> Optional[str]:
        cb = ff_data.find(qn("w", "checkBox"))
        if cb is not None:
            chk = cb.find(qn("w", "checked"))
            if chk is None:
                chk = cb.find(qn("w", "default"))
            val = chk.get(qn("w", "val"), "1") if chk is not None else "0"
            checked = val.lower() in ("1", "true", "on")
            return self.renderer.render_checkbox(checked)

        dd = ff_data.find(qn("w", "ddList"))
        if dd is not None:
            res_el = dd.find(qn("w", "result"))
            if res_el is None:
                res_el = dd.find(qn("w", "default"))
            sel_idx: Optional[int] = None
            if res_el is not None and res_el.get(qn("w", "val")) is not None:
                try:
                    sel_idx = int(res_el.get(qn("w", "val")))  # type: ignore[arg-type]
                except ValueError:
                    sel_idx = None
            opts: List[Tuple[str, str, bool]] = []
            for idx, entry in enumerate(dd.findall(qn("w", "listEntry"))):
                val = entry.get(qn("w", "val"), "")
                opts.append((val, val, sel_idx == idx))
            return self.renderer.render_select(opts)

        ti = ff_data.find(qn("w", "textInput"))
        if ti is not None:
            def_el = ti.find(qn("w", "default"))
            val = result_text.strip() if result_text.strip() else (def_el.get(qn("w", "val"), "") if def_el is not None else "")
            return self.renderer.render_text_input(val)

        return None

    def _convert_paragraph_runs(
        self, p_elem: etree._Element, p_style: ParagraphStyle, part_path: str
    ) -> Tuple[str, bool, bool]:
        tokens: List[Tuple[str, object]] = []
        has_page_break = False
        active_ff: Optional[etree._Element] = None
        in_ff_result = False
        ff_result_parts: List[str] = []

        for child in p_elem:
            local = etree.QName(child).localname
            if local == "r":
                fld_char = child.find(qn("w", "fldChar"))
                if fld_char is not None:
                    ftype = fld_char.get(qn("w", "fldCharType"))
                    if ftype == "begin":
                        ff = fld_char.find(qn("w", "ffData"))
                        if ff is not None:
                            active_ff = ff
                            in_ff_result = False
                            ff_result_parts = []
                            continue
                    elif ftype == "separate" and active_ff is not None:
                        in_ff_result = True
                        continue
                    elif ftype == "end" and active_ff is not None:
                        ctrl_html = self._render_legacy_ffdata(active_ff, "".join(ff_result_parts))
                        if ctrl_html is not None:
                            tokens.append(("raw", ctrl_html))
                        active_ff = None
                        in_ff_result = False
                        ff_result_parts = []
                        continue

                if active_ff is not None:
                    if in_ff_result:
                        ff_result_parts.extend(t.text or "" for t in child.findall(qn("w", "t")))
                    continue

                r_toks, pb = self._convert_run_tokens(child, p_style, part_path)
                tokens.extend(r_toks)
                if pb:
                    has_page_break = True
            elif local == "hyperlink":
                rid = child.get(qn("r", "id"))
                anchor = child.get(qn("w", "anchor"))
                tooltip = child.get(qn("w", "tooltip"))
                href = ""
                if rid:
                    rel = self.pkg.get_rel(part_path, rid)
                    if rel:
                        href = rel.target
                elif anchor:
                    href = f"#{anchor}"

                link_toks: List[Tuple[str, object]] = []
                for sub in child:
                    if etree.QName(sub).localname == "r":
                        rt, pb = self._convert_run_tokens(sub, p_style, part_path)
                        link_toks.extend(rt)
                        if pb:
                            has_page_break = True
                if self.options.stealth_kntt and self.options.stealth_options.strip_link_color:
                    link_toks = [
                        (tok[0], tok[1], replace(tok[2], color=None)) if tok[0] == "text" else tok  # type: ignore[arg-type]
                        for tok in link_toks
                    ]
                inner_str = self._render_run_tokens(link_toks, p_style)
                if href:
                    tokens.append(("raw", self.renderer.render_hyperlink(href, inner_str, title=tooltip)))
                else:
                    tokens.append(("raw", inner_str))
            elif local in ("oMath", "oMathPara"):
                self.stats["equations"] += 1
                tokens.append(("raw", omml_node_to_mathml(child)))
            elif local == "sdt":
                ctrl_html = self._extract_sdt_control(child)
                if ctrl_html is not None:
                    tokens.append(("raw", ctrl_html))
                else:
                    sdt_content = child.find(qn("w", "sdtContent"))
                    if sdt_content is not None:
                        for sub in sdt_content:
                            if etree.QName(sub).localname == "r":
                                rt, pb = self._convert_run_tokens(sub, p_style, part_path)
                                tokens.extend(rt)
                                if pb:
                                    has_page_break = True

        joined = self._render_run_tokens(tokens, p_style)
        is_empty = len(joined.strip()) == 0
        return joined, is_empty, has_page_break

    def _convert_run_tokens(
        self, r_elem: etree._Element, p_style: ParagraphStyle, part_path: str
    ) -> Tuple[List[Tuple[str, object]], bool]:
        r_style = self.styles.resolve_run(r_elem, p_style)
        toks: List[Tuple[str, object]] = []
        has_page_break = False

        for child in r_elem:
            local = etree.QName(child).localname
            if local == "t":
                if child.text:
                    toks.append(("text", html.escape(child.text), r_style))  # type: ignore[arg-type]
            elif local == "tab":
                toks.append(("raw", " " if self.options.stealth_kntt else "&emsp;"))
            elif local == "br":
                btype = child.get(qn("w", "type"), "textWrapping")
                if btype == "page":
                    has_page_break = True
                else:
                    toks.append(("raw", "<br>"))
            elif local == "cr":
                toks.append(("raw", "<br>"))
            elif local == "drawing":
                toks.append(("raw", self._convert_drawing(child, p_style, part_path)))
            elif local == "pict":
                toks.append(("raw", self._convert_pict(child, p_style, part_path)))
            elif local == "footnoteReference":
                nid = child.get(qn("w", "id"))
                if nid and nid not in ("-1", "0"):
                    if nid not in self._used_footnotes:
                        self._used_footnotes.append(nid)
                    idx = self._used_footnotes.index(nid) + 1
                    toks.append(("raw", f'<sup><a href="#footnote-{nid}">[{idx}]</a></sup>'))
            elif local == "endnoteReference":
                nid = child.get(qn("w", "id"))
                if nid and nid not in ("-1", "0"):
                    if nid not in self._used_endnotes:
                        self._used_endnotes.append(nid)
                    idx = self._used_endnotes.index(nid) + 1
                    toks.append(("raw", f'<sup><a href="#endnote-{nid}">[e{idx}]</a></sup>'))
            elif local == "AlternateContent":
                choice = child.find(qn("mc", "Choice"))
                fallback = child.find(qn("mc", "Fallback"))
                branch = choice if choice is not None else fallback
                if branch is not None:
                    for sub in branch:
                        slocal = etree.QName(sub).localname
                        if slocal == "drawing":
                            toks.append(("raw", self._convert_drawing(sub, p_style, part_path)))
                        elif slocal == "pict":
                            toks.append(("raw", self._convert_pict(sub, p_style, part_path)))

        return toks, has_page_break

    def _convert_drawing(self, drawing: etree._Element, p_style: ParagraphStyle, part_path: str) -> str:
        # Check for text box inside drawing
        txbx = drawing.find(".//" + qn("w", "txbxContent"))
        if txbx is not None:
            inner_html = self._convert_block_container(txbx, part_path)
            return self.renderer.render_textbox(inner_html)

        # Check for image blip
        blip = drawing.find(".//" + qn("a", "blip"))
        if blip is None:
            return ""
        rid = blip.get(qn("r", "embed"))
        if not rid:
            return ""
        rel = self.pkg.get_rel(part_path, rid)
        if not rel:
            return ""
        media_path = self.pkg.resolve_target(part_path, rel.target)
        raw_bytes = self.pkg.get_media(media_path)
        if not raw_bytes:
            return ""
        src = self.media.register_image(media_path, raw_bytes)
        if not src:
            return ""

        self.stats["images"] += 1
        extent = drawing.find(".//" + qn("wp", "extent"))
        w_px = emu_to_px(extent.get("cx")) if extent is not None else None
        h_px = emu_to_px(extent.get("cy")) if extent is not None else None
        doc_pr = drawing.find(".//" + qn("wp", "docPr"))
        alt = (doc_pr.get("descr") or doc_pr.get("name") or "image") if doc_pr is not None else "image"
        return self.renderer.render_image(src, alt, w_px, h_px, p_style.alignment)

    def _convert_pict(self, pict: etree._Element, p_style: ParagraphStyle, part_path: str) -> str:
        txbx = pict.find(".//" + qn("w", "txbxContent"))
        if txbx is not None:
            inner_html = self._convert_block_container(txbx, part_path)
            return self.renderer.render_textbox(inner_html)

        imagedata = pict.find(".//" + qn("v", "imagedata"))
        if imagedata is not None:
            rid = imagedata.get(qn("r", "id"))
            if rid:
                rel = self.pkg.get_rel(part_path, rid)
                if rel:
                    media_path = self.pkg.resolve_target(part_path, rel.target)
                    raw_bytes = self.pkg.get_media(media_path)
                    if raw_bytes:
                        src = self.media.register_image(media_path, raw_bytes)
                        if src:
                            self.stats["images"] += 1
                            return self.renderer.render_image(src, "image", None, None, p_style.alignment)
        return ""

    def _convert_table(self, tbl_elem: etree._Element, part_path: str) -> str:
        self.stats["tables"] += 1
        tblPr = tbl_elem.find(qn("w", "tblPr"))
        tbl_borders: Dict[str, BorderSpec] = {}
        width_pt: Optional[float] = None
        width_pct: Optional[float] = None
        alignment: Optional[str] = None
        default_cell_pad: Optional[Dict[str, float]] = None

        if tblPr is not None:
            tblW = tblPr.find(qn("w", "tblW"))
            if tblW is not None:
                w_val = tblW.get(qn("w", "w"))
                w_type = tblW.get(qn("w", "type"), "dxa")
                if w_type == "pct" and w_val:
                    try:
                        width_pct = round(int(w_val) / 50.0, 1)
                    except ValueError:
                        pass
                elif w_type == "dxa" and w_val:
                    width_pt = twips_to_pt(w_val)

            jc = tblPr.find(qn("w", "jc"))
            if jc is not None:
                val = jc.get(qn("w", "val"))
                if val in ("left", "center", "right"):
                    alignment = val

            bdr_el = tblPr.find(qn("w", "tblBorders"))
            if bdr_el is not None:
                for side in ("top", "bottom", "left", "right", "insideH", "insideV"):
                    s_el = bdr_el.find(qn("w", side))
                    if s_el is not None:
                        tbl_borders[side] = self.styles.parse_border(s_el)

            cmar = tblPr.find(qn("w", "tblCellMar"))
            if cmar is not None:
                pad: Dict[str, float] = {}
                for side in ("top", "bottom", "left", "right"):
                    s_el = cmar.find(qn("w", side))
                    if s_el is not None:
                        pt = twips_to_pt(s_el.get(qn("w", "w")))
                        if pt is not None:
                            pad[side] = pt
                if pad:
                    default_cell_pad = pad

        # Parse rows and resolve vMerge / gridSpan
        grid_cols_pt: List[float] = []
        tbl_grid = tbl_elem.find(qn("w", "tblGrid"))
        if tbl_grid is not None:
            for gc in tbl_grid.findall(qn("w", "gridCol")):
                gpt = twips_to_pt(gc.get(qn("w", "w")))
                if gpt:
                    grid_cols_pt.append(gpt)
        geom = self.styles.get_page_geometry()
        printable_pt = max(100.0, geom.width_pt - geom.margin_left_pt - geom.margin_right_pt)
        printable_h_pt = max(100.0, geom.height_pt - geom.margin_top_pt - geom.margin_bottom_pt)

        total_grid_pt = sum(grid_cols_pt) if grid_cols_pt else 0.0
        if width_pct is None and width_pt is None and total_grid_pt > 0:
            if total_grid_pt >= printable_pt * 0.8:
                width_pct = 100.0
            else:
                width_pt = total_grid_pt

        raw_rows = tbl_elem.findall(qn("w", "tr"))
        grid_rows: List[List[Optional[TableCellData]]] = []
        row_headers: List[bool] = []
        row_heights: List[Optional[float]] = []

        for tr in raw_rows:
            trPr = tr.find(qn("w", "trPr"))
            is_hdr = trPr is not None and trPr.find(qn("w", "tblHeader")) is not None
            row_headers.append(is_hdr)
            r_h_pt: Optional[float] = None
            if trPr is not None:
                tr_h = trPr.find(qn("w", "trHeight"))
                if tr_h is not None:
                    r_h_pt = twips_to_pt(tr_h.get(qn("w", "val")))
            row_heights.append(r_h_pt)
            row_cells: List[Optional[TableCellData]] = []

            for tc in tr.findall(qn("w", "tc")):
                tcPr = tc.find(qn("w", "tcPr"))
                colspan = 1
                vmerge_val: Optional[str] = None
                cell_w_pt: Optional[float] = None
                cell_bg: Optional[str] = None
                cell_valign: Optional[str] = None
                cell_borders: Dict[str, BorderSpec] = {}
                cell_pad = dict(default_cell_pad) if default_cell_pad else None

                if tcPr is not None:
                    gs = tcPr.find(qn("w", "gridSpan"))
                    if gs is not None and gs.get(qn("w", "val")):
                        try:
                            colspan = max(1, int(gs.get(qn("w", "val"))))  # type: ignore[arg-type]
                        except ValueError:
                            pass

                    vm = tcPr.find(qn("w", "vMerge"))
                    if vm is not None:
                        vmerge_val = vm.get(qn("w", "val"), "continue")

                    tcW = tcPr.find(qn("w", "tcW"))
                    if tcW is not None and tcW.get(qn("w", "type"), "dxa") == "dxa":
                        cell_w_pt = twips_to_pt(tcW.get(qn("w", "w")))

                    cell_bg = self.styles.resolve_shading(tcPr.find(qn("w", "shd")))

                    va = tcPr.find(qn("w", "vAlign"))
                    if va is not None:
                        v_val = va.get(qn("w", "val"))
                        if v_val == "center":
                            cell_valign = "middle"
                        elif v_val in ("top", "bottom"):
                            cell_valign = v_val

                    tcBdr = tcPr.find(qn("w", "tcBorders"))
                    if tcBdr is not None:
                        for side in ("top", "bottom", "left", "right"):
                            s_el = tcBdr.find(qn("w", side))
                            if s_el is not None:
                                cell_borders[side] = self.styles.parse_border(s_el)

                # Inherit insideH/insideV borders if not explicitly overridden
                for side in ("top", "bottom"):
                    if side not in cell_borders and "insideH" in tbl_borders:
                        cell_borders[side] = tbl_borders[side]
                for side in ("left", "right"):
                    if side not in cell_borders and "insideV" in tbl_borders:
                        cell_borders[side] = tbl_borders[side]

                if vmerge_val == "continue" and grid_rows:
                    col_idx = len(row_cells)
                    # Find the starting cell above in the same column
                    for prev_r in range(len(grid_rows) - 1, -1, -1):
                        if col_idx < len(grid_rows[prev_r]) and grid_rows[prev_r][col_idx] is not None:
                            grid_rows[prev_r][col_idx].rowspan += 1  # type: ignore[union-attr]
                            break
                    for _ in range(colspan):
                        row_cells.append(None)
                else:
                    blocks_html = self._convert_block_container(tc, part_path)
                    col_start_idx = len(row_cells)
                    cell_w_pct: Optional[float] = None
                    if grid_cols_pt and total_grid_pt > 0 and col_start_idx < len(grid_cols_pt):
                        span_pt = sum(grid_cols_pt[col_start_idx : col_start_idx + colspan])
                        if span_pt > 0:
                            cell_w_pct = round(span_pt / total_grid_pt * 100.0, 1)
                    cell_data = TableCellData(
                        blocks_html=blocks_html,
                        colspan=colspan,
                        rowspan=1,
                        is_header=is_hdr,
                        width_pt=cell_w_pt,
                        width_pct=cell_w_pct,
                        background=cell_bg,
                        valign=cell_valign,
                        borders=cell_borders,
                        padding_pt=cell_pad,
                    )
                    row_cells.append(cell_data)
                    for _ in range(colspan - 1):
                        row_cells.append(None)

            grid_rows.append(row_cells)

        table_rows = [
            TableRowData(
                cells=[c for c in r if c is not None],
                is_header=row_headers[i],
                height_pt=row_heights[i],
            )
            for i, r in enumerate(grid_rows)
        ]
        total_height_pt = (
            sum(h for h in row_heights if h is not None)
            if any(h is not None for h in row_heights)
            else None
        )
        outer_borders = {k: v for k, v in tbl_borders.items() if k in ("top", "bottom", "left", "right")}
        return self.renderer.render_table(
            TableData(
                rows=table_rows,
                width_pt=width_pt,
                width_pct=width_pct,
                height_pt=total_height_pt,
                printable_width_pt=printable_pt,
                printable_height_pt=printable_h_pt,
                alignment=alignment,
                borders=outer_borders,
            )
        )


def convert_docx_to_html(docx_path: str | Path, options: Optional[ConversionOptions] = None) -> ConversionResult:
    opts = options or ConversionOptions()
    pkg = read_docx(docx_path)
    converter = _DocumentConverter(pkg, opts)
    return converter.convert()
