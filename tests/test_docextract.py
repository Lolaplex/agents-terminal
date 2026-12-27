"""Document extraction (PDF/DOCX -> text) on read."""

import tempfile
import unittest
import zlib
import zipfile
from pathlib import Path

from agents_terminal.readonly import ReadonlyError, read_file


def _pdf(body_stream: bytes) -> bytes:
    return b"%PDF-1.4\n1 0 obj\nstream\n" + zlib.compress(body_stream) + b"\nendstream\nendobj\n%%EOF\n"


class TestDocRead(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()

    def test_pdf_tj(self) -> None:
        stream = b"BT /F1 12 Tf 10 10 Td (Hello PDF) Tj (second) Tj ET"
        (self.root / "doc.pdf").write_bytes(_pdf(stream))
        hit = read_file(self.root, "doc.pdf")
        self.assertEqual(hit["encoding"], "pdf")
        self.assertIn("Hello PDF", hit["content"])
        self.assertIn("second", hit["content"])

    def test_pdf_tj_array_and_escapes(self) -> None:
        stream = b"BT (a\\)b) Tj [(x) 20 (y)] TJ ET"
        (self.root / "d2.pdf").write_bytes(_pdf(stream))
        hit = read_file(self.root, "d2.pdf")
        self.assertIn("a)b", hit["content"])
        self.assertIn("xy", hit["content"])

    def test_docx(self) -> None:
        path = self.root / "paper.docx"
        xml = (
            '<?xml version="1.0"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Hello DOCX</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Second &amp; third</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml)
        hit = read_file(self.root, "paper.docx")
        self.assertEqual(hit["encoding"], "docx")
        self.assertIn("Hello DOCX", hit["content"])
        self.assertIn("Second & third", hit["content"])

    def test_broken_docx_refused(self) -> None:
        (self.root / "bad.docx").write_bytes(b"PK\x03\x04" + b"\x00" * 64)
        with self.assertRaises(ReadonlyError):
            read_file(self.root, "bad.docx")

    def _office(self, name: str, parts: dict[str, str]) -> None:
        with zipfile.ZipFile(self.root / name, "w") as zf:
            for part, xml in parts.items():
                zf.writestr(part, xml)

    def _workbook(self, sheet_rows: str, **extra: str) -> dict[str, str]:
        main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
        return {
            "xl/workbook.xml": f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
            '<sheet name="Costs" sheetId="1" r:id="rId7"/></sheets></workbook>',
            "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId7" Target="worksheets/sheet3.xml"/></Relationships>',
            "xl/sharedStrings.xml": f'<sst xmlns="{main}"><si><t>Rent</t></si>'
            "<si><r><t>Pow</t></r><r><t>er</t></r><rPh><t>hint</t></rPh></si></sst>",
            "xl/worksheets/sheet3.xml": f'<worksheet xmlns="{main}"><sheetData>{sheet_rows}</sheetData></worksheet>',
            **extra,
        }

    def test_xlsx_keeps_columns_apart(self) -> None:
        self._office("costs.xlsx", self._workbook(
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1"><v>950.5</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="inlineStr"><is><t>a &amp; b</t></is></c>'
            '<c r="C2" t="b"><v>1</v></c></row>'
        ))
        hit = read_file(self.root, "costs.xlsx")
        self.assertEqual(hit["encoding"], "xlsx")
        for line in ("# Costs", "Rent\t\t950.5", "Power\ta & b\tTRUE"):
            self.assertIn(line, hit["content"])

    def test_pptx_follows_the_order_of_the_deck(self) -> None:
        p = "http://schemas.openxmlformats.org/presentationml/2006/main"
        a = "http://schemas.openxmlformats.org/drawingml/2006/main"
        rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

        def slide(text: str) -> str:
            return f'<p:sld xmlns:p="{p}" xmlns:a="{a}"><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>'

        self._office("deck.pptx", {
            "ppt/presentation.xml": f'<p:presentation xmlns:p="{p}" xmlns:r="{rel}"><p:sldIdLst>'
            '<p:sldId id="1" r:id="b"/><p:sldId id="2" r:id="a"/></p:sldIdLst></p:presentation>',
            "ppt/_rels/presentation.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="a" Target="slides/slide1.xml"/><Relationship Id="b" Target="/ppt/slides/slide2.xml"/></Relationships>',
            "ppt/slides/slide1.xml": slide("Second"),
            "ppt/slides/slide2.xml": slide("First"),
        })
        text = read_file(self.root, "deck.pptx")["content"]
        self.assertLess(text.index("First"), text.index("Second"))
        self.assertIn("# Slide 2", text)

    def test_office_file_with_entities_or_damage_refused(self) -> None:
        bomb = '<!DOCTYPE x [<!ENTITY a "aaaa">]><sst>&a;</sst>'
        self._office("bomb.xlsx", self._workbook("", **{"xl/sharedStrings.xml": bomb}))
        self._office("half.xlsx", {"xl/workbook.xml": "<workbook"})
        for name in ("bomb.xlsx", "half.xlsx"):
            with self.assertRaises(ReadonlyError):
                read_file(self.root, name)


if __name__ == "__main__":
    unittest.main()
