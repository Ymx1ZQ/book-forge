"""M179: a recorded correction keeps the fix the author asked for.

A findings file said a scene "is not in the book" and asked, in its fix, to add it
to a chapter. The first repair round added it. The correction was recorded with
its issue alone, the audit read "is not in the book" as an exclusion, and the
second round removed the scene; the run ended clean."""

import contextlib
import io
import json
import unittest
from pathlib import Path

from test_book_brief_audit import RecordingProvider, chapter
from test_book_review_findings import DesignedBook
from test_speech_and_corrections import ChapterFixture


ISSUE = "The evenings at the harbour bar, when the wind is too strong, are not in the book."
FIX = "Open CH-0002 with Mara and her brother at the harbour bar, sitting inside behind the glass."


class RecordTests(DesignedBook):
    def finding(self, fix=FIX, issue=ISSUE, rows=("CH-0002",)):
        row = {"id": "R-001", "issue": issue, "repair_scope": list(rows), "severity": "blocking"}
        if fix is not None:
            row["fix"] = fix
        return row

    def stored(self):
        path = self.project / f"books/{self.book}/author-corrections.json"
        return json.loads(path.read_text())["corrections"]

    def test_a_findings_fix_is_recorded_with_it(self):
        self.assertEqual(self.bf._record_author_corrections(self.project, self.book, [self.finding()], "notes.json"), 1)
        self.assertEqual(
            [(row["id"], row["issue"], row["rows"], row["fix"]) for row in self.stored()],
            [("AC-001", ISSUE, ["CH-0002"], FIX)],
        )

    def test_a_finding_without_a_fix_records_no_fix(self):
        self.bf._record_author_corrections(self.project, self.book, [self.finding(fix=None)], "notes.json")
        self.assertNotIn("fix", self.stored()[0])

    def test_the_same_issue_with_a_new_fix_updates_the_row_and_adds_none(self):
        record = self.bf._record_author_corrections
        self.assertEqual(record(self.project, self.book, [self.finding()], "notes.json"), 1)
        self.assertEqual(record(self.project, self.book, [self.finding()], "notes.json"), 0)
        later = "Open CH-0002 at the harbour bar on the promenade; they walk home past the shut lido."
        self.assertEqual(record(self.project, self.book, [self.finding(fix=later)], "later.json"), 1)
        self.assertEqual(record(self.project, self.book, [self.finding(fix=None)], "later.json"), 0)
        self.assertEqual([(row["id"], row["fix"], row["source"]) for row in self.stored()], [("AC-001", later, "notes.json")])

    def write_source(self, rows, name="research/reviews/notes.json"):
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"findings": rows}))
        return name

    def write_corrections(self, source, rows=("CH-0002",)):
        path = self.project / f"books/{self.book}/author-corrections.json"
        path.write_text(json.dumps({"schema": 1, "corrections": [
            {"id": "AC-001", "issue": ISSUE, "rows": list(rows), "source": source},
        ]}))
        return path

    def test_a_row_recorded_without_its_fix_reads_it_from_its_source(self):
        source = self.write_source([{"rows": "CH-0002", "issue": ISSUE, "fix": FIX}])
        path = self.write_corrections(source)
        before = path.read_text()
        self.assertEqual([row.get("fix") for row in self.bf._author_corrections(self.project, self.book)], [FIX])
        self.assertEqual([row.get("fix") for row in self.bf._author_corrections(self.project, self.book, ["CH-0002"])], [FIX])
        self.assertEqual(path.read_text(), before, "reading writes nothing")
        self.assertEqual(self.bf._record_author_corrections(self.project, self.book, [], "other.json"), 0)
        self.assertEqual([row.get("fix") for row in self.stored()], [FIX], "the next recording writes the fix")

    def test_a_row_keeps_no_fix_when_its_source_has_none_or_is_gone(self):
        for rows in (
            [{"rows": ["CH-0002"], "issue": ISSUE}],
            [{"rows": ["CH-0003"], "issue": ISSUE, "fix": FIX}],
            [{"rows": ["CH-0002"], "issue": "Another issue.", "fix": FIX}],
        ):
            with self.subTest(rows=rows):
                self.write_corrections(self.write_source(rows))
                self.assertNotIn("fix", self.bf._author_corrections(self.project, self.book)[0])
        self.write_corrections("research/reviews/missing.json")
        self.assertNotIn("fix", self.bf._author_corrections(self.project, self.book)[0])
        self.write_corrections("../outside.json")
        self.assertNotIn("fix", self.bf._author_corrections(self.project, self.book)[0])

    def test_a_source_changed_on_disk_is_read_again(self):
        source = self.write_source([{"rows": ["CH-0002"], "issue": ISSUE}])
        self.write_corrections(source)
        self.assertNotIn("fix", self.bf._author_corrections(self.project, self.book)[0])
        self.write_source([{"rows": ["CH-0002"], "issue": ISSUE, "fix": FIX + " Then home."}])
        self.assertEqual(self.bf._author_corrections(self.project, self.book)[0]["fix"], FIX + " Then home.")

    def test_the_repair_and_the_audit_read_the_fix_with_the_rule(self):
        undo = {
            "id": "F-0009", "severity": "blocking", "repair_scope": ["CH-0002"],
            "issue": "CH-0002 stages the evenings at the harbour bar that AC-001 excludes from the book.",
            "evidence": [{"location": f"{self.book}#proposal/chapters/CH-0002"}],
        }
        provider = RecordingProvider(self.bf, audits=[[undo], []])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.bf.execute_book_design(
                self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True,
                findings=self.review([{"id": "N-1", "rows": ["CH-0002"], "issue": ISSUE, "fix": FIX}]),
            )
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual([row["fix"] for row in self.stored()], [FIX])
        second = provider.repair_capsules[-1]["repair"]
        self.assertEqual([(row["issue"], row["fix"]) for row in second["author_corrections"]], [(ISSUE, FIX)])
        self.assertIn(self.bf.CORRECTION_FIX_READS, second["corrections_stand"])
        read = [scope for scope in provider.audit_scopes if scope.get("author_corrections")]
        self.assertTrue(read, "the re-audit reads the correction")
        self.assertTrue(all(row.get("fix") == FIX for scope in read for row in scope["author_corrections"]))
        self.assertTrue(all(self.bf.CORRECTION_FIX_READS in scope["brief_check"] for scope in read))


class ChapterCorrectionsTests(ChapterFixture):
    def test_a_chapters_corrections_carry_the_fix_when_there_is_one(self):
        self.corrections.write_text(json.dumps({"schema": 1, "corrections": [
            {"id": "AC-001", "issue": ISSUE, "rows": ["CH-0001"], "source": "notes.json", "fix": FIX},
            {"id": "AC-002", "issue": "Ada never drives.", "rows": ["CH-0001"], "source": "notes.json"},
        ]}))
        found = self.bf._chapter_corrections(self.project, self.book, "CH-0001", self.bf.WRITER_CORRECTIONS_STAND)
        self.assertEqual(found["author_corrections"], [
            {"id": "AC-001", "issue": ISSUE, "fix": FIX}, {"id": "AC-002", "issue": "Ada never drives."},
        ])


class NeighbourhoodTests(unittest.TestCase):
    def test_a_chapter_the_fix_cites_comes_with_its_beats(self):
        from test_design_repair import load_module

        bf = load_module()
        proposal = {"chapters": [chapter(order) for order in range(1, 31)]}
        finding = {"issue": "The bar is not in the book.", "fix": "As in CH-0020, they sit inside.", "repair_scope": ["CH-0030"]}
        rows = {row["id"]: row for row in bf._repair_neighbourhood(proposal, ["CH-0030"], [finding])}
        self.assertIn("CH-0020", rows)


class InstructionTests(unittest.TestCase):
    def test_every_reader_is_told_the_fix_binds(self):
        from test_design_repair import load_module

        bf = load_module()
        for name in ("BOOK_BRIEF_CHECK", "AUTHOR_CORRECTIONS_STAND", "WRITER_CORRECTIONS_STAND", "CORRECTIONS_CHECK"):
            self.assertIn(bf.CORRECTION_FIX_READS, getattr(bf, name), name)
        prompts = Path(__file__).parents[1] / "assets" / "prompts"
        for name in ("writer.md", "technical-editor.md", "reviser.md", "designer.md"):
            self.assertIn("`fix`", (prompts / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
