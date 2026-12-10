from __future__ import annotations

import html
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from lxml import etree

from .css_renderer import CssRenderer, TableCellData, TableData, TableRowData
from .math_omml import omml_node_to_mathml
from .media_handler import MediaAsset, MediaHandler
from .nocss_renderer import NoCssRenderer
from .ooxml_reader import DocxPackage, NS, qn, read_docx
from .style_resolver import BorderSpec, ParagraphStyle, StyleResolver, emu_to_px, twips_to_pt


@dataclass
class ConversionOptions:
    force_no_css: bool = False
    image_mode: str = "base64"  # "base64" | "assets"
    include_headers_footers: bool = True
    title: Optional[str] = None


@dataclass
class ConversionResult:
    html: str
    assets: Dict[str, MediaAsset] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    stats: Dict[str, int] = field(default_factory=dict)


RendererType = Union[CssRenderer, NoCssRenderer]


class _DocumentConverter:
    def __init__(self, pkg: DocxPackage, options: ConversionOptions) -> None:
        self.pkg = pkg
        self.options = options
        self.styles = StyleResolver(pkg)
        self.media = MediaHandler(mode=options.image_mode)
        self.renderer: RendererType = NoCssRenderer() if options.force_no_css else CssRenderer()
        self.warnings: List[str] = []
        self.stats: Dict[str, int] = {"paragraphs": 0, "tables": 0, "images": 0, "equations": 0}
        self._used_footnotes: List[str] = []
        self._used_endnotes: List[str] = []

    def convert(self) -> ConversionResult:
        body = self.pkg.document_xml.find(qn("w", "body"))
        if body is None:
            raise ValueError("Document has no <w:body> element")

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

            if local == "tbl":
                flush_code()
                close_lists_to(-1)
                out.append(self._convert_table(el, part_path))
                continue

            # Paragraph
            self.stats["paragraphs"] += 1
            p_style = self.styles.resolve_paragraph(el)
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

    def _convert_paragraph_runs(
        self, p_elem: etree._Element, p_style: ParagraphStyle, part_path: str
    ) -> Tuple[str, bool, bool]:
        parts: List[str] = []
        has_page_break = False

        for child in p_elem:
            local = etree.QName(child).localname
            if local == "r":
                r_html, pb = self._convert_run(child, p_style, part_path)
                parts.append(r_html)
                if pb:
                    has_page_break = True
            elif local == "hyperlink":
                rid = child.get(qn("r", "id"))
                anchor = child.get(qn("w", "anchor"))
                href = ""
                if rid:
                    rel = self.pkg.get_rel(part_path, rid)
                    if rel:
                        href = rel.target
                elif anchor:
                    href = f"#{anchor}"

                link_inner: List[str] = []
                for sub in child:
                    if etree.QName(sub).localname == "r":
                        rh, pb = self._convert_run(sub, p_style, part_path)
                        link_inner.append(rh)
                        if pb:
                            has_page_break = True
                inner_str = "".join(link_inner)
                if href:
                    parts.append(self.renderer.render_hyperlink(href, inner_str))
                else:
                    parts.append(inner_str)
            elif local in ("oMath", "oMathPara"):
                self.stats["equations"] += 1
                parts.append(omml_node_to_mathml(child))
            elif local == "sdt":
                sdt_content = child.find(qn("w", "sdtContent"))
                if sdt_content is not None:
                    for sub in sdt_content:
                        if etree.QName(sub).localname == "r":
                            rh, pb = self._convert_run(sub, p_style, part_path)
                            parts.append(rh)
                            if pb:
                                has_page_break = True

        joined = "".join(parts)
        is_empty = len(joined.strip()) == 0
        return joined, is_empty, has_page_break

    def _convert_run(self, r_elem: etree._Element, p_style: ParagraphStyle, part_path: str) -> Tuple[str, bool]:
        r_style = self.styles.resolve_run(r_elem, p_style)
        out: List[str] = []
        has_page_break = False

        for child in r_elem:
            local = etree.QName(child).localname
            if local == "t":
                if child.text:
                    escaped = html.escape(child.text)
                    out.append(self.renderer.render_run(escaped, r_style, self.styles.doc_run_default))
            elif local == "tab":
                out.append("&emsp;")
            elif local == "br":
                btype = child.get(qn("w", "type"), "textWrapping")
                if btype == "page":
                    has_page_break = True
                else:
                    out.append("<br>")
            elif local == "cr":
                out.append("<br>")
            elif local == "drawing":
                out.append(self._convert_drawing(child, p_style, part_path))
            elif local == "pict":
                out.append(self._convert_pict(child, p_style, part_path))
            elif local == "footnoteReference":
                nid = child.get(qn("w", "id"))
                if nid and nid not in ("-1", "0"):
                    if nid not in self._used_footnotes:
                        self._used_footnotes.append(nid)
                    idx = self._used_footnotes.index(nid) + 1
                    out.append(f'<sup><a href="#footnote-{nid}">[{idx}]</a></sup>')
            elif local == "endnoteReference":
                nid = child.get(qn("w", "id"))
                if nid and nid not in ("-1", "0"):
                    if nid not in self._used_endnotes:
                        self._used_endnotes.append(nid)
                    idx = self._used_endnotes.index(nid) + 1
                    out.append(f'<sup><a href="#endnote-{nid}">[e{idx}]</a></sup>')
            elif local == "AlternateContent":
                # Prefer Choice or Fallback for textboxes / drawings
                choice = child.find(qn("mc", "Choice"))
                fallback = child.find(qn("mc", "Fallback"))
                branch = choice if choice is not None else fallback
                if branch is not None:
                    for sub in branch:
                        slocal = etree.QName(sub).localname
                        if slocal == "drawing":
                            out.append(self._convert_drawing(sub, p_style, part_path))
                        elif slocal == "pict":
                            out.append(self._convert_pict(sub, p_style, part_path))

        return "".join(out), has_page_break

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
        raw_rows = tbl_elem.findall(qn("w", "tr"))
        grid_rows: List[List[Optional[TableCellData]]] = []
        row_headers: List[bool] = []

        for tr in raw_rows:
            trPr = tr.find(qn("w", "trPr"))
            is_hdr = trPr is not None and trPr.find(qn("w", "tblHeader")) is not None
            row_headers.append(is_hdr)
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
                    cell_data = TableCellData(
                        blocks_html=blocks_html,
                        colspan=colspan,
                        rowspan=1,
                        is_header=is_hdr,
                        width_pt=cell_w_pt,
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
            TableRowData(cells=[c for c in r if c is not None], is_header=row_headers[i])
            for i, r in enumerate(grid_rows)
        ]
        outer_borders = {k: v for k, v in tbl_borders.items() if k in ("top", "bottom", "left", "right")}
        return self.renderer.render_table(
            TableData(
                rows=table_rows,
                width_pt=width_pt,
                width_pct=width_pct,
                alignment=alignment,
                borders=outer_borders,
            )
        )


def convert_docx_to_html(docx_path: str | Path, options: Optional[ConversionOptions] = None) -> ConversionResult:
    opts = options or ConversionOptions()
    pkg = read_docx(docx_path)
    converter = _DocumentConverter(pkg, opts)
    return converter.convert()
