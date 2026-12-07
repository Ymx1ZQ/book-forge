"""M120: an author's note outranks a line-read note on the same paragraph.

An author's note asked that a childhood memory of a clinic stay whole as its
paragraph's centre. `revise --sequence` then raised an `exposition` note on the
same paragraph, the passage reviser cut the memory and the technical editor passed
it. A line-read passage note (`exposition`, `argument`) on a paragraph an author's
note revised is now set aside, recorded and reported, and never reaches the
passage reviser. The paragraph is found by its text, so the link survives edits
that renumber the chapter or change a few words of it. Span edits of the line read
still apply."""
import contextlib
import io
import json
import unittest

from test_line_read_kinds import noted, passage, verdicts
from test_review import cold_answer
from test_sequence_check import SeqProvider, SequenceFixture, answer, finding

P2 = "Mara climbed the tower at dawn and counted the lamps."
FILLER = " ".join(["memory"] * 640)
MEMORY = (
    "Mara remembered the clinic: the green bench, her mother's coat across her knees, the nurse who folded her "
    "a paper boat. Her father had kept the ferry ledgers, her brother had gone to the war, and she had meant to "
    "learn the bell-founder's trade."
)
MEMORY_AUTHOR = (
    "Mara remembered the clinic whole: the green bench, her mother's coat across her knees, the rain on the "
    "window, the nurse who folded her a paper boat and told her to sail it home. Her father had kept the ferry "
    "ledgers, her brother had gone to the war, and she had meant to learn the bell-founder's trade."
)
# What the passage reviser wrote for the line read's note: the memory is gone.
MEMORY_CUT = "Her father had kept the ferry ledgers, and she had meant to learn the bell-founder's trade."
AUNT = "Her aunt had sailed the delta, buried two husbands, sold her boat to a stranger and moved inland."
AUNT_ONE = "Her aunt had sailed the delta once, and never again."
PROSE = f"# Chapter\n\n{P2}\n\n{FILLER}\n\n{MEMORY}\n"
AUTHOR_NOTE = {
    "note": "Keep the clinic memory whole; it is the centre of this paragraph.",
    "anchor": "Mara remembered the clinic",
}
PACKED = noted("Q-01", "her brother had gone to the war", "exposition")


class AuthorNoteFixture(SequenceFixture):
    """A closed chapter whose fourth paragraph an author's note has revised."""

    def setUp(self):
        super().setUp()
        self.close(SeqProvider({
            "cold-reader": [cold_answer()],
            "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": [self.revision(PROSE)],
        }))
        author = SeqProvider({"reviser": [passage(p4=MEMORY_AUTHOR)], "technical-editor": [verdicts(4)]})
        report = self.bf.revise_passages(self.project, self.book, "CH-0001", [AUTHOR_NOTE], author)
        self.assertEqual(report["changed"], [4])
        self.assertIn(MEMORY_AUTHOR, self.manuscript().read_text())

    def feedback_path(self):
        return self.project / f"books/{self.book}/feedback/CH-0001.json"

    def feedback(self):
        return json.loads(self.feedback_path().read_text())

    def rewrite_author_note(self, change):
        feedback = self.feedback()
        for row in feedback["notes"]:
            if row["origin"] == "author":
                change(row)
        self.feedback_path().write_text(json.dumps(feedback))

    def line_read(self, reads, revisions=(), checks=()):
        """`revise --sequence` with the line read's answers; returns the report and stderr."""
        provider = SeqProvider({"reviser": list(revisions), "technical-editor": list(checks)}, reads)
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            report = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=provider)
        return report, stderr.getvalue(), provider

    def passage_capsules(self, provider):
        return [row["capsule"] for row in provider.envelopes
                if row["role"] == "reviser" and "Revise only the paragraphs the notes point at" in row["prompt"]]


class AuthorNoteOutranksTests(AuthorNoteFixture):
    def test_a_line_read_note_on_the_paragraph_an_author_note_revised_is_set_aside_and_reported(self):
        report, stderr, provider = self.line_read(
            {"1-reader-a": [answer(PACKED)]}, revisions=[passage(p4=MEMORY_CUT)], checks=[verdicts(4)],
        )
        self.assertEqual(self.passage_capsules(provider), [], "the passage reviser is not asked")
        self.assertIn(MEMORY_AUTHOR, self.manuscript().read_text())
        (row,) = report["passages"]["set_aside"]
        self.assertEqual(row["paragraphs"], [4])
        self.assertEqual(row["author_note"]["id"], "N-1")
        self.assertEqual(row["author_note"]["note"], AUTHOR_NOTE["note"])
        self.assertIn("author", row["why"])
        self.assertEqual(report["passages"]["changed"], [])
        self.assertEqual(report["passages"]["calls"], 0)
        line = next(line for line in stderr.splitlines() if "set aside" in line)
        self.assertIn("N-1", line)
        self.assertIn("Keep the clinic memory whole", line)
        # Nothing about the set-aside note reached the feedback file as a sequence note.
        self.assertEqual([row["origin"] for row in self.feedback()["notes"]], ["author"])

    def test_the_author_note_records_the_paragraph_it_wrote(self):
        (note,) = self.feedback()["notes"]
        self.assertEqual(note["changed"], [4])
        self.assertEqual(note["revised"], [MEMORY_AUTHOR])

    def test_the_link_is_the_text_so_a_renumbered_paragraph_keeps_it_and_another_paragraph_is_revised(self):
        text = self.manuscript().read_text().replace(MEMORY_AUTHOR, f"{AUNT}\n\n{MEMORY_AUTHOR}")
        self.manuscript().write_text(text)
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="a paragraph added by hand")
        report, _stderr, provider = self.line_read(
            {"1-reader-a": [answer(PACKED, noted("Q-02", "buried two husbands", "exposition"))]},
            revisions=[passage(p4=AUNT_ONE)], checks=[verdicts(4)],
        )
        (capsule,) = self.passage_capsules(provider)
        self.assertEqual(capsule["allowed"], [4])
        self.assertEqual([row["paragraphs"] for row in capsule["notes"]], [[4]])
        (row,) = report["passages"]["set_aside"]
        self.assertEqual(row["paragraphs"], [5])
        self.assertEqual(report["passages"]["changed"], [4])
        text = self.manuscript().read_text()
        self.assertIn(AUNT_ONE, text)
        self.assertIn(MEMORY_AUTHOR, text)

    def test_a_span_edit_in_the_authors_paragraph_still_applies_and_the_note_stays_set_aside(self):
        idiom = finding("Q-03", "folded her a paper boat", "folded a paper boat for her", kind="idiom")
        report, _stderr, provider = self.line_read({"1-reader-a": [answer(PACKED, idiom)]})
        self.assertEqual(report["applied"], ["1:reader-a-Q-03"])
        self.assertIn("folded a paper boat for her", self.manuscript().read_text())
        self.assertEqual(self.passage_capsules(provider), [])
        self.assertEqual([row["author_note"]["id"] for row in report["passages"]["set_aside"]], ["N-1"])

    def test_an_author_note_recorded_before_the_paragraph_text_was_is_linked_through_its_revision(self):
        self.rewrite_author_note(lambda row: row.pop("revised"))
        report, _stderr, provider = self.line_read({"1-reader-a": [answer(PACKED)]}, revisions=[passage(p4=MEMORY_CUT)])
        self.assertEqual(self.passage_capsules(provider), [])
        self.assertEqual(len(report["passages"]["set_aside"]), 1)

    def test_with_neither_recorded_its_anchor_links_it(self):
        self.rewrite_author_note(lambda row: row.pop("revised"))
        (self.project / f"books/{self.book}/reviews/CH-0001/passages.json").unlink()
        report, _stderr, provider = self.line_read({"1-reader-a": [answer(PACKED)]}, revisions=[passage(p4=MEMORY_CUT)])
        self.assertEqual(self.passage_capsules(provider), [])
        self.assertEqual(len(report["passages"]["set_aside"]), 1)

    def test_a_note_of_another_origin_does_not_hold_the_paragraph(self):
        self.rewrite_author_note(lambda row: row.update(origin="humanize"))
        report, _stderr, provider = self.line_read(
            {"1-reader-a": [answer(PACKED)]}, revisions=[passage(p4=MEMORY_CUT)], checks=[verdicts(4)],
        )
        (capsule,) = self.passage_capsules(provider)
        self.assertEqual(capsule["allowed"], [4])
        self.assertNotIn("set_aside", report["passages"])
        self.assertIn(MEMORY_CUT, self.manuscript().read_text())

    def test_an_author_note_that_changed_nothing_does_not_hold_the_paragraph(self):
        self.rewrite_author_note(lambda row: row.update(status="not applied", changed=[], revised=[]))
        (self.project / f"books/{self.book}/reviews/CH-0001/passages.json").unlink()
        _report, _stderr, provider = self.line_read(
            {"1-reader-a": [answer(PACKED)]}, revisions=[passage(p4=MEMORY_CUT)], checks=[verdicts(4)],
        )
        self.assertEqual(len(self.passage_capsules(provider)), 1)

    def test_the_stored_sequence_record_of_a_promoted_check_carries_the_set_aside_note(self):
        path = self.project / f"books/{self.book}/reviews/CH-0001/sequence.json"
        record = json.loads(path.read_text())
        record["notes"] = [{"id": "reader-a-Q-01", "note": "Several pieces of a character's past arrive at once.", "paragraphs": [4]}]
        path.write_text(json.dumps(record))
        provider = SeqProvider({"reviser": [passage(p4=MEMORY_CUT)], "technical-editor": [verdicts(4)]})
        with contextlib.redirect_stderr(io.StringIO()):
            report = self.bf._revise_sequence_notes(self.project, self.book, "CH-0001", record, provider)
        self.assertEqual(self.passage_capsules(provider), [])
        stored = json.loads(path.read_text())
        self.assertEqual([row["id"] for row in stored["set_aside"]], ["reader-a-Q-01"])
        self.assertEqual(stored["set_aside"][0]["author_note"]["id"], "N-1")
        self.assertEqual(report["set_aside"], stored["set_aside"])
        self.assertIn(MEMORY_AUTHOR, self.manuscript().read_text())


if __name__ == "__main__":
    unittest.main()
