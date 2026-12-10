from __future__ import annotations

import html
from typing import List, Optional, Tuple

from .css_renderer import TableData, _indent_block
from .style_resolver import PageGeometry, ParagraphStyle, RunStyle


def _pt_to_font_size(pt: Optional[float]) -> Optional[str]:
    """Map Word point size to legacy HTML <font size='1..7'>."""
    if pt is None:
        return None
    if pt <= 8.5:
        return "1"
    if pt <= 10.5:
        return "2"
    if pt <= 12.5:
        return "3"
    if pt <= 15.0:
        return "4"
    if pt <= 20.0:
        return "5"
    if pt <= 28.0:
        return "6"
    return "7"


class NoCssRenderer:
    """
    Pure HTML renderer with ZERO CSS (<style>, <link>, or style='...').
    Uses semantic HTML5 tags plus legacy HTML attributes (align, border,
    cellpadding, cellspacing, bgcolor, <font>, etc.) as requested.
    """

    def render_document(
        self,
        title: str,
        page_geom: PageGeometry,
        header_html: str,
        body_html: str,
        footer_html: str,
        footnotes_html: str,
        endnotes_html: str,
        doc_font_family: Optional[str] = None,
        doc_font_size_pt: Optional[float] = None,
        doc_color: Optional[str] = None,
    ) -> str:
        parts: List[str] = []
        if header_html:
            parts.append(f"<header>\n{_indent_block(header_html, 2)}\n  <hr>\n</header>")
        parts.append(f"<main>\n{_indent_block(body_html, 2)}\n</main>")
        if footnotes_html:
            parts.append(f"<section>\n  <hr>\n{_indent_block(footnotes_html, 2)}\n</section>")
        if endnotes_html:
            parts.append(f"<section>\n  <hr>\n{_indent_block(endnotes_html, 2)}\n</section>")
        if footer_html:
            parts.append(f"<footer>\n  <hr>\n{_indent_block(footer_html, 2)}\n</footer>")

        inner = "\n".join(parts)

        # Scope dominant document font once at the document level if set
        doc_font_attrs: List[str] = []
        if doc_font_family:
            doc_font_attrs.append(f'face="{html.escape(doc_font_family, quote=True)}"')
        if doc_color and doc_color.upper() != "#000000":
            doc_font_attrs.append(f'color="{html.escape(doc_color, quote=True)}"')

        if doc_font_attrs:
            wrapped_body = f"  <font {' '.join(doc_font_attrs)}>\n{_indent_block(inner, 4)}\n  </font>"
        else:
            wrapped_body = _indent_block(inner, 2)

        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            f"  <title>{html.escape(title)}</title>\n"
            "</head>\n"
            "<body>\n"
            f"{wrapped_body}\n"
            "</body>\n"
            "</html>\n"
        )

    def _align_attr(self, p: ParagraphStyle) -> str:
        if p.alignment in ("left", "center", "right", "justify"):
            return f' align="{p.alignment}"'
        return ""

    def render_paragraph(self, p_style: ParagraphStyle, inner_html: str, is_empty: bool) -> str:
        content = "&nbsp;" if is_empty else inner_html
        align = self._align_attr(p_style)
        out = f"<p{align}>{content}</p>"
        if p_style.page_break_before:
            out = "<hr>\n" + out
        return out

    def render_heading(self, level: int, p_style: ParagraphStyle, inner_html: str) -> str:
        lvl = max(1, min(6, level))
        align = self._align_attr(p_style)
        out = f"<h{lvl}{align}>{inner_html}</h{lvl}>"
        if p_style.page_break_before:
            out = "<hr>\n" + out
        return out

    def render_blockquote(self, p_style: ParagraphStyle, inner_html: str) -> str:
        align = self._align_attr(p_style)
        return f"<blockquote{align}>{inner_html}</blockquote>"

    def render_code_block(self, lines_html: List[str], p_style: ParagraphStyle) -> str:
        joined = "\n".join(lines_html)
        return f"<pre><code>{joined}</code></pre>"

    def render_hr(self) -> str:
        return "<hr>"

    def render_page_break(self) -> str:
        return "<hr>"

    def render_list_open(self, ordered: bool, num_fmt: str, start: int, level: int) -> str:
        if not ordered:
            type_map = ["disc", "circle", "square"]
            ltype = type_map[level % len(type_map)]
            return f'<ul type="{ltype}">'
        fmt_map = {
            "decimal": "1",
            "lowerLetter": "a",
            "upperLetter": "A",
            "lowerRoman": "i",
            "upperRoman": "I",
        }
        ltype = fmt_map.get(num_fmt, "1")
        start_attr = f' start="{start}"' if start != 1 else ""
        return f'<ol type="{ltype}"{start_attr}>'

    def render_list_close(self, ordered: bool) -> str:
        return "</ol>" if ordered else "</ul>"

    def render_list_item(self, p_style: ParagraphStyle, inner_html: str) -> str:
        return f"  <li>{inner_html}</li>"

    def render_run(self, text_html: str, r_style: RunStyle, default_run: RunStyle) -> str:
        if not text_html:
            return ""
        out = text_html

        if r_style.is_monospace:
            out = f"<code>{out}</code>"

        font_attrs: List[str] = []
        if r_style.color and r_style.color != default_run.color:
            font_attrs.append(f'color="{html.escape(r_style.color, quote=True)}"')
        if r_style.font_family and r_style.font_family != default_run.font_family and not r_style.is_monospace:
            font_attrs.append(f'face="{html.escape(r_style.font_family, quote=True)}"')
        if r_style.font_size_pt and r_style.font_size_pt != default_run.font_size_pt:
            sz = _pt_to_font_size(r_style.font_size_pt)
            def_sz = _pt_to_font_size(default_run.font_size_pt or 11.0)
            if sz and sz != def_sz:
                font_attrs.append(f'size="{sz}"')

        if font_attrs:
            out = f"<font {' '.join(font_attrs)}>{out}</font>"

        if r_style.background:
            out = f"<mark>{out}</mark>"

        if r_style.bold:
            out = f"<strong>{out}</strong>"
        if r_style.italic:
            out = f"<em>{out}</em>"
        if r_style.underline:
            out = f"<u>{out}</u>"
        if r_style.strike:
            out = f"<s>{out}</s>"
        if r_style.vert_align == "superscript":
            out = f"<sup>{out}</sup>"
        elif r_style.vert_align == "subscript":
            out = f"<sub>{out}</sub>"
        return out

    def render_hyperlink(self, href: str, inner_html: str, title: Optional[str] = None) -> str:
        cap = f"<caption>{html.escape(title)}</caption>" if title else ""
        return f'<a href="{html.escape(href, quote=True)}">{inner_html}{cap}</a>'

    def render_image(
        self,
        src: str,
        alt: str,
        width_px: Optional[int],
        height_px: Optional[int],
        align: Optional[str],
    ) -> str:
        attrs = [
            f'src="{html.escape(src, quote=True)}"',
            f'alt="{html.escape(alt, quote=True)}"',
        ]
        if width_px:
            attrs.append(f'width="{width_px}"')
        if height_px:
            attrs.append(f'height="{height_px}"')
        if align in ("left", "right"):
            attrs.append(f'align="{align}"')
        img_tag = f"<img {' '.join(attrs)}>"
        if align == "center":
            return f"<center>{img_tag}</center>"
        return img_tag

    def render_checkbox(self, checked: bool) -> str:
        return '<input type="checkbox" checked>' if checked else '<input type="checkbox">'

    def render_text_input(self, value: str, placeholder: str = "") -> str:
        attrs = ['type="text"']
        if value:
            attrs.append(f'value="{html.escape(value, quote=True)}"')
        if placeholder:
            attrs.append(f'placeholder="{html.escape(placeholder, quote=True)}"')
        return f"<input {' '.join(attrs)}>"

    def render_select(self, options: List[Tuple[str, str, bool]]) -> str:
        opts_html: List[str] = []
        for val, disp, sel in options:
            sel_attr = " selected" if sel else ""
            if val != disp:
                opts_html.append(f'<option value="{html.escape(val, quote=True)}"{sel_attr}>{html.escape(disp)}</option>')
            else:
                opts_html.append(f"<option{sel_attr}>{html.escape(disp)}</option>")
        return f"<select>{''.join(opts_html)}</select>"

    def render_textbox(self, inner_blocks_html: str) -> str:
        return (
            '<table border="1" cellpadding="8" cellspacing="0" width="100%">\n'
            "  <tr>\n"
            "    <td>\n"
            f"{_indent_block(inner_blocks_html, 6)}\n"
            "    </td>\n"
            "  </tr>\n"
            "</table>"
        )

    def render_table(self, table: TableData) -> str:
        t_attrs = ['border="1"', 'cellspacing="0"', 'cellpadding="6"']
        if table.width_pct is not None:
            t_attrs.append(f'width="{round(table.width_pct)}%"')
        if table.alignment in ("left", "center", "right"):
            t_attrs.append(f'align="{table.alignment}"')

        rows_html: List[str] = []
        for r_idx, row in enumerate(table.rows):
            cells_html: List[str] = []
            for cell in row.cells:
                tag = "th" if cell.is_header else "td"
                c_attrs: List[str] = []
                if cell.colspan > 1:
                    c_attrs.append(f'colspan="{cell.colspan}"')
                if cell.rowspan > 1:
                    c_attrs.append(f'rowspan="{cell.rowspan}"')
                if r_idx == 0 and cell.width_pct is not None:
                    c_attrs.append(f'width="{round(cell.width_pct)}%"')
                if cell.background:
                    c_attrs.append(f'bgcolor="{html.escape(cell.background, quote=True)}"')
                if cell.valign in ("top", "middle", "bottom"):
                    c_attrs.append(f'valign="{cell.valign}"')
                attr_str = (" " + " ".join(c_attrs)) if c_attrs else ""
                if "\n" in cell.blocks_html:
                    cells_html.append(
                        f"    <{tag}{attr_str}>\n"
                        f"{_indent_block(cell.blocks_html, 6)}\n"
                        f"    </{tag}>"
                    )
                else:
                    cells_html.append(f"    <{tag}{attr_str}>{cell.blocks_html}</{tag}>")
            rows_html.append("  <tr>\n" + "\n".join(cells_html) + "\n  </tr>")
        return f"<table {' '.join(t_attrs)}>\n" + "\n".join(rows_html) + "\n</table>"
