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

from converter import ConversionOptions, convert_docx_to_html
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


if __name__ == "__main__":
    unittest.main()
