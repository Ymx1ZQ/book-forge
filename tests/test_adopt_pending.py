"""M194: an adopt that took effect exits 0 while other hand edits wait, and a `not_carried` line names the way through."""
import contextlib
import io
import json
import subprocess
import unittest

from test_passages import I2, P2, P3, P3_NEW, SOURCE
from test_translation_pins import PinFixture

P2_EDITED = "Mara climbed the tower at dawn and counted the lamps still burning."
I2_FIXED = "Mara salì sulla torre all'alba e contò le lampade rimaste accese."


class PendingFixture(PinFixture):
    """Two chapters translated; the tests edit their sources by hand."""

    def setUp(self):
        super().setUp()
        self.add_second_chapter()
        self.assertEqual(self.bf.reconcile_artifacts(self.project), [])

    def source_id(self, chapter):
        return f"SOURCE-{self.book}-{chapter}"

    def translation_id(self, chapter):
        return f"TRANSLATION-{self.book}-{chapter}-it"

    def edit_source(self, chapter, old, new):
        path = self.path(f"manuscript/chapters/{chapter}.md")
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def journal(self):
        return [json.loads(line) for line in (self.project / ".book-forge/adopted.jsonl").read_text().splitlines()]

    def adopt_by_command(self, *words):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.bf.main(["--project", str(self.project), "adopt", *words, "--reason", "by hand"])
        return code, json.loads(out.getvalue()), err.getvalue()

    def last_commit(self):
        return subprocess.run(["git", "-C", str(self.project), "log", "-1", "--format=%s"], capture_output=True, text=True, check=True).stdout.strip()


class PendingAdoptTests(PendingFixture):
    def setUp(self):
        super().setUp()
        self.first, self.second = self.source_id("CH-0001"), self.source_id("CH-0002")
        self.held = self.registry()[self.second]["hash"]
        self.edit_source("CH-0001", P3, P3_NEW)
        self.edit_source("CH-0002", P2, P2_EDITED)

    def test_adopting_the_first_exits_0_names_the_second_and_records_the_first(self):
        code, result, err = self.adopt_by_command(self.first)

        self.assertEqual(code, 0, err)
        self.assertEqual(result["pending_adopt"], [self.second])
        self.assertIn(
            f"[adopt] {self.first} is adopted; 1 other file(s) edited directly wait to be adopted: "
            f"{self.second}: `book-forge adopt {self.second} --reason TEXT`",
            err,
        )
        self.assertEqual(self.registry()[self.first]["hash"], self.file_hash("manuscript/chapters/CH-0001.md"))
        self.assertEqual((self.journal()[-1]["artifact"], self.journal()[-1]["new_hash"]), (self.first, result["new_hash"]))
        self.assertEqual(self.last_commit(), f"book-forge: adopt {self.first}")

    def test_the_second_keeps_its_registry_hash_so_it_stays_edited_directly(self):
        self.adopt_by_command(self.first)

        self.assertEqual(self.registry()[self.second]["hash"], self.held)
        self.assertTrue(self.currentness()[self.second]["pending_adopt"])
        self.assertNotIn("pending_adopt", self.currentness()[self.first])
        self.assertIn(self.translation_id("CH-0002"), self.currentness())

    def test_adopting_the_second_then_reconciles_clean(self):
        self.adopt_by_command(self.first)

        code, result, err = self.adopt_by_command(self.second)

        self.assertEqual(code, 0, err)
        self.assertNotIn("pending_adopt", result)
        self.assertNotIn("wait to be adopted", err)
        self.bf.reconcile_artifacts(self.project)
        self.assertFalse(any(row.get("pending_adopt") for row in self.currentness().values()))
        self.assertEqual([row["artifact"] for row in self.journal()[-2:]], [self.first, self.second])

    def test_the_function_returns_the_pending_files_when_asked(self):
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.bf.adopt_artifact(self.project, self.first, reason="by hand", pending_ok=True)
        self.assertEqual(result["pending_adopt"], [self.second])

    def test_another_command_still_refuses_while_a_file_is_edited_directly(self):
        self.adopt_by_command(self.first)

        with self.assertRaisesRegex(self.bf.BookForgeError, f"edited directly: {self.second}; .*book-forge adopt {self.second}"):
            self.bf.reconcile_artifacts(self.project)
        # An engine edit adopts without `pending_ok` and refuses as before.
        self.edit_source("CH-0001", P3_NEW, P3)
        with self.assertRaisesRegex(self.bf.BookForgeError, f"edited directly: {self.second}"):
            self.bf.adopt_artifact(self.project, self.first, reason="sequence check")


class NotCarriedWhilePendingTests(PendingFixture):
    def setUp(self):
        super().setUp()
        self.source, self.translation = self.source_id("CH-0001"), self.translation_id("CH-0001")
        # An engine edit changes one source paragraph and adopts it.
        self.edit_source("CH-0001", P3, P3_NEW)
        self.bf.adopt_artifact(self.project, self.source, reason="continuity repair")
        # Another chapter is fixed by hand and not adopted yet.
        self.edit_source("CH-0002", P2, P2_EDITED)
        # The translation is fixed elsewhere and adopted: paragraph 3 is not carried.
        italian = self.path("translations/it/chapters/CH-0001.md")
        italian.write_text(italian.read_text(encoding="utf-8").replace(I2, I2_FIXED), encoding="utf-8")

    def test_not_carried_is_printed_while_another_file_is_pending(self):
        code, result, err = self.adopt_by_command(self.translation)

        self.assertEqual(code, 0, err)
        self.assertEqual(result["not_carried"], {self.source: {"paragraphs": [3]}})
        self.assertEqual(result["pending_adopt"], [self.source_id("CH-0002")])
        self.assertIn(
            f"[adopt] {self.translation}: {self.source} is not carried: source paragraph 3 changed and the translation's did not; it stays stale.",
            err,
        )
        self.assertIn(self.translation, result["stale"])

    def test_the_not_carried_line_names_the_way_through_and_it_works(self):
        _code, _result, err = self.adopt_by_command(self.translation)

        self.assertIn(
            f"If the translation's paragraph 3 already says it, `book-forge adopt {self.source} --keep-translations --reason TEXT` "
            "moves the pin of every translation of that chapter",
            err,
        )
        code, result, err = self.adopt_by_command(self.source, "--keep-translations")
        self.assertEqual(code, 0, err)
        self.assertIn(self.translation, result["kept"])
        self.assertNotIn(self.translation, result["stale"])
        self.assertNotIn("CH-0001", self.bf._stale_translations(self.project, self.book, "it"))

    def test_the_line_names_the_way_through_when_the_paragraphs_cannot_be_checked(self):
        line = self.bf._not_carried_line(self.translation, self.source, {"unverified": "the source as it stood at the last pin is not on record"})
        self.assertIn("the source as it stood at the last pin is not on record; it stays stale.", line)
        self.assertIn(f"If the translation already says what the source says now, `book-forge adopt {self.source} --keep-translations", line)

    def test_two_paragraphs_are_named_together(self):
        line = self.bf._not_carried_line(self.translation, self.source, {"paragraphs": [3, 5]})
        self.assertIn("source paragraphs 3, 5 changed and the translation's did not", line)
        self.assertIn("If the translation's paragraphs 3, 5 already say it,", line)


if __name__ == "__main__":
    unittest.main()
