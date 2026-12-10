from __future__ import annotations

import html
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .css_renderer import TableData, _indent_block
from .nocss_renderer import _pt_to_font_size
from .style_resolver import PageGeometry, ParagraphStyle, RunStyle


@dataclass
class StealthOptions:
    use_rgb: bool = True
    randomize: bool = True
    use_p_style_color: bool = True
    font_family_over_face: bool = False
    strip_alt: bool = False
    strip_align: bool = False
    strip_cell_width: bool = False
    strip_doc_base_font: bool = True
    strip_cellpadding_cellspacing: bool = False
    table_width_height_percent: bool = False
    strip_link_color: bool = False
    kntt_css_mode: bool = False
    strip_font_settings: bool = False


def _format_color(color: Optional[str], use_rgb: bool, space_after_comma: bool = False) -> Optional[str]:
    if not color:
        return None
    c = color.strip()
    if not use_rgb:
        return c
    if c.lower().startswith("rgb"):
        return c
    h = c.lstrip("#")
    if len(h) == 6:
        try:
            r = int(h[0:2], 16)
            g = int(h[2:4], 16)
            b = int(h[4:6], 16)
            sep = ", " if space_after_comma else ","
            return f"rgb({r}{sep}{g}{sep}{b})"
        except ValueError:
            pass
    return color



def _kntt_font_stack(font_name: str) -> str:
    low = font_name.lower()
    if any(k in low for k in ("consolas", "courier", "mono", "code")):
        generic = "monospace"
    elif any(k in low for k in ("times", "georgia", "cambria", "garamond", "serif")):
        generic = "serif"
    else:
        generic = "sans-serif"
    quoted = f'"{font_name}"' if " " in font_name else font_name
    return f"{quoted}, {generic}"


class KnttStealthRenderer:
    """
    Stealth renderer following Vietnam's Grade 12 Informatics textbook
    (Sách giáo khoa Tin học 12 - Kết nối tri thức với cuộc sống, Bài 7–16).
    """

    def __init__(
        self,
        force_no_css: bool = False,
        stealth_options: Optional[StealthOptions] = None,
        seed: Optional[int] = None,
    ) -> None:
        self.opts = stealth_options or StealthOptions()
        self.force_no_css = False if self.opts.kntt_css_mode else force_no_css
        self._doc_color: Optional[str] = None
        self._doc_font: Optional[str] = None
        self._rng = random.Random(seed)

        if self.opts.randomize:
            self._indent = self._rng.choice([2, 4])
            self._rgb_spaced = self._rng.choice([False, True])
            self._bold_tag = self._rng.choice(["strong", "b"])
            self._italic_tag = self._rng.choice(["em", "i"])
            self._trailing_semi = self._rng.choice([False, True])
            self._colon_sep = self._rng.choice([": ", ":"])
            self._body_margin = self._rng.choice(["16px", "20px", "24px", None])
            self._body_lh = self._rng.choice(["1.4", "1.5", "1.6", None])
            self._td_pad = self._rng.choice(["4px 8px", "5px 8px", "6px 10px"])
            self._border_hex = self._rng.choice(["#888888", "#999999", "#9CA3AF", "#CCCCCC"])
        else:
            self._indent = 2
            self._rgb_spaced = False
            self._bold_tag = "strong"
            self._italic_tag = "em"
            self._trailing_semi = False
            self._colon_sep = ": "
            self._body_margin = "20px"
            self._body_lh = "1.5"
            self._td_pad = "6px 10px"
            self._border_hex = "#9CA3AF"

    def _join_styles(self, styles: List[str]) -> str:
        items = [s.replace(": ", self._colon_sep, 1) for s in styles]
        if self.opts.randomize and len(items) > 1:
            self._rng.shuffle(items)
        sep = "; " if self._colon_sep == ": " else ";"
        joined = sep.join(items)
        if self._trailing_semi and joined:
            joined += ";"
        return joined

    def _join_attrs(self, attrs: List[str]) -> str:
        items = list(attrs)
        if self.opts.randomize and len(items) > 1:
            self._rng.shuffle(items)
        return " ".join(items)

    def _color_val(self, color: Optional[str]) -> Optional[str]:
        return _format_color(color, self.opts.use_rgb, self._rgb_spaced)

    def _maybe_gap(self) -> str:
        if self.opts.randomize and self._rng.random() < 0.3:
            return "\n\n"
        return "\n"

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
        self._doc_color = doc_color
        self._doc_font = doc_font_family
        sections: List[str] = []
        if header_html:
            sections.append(header_html)
            sections.append("<hr>")
        sections.append(body_html)
        if footnotes_html:
            sections.append("<hr>")
            sections.append(footnotes_html)
        if endnotes_html:
            sections.append("<hr>")
            sections.append(endnotes_html)
        if footer_html:
            sections.append("<hr>")
            sections.append(footer_html)

        content = self._maybe_gap().join(s for s in sections if s)
        ind = self._indent

        if self.force_no_css:
            if doc_font_family and not self.opts.strip_doc_base_font and not self.opts.strip_font_settings:
                if self.opts.font_family_over_face:
                    body_tag = f'<body style="font-family: {html.escape(doc_font_family, quote=True)}">'
                    wrapped = _indent_block(content, ind)
                else:
                    body_tag = "<body>"
                    wrapped = (
                        f'{" " * ind}<font face="{html.escape(doc_font_family, quote=True)}">\n'
                        f"{_indent_block(content, ind * 2)}\n"
                        f'{" " * ind}</font>'
                    )
            else:
                body_tag = "<body>"
                wrapped = _indent_block(content, ind)
            return (
                "<!DOCTYPE html>\n"
                "<html>\n"
                "<head>\n"
                f'{" " * ind}<meta charset="utf-8">\n'
                f'{" " * ind}<title>{html.escape(title)}</title>\n'
                "</head>\n"
                f"{body_tag}\n"
                f"{wrapped}\n"
                "</body>\n"
                "</html>\n"
            )

        body_props: List[str] = []
        if not self.opts.strip_font_settings:
            if doc_font_family and not self.opts.strip_doc_base_font:
                ff_val = _kntt_font_stack(doc_font_family) if self.opts.kntt_css_mode else doc_font_family
                body_props.append(f"font-family: {ff_val}")
            if doc_font_size_pt:
                body_props.append(f"font-size: {doc_font_size_pt:.0f}pt")
        if doc_color and doc_color.upper() != "#000000":
            c_val = self._color_val(doc_color)
            if c_val:
                body_props.append(f"color: {c_val}")
        if self._body_margin:
            body_props.append(f"margin: {self._body_margin}")
        if self._body_lh:
            body_props.append(f"line-height: {self._body_lh}")

        style_rules: List[str] = []
        if body_props:
            style_rules.append(f'{" " * (ind * 2)}body {{ {self._join_styles(body_props)} }}')

        has_table = "<table" in content
        has_link = "<a " in content
        has_quote = "<blockquote" in content

        extra_rules: List[str] = []
        if has_table:
            td_props = ["vertical-align: top"]
            if not self.opts.strip_cellpadding_cellspacing:
                td_props.insert(0, f"padding: {self._td_pad}")
            if self.opts.kntt_css_mode:
                b_col = self._color_val(self._border_hex) or self._border_hex
                td_props.append(f"border: 1px solid {b_col}")
            extra_rules.append(
                f'{" " * (ind * 2)}table {{ {self._join_styles(["border-collapse: collapse", "margin: 10px 0"])} }}'
            )
            extra_rules.append(
                f'{" " * (ind * 2)}th, td {{ {self._join_styles(td_props)} }}'
            )

        if self.opts.kntt_css_mode:
            if has_link:
                if not self.opts.strip_link_color:
                    lnk_col = self._color_val("#0563C1") or "#0563C1"
                    extra_rules.append(
                        f'{" " * (ind * 2)}a:link {{ {self._join_styles([f"color: {lnk_col}", "text-decoration: none"])} }}'
                    )
                extra_rules.append(
                    f'{" " * (ind * 2)}a:hover {{ {self._join_styles(["text-decoration: underline"])} }}'
                )
            if has_quote:
                bq_col = self._color_val("#64748B") or "#64748B"
                extra_rules.append(
                    f'{" " * (ind * 2)}blockquote {{ {self._join_styles([f"border-left: 3px solid {bq_col}", "padding: 4px 10px", "margin: 8px 0 8px 18px"])} }}'
                )

        if self.opts.randomize and len(extra_rules) > 1:
            self._rng.shuffle(extra_rules)
        style_rules.extend(extra_rules)

        style_section = ""
        if style_rules:
            style_block = "\n".join(style_rules)
            style_section = (
                f'{" " * ind}<style>\n'
                f"{style_block}\n"
                f'{" " * ind}</style>\n'
            )

        return (
            "<!DOCTYPE html>\n"
            "<html>\n"
            "<head>\n"
            f'{" " * ind}<meta charset="utf-8">\n'
            f'{" " * ind}<title>{html.escape(title)}</title>\n'
            f"{style_section}"
            "</head>\n"
            "<body>\n"
            f"{_indent_block(content, ind)}\n"
            "</body>\n"
            "</html>\n"
        )

    def _p_attr(self, p: ParagraphStyle) -> str:
        attrs: List[str] = []
        styles: List[str] = []

        if not self.opts.strip_align and p.alignment in ("left", "center", "right", "justify"):
            if self.force_no_css:
                attrs.append(f'align="{p.alignment}"')
            else:
                styles.append(f"text-align: {p.alignment}")

        if (not self.force_no_css) or self.opts.use_p_style_color:
            p_color = p.run_defaults.color
            doc_is_default_black = self._doc_color is None or self._doc_color.upper() == "#000000"
            if (
                p_color
                and p_color != self._doc_color
                and not (doc_is_default_black and p_color.upper() == "#000000")
            ):
                c_val = self._color_val(p_color)
                if c_val:
                    styles.append(f"color: {c_val}")
            if not self.opts.strip_font_settings:
                if p.run_defaults.font_family and p.run_defaults.font_family != self._doc_font:
                    if (not self.force_no_css) or self.opts.font_family_over_face:
                        ff_val = _kntt_font_stack(p.run_defaults.font_family) if self.opts.kntt_css_mode else p.run_defaults.font_family
                        styles.append(f"font-family: {ff_val}")
                if p.run_defaults.font_size_pt and p.run_defaults.font_size_pt != 11.0 and not self.force_no_css:
                    styles.append(f"font-size: {p.run_defaults.font_size_pt:.0f}pt")

        if not self.force_no_css:
            if p.background:
                bg_val = self._color_val(p.background)
                if bg_val:
                    styles.append(f"background-color: {bg_val}")
            if p.indent_left_pt:
                styles.append(f"margin-left: {p.indent_left_pt:.0f}pt")
            if self.opts.kntt_css_mode:
                if p.indent_first_pt:
                    styles.append(f"text-indent: {p.indent_first_pt:.0f}pt")
                if p.line_height:
                    styles.append(f"line-height: {p.line_height}")
                if p.space_before_pt:
                    styles.append(f"margin-top: {p.space_before_pt:.0f}pt")
                if p.space_after_pt:
                    styles.append(f"margin-bottom: {p.space_after_pt:.0f}pt")

        if styles:
            attrs.append(f'style="{self._join_styles(styles)}"')
        return (" " + self._join_attrs(attrs)) if attrs else ""

    def render_paragraph(self, p_style: ParagraphStyle, inner_html: str, is_empty: bool) -> str:
        if is_empty:
            return "<br>"
        out = f"<p{self._p_attr(p_style)}>{inner_html}</p>"
        if p_style.page_break_before:
            out = "<hr>\n" + out
        return out

    def render_heading(self, level: int, p_style: ParagraphStyle, inner_html: str) -> str:
        lvl = max(1, min(6, level))
        out = f"<h{lvl}{self._p_attr(p_style)}>{inner_html}</h{lvl}>"
        if p_style.page_break_before:
            out = "<hr>\n" + out
        return out

    def render_blockquote(self, p_style: ParagraphStyle, inner_html: str) -> str:
        return f"<blockquote{self._p_attr(p_style)}>{inner_html}</blockquote>"

    def render_code_block(self, lines_html: List[str], p_style: ParagraphStyle) -> str:
        return "<pre><code>" + "\n".join(lines_html) + "</code></pre>"

    def render_hr(self) -> str:
        return "<hr>"

    def render_page_break(self) -> str:
        return "<hr>"

    def render_list_open(self, ordered: bool, num_fmt: str, start: int, level: int) -> str:
        if not ordered:
            return "<ul>"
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
        return f'{" " * self._indent}<li>{inner_html}</li>'

    def render_run(self, text_html: str, r_style: RunStyle, default_run: RunStyle) -> str:
        if not text_html:
            return ""
        out = text_html

        use_span_css = (not self.force_no_css) or self.opts.use_p_style_color or self.opts.font_family_over_face
        def_is_black = default_run.color is None or default_run.color.upper() == "#000000"
        has_diff_color = (
            r_style.color is not None
            and r_style.color != default_run.color
            and not (def_is_black and r_style.color.upper() == "#000000")
        )

        if not use_span_css:
            font_attrs: List[str] = []
            if has_diff_color:
                # Legacy <font color="..."> requires #RRGGBB hex; rgb() is invalid in HTML color attr
                font_attrs.append(f'color="{html.escape(r_style.color, quote=True)}"')  # type: ignore[arg-type]
            if not self.opts.strip_font_settings:
                if r_style.font_family and r_style.font_family != default_run.font_family and not r_style.is_monospace:
                    font_attrs.append(f'face="{html.escape(r_style.font_family, quote=True)}"')
                if r_style.font_size_pt and r_style.font_size_pt != default_run.font_size_pt:
                    sz = _pt_to_font_size(r_style.font_size_pt)
                    def_sz = _pt_to_font_size(default_run.font_size_pt or 11.0)
                    if sz and sz != def_sz:
                        font_attrs.append(f'size="{sz}"')
            if font_attrs:
                out = f"<font {self._join_attrs(font_attrs)}>{out}</font>"
        else:
            styles: List[str] = []
            font_attrs: List[str] = []
            if has_diff_color:
                if (not self.force_no_css) or self.opts.use_p_style_color:
                    c_val = self._color_val(r_style.color)
                    if c_val:
                        styles.append(f"color: {c_val}")
                else:
                    font_attrs.append(f'color="{html.escape(r_style.color, quote=True)}"')  # type: ignore[arg-type]

            if not self.opts.strip_font_settings:
                if r_style.font_family and r_style.font_family != default_run.font_family and not r_style.is_monospace:
                    if (not self.force_no_css) or self.opts.font_family_over_face:
                        ff_val = _kntt_font_stack(r_style.font_family) if self.opts.kntt_css_mode else r_style.font_family
                        styles.append(f"font-family: {ff_val}")
                    else:
                        font_attrs.append(f'face="{html.escape(r_style.font_family, quote=True)}"')

                if r_style.font_size_pt and r_style.font_size_pt != default_run.font_size_pt:
                    if not self.force_no_css:
                        styles.append(f"font-size: {r_style.font_size_pt:.0f}pt")
                    else:
                        sz = _pt_to_font_size(r_style.font_size_pt)
                        def_sz = _pt_to_font_size(default_run.font_size_pt or 11.0)
                        if sz and sz != def_sz:
                            font_attrs.append(f'size="{sz}"')

            if self.opts.kntt_css_mode:
                if r_style.background:
                    bg_val = self._color_val(r_style.background)
                    if bg_val:
                        styles.append(f"background-color: {bg_val}")
                if r_style.bold:
                    styles.append("font-weight: bold")
                if r_style.italic:
                    styles.append("font-style: italic")
                decs: List[str] = []
                if r_style.underline:
                    decs.append("underline")
                if r_style.strike:
                    decs.append("line-through")
                if decs:
                    styles.append(f"text-decoration: {' '.join(decs)}")
            if font_attrs:
                out = f"<font {self._join_attrs(font_attrs)}>{out}</font>"
            if styles:
                out = f'<span style="{self._join_styles(styles)}">{out}</span>'

        wrappers: List[str] = []
        if not self.opts.kntt_css_mode:
            if r_style.background:
                wrappers.append("mark")
            if r_style.bold:
                wrappers.append(self._bold_tag)
            if r_style.italic:
                wrappers.append(self._italic_tag)
            if r_style.underline:
                wrappers.append("u")
            if r_style.strike:
                wrappers.append("s")
        if self.opts.randomize and len(wrappers) > 1:
            self._rng.shuffle(wrappers)
        for tag in wrappers:
            out = f"<{tag}>{out}</{tag}>"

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
        attrs = [f'src="{html.escape(src, quote=True)}"']
        if not self.opts.strip_alt:
            attrs.append(f'alt="{html.escape(alt, quote=True)}"')
        if width_px:
            attrs.append(f'width="{width_px}"')
        if height_px:
            attrs.append(f'height="{height_px}"')
        return f"<img {self._join_attrs(attrs)}>"

    def render_checkbox(self, checked: bool) -> str:
        return '<input type="checkbox" checked>' if checked else '<input type="checkbox">'

    def render_text_input(self, value: str, placeholder: str = "") -> str:
        attrs = ['type="text"']
        if value:
            attrs.append(f'value="{html.escape(value, quote=True)}"')
        if placeholder:
            attrs.append(f'placeholder="{html.escape(placeholder, quote=True)}"')
        return f"<input {self._join_attrs(attrs)}>"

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
        ind = self._indent
        return (
            '<table border="1">\n'
            f'{" " * ind}<tr>\n'
            f'{" " * (ind * 2)}<td>\n'
            f"{_indent_block(inner_blocks_html, ind * 3)}\n"
            f'{" " * (ind * 2)}</td>\n'
            f'{" " * ind}</tr>\n'
            "</table>"
        )

    def render_table(self, table: TableData) -> str:
        ind = self._indent
        t_attrs: List[str] = []
        t_styles: List[str] = []
        if not self.opts.kntt_css_mode:
            t_attrs.append('border="1"')
            if not self.opts.strip_cellpadding_cellspacing:
                t_attrs.extend(['cellspacing="0"', 'cellpadding="6"'])
        if table.width_pct is not None:
            val = f"{round(table.width_pct)}%"
            if self.opts.kntt_css_mode:
                t_styles.append(f"width: {val}")
            else:
                t_attrs.append(f'width="{val}"')
        elif table.width_pt is not None:
            if self.opts.table_width_height_percent:
                base_w = table.printable_width_pt or 468.0
                pct = min(100, max(1, round(table.width_pt / base_w * 100)))
                val = f"{pct}%"
                if self.opts.kntt_css_mode:
                    t_styles.append(f"width: {val}")
                else:
                    t_attrs.append(f'width="{val}"')
            else:
                px = round(table.width_pt * 96 / 72)
                if self.opts.kntt_css_mode:
                    t_styles.append(f"width: {px}px")
                else:
                    t_attrs.append(f'width="{px}"')
        if self.opts.table_width_height_percent and table.height_pt is not None:
            base_h = table.printable_height_pt or 648.0
            h_pct = min(100, max(1, round(table.height_pt / base_h * 100)))
            if self.opts.kntt_css_mode:
                t_styles.append(f"height: {h_pct}%")
            else:
                t_attrs.append(f'height="{h_pct}%"')
        if t_styles:
            t_attrs.append(f'style="{self._join_styles(t_styles)}"')

        rows_html: List[str] = []
        for r_idx, row in enumerate(table.rows):
            cells_html: List[str] = []
            collapse_row = self.opts.randomize and all("\n" not in c.blocks_html for c in row.cells) and self._rng.random() < 0.25
            for cell in row.cells:
                tag = "th" if cell.is_header else "td"
                attrs: List[str] = []
                if cell.colspan > 1:
                    attrs.append(f'colspan="{cell.colspan}"')
                if cell.rowspan > 1:
                    attrs.append(f'rowspan="{cell.rowspan}"')
                if r_idx == 0 and cell.width_pct is not None and not self.opts.strip_cell_width:
                    attrs.append(f'width="{round(cell.width_pct)}%"')
                if cell.background:
                    if self.force_no_css and not self.opts.use_rgb:
                        attrs.append(f'bgcolor="{html.escape(cell.background, quote=True)}"')
                    else:
                        bg_val = self._color_val(cell.background)
                        attrs.append(f'style="background-color: {bg_val or cell.background}"')
                attr_str = (" " + self._join_attrs(attrs)) if attrs else ""
                if collapse_row:
                    cells_html.append(f"<{tag}{attr_str}>{cell.blocks_html}</{tag}>")
                elif "\n" in cell.blocks_html:
                    cells_html.append(
                        f'{" " * (ind * 2)}<{tag}{attr_str}>\n'
                        f"{_indent_block(cell.blocks_html, ind * 3)}\n"
                        f'{" " * (ind * 2)}</{tag}>'
                    )
                else:
                    cells_html.append(f'{" " * (ind * 2)}<{tag}{attr_str}>{cell.blocks_html}</{tag}>')
            tr_attr = ""
            if self.opts.table_width_height_percent and row.height_pt is not None and table.height_pt:
                r_pct = min(100, max(1, round(row.height_pt / table.height_pt * 100)))
                tr_attr = f' height="{r_pct}%"'
            if collapse_row:
                rows_html.append(f'{" " * ind}<tr{tr_attr}>{"".join(cells_html)}</tr>')
            else:
                rows_html.append(f'{" " * ind}<tr{tr_attr}>\n' + "\n".join(cells_html) + f'\n{" " * ind}</tr>')
        sep = "\n\n" if (self.opts.randomize and self._rng.random() < 0.25) else "\n"
        t_attr_str = (" " + self._join_attrs(t_attrs)) if t_attrs else ""
        return f"<table{t_attr_str}>\n" + sep.join(rows_html) + "\n</table>"
