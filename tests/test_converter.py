from __future__ import annotations

import io
import re
import sys
import tempfile
import unittest
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn as docx_qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from converter import ConversionOptions, StealthOptions, convert_docx_to_html
from converter.media_handler import MediaHandler


def _build_complex_docx(path: Path) -> None:
    doc = Document()

    # Header & Footer
    sec = doc.sections[0]
    sec.header.paragraphs[0].text = "Confidential Engineering Brief"
    sec.footer.paragraphs[0].text = "Page Footer Note"

    # Heading
    doc.add_heading("Project Architecture Overview", level=1)

    # Rich paragraph
    p = doc.add_paragraph()
    r1 = p.add_run("Bold Red")
    r1.bold = True
    r1.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    r1.font.size = Pt(14)

    p.add_run(" and ")

    r2 = p.add_run("Italic Subscript")
    r2.italic = True
    r2.font.subscript = True

    p.add_run(" plus ")
    r3 = p.add_run("inline_code()")
    r3.font.name = "Consolas"

    # Hyperlink
    p_link = doc.add_paragraph("Visit ")
    part = p_link.part
    r_id = part.relate_to(
        "https://example.com/docs",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hl = parse_xml(
        f'<w:hyperlink {nsdecls("w", "r")} r:id="{r_id}">'
        '<w:r><w:t>Example Docs</w:t></w:r>'
        "</w:hyperlink>"
    )
    p_link._p.append(hl)

    # Lists
    doc.add_paragraph("First bullet", style="List Bullet")
    doc.add_paragraph("Second bullet", style="List Bullet")
    doc.add_paragraph("Step one", style="List Number")
    doc.add_paragraph("Step two", style="List Number")

    # Table with colspan + rowspan + shading
    tbl = doc.add_table(rows=3, cols=3)
    tbl.cell(0, 0).text = "Header A"
    tbl.cell(0, 1).merge(tbl.cell(0, 2)).text = "Merged Header B+C"
    tbl.cell(1, 0).merge(tbl.cell(2, 0)).text = "Vertical Span"
    tbl.cell(1, 1).text = "R1C1"
    tbl.cell(1, 2).text = "R1C2"
    tbl.cell(2, 1).text = "R2C1"
    tbl.cell(2, 2).text = "R2C2"

    # Add shading to (0, 0)
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="D9E1F2"/>')
    tbl.cell(0, 0)._tc.get_or_add_tcPr().append(shd)

    # Embedded PNG image
    img_buf = io.BytesIO()
    Image.new("RGB", (64, 48), color=(37, 99, 235)).save(img_buf, format="PNG")
    img_buf.seek(0)
    doc.add_picture(img_buf, width=Inches(1.0))

    # OMML Math equation
    p_math = doc.add_paragraph()
    omml = parse_xml(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<m:f>"
        "<m:num><m:r><m:t>a</m:t></m:r></m:num>"
        "<m:den><m:r><m:t>b</m:t></m:r></m:den>"
        "</m:f>"
        "</m:oMath>"
    )
    p_math._p.append(omml)

    doc.save(str(path))


class TestDocxToHtml(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.docx_path = self.tmp_path / "complex.docx"
        _build_complex_docx(self.docx_path)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_css_mode_base64(self) -> None:
        res = convert_docx_to_html(self.docx_path, ConversionOptions(force_no_css=False, image_mode="base64"))
        self.assertIn("<style>", res.html)
        self.assertIn("Project Architecture Overview", res.html)
        self.assertIn("#C00000", res.html)
        self.assertIn("<code>inline_code()</code>", res.html)
        self.assertIn('href="https://example.com/docs"', res.html)
        self.assertIn('colspan="2"', res.html)
        self.assertIn('rowspan="2"', res.html)
        self.assertIn("data:image/png;base64,", res.html)
        self.assertIn("<mfrac>", res.html)
        self.assertIn("Confidential Engineering Brief", res.html)

    def test_force_no_css_mode(self) -> None:
        res = convert_docx_to_html(self.docx_path, ConversionOptions(force_no_css=True, image_mode="base64"))
        self.assertNotIn("<style", res.html.lower())
        self.assertNotIn("<link", res.html.lower())
        self.assertIsNone(re.search(r'\bstyle\s*=', res.html, re.IGNORECASE))
        self.assertIn('border="1"', res.html)
        self.assertIn('colspan="2"', res.html)
        self.assertIn('rowspan="2"', res.html)
        self.assertIn("<font", res.html)
        self.assertIn("<strong>", res.html)
        self.assertIn("<mfrac>", res.html)

    def test_assets_image_mode(self) -> None:
        res = convert_docx_to_html(self.docx_path, ConversionOptions(force_no_css=False, image_mode="assets"))
        self.assertIn('src="assets/', res.html)
        self.assertNotIn("data:image/png;base64,", res.html)
        self.assertEqual(len(res.assets), 1)
        out_dir = self.tmp_path / "export"
        out_dir.mkdir()
        written = MediaHandler(mode="assets", assets=res.assets).write_assets_to(out_dir)
        self.assertEqual(len(written), 1)
        self.assertTrue(written[0].exists())


    def test_stealth_kntt_mode(self) -> None:
        res_css = convert_docx_to_html(
            self.docx_path, ConversionOptions(force_no_css=False, stealth_kntt=True)
        )
        self.assertNotIn("docx-page", res_css.html)
        self.assertIn('<table ', res_css.html)
        self.assertIn('border="1"', res_css.html)
        self.assertIn("<style>", res_css.html)
        self.assertIn("rgb(", res_css.html)
        self.assertNotIn("#C00000", res_css.html)

        res_nocss = convert_docx_to_html(
            self.docx_path,
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=StealthOptions(use_p_style_color=False, use_rgb=False)),
        )
        self.assertNotIn("<style", res_nocss.html.lower())
        self.assertIsNone(re.search(r'\bstyle\s*=', res_nocss.html, re.IGNORECASE))
        self.assertIn('<table ', res_nocss.html)
        self.assertIn('border="1"', res_nocss.html)


    def test_run_compaction_and_stealth_randomization(self) -> None:
        p_split = self.tmp_path / "split_runs.docx"
        d = Document()
        para = d.add_paragraph()
        for word in ["Sample", " ", "Sample", " ", "Sample"]:
            r = para.add_run(word)
            r.font.color.rgb = RGBColor(0xEE, 0x00, 0x00)
        d.save(str(p_split))

        nocss = convert_docx_to_html(p_split, ConversionOptions(force_no_css=True))
        self.assertEqual(nocss.html.count('color="#EE0000"'), 1)
        self.assertIn("Sample Sample Sample", nocss.html)

        # Stealth mode outputs should vary across runs
        outputs = {
            convert_docx_to_html(self.docx_path, ConversionOptions(force_no_css=False, stealth_kntt=True)).html
            for _ in range(5)
        }
        self.assertGreater(len(outputs), 1)


    def test_stealth_options_flags(self) -> None:
        s_opts = StealthOptions(
            use_rgb=True,
            randomize=False,
            use_p_style_color=True,
            font_family_over_face=True,
            strip_alt=True,
            strip_align=True,
            strip_cell_width=True,
            strip_doc_base_font=True,
        )
        res = convert_docx_to_html(
            self.docx_path,
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=s_opts),
        )
        self.assertNotIn("alt=", res.html)
        self.assertNotIn("align=", res.html)
        self.assertNotIn("<body style=", res.html)
        self.assertNotIn('<td width="', res.html)
        self.assertNotIn("<font face=", res.html)
        self.assertIn("font-family:", res.html)
        self.assertIn("rgb(", res.html)
        self.assertNotIn("#C00000", res.html)
        self.assertNotIn("#D9E1F2", res.html)


    def test_no_duplicate_span_and_font_color(self) -> None:
        p_mid = self.tmp_path / "mid_color.docx"
        d = Document()
        para = d.add_paragraph("Plain ")
        r = para.add_run("Colored")
        r.font.color.rgb = RGBColor(0x73, 0xA0, 0xB4)
        para.add_run(" Plain")
        d.save(str(p_mid))

        res = convert_docx_to_html(
            p_mid,
            ConversionOptions(
                force_no_css=True,
                stealth_kntt=True,
                stealth_options=StealthOptions(use_p_style_color=True, use_rgb=False),
            ),
        )
        self.assertIn("color: #73A0B4", res.html)
        self.assertIn("<span ", res.html)
        self.assertNotIn('<font color="#73A0B4">', res.html)


    def test_table_percent_cellpad_link_color_and_screentip(self) -> None:
        p_doc = self.tmp_path / "links_and_tbl.docx"
        d = Document()

        # Hyperlink with w:tooltip (ScreenTip) and explicit blue color
        p = d.add_paragraph("Check ")
        r_id = p.part.relate_to(
            "https://example.org/guide",
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
            is_external=True,
        )
        hl = parse_xml(
            f'<w:hyperlink {nsdecls("w", "r")} r:id="{r_id}" w:tooltip="Open Guide">'
            '<w:r><w:rPr><w:color w:val="0563C1"/></w:rPr><w:t>Guide</w:t></w:r>'
            "</w:hyperlink>"
        )
        p._p.append(hl)

        # Table with explicit dxa width and row trHeight
        tbl = d.add_table(rows=2, cols=2)
        tbl._tbl.tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="4680" w:type="dxa"/>'))
        for idx, tr in enumerate(tbl._tbl.findall(docx_qn("w:tr"))):
            trPr = tr.find(docx_qn("w:trPr"))
            if trPr is None:
                trPr = parse_xml(f'<w:trPr {nsdecls("w")}/>')
                tr.insert(0, trPr)
            h_val = "1440" if idx == 0 else "2880"
            trPr.append(parse_xml(f'<w:trHeight {nsdecls("w")} w:val="{h_val}"/>'))
        tbl.cell(0, 0).text = "A"
        tbl.cell(0, 1).text = "B"
        tbl.cell(1, 0).text = "C"
        tbl.cell(1, 1).text = "D"
        d.save(str(p_doc))

        # CSS & NoCSS screentip -> title
        res_css = convert_docx_to_html(p_doc, ConversionOptions(force_no_css=False))
        self.assertIn('<caption>Open Guide</caption>', res_css.html)

        res_nocss = convert_docx_to_html(p_doc, ConversionOptions(force_no_css=True))
        self.assertIn('<caption>Open Guide</caption>', res_nocss.html)

        # Stealth with new options enabled
        s_opts = StealthOptions(
            randomize=False,
            strip_cellpadding_cellspacing=True,
            table_width_height_percent=True,
            strip_link_color=True,
        )
        res_stealth = convert_docx_to_html(
            p_doc,
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=s_opts),
        )
        self.assertIn('<caption>Open Guide</caption>', res_stealth.html)
        self.assertNotIn("0563C1", res_stealth.html)
        self.assertNotIn("rgb(5,99,193)", res_stealth.html)
        self.assertNotIn("cellpadding=", res_stealth.html)
        self.assertNotIn("cellspacing=", res_stealth.html)
        self.assertIn('width="50%"', res_stealth.html)
        self.assertRegex(res_stealth.html, r'<table [^>]*height="\d+%"')
        self.assertIn('<tr height="33%">', res_stealth.html)
        self.assertIn('<tr height="67%">', res_stealth.html)

    def test_form_controls_checkbox_textbox_dropdown(self) -> None:
        p_form = self.tmp_path / "forms.docx"
        d = Document()

        # 1. SDT Checkbox (checked) + SDT Textbox + SDT Dropdown
        p1 = d.add_paragraph("Agree: ")
        cb_sdt = parse_xml(
            f'<w:sdt {nsdecls("w", "w14")}>'
            "<w:sdtPr><w14:checkbox><w14:checked w14:val=\"1\"/></w14:checkbox></w:sdtPr>"
            "<w:sdtContent><w:r><w:t>☒</w:t></w:r></w:sdtContent>"
            "</w:sdt>"
        )
        p1._p.append(cb_sdt)

        p2 = d.add_paragraph("Name: ")
        tb_sdt = parse_xml(
            f'<w:sdt {nsdecls("w")}>'
            "<w:sdtPr><w:text/></w:sdtPr>"
            "<w:sdtContent><w:r><w:t>Alice</w:t></w:r></w:sdtContent>"
            "</w:sdt>"
        )
        p2._p.append(tb_sdt)

        p3 = d.add_paragraph("Role: ")
        dd_sdt = parse_xml(
            f'<w:sdt {nsdecls("w")}>'
            "<w:sdtPr><w:dropDownList>"
            '<w:listItem w:displayText="Admin" w:value="admin"/>'
            '<w:listItem w:displayText="User" w:value="user"/>'
            "</w:dropDownList></w:sdtPr>"
            "<w:sdtContent><w:r><w:t>User</w:t></w:r></w:sdtContent>"
            "</w:sdt>"
        )
        p3._p.append(dd_sdt)

        # 2. Legacy ffData Checkbox (unchecked) + ffData Dropdown + ffData TextInput
        p4 = d.add_paragraph("Legacy: ")
        for chunk in [
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="begin"><w:ffData><w:checkBox><w:default w:val="0"/></w:checkBox></w:ffData></w:fldChar></w:r>',
            f'<w:r {nsdecls("w")}><w:instrText> FORMCHECKBOX </w:instrText></w:r>',
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="end"/></w:r>',
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="begin"><w:ffData><w:ddList><w:result w:val="1"/><w:listEntry w:val="Red"/><w:listEntry w:val="Green"/></w:ddList></w:ffData></w:fldChar></w:r>',
            f'<w:r {nsdecls("w")}><w:instrText> FORMDROPDOWN </w:instrText></w:r>',
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="end"/></w:r>',
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="begin"><w:ffData><w:textInput><w:default w:val="DefaultVal"/></w:textInput></w:ffData></w:fldChar></w:r>',
            f'<w:r {nsdecls("w")}><w:instrText> FORMTEXT </w:instrText></w:r>',
            f'<w:r {nsdecls("w")}><w:fldChar w:fldCharType="end"/></w:r>',
        ]:
            p4._p.append(parse_xml(chunk))

        d.save(str(p_form))

        for opts in [
            ConversionOptions(force_no_css=False),
            ConversionOptions(force_no_css=True),
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=StealthOptions(randomize=False)),
        ]:
            res = convert_docx_to_html(p_form, opts)
            self.assertIn('type="checkbox" checked', res.html)
            self.assertIn('type="text"', res.html)
            self.assertIn('value="Alice"', res.html)
            self.assertIn('value="DefaultVal"', res.html)
            self.assertIn("<select", res.html)
            self.assertIn('<option value="user" selected>User</option>', res.html)
            self.assertIn("<option selected>Green</option>", res.html)

    def test_kntt_css_mode(self) -> None:
        s_opts = StealthOptions(
            kntt_css_mode=True,
            randomize=False,
            use_rgb=True,
            strip_doc_base_font=False,
        )
        res = convert_docx_to_html(
            self.docx_path,
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=s_opts),
        )
        self.assertIn("<style>", res.html)
        self.assertIn("a:link", res.html)
        self.assertIn("a:hover", res.html)
        self.assertIn("font-weight: bold", res.html)
        self.assertIn("font-style: italic", res.html)
        self.assertIn("border-collapse: collapse", res.html)
        self.assertNotIn("<strong>", res.html)
        self.assertNotIn("<em>", res.html)
        self.assertNotIn('border="1"', res.html)
        self.assertNotIn("docx-page", res.html)

    def test_strip_all_font_settings(self) -> None:
        s_opts = StealthOptions(
            kntt_css_mode=True,
            strip_font_settings=True,
            randomize=False,
        )
        res = convert_docx_to_html(
            self.docx_path,
            ConversionOptions(force_no_css=True, stealth_kntt=True, stealth_options=s_opts),
        )
        self.assertNotIn("font-family", res.html)
        self.assertNotIn("font-size", res.html)
        self.assertNotIn("face=", res.html)
        self.assertNotIn("<font", res.html)

if __name__ == "__main__":
    unittest.main()
