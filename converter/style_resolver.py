from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from lxml import etree

from .ooxml_reader import DocxPackage, qn

HIGHLIGHT_MAP: Dict[str, str] = {
    "yellow": "#FFFF00",
    "green": "#00FF00",
    "cyan": "#00FFFF",
    "magenta": "#FF00FF",
    "blue": "#0000FF",
    "red": "#FF0000",
    "darkBlue": "#000080",
    "darkCyan": "#008080",
    "darkGreen": "#008000",
    "darkMagenta": "#800080",
    "darkRed": "#800000",
    "darkYellow": "#808000",
    "darkGray": "#808080",
    "lightGray": "#C0C0C0",
    "black": "#000000",
    "white": "#FFFFFF",
}

MONOSPACE_FONTS = {
    "consolas",
    "courier new",
    "courier",
    "cascadia code",
    "cascadia mono",
    "fira code",
    "jetbrains mono",
    "menlo",
    "monaco",
    "lucida console",
    "dejavu sans mono",
    "monospace",
}

BORDER_STYLE_MAP: Dict[str, str] = {
    "single": "solid",
    "thick": "solid",
    "double": "double",
    "dotted": "dotted",
    "dashed": "dashed",
    "dashSmallGap": "dashed",
    "dotDash": "dashed",
    "dotDotDash": "dotted",
    "triple": "double",
    "inset": "inset",
    "outset": "outset",
    "ridge": "ridge",
    "groove": "groove",
    "none": "none",
    "nil": "none",
}


def twips_to_pt(val: Optional[str | int]) -> Optional[float]:
    if val is None:
        return None
    try:
        return round(int(val) / 20.0, 2)
    except (ValueError, TypeError):
        return None


def emu_to_px(val: Optional[str | int]) -> Optional[int]:
    if val is None:
        return None
    try:
        # 1 inch = 914400 EMU = 96 px
        return max(1, round(int(val) / 914400.0 * 96.0))
    except (ValueError, TypeError):
        return None


def _apply_tint_shade(hex_color: str, tint: Optional[str], shade: Optional[str]) -> str:
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return "#" + hex_color
    try:
        r = int(hex_color[0:2], 16)
        g = int(hex_color[2:4], 16)
        b = int(hex_color[4:6], 16)
    except ValueError:
        return "#" + hex_color

    if tint:
        try:
            t = int(tint, 16) / 255.0
            r = round(r * t + 255 * (1.0 - t))
            g = round(g * t + 255 * (1.0 - t))
            b = round(b * t + 255 * (1.0 - t))
        except ValueError:
            pass
    elif shade:
        try:
            s = int(shade, 16) / 255.0
            r = round(r * s)
            g = round(g * s)
            b = round(b * s)
        except ValueError:
            pass

    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    return f"#{r:02X}{g:02X}{b:02X}"


@dataclass
class BorderSpec:
    style: str = "none"
    width_pt: float = 0.0
    color: str = "#000000"

    def to_css(self) -> str:
        if self.style == "none" or self.width_pt <= 0:
            return "none"
        w = max(0.75, self.width_pt)
        return f"{w:.2f}pt {self.style} {self.color}"


@dataclass
class RunStyle:
    font_family: Optional[str] = None
    font_size_pt: Optional[float] = None
    bold: Optional[bool] = None
    italic: Optional[bool] = None
    underline: Optional[bool] = None
    strike: Optional[bool] = None
    vert_align: Optional[str] = None  # "superscript" | "subscript" | "baseline"
    color: Optional[str] = None
    background: Optional[str] = None
    all_caps: Optional[bool] = None
    small_caps: Optional[bool] = None

    def copy(self) -> "RunStyle":
        return RunStyle(**self.__dict__)

    def merge(self, other: "RunStyle") -> "RunStyle":
        out = self.copy()
        for k, v in other.__dict__.items():
            if v is not None:
                setattr(out, k, v)
        return out

    @property
    def is_monospace(self) -> bool:
        if not self.font_family:
            return False
        primary = self.font_family.split(",")[0].strip().strip("'\"").lower()
        return primary in MONOSPACE_FONTS


@dataclass
class ParagraphStyle:
    style_id: Optional[str] = None
    style_name: Optional[str] = None
    heading_level: Optional[int] = None  # 1..6
    is_quote: bool = False
    alignment: Optional[str] = None  # left, center, right, justify
    indent_left_pt: Optional[float] = None
    indent_right_pt: Optional[float] = None
    indent_first_pt: Optional[float] = None
    indent_hanging_pt: Optional[float] = None
    space_before_pt: Optional[float] = None
    space_after_pt: Optional[float] = None
    line_height: Optional[str] = None
    background: Optional[str] = None
    borders: Dict[str, BorderSpec] = field(default_factory=dict)
    num_id: Optional[str] = None
    ilvl: Optional[int] = None
    page_break_before: bool = False
    run_defaults: RunStyle = field(default_factory=RunStyle)

    def copy(self) -> "ParagraphStyle":
        return ParagraphStyle(
            style_id=self.style_id,
            style_name=self.style_name,
            heading_level=self.heading_level,
            is_quote=self.is_quote,
            alignment=self.alignment,
            indent_left_pt=self.indent_left_pt,
            indent_right_pt=self.indent_right_pt,
            indent_first_pt=self.indent_first_pt,
            indent_hanging_pt=self.indent_hanging_pt,
            space_before_pt=self.space_before_pt,
            space_after_pt=self.space_after_pt,
            line_height=self.line_height,
            background=self.background,
            borders=dict(self.borders),
            num_id=self.num_id,
            ilvl=self.ilvl,
            page_break_before=self.page_break_before,
            run_defaults=self.run_defaults.copy(),
        )

    def merge(self, other: "ParagraphStyle") -> "ParagraphStyle":
        out = self.copy()
        for k in (
            "style_id",
            "style_name",
            "heading_level",
            "alignment",
            "indent_left_pt",
            "indent_right_pt",
            "indent_first_pt",
            "indent_hanging_pt",
            "space_before_pt",
            "space_after_pt",
            "line_height",
            "background",
            "num_id",
            "ilvl",
        ):
            val = getattr(other, k)
            if val is not None:
                setattr(out, k, val)
        if other.is_quote:
            out.is_quote = True
        if other.page_break_before:
            out.page_break_before = True
        if other.borders:
            out.borders.update(other.borders)
        out.run_defaults = out.run_defaults.merge(other.run_defaults)
        return out


@dataclass
class NumberingLevel:
    ilvl: int
    num_fmt: str = "bullet"  # bullet, decimal, lowerLetter, upperLetter, lowerRoman, upperRoman
    lvl_text: str = "•"
    start: int = 1
    indent_left_pt: Optional[float] = None


@dataclass
class PageGeometry:
    width_pt: float = 595.3  # A4 default
    height_pt: float = 841.9
    margin_top_pt: float = 72.0
    margin_bottom_pt: float = 72.0
    margin_left_pt: float = 72.0
    margin_right_pt: float = 72.0
    columns: int = 1
    col_space_pt: float = 36.0


class StyleResolver:
    def __init__(self, pkg: DocxPackage) -> None:
        self.pkg = pkg
        self.theme_colors: Dict[str, str] = {}
        self.major_font: str = "Calibri"
        self.minor_font: str = "Calibri"
        self.doc_run_default = RunStyle(font_family="Calibri", font_size_pt=11.0, color="#000000")
        self.doc_para_default = ParagraphStyle(space_after_pt=8.0, line_height="1.15")
        self.raw_styles: Dict[str, etree._Element] = {}
        self.resolved_para_styles: Dict[str, ParagraphStyle] = {}
        self.resolved_char_styles: Dict[str, RunStyle] = {}
        self.resolved_table_styles: Dict[str, etree._Element] = {}
        self.numbering_map: Dict[str, Dict[int, NumberingLevel]] = {}

        self._parse_theme()
        self._parse_styles()
        self._parse_numbering()

    def _parse_theme(self) -> None:
        if self.pkg.theme_xml is None:
            return
        clr_scheme = self.pkg.theme_xml.find(".//" + qn("a", "clrScheme"))
        if clr_scheme is not None:
            for child in clr_scheme:
                tag_name = etree.QName(child).localname
                srgb = child.find(qn("a", "srgbClr"))
                sys_clr = child.find(qn("a", "sysClr"))
                val = None
                if srgb is not None:
                    val = srgb.get("val")
                elif sys_clr is not None:
                    val = sys_clr.get("lastClr") or sys_clr.get("val")
                if val and len(val) == 6:
                    self.theme_colors[tag_name] = "#" + val.upper()

        # Map Word aliases
        if "dk1" in self.theme_colors:
            self.theme_colors.setdefault("text1", self.theme_colors["dk1"])
        if "lt1" in self.theme_colors:
            self.theme_colors.setdefault("background1", self.theme_colors["lt1"])
        if "dk2" in self.theme_colors:
            self.theme_colors.setdefault("text2", self.theme_colors["dk2"])
        if "lt2" in self.theme_colors:
            self.theme_colors.setdefault("background2", self.theme_colors["lt2"])

        major = self.pkg.theme_xml.find(".//" + qn("a", "majorFont") + "/" + qn("a", "latin"))
        minor = self.pkg.theme_xml.find(".//" + qn("a", "minorFont") + "/" + qn("a", "latin"))
        if major is not None and major.get("typeface"):
            self.major_font = major.get("typeface")  # type: ignore[assignment]
        if minor is not None and minor.get("typeface"):
            self.minor_font = minor.get("typeface")  # type: ignore[assignment]
        self.doc_run_default.font_family = self.minor_font

    def resolve_color(self, elem: Optional[etree._Element]) -> Optional[str]:
        if elem is None:
            return None
        val = elem.get(qn("w", "val"))
        theme_color = elem.get(qn("w", "themeColor"))
        tint = elem.get(qn("w", "themeTint"))
        shade = elem.get(qn("w", "themeShade"))

        if theme_color and theme_color in self.theme_colors:
            base = self.theme_colors[theme_color]
            return _apply_tint_shade(base, tint, shade)

        if val and val.lower() not in ("auto", "none", ""):
            clean = val.lstrip("#").upper()
            if len(clean) == 6:
                return "#" + clean
        return None

    def resolve_shading(self, shd_elem: Optional[etree._Element]) -> Optional[str]:
        if shd_elem is None:
            return None
        fill = shd_elem.get(qn("w", "fill"))
        theme_fill = shd_elem.get(qn("w", "themeFill"))
        tint = shd_elem.get(qn("w", "themeFillTint"))
        shade = shd_elem.get(qn("w", "themeFillShade"))

        if theme_fill and theme_fill in self.theme_colors:
            return _apply_tint_shade(self.theme_colors[theme_fill], tint, shade)
        if fill and fill.lower() not in ("auto", "none", ""):
            clean = fill.lstrip("#").upper()
            if len(clean) == 6:
                return "#" + clean
        return None

    def parse_border(self, bdr_elem: Optional[etree._Element]) -> BorderSpec:
        if bdr_elem is None:
            return BorderSpec()
        val = bdr_elem.get(qn("w", "val"), "none")
        css_style = BORDER_STYLE_MAP.get(val, "solid")
        if css_style == "none":
            return BorderSpec(style="none", width_pt=0.0)
        sz = bdr_elem.get(qn("w", "sz"))
        width_pt = 0.75
        if sz is not None:
            try:
                width_pt = max(0.5, int(sz) / 8.0)
            except ValueError:
                pass
        color = self.resolve_color(bdr_elem) or "#000000"
        return BorderSpec(style=css_style, width_pt=width_pt, color=color)

    def _parse_bool_prop(self, elem: Optional[etree._Element]) -> Optional[bool]:
        if elem is None:
            return None
        val = elem.get(qn("w", "val"))
        if val is None:
            return True
        return val.lower() not in ("0", "false", "off")

    def parse_rPr(self, rPr: Optional[etree._Element]) -> RunStyle:
        rs = RunStyle()
        if rPr is None:
            return rs

        rFonts = rPr.find(qn("w", "rFonts"))
        if rFonts is not None:
            ascii_theme = rFonts.get(qn("w", "asciiTheme")) or rFonts.get(qn("w", "hAnsiTheme"))
            font = rFonts.get(qn("w", "ascii")) or rFonts.get(qn("w", "hAnsi")) or rFonts.get(qn("w", "cs"))
            if font:
                rs.font_family = font
            elif ascii_theme:
                if "major" in ascii_theme:
                    rs.font_family = self.major_font
                elif "minor" in ascii_theme:
                    rs.font_family = self.minor_font

        sz = rPr.find(qn("w", "sz"))
        if sz is not None and sz.get(qn("w", "val")):
            try:
                rs.font_size_pt = round(int(sz.get(qn("w", "val"))) / 2.0, 2)  # type: ignore[arg-type]
            except ValueError:
                pass

        rs.bold = self._parse_bool_prop(rPr.find(qn("w", "b")))
        rs.italic = self._parse_bool_prop(rPr.find(qn("w", "i")))
        rs.strike = self._parse_bool_prop(rPr.find(qn("w", "strike"))) or self._parse_bool_prop(
            rPr.find(qn("w", "dstrike"))
        )
        rs.all_caps = self._parse_bool_prop(rPr.find(qn("w", "caps")))
        rs.small_caps = self._parse_bool_prop(rPr.find(qn("w", "smallCaps")))

        u = rPr.find(qn("w", "u"))
        if u is not None:
            u_val = u.get(qn("w", "val"), "single")
            rs.underline = u_val.lower() != "none"

        va = rPr.find(qn("w", "vertAlign"))
        if va is not None:
            rs.vert_align = va.get(qn("w", "val"))

        color = self.resolve_color(rPr.find(qn("w", "color")))
        if color:
            rs.color = color

        hl = rPr.find(qn("w", "highlight"))
        if hl is not None:
            hl_val = hl.get(qn("w", "val"), "")
            if hl_val in HIGHLIGHT_MAP:
                rs.background = HIGHLIGHT_MAP[hl_val]
        shd = self.resolve_shading(rPr.find(qn("w", "shd")))
        if shd and not rs.background:
            rs.background = shd

        return rs

    def parse_pPr(self, pPr: Optional[etree._Element]) -> ParagraphStyle:
        ps = ParagraphStyle()
        if pPr is None:
            return ps

        jc = pPr.find(qn("w", "jc"))
        if jc is not None:
            val = jc.get(qn("w", "val"), "")
            if val in ("both", "distribute"):
                ps.alignment = "justify"
            elif val in ("left", "start"):
                ps.alignment = "left"
            elif val in ("right", "end"):
                ps.alignment = "right"
            elif val == "center":
                ps.alignment = "center"

        ind = pPr.find(qn("w", "ind"))
        if ind is not None:
            ps.indent_left_pt = twips_to_pt(ind.get(qn("w", "left")) or ind.get(qn("w", "start")))
            ps.indent_right_pt = twips_to_pt(ind.get(qn("w", "right")) or ind.get(qn("w", "end")))
            ps.indent_first_pt = twips_to_pt(ind.get(qn("w", "firstLine")))
            ps.indent_hanging_pt = twips_to_pt(ind.get(qn("w", "hanging")))

        spacing = pPr.find(qn("w", "spacing"))
        if spacing is not None:
            ps.space_before_pt = twips_to_pt(spacing.get(qn("w", "before")))
            ps.space_after_pt = twips_to_pt(spacing.get(qn("w", "after")))
            line = spacing.get(qn("w", "line"))
            line_rule = spacing.get(qn("w", "lineRule"), "auto")
            if line is not None:
                try:
                    line_val = int(line)
                    if line_rule == "auto":
                        ps.line_height = f"{max(0.8, round(line_val / 240.0, 2))}"
                    elif line_rule in ("exact", "atLeast"):
                        pt = twips_to_pt(line_val)
                        if pt:
                            ps.line_height = f"{pt}pt"
                except ValueError:
                    pass

        shd = self.resolve_shading(pPr.find(qn("w", "shd")))
        if shd:
            ps.background = shd

        pBdr = pPr.find(qn("w", "pBdr"))
        if pBdr is not None:
            for side in ("top", "bottom", "left", "right"):
                el = pBdr.find(qn("w", side))
                if el is not None:
                    ps.borders[side] = self.parse_border(el)

        numPr = pPr.find(qn("w", "numPr"))
        if numPr is not None:
            nid = numPr.find(qn("w", "numId"))
            ilvl = numPr.find(qn("w", "ilvl"))
            if nid is not None and nid.get(qn("w", "val")):
                val = nid.get(qn("w", "val"))
                if val != "0":
                    ps.num_id = val
            if ilvl is not None and ilvl.get(qn("w", "val")):
                try:
                    ps.ilvl = int(ilvl.get(qn("w", "val")))  # type: ignore[arg-type]
                except ValueError:
                    pass

        ol = pPr.find(qn("w", "outlineLvl"))
        if ol is not None and ol.get(qn("w", "val")):
            try:
                lvl = int(ol.get(qn("w", "val")))  # type: ignore[arg-type]
                if 0 <= lvl <= 5:
                    ps.heading_level = lvl + 1
            except ValueError:
                pass

        if pPr.find(qn("w", "pageBreakBefore")) is not None:
            pb = self._parse_bool_prop(pPr.find(qn("w", "pageBreakBefore")))
            if pb:
                ps.page_break_before = True

        return ps

    def _parse_styles(self) -> None:
        if self.pkg.styles_xml is None:
            return

        doc_def = self.pkg.styles_xml.find(qn("w", "docDefaults"))
        if doc_def is not None:
            r_def = doc_def.find(qn("w", "rPrDefault") + "/" + qn("w", "rPr"))
            if r_def is not None:
                self.doc_run_default = self.doc_run_default.merge(self.parse_rPr(r_def))
            p_def = doc_def.find(qn("w", "pPrDefault") + "/" + qn("w", "pPr"))
            if p_def is not None:
                self.doc_para_default = self.doc_para_default.merge(self.parse_pPr(p_def))

        for style_el in self.pkg.styles_xml.findall(qn("w", "style")):
            sid = style_el.get(qn("w", "styleId"))
            if sid:
                self.raw_styles[sid] = style_el
                if style_el.get(qn("w", "type")) == "table":
                    self.resolved_table_styles[sid] = style_el

        for sid in list(self.raw_styles.keys()):
            st = self.raw_styles[sid].get(qn("w", "type"))
            if st == "paragraph":
                self.get_paragraph_style(sid)
            elif st == "character":
                self.get_character_style(sid)

    def get_paragraph_style(self, style_id: Optional[str], visited: Optional[set] = None) -> ParagraphStyle:
        if not style_id or style_id not in self.raw_styles:
            return self.doc_para_default.copy()
        if style_id in self.resolved_para_styles:
            return self.resolved_para_styles[style_id].copy()

        visited = visited or set()
        if style_id in visited:
            return self.doc_para_default.copy()
        visited.add(style_id)

        el = self.raw_styles[style_id]
        based_on_el = el.find(qn("w", "basedOn"))
        if based_on_el is not None and based_on_el.get(qn("w", "val")):
            base = self.get_paragraph_style(based_on_el.get(qn("w", "val")), visited)
        else:
            base = self.doc_para_default.copy()

        own_p = self.parse_pPr(el.find(qn("w", "pPr")))
        own_r = self.parse_rPr(el.find(qn("w", "rPr")))
        merged = base.merge(own_p)
        merged.run_defaults = merged.run_defaults.merge(own_r)
        merged.style_id = style_id

        name_el = el.find(qn("w", "name"))
        if name_el is not None and name_el.get(qn("w", "val")):
            sname = name_el.get(qn("w", "val"))
            merged.style_name = sname
            if sname:
                low = sname.lower()
                if low.startswith("heading "):
                    try:
                        h = int(low.replace("heading ", "").strip())
                        if 1 <= h <= 6:
                            merged.heading_level = h
                    except ValueError:
                        pass
                elif low == "title" and merged.heading_level is None:
                    merged.heading_level = 1
                elif low == "subtitle" and merged.heading_level is None:
                    merged.heading_level = 2
                elif "quote" in low:
                    merged.is_quote = True

        self.resolved_para_styles[style_id] = merged
        return merged.copy()

    def get_character_style(self, style_id: Optional[str], visited: Optional[set] = None) -> RunStyle:
        if not style_id or style_id not in self.raw_styles:
            return RunStyle()
        if style_id in self.resolved_char_styles:
            return self.resolved_char_styles[style_id].copy()

        visited = visited or set()
        if style_id in visited:
            return RunStyle()
        visited.add(style_id)

        el = self.raw_styles[style_id]
        based_on_el = el.find(qn("w", "basedOn"))
        base = RunStyle()
        if based_on_el is not None and based_on_el.get(qn("w", "val")):
            base = self.get_character_style(based_on_el.get(qn("w", "val")), visited)

        own = self.parse_rPr(el.find(qn("w", "rPr")))
        merged = base.merge(own)
        self.resolved_char_styles[style_id] = merged
        return merged.copy()

    def resolve_paragraph(self, p_elem: etree._Element) -> ParagraphStyle:
        pPr = p_elem.find(qn("w", "pPr"))
        style_id = None
        if pPr is not None:
            ps = pPr.find(qn("w", "pStyle"))
            if ps is not None:
                style_id = ps.get(qn("w", "val"))
        base = self.get_paragraph_style(style_id)
        direct = self.parse_pPr(pPr)
        merged = base.merge(direct)
        # Also merge pPr/rPr if present
        if pPr is not None:
            p_rpr = pPr.find(qn("w", "rPr"))
            if p_rpr is not None:
                merged.run_defaults = merged.run_defaults.merge(self.parse_rPr(p_rpr))
        return merged

    def resolve_run(self, r_elem: etree._Element, para_style: ParagraphStyle) -> RunStyle:
        base = self.doc_run_default.merge(para_style.run_defaults)
        rPr = r_elem.find(qn("w", "rPr"))
        if rPr is not None:
            rs_el = rPr.find(qn("w", "rStyle"))
            if rs_el is not None and rs_el.get(qn("w", "val")):
                base = base.merge(self.get_character_style(rs_el.get(qn("w", "val"))))
            base = base.merge(self.parse_rPr(rPr))
        return base

    def _parse_numbering(self) -> None:
        if self.pkg.numbering_xml is None:
            return
        abstract_nums: Dict[str, Dict[int, NumberingLevel]] = {}
        for abs_el in self.pkg.numbering_xml.findall(qn("w", "abstractNum")):
            aid = abs_el.get(qn("w", "abstractNumId"))
            if not aid:
                continue
            lvls: Dict[int, NumberingLevel] = {}
            for lvl_el in abs_el.findall(qn("w", "lvl")):
                ilvl_str = lvl_el.get(qn("w", "ilvl"), "0")
                try:
                    ilvl = int(ilvl_str)
                except ValueError:
                    ilvl = 0
                num_fmt_el = lvl_el.find(qn("w", "numFmt"))
                num_fmt = num_fmt_el.get(qn("w", "val"), "bullet") if num_fmt_el is not None else "bullet"
                lvl_text_el = lvl_el.find(qn("w", "lvlText"))
                lvl_text = lvl_text_el.get(qn("w", "val"), "•") if lvl_text_el is not None else "•"
                start_el = lvl_el.find(qn("w", "start"))
                start = 1
                if start_el is not None and start_el.get(qn("w", "val")):
                    try:
                        start = int(start_el.get(qn("w", "val")))  # type: ignore[arg-type]
                    except ValueError:
                        pass
                ind_el = lvl_el.find(qn("w", "pPr") + "/" + qn("w", "ind"))
                indent_left = twips_to_pt(ind_el.get(qn("w", "left"))) if ind_el is not None else None
                lvls[ilvl] = NumberingLevel(
                    ilvl=ilvl,
                    num_fmt=num_fmt,
                    lvl_text=lvl_text,
                    start=start,
                    indent_left_pt=indent_left,
                )
            abstract_nums[aid] = lvls

        for num_el in self.pkg.numbering_xml.findall(qn("w", "num")):
            nid = num_el.get(qn("w", "numId"))
            abs_ref = num_el.find(qn("w", "abstractNumId"))
            if nid and abs_ref is not None:
                aid = abs_ref.get(qn("w", "val"))
                if aid and aid in abstract_nums:
                    # Copy levels and apply any lvlOverride
                    lvls = {k: NumberingLevel(**v.__dict__) for k, v in abstract_nums[aid].items()}
                    for ov in num_el.findall(qn("w", "lvlOverride")):
                        try:
                            olvl = int(ov.get(qn("w", "ilvl"), "0"))
                        except ValueError:
                            continue
                        so = ov.find(qn("w", "startOverride"))
                        if so is not None and so.get(qn("w", "val")) and olvl in lvls:
                            try:
                                lvls[olvl].start = int(so.get(qn("w", "val")))  # type: ignore[arg-type]
                            except ValueError:
                                pass
                    self.numbering_map[nid] = lvls

    def get_numbering_level(self, num_id: Optional[str], ilvl: Optional[int]) -> Optional[NumberingLevel]:
        if not num_id or num_id not in self.numbering_map:
            return None
        level = ilvl if ilvl is not None else 0
        return self.numbering_map[num_id].get(level) or self.numbering_map[num_id].get(0)

    def get_page_geometry(self) -> PageGeometry:
        geom = PageGeometry()
        body = self.pkg.document_xml.find(qn("w", "body"))
        if body is None:
            return geom
        sectPr = body.find(qn("w", "sectPr"))
        if sectPr is None:
            # Check last paragraph pPr/sectPr
            all_sect = body.findall(".//" + qn("w", "sectPr"))
            if all_sect:
                sectPr = all_sect[-1]
        if sectPr is None:
            return geom

        pgSz = sectPr.find(qn("w", "pgSz"))
        if pgSz is not None:
            w = twips_to_pt(pgSz.get(qn("w", "w")))
            h = twips_to_pt(pgSz.get(qn("w", "h")))
            if w:
                geom.width_pt = w
            if h:
                geom.height_pt = h

        pgMar = sectPr.find(qn("w", "pgMar"))
        if pgMar is not None:
            for attr, field_name in (
                ("top", "margin_top_pt"),
                ("bottom", "margin_bottom_pt"),
                ("left", "margin_left_pt"),
                ("right", "margin_right_pt"),
            ):
                val = twips_to_pt(pgMar.get(qn("w", attr)))
                if val is not None:
                    setattr(geom, field_name, val)

        cols = sectPr.find(qn("w", "cols"))
        if cols is not None:
            num = cols.get(qn("w", "num"))
            if num:
                try:
                    geom.columns = max(1, int(num))
                except ValueError:
                    pass
            sp = twips_to_pt(cols.get(qn("w", "space")))
            if sp is not None:
                geom.col_space_pt = sp

        return geom
