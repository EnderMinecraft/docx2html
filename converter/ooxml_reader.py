from __future__ import annotations

import posixpath
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from lxml import etree

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def qn(prefix: str, tag: str) -> str:
    return f"{{{NS[prefix]}}}{tag}"


@dataclass
class Relationship:
    rel_id: str
    rel_type: str
    target: str
    target_mode: str = "Internal"


@dataclass
class DocxPackage:
    path: Path
    document_xml: etree._Element
    styles_xml: Optional[etree._Element] = None
    numbering_xml: Optional[etree._Element] = None
    theme_xml: Optional[etree._Element] = None
    footnotes_xml: Optional[etree._Element] = None
    endnotes_xml: Optional[etree._Element] = None
    rels_by_part: Dict[str, Dict[str, Relationship]] = field(default_factory=dict)
    parts_xml: Dict[str, etree._Element] = field(default_factory=dict)
    media_files: Dict[str, bytes] = field(default_factory=dict)

    def get_rel(self, part_path: str, rel_id: str) -> Optional[Relationship]:
        return self.rels_by_part.get(part_path, {}).get(rel_id)

    def resolve_target(self, base_part: str, target: str) -> str:
        if target.startswith("/"):
            return target.lstrip("/")
        base_dir = posixpath.dirname(base_part)
        return posixpath.normpath(posixpath.join(base_dir, target))

    def get_part_xml(self, part_path: str) -> Optional[etree._Element]:
        return self.parts_xml.get(part_path)

    def get_media(self, resolved_path: str) -> Optional[bytes]:
        return self.media_files.get(resolved_path)


def _parse_xml_bytes(data: bytes) -> etree._Element:
    parser = etree.XMLParser(recover=True, remove_comments=False)
    return etree.fromstring(data, parser=parser)


def _parse_rels(data: bytes) -> Dict[str, Relationship]:
    root = _parse_xml_bytes(data)
    rels: Dict[str, Relationship] = {}
    for rel in root.findall(qn("rel", "Relationship")):
        rid = rel.get("Id", "")
        rtype = rel.get("Type", "")
        target = rel.get("Target", "")
        mode = rel.get("TargetMode", "Internal")
        if rid:
            rels[rid] = Relationship(
                rel_id=rid,
                rel_type=rtype,
                target=target,
                target_mode=mode,
            )
    return rels


def read_docx(path: str | Path) -> DocxPackage:
    docx_path = Path(path)
    if not docx_path.exists():
        raise FileNotFoundError(f"DOCX file not found: {docx_path}")

    with zipfile.ZipFile(docx_path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            raise ValueError("Invalid .docx archive: missing word/document.xml")

        doc_xml = _parse_xml_bytes(zf.read("word/document.xml"))
        pkg = DocxPackage(path=docx_path, document_xml=doc_xml)

        if "word/styles.xml" in names:
            pkg.styles_xml = _parse_xml_bytes(zf.read("word/styles.xml"))
        if "word/numbering.xml" in names:
            pkg.numbering_xml = _parse_xml_bytes(zf.read("word/numbering.xml"))
        if "word/theme/theme1.xml" in names:
            pkg.theme_xml = _parse_xml_bytes(zf.read("word/theme/theme1.xml"))
        if "word/footnotes.xml" in names:
            pkg.footnotes_xml = _parse_xml_bytes(zf.read("word/footnotes.xml"))
        if "word/endnotes.xml" in names:
            pkg.endnotes_xml = _parse_xml_bytes(zf.read("word/endnotes.xml"))

        # Load relationships for word/*.xml parts
        for name in names:
            if name.startswith("word/_rels/") and name.endswith(".rels"):
                part_name = "word/" + name[len("word/_rels/") : -len(".rels")]
                pkg.rels_by_part[part_name] = _parse_rels(zf.read(name))

        # Load headers, footers, and other XML parts
        for name in names:
            if name.startswith("word/") and name.endswith(".xml"):
                if name in (
                    "word/document.xml",
                    "word/styles.xml",
                    "word/numbering.xml",
                    "word/footnotes.xml",
                    "word/endnotes.xml",
                ):
                    continue
                if name.startswith("word/header") or name.startswith("word/footer"):
                    pkg.parts_xml[name] = _parse_xml_bytes(zf.read(name))

        # Load all media files
        for name in names:
            if name.startswith("word/media/"):
                pkg.media_files[name] = zf.read(name)

    return pkg
