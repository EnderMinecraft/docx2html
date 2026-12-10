from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .style_resolver import BorderSpec, PageGeometry, ParagraphStyle, RunStyle


@dataclass
class TableCellData:
    blocks_html: str
    colspan: int = 1
    rowspan: int = 1
    is_header: bool = False
    width_pt: Optional[float] = None
    width_pct: Optional[float] = None
    background: Optional[str] = None
    valign: Optional[str] = None  # top, middle, bottom
    borders: Dict[str, BorderSpec] = field(default_factory=dict)
    padding_pt: Optional[Dict[str, float]] = None


@dataclass
class TableRowData:
    cells: List[TableCellData]
    is_header: bool = False
    height_pt: Optional[float] = None


@dataclass
class TableData:
    rows: List[TableRowData]
    width_pt: Optional[float] = None
    width_pct: Optional[float] = None
    height_pt: Optional[float] = None
    printable_width_pt: Optional[float] = None
    printable_height_pt: Optional[float] = None
    alignment: Optional[str] = None
    borders: Dict[str, BorderSpec] = field(default_factory=dict)


def _css_attrs(styles: List[str]) -> str:
    joined = "; ".join(s for s in styles if s)
    return f' style="{html.escape(joined, quote=True)}"' if joined else ""


def _border_css(borders: Dict[str, BorderSpec]) -> List[str]:
    out: List[str] = []
    for side in ("top", "right", "bottom", "left"):
        if side in borders:
            b = borders[side]
            out.append(f"border-{side}: {b.to_css()}")
    return out


def _indent_block(block: str, spaces: int = 2) -> str:
    pad = " " * spaces
    return "\n".join(pad + line if line else line for line in block.splitlines())


class CssRenderer:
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
        col_css = ""
        if page_geom.columns > 1:
            col_css = (
                f"  column-count: {page_geom.columns};\n"
                f"  column-gap: {page_geom.col_space_pt:.1f}pt;\n"
            )

        primary_font = f"'{doc_font_family}', " if doc_font_family else ""
        font_stack = f'{primary_font}Calibri, "Segoe UI", Arial, sans-serif'
        if doc_font_family and doc_font_family.lower() == "calibri":
            font_stack = 'Calibri, "Segoe UI", Arial, sans-serif'
        base_size = f"{doc_font_size_pt:.1f}pt" if doc_font_size_pt else "11.0pt"
        base_color = doc_color or "#111827"

        base_css = f"""body {{
  margin: 0;
  padding: 24px 16px;
  background: #e9ecef;
  font-family: {font_stack};
  font-size: {base_size};
  color: {base_color};
  -webkit-font-smoothing: antialiased;
}}
.docx-page {{
  box-sizing: border-box;
  width: 100%;
  max-width: {page_geom.width_pt:.1f}pt;
  min-height: {page_geom.height_pt:.1f}pt;
  margin: 0 auto;
  padding: {page_geom.margin_top_pt:.1f}pt {page_geom.margin_right_pt:.1f}pt {page_geom.margin_bottom_pt:.1f}pt {page_geom.margin_left_pt:.1f}pt;
  background: #ffffff;
  box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
}}
.docx-body {{
{col_css}}}
.docx-header {{
  margin-bottom: 16pt;
  padding-bottom: 6pt;
  border-bottom: 0.75pt solid #d1d5db;
  color: #4b5563;
  font-size: 9.5pt;
}}
.docx-footer {{
  margin-top: 18pt;
  padding-top: 6pt;
  border-top: 0.75pt solid #d1d5db;
  color: #4b5563;
  font-size: 9.5pt;
}}
.docx-notes {{
  margin-top: 20pt;
  padding-top: 8pt;
  border-top: 0.75pt solid #9ca3af;
  font-size: 9.5pt;
}}
.docx-textbox {{
  border: 0.75pt solid #9ca3af;
  background: #f9fafb;
  padding: 8pt 10pt;
  margin: 8pt 0;
  border-radius: 3px;
}}
.docx-page-break {{
  border: 0;
  border-top: 1px dashed #cbd5e1;
  margin: 18pt 0;
  page-break-after: always;
}}
p {{
  margin: 0;
}}
h1, h2, h3, h4, h5, h6 {{
  margin: 0;
}}
ul, ol {{
  margin-top: 0;
  margin-bottom: 6pt;
  padding-left: 22pt;
}}
table {{
  border-collapse: collapse;
  margin: 6pt 0 10pt 0;
  max-width: 100%;
}}
td, th {{
  vertical-align: top;
  padding: 4pt 6pt;
  word-wrap: break-word;
}}
img {{
  max-width: 100%;
  height: auto;
}}
blockquote {{
  margin: 8pt 0 8pt 18pt;
  padding: 4pt 10pt;
  border-left: 3pt solid #94a3b8;
  color: #334155;
}}
pre {{
  background: #f3f4f6;
  border: 0.75pt solid #d1d5db;
  padding: 8pt 10pt;
  border-radius: 4px;
  overflow-x: auto;
  font-family: Consolas, "Courier New", monospace;
  font-size: 9.5pt;
}}
@media print {{
  body {{
    background: #ffffff;
    padding: 0;
  }}
  .docx-page {{
    box-shadow: none;
    margin: 0;
    max-width: none;
  }}
}}"""

        parts: List[str] = []
        if header_html:
            parts.append(f'  <header class="docx-header">\n{_indent_block(header_html, 4)}\n  </header>')
        parts.append(f'  <main class="docx-body">\n{_indent_block(body_html, 4)}\n  </main>')
        if footnotes_html:
            parts.append(f'  <section class="docx-notes">\n{_indent_block(footnotes_html, 4)}\n  </section>')
        if endnotes_html:
            parts.append(f'  <section class="docx-notes">\n{_indent_block(endnotes_html, 4)}\n  </section>')
        if footer_html:
            parts.append(f'  <footer class="docx-footer">\n{_indent_block(footer_html, 4)}\n  </footer>')

        inner = "\n".join(parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"  <title>{html.escape(title)}</title>\n"
            f"  <style>\n{_indent_block(base_css, 4)}\n  </style>\n"
            "</head>\n"
            "<body>\n"
            '  <div class="docx-page">\n'
            f"{_indent_block(inner, 2)}\n"
            "  </div>\n"
            "</body>\n"
            "</html>\n"
        )

    def _para_styles(self, p: ParagraphStyle) -> List[str]:
        styles: List[str] = []
        if p.page_break_before:
            styles.append("page-break-before: always")
        if p.alignment:
            styles.append(f"text-align: {p.alignment}")
        if p.space_before_pt is not None:
            styles.append(f"margin-top: {p.space_before_pt:.2f}pt")
        if p.space_after_pt is not None:
            styles.append(f"margin-bottom: {p.space_after_pt:.2f}pt")
        if p.line_height:
            styles.append(f"line-height: {p.line_height}")
        if p.indent_left_pt is not None:
            styles.append(f"margin-left: {p.indent_left_pt:.2f}pt")
        if p.indent_right_pt is not None:
            styles.append(f"margin-right: {p.indent_right_pt:.2f}pt")
        if p.indent_first_pt is not None:
            styles.append(f"text-indent: {p.indent_first_pt:.2f}pt")
        elif p.indent_hanging_pt is not None:
            styles.append(f"text-indent: -{p.indent_hanging_pt:.2f}pt")
        if p.background:
            styles.append(f"background-color: {p.background}")
        if p.borders:
            styles.extend(_border_css(p.borders))
            styles.append("padding: 3pt 6pt")
        return styles

    def render_paragraph(self, p_style: ParagraphStyle, inner_html: str, is_empty: bool) -> str:
        styles = self._para_styles(p_style)
        content = "&nbsp;" if is_empty else inner_html
        return f"<p{_css_attrs(styles)}>{content}</p>"

    def render_heading(self, level: int, p_style: ParagraphStyle, inner_html: str) -> str:
        lvl = max(1, min(6, level))
        styles = self._para_styles(p_style)
        return f"<h{lvl}{_css_attrs(styles)}>{inner_html}</h{lvl}>"

    def render_blockquote(self, p_style: ParagraphStyle, inner_html: str) -> str:
        styles = self._para_styles(p_style)
        return f"<blockquote{_css_attrs(styles)}>{inner_html}</blockquote>"

    def render_code_block(self, lines_html: List[str], p_style: ParagraphStyle) -> str:
        joined = "\n".join(lines_html)
        return f"<pre><code>{joined}</code></pre>"

    def render_hr(self) -> str:
        return '<hr style="border: 0; border-top: 1pt solid #9ca3af; margin: 10pt 0">'

    def render_page_break(self) -> str:
        return '<hr class="docx-page-break">'

    def render_list_open(self, ordered: bool, num_fmt: str, start: int, level: int) -> str:
        if not ordered:
            bullet_styles = ["disc", "circle", "square"]
            lstyle = bullet_styles[level % len(bullet_styles)]
            return f'<ul style="list-style-type: {lstyle}">'
        fmt_map = {
            "decimal": "decimal",
            "lowerLetter": "lower-alpha",
            "upperLetter": "upper-alpha",
            "lowerRoman": "lower-roman",
            "upperRoman": "upper-roman",
        }
        lstyle = fmt_map.get(num_fmt, "decimal")
        start_attr = f' start="{start}"' if start != 1 else ""
        return f'<ol{start_attr} style="list-style-type: {lstyle}">'

    def render_list_close(self, ordered: bool) -> str:
        return "</ol>" if ordered else "</ul>"

    def render_list_item(self, p_style: ParagraphStyle, inner_html: str) -> str:
        styles = []
        if p_style.alignment:
            styles.append(f"text-align: {p_style.alignment}")
        if p_style.space_after_pt is not None:
            styles.append(f"margin-bottom: {p_style.space_after_pt:.2f}pt")
        if p_style.line_height:
            styles.append(f"line-height: {p_style.line_height}")
        return f"  <li{_css_attrs(styles)}>{inner_html}</li>"

    def render_run(self, text_html: str, r_style: RunStyle, default_run: RunStyle) -> str:
        if not text_html:
            return ""
        out = text_html

        if r_style.is_monospace:
            out = f"<code>{out}</code>"

        styles: List[str] = []
        if r_style.font_family and r_style.font_family != default_run.font_family and not r_style.is_monospace:
            styles.append(f"font-family: '{r_style.font_family}', sans-serif")
        if r_style.font_size_pt and r_style.font_size_pt != default_run.font_size_pt:
            styles.append(f"font-size: {r_style.font_size_pt:.1f}pt")
        if r_style.color and r_style.color != default_run.color:
            styles.append(f"color: {r_style.color}")
        if r_style.background:
            styles.append(f"background-color: {r_style.background}")
        if r_style.all_caps:
            styles.append("text-transform: uppercase")
        elif r_style.small_caps:
            styles.append("font-variant: small-caps")

        if styles:
            out = f"<span{_css_attrs(styles)}>{out}</span>"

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
        return f'<a href="{html.escape(href, quote=True)}" style="color: #0563c1; text-decoration: underline">{inner_html}{cap}</a>'

    def render_image(
        self,
        src: str,
        alt: str,
        width_px: Optional[int],
        height_px: Optional[int],
        align: Optional[str],
    ) -> str:
        styles: List[str] = []
        if width_px:
            styles.append(f"width: {width_px}px")
        if height_px:
            styles.append(f"height: {height_px}px")
        if align == "center":
            styles.extend(["display: block", "margin-left: auto", "margin-right: auto"])
        elif align == "right":
            styles.extend(["display: block", "margin-left: auto"])
        return f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(alt, quote=True)}"{_css_attrs(styles)}>'

    def render_textbox(self, inner_blocks_html: str) -> str:
        return f'<div class="docx-textbox">\n{_indent_block(inner_blocks_html, 2)}\n</div>'

    def render_checkbox(self, checked: bool) -> str:
        chk = " checked" if checked else ""
        return f'<input type="checkbox"{chk} style="vertical-align: middle; margin-right: 4pt">'

    def render_text_input(self, value: str, placeholder: str = "") -> str:
        attrs = ['type="text"']
        if value:
            attrs.append(f'value="{html.escape(value, quote=True)}"')
        if placeholder:
            attrs.append(f'placeholder="{html.escape(placeholder, quote=True)}"')
        attrs.append('style="padding: 2pt 4pt; border: 0.75pt solid #9ca3af; border-radius: 2pt; font-family: inherit; font-size: inherit"')
        return f"<input {' '.join(attrs)}>"

    def render_select(self, options: List[Tuple[str, str, bool]]) -> str:
        opts_html: List[str] = []
        for val, disp, sel in options:
            sel_attr = " selected" if sel else ""
            if val != disp:
                opts_html.append(f'<option value="{html.escape(val, quote=True)}"{sel_attr}>{html.escape(disp)}</option>')
            else:
                opts_html.append(f"<option{sel_attr}>{html.escape(disp)}</option>")
        return (
            '<select style="padding: 2pt 4pt; border: 0.75pt solid #9ca3af; border-radius: 2pt; font-family: inherit; font-size: inherit">'
            + "".join(opts_html)
            + "</select>"
        )

    def render_table(self, table: TableData) -> str:
        tbl_styles: List[str] = []
        if table.width_pct is not None:
            tbl_styles.append(f"width: {table.width_pct:.1f}%")
        elif table.width_pt is not None:
            tbl_styles.append(f"width: {table.width_pt:.1f}pt")
        if table.alignment == "center":
            tbl_styles.extend(["margin-left: auto", "margin-right: auto"])
        elif table.alignment == "right":
            tbl_styles.append("margin-left: auto")
        if table.borders:
            tbl_styles.extend(_border_css(table.borders))

        rows_html: List[str] = []
        for row in table.rows:
            cells_html: List[str] = []
            for cell in row.cells:
                tag = "th" if cell.is_header else "td"
                attrs = ""
                if cell.colspan > 1:
                    attrs += f' colspan="{cell.colspan}"'
                if cell.rowspan > 1:
                    attrs += f' rowspan="{cell.rowspan}"'
                c_styles: List[str] = []
                if cell.width_pt is not None:
                    c_styles.append(f"width: {cell.width_pt:.1f}pt")
                if cell.background:
                    c_styles.append(f"background-color: {cell.background}")
                if cell.valign:
                    c_styles.append(f"vertical-align: {cell.valign}")
                if cell.borders:
                    c_styles.extend(_border_css(cell.borders))
                elif not table.borders:
                    c_styles.append("border: 0.75pt solid #d1d5db")
                if cell.padding_pt:
                    p = cell.padding_pt
                    c_styles.append(
                        f"padding: {p.get('top', 4):.1f}pt {p.get('right', 6):.1f}pt "
                        f"{p.get('bottom', 4):.1f}pt {p.get('left', 6):.1f}pt"
                    )
                if "\n" in cell.blocks_html:
                    cells_html.append(
                        f"    <{tag}{attrs}{_css_attrs(c_styles)}>\n"
                        f"{_indent_block(cell.blocks_html, 6)}\n"
                        f"    </{tag}>"
                    )
                else:
                    cells_html.append(f"    <{tag}{attrs}{_css_attrs(c_styles)}>{cell.blocks_html}</{tag}>")
            rows_html.append("  <tr>\n" + "\n".join(cells_html) + "\n  </tr>")
        return f"<table{_css_attrs(tbl_styles)}>\n" + "\n".join(rows_html) + "\n</table>"
