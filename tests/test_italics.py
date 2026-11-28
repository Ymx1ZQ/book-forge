"""M107: the export sets `*text*` in italics and `**text**` in bold, so no markup
asterisk reaches the EPUB or the PDF. A lone asterisk and the `***` scene break
are left as they are."""
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_epub import load_module

PROSE = (
    "# The *Tide* Log\n\nMara watched *Low Water* twice, then **once more**,\n"
    "and the counter read 5 * 3 & a*b.\n\n***\n\nShe said *every* word < *once*."
)


class MarkupTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_emphasis_in_a_paragraph_and_a_heading(self):
        rendered = self.bf._markdown_xhtml(PROSE)
        self.assertIn("<h1>The <em>Tide</em> Log</h1>", rendered)
        self.assertIn("Mara watched <em>Low Water</em> twice, then <strong>once more</strong>, and the counter", rendered)
        self.assertIn("She said <em>every</em> word &lt; <em>once</em>.", rendered)

    def test_a_lone_asterisk_and_the_scene_break_are_unchanged(self):
        rendered = self.bf._markdown_xhtml(PROSE)
        self.assertIn("read 5 * 3 &amp; a*b.", rendered)
        self.assertIn('<p class="scene-break">* * *</p>', rendered)

    def test_bold_italic_nests(self):
        self.assertEqual(self.bf._markdown_xhtml("A ***very*** loud bell."), "<p>A <em><strong>very</strong></em> loud bell.</p>")

    def test_an_asterisk_beside_a_space_opens_nothing(self):
        self.assertEqual(self.bf._markdown_xhtml("Rate * hours * days."), "<p>Rate * hours * days.</p>")

    def test_markup_is_plain_text_where_no_tag_can_go(self):
        self.assertEqual(self.bf._markup_plain("The *Tide* Log, **loud**, 5 * 3"), "The Tide Log, loud, 5 * 3")


class EditionFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name) / "base"
        self.bf.init_project(base, "World")
        self.book = self.bf.add_book(base, "Glass Tide")["id"]
        contracts = base / f"books/{self.book}/chapters"
        contracts.mkdir()
        manuscript = base / f"books/{self.book}/manuscript/chapters"
        (contracts / "CH-0001.json").write_text(json.dumps({"schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "target_words": 10, "imports": []}))
        (manuscript / "CH-0001.md").write_text(PROSE)
        state_path = base / f"books/{self.book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["closed_chapters"] = ["CH-0001"]
        state_path.write_text(json.dumps(state))
        self.base = base


class EpubItalicTests(EditionFixture):
    def test_the_epub_carries_the_tags_and_no_markup_asterisk(self):
        result = self.bf.export_epub(self.base, self.book, "en")
        self.assertTrue(self.bf.validate_epub(Path(result["path"]), expected_chapters=1)["valid"])
        with zipfile.ZipFile(result["path"]) as archive:
            chapter = archive.read("OEBPS/chapter-0001.xhtml").decode()
            nav = archive.read("OEBPS/nav.xhtml").decode()
            ncx = archive.read("OEBPS/toc.ncx").decode()
        self.assertIn("<em>Low Water</em>", chapter)
        self.assertIn("<title>The Tide Log</title>", chapter)
        for text in (chapter.replace("5 * 3", "").replace("a*b", "").replace("* * *", ""), nav, ncx):
            self.assertNotIn("*", text)
        self.assertIn("1. The Tide Log", nav)


class PdfItalicTests(EditionFixture):
    def test_the_pdf_validates_and_reads_in_order_without_the_markup(self):
        result = self.bf.export_pdf(self.base, self.book, "en")
        text = subprocess.run(["pdftotext", result["path"], "-"], capture_output=True, text=True, check=True).stdout
        flat = " ".join(text.split())
        self.assertIn("The Tide Log", flat)
        self.assertIn("Mara watched Low Water twice, then once more,", flat)
        self.assertIn("She said every word < once.", flat)
        self.assertNotIn("*Low", flat)
        self.assertTrue(self.bf.validate_pdf(Path(result["path"]), expected_titles=["The Tide Log"])["valid"])

    def test_the_italics_are_set_in_the_pinned_italic_face(self):
        result = self.bf.export_pdf(self.base, self.book, "en")
        fonts = subprocess.run(["pdffonts", result["path"]], capture_output=True, text=True, check=True).stdout
        rows = [line for line in fonts.splitlines()[2:] if line.strip()]
        self.assertGreaterEqual(len(rows), 3, fonts)
        self.assertTrue(all("Book-Forge-Serif" in row for row in rows), fonts)
        self.assertTrue(any("Italic" in row for row in rows), fonts)
        self.assertFalse(any("Oblique" in row for row in rows), "an oblique is drawn upright: " + fonts)


class ItalicPinTests(EditionFixture):
    def test_a_drifted_or_missing_italic_face_fails_closed(self):
        wrong = Path(self.temp.name) / "wrong.ttf"
        wrong.write_bytes(b"not a font")
        for fonts in ({**self.bf.PDF_FONT_PATHS, "italic": wrong}, {**self.bf.PDF_FONT_PATHS, "bold-italic": wrong},
                      {key: value for key, value in self.bf.PDF_FONT_PATHS.items() if key != "italic"}):
            with self.subTest(fonts=sorted(fonts)), self.assertRaises(self.bf.BookForgeError):
                self.bf.export_pdf(self.base, self.book, "en", font_paths=fonts)


if __name__ == "__main__":
    unittest.main()
