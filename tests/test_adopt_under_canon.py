"""M165: adopting a closed chapter accepts it under the canon as it stands."""
import contextlib
import io
import json
import unittest

from test_advance import AdvanceFixture, TaggedProvider


STYLE = (
    "---\nid: LOC\n---\n\n# Locale Style\n\n<!-- bf:block style -->\n"
    "Formal address throughout; guillemets for dialogue; past tense preserved.\n"
)


class AdoptUnderCanonTests(AdvanceFixture):
    """Two chapters closed and translated; then a canon row they import changes,
    as a canon repair changes it, and their prose does not."""

    def setUp(self):
        super().setUp()
        self.dir = self.project / f"books/{self.book}"
        self.bf.advance_book(self.project, self.book, until="chapters", provider=TaggedProvider(self.bf, "amber"))
        self.bf.add_translation(self.project, self.book, "it")
        (self.dir / "translations/it/style.md").write_text(STYLE, encoding="utf-8")
        self.bf.advance_book(self.project, self.book, until="translate", locales=["it"], provider=TaggedProvider(self.bf, "amber"))
        self.source = f"SOURCE-{self.book}-CH-0001"
        self.translation = f"TRANSLATION-{self.book}-CH-0001-it"
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])
        self.prose = (self.dir / "manuscript/chapters/CH-0001.md").read_bytes()
        kernel = self.project / "universe/kernel.md"
        kernel.write_text(kernel.read_text(encoding="utf-8").rstrip() + "\nThe pier closed in winter.\n", encoding="utf-8")
        self.stale = self.bf.reconcile_artifacts(self.project)
        self.assertIn(self.source, self.stale)
        self.assertIn(self.translation, self.stale)

    def journal(self):
        path = self.project / ".book-forge/adopted.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []

    def adopt_by_command(self, artifact):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.bf.main(["--project", str(self.project), "adopt", artifact, "--reason", "accepted under the revised canon"])
        self.assertEqual(code, 0)
        return json.loads(out.getvalue())

    def test_adopting_the_unchanged_chapter_clears_it_and_its_translation(self):
        before = len(self.journal())

        result = self.adopt_by_command(self.source)

        self.assertEqual(result["old_hash"], result["new_hash"])
        self.assertNotIn(self.source, result["stale"])
        self.assertNotIn(self.translation, result["stale"])
        self.assertNotIn(self.source, self.bf.reconcile_artifacts(self.project))
        self.assertEqual((self.dir / "manuscript/chapters/CH-0001.md").read_bytes(), self.prose)
        rows = self.journal()[before:]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["artifact"], self.source)
        self.assertEqual(rows[0]["reason"], "accepted under the revised canon")
        self.assertTrue(rows[0]["repinned"])
        self.assertEqual(sorted(rows[0]["repinned"]), sorted(result["repinned"]))

    def test_a_second_adopt_writes_nothing(self):
        self.adopt_by_command(self.source)
        before = len(self.journal())

        result = self.adopt_by_command(self.source)

        self.assertNotIn("repinned", result)
        self.assertEqual(len(self.journal()), before)

    def test_an_engine_adopt_keeps_the_canon_pins(self):
        """A continuity repair or a sequence-check edit adopts the text it wrote; that
        says nothing about the chapter's standing against a changed canon."""
        result = self.bf.adopt_artifact(self.project, self.source, reason="continuity repair CF-1")

        self.assertNotIn("repinned", result)
        self.assertIn(self.source, result["stale"])
        self.assertIn(self.translation, result["stale"])


if __name__ == "__main__":
    unittest.main()
