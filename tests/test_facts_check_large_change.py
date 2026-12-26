"""M180: a facts check of a change too large to quote reads the whole chapter.

A chapter of about 4,900 words took six hand fixes across most of its text. The
facts check quoted every changed passage as it read and as it reads in one note,
36.6 KB in a single element of the `notes` list, which the wire cannot cut, so the
envelope was refused three runs in a row and the driver stopped."""
import json
import tempfile
import unittest
from pathlib import Path

from test_hand_edit_facts import FactsCheckFixture
from test_passages import P3, P3_NEW
from test_revise_facts_only import FactsProvider

SENTENCE = "She read the letter twice, and each time the harbour outside the window had moved further into the evening."
P3_LONG = " ".join([SENTENCE] * 300)


class WireCheckingProvider(FactsProvider):
    """A FactsProvider that also renders every envelope for the wire, as `run_opencode_role` does."""

    def __call__(self, role, envelope, attempt_dir):
        payload = json.loads(envelope["bytes"])
        payload.pop("agent_prompt_sha256", None)
        with tempfile.TemporaryDirectory() as directory:
            self.parts = len(self.bf_module._wire_attachments(payload, Path(directory)))
        return super().__call__(role, envelope, attempt_dir)


class LargeChangeTests(FactsCheckFixture):
    def provider(self):
        provider = WireCheckingProvider()
        provider.bf_module = self.bf
        return provider

    def test_a_change_whose_note_fits_is_checked_against_the_changed_passages(self):
        self.hand_edit(P3, P3_NEW)
        due = self.due()
        self.assertEqual(due["changes"], [{"before": [P3], "after": [3], "now": [P3_NEW]}])
        self.assertNotIn("too_large", due)

    def test_a_change_too_large_to_quote_is_checked_against_the_whole_chapter(self):
        self.hand_edit(P3, P3_LONG)
        due = self.due()
        self.assertTrue(due["call"])
        self.assertIsNone(due["changes"])
        self.assertTrue(due["too_large"])
        status = self.bf.status_project(self.project, book_id=self.book)
        self.assertEqual(status["facts_due"], [{"book": self.book, "chapter": "CH-0001", "facts": 2, "against": "whole chapter"}])
        provider = self.provider()
        report, printed = self.check(provider)
        self.assertEqual(provider.roles, ["reviser"])
        self.assertIn("read the whole chapter in `paragraphs`", self.note(provider))
        self.assertNotIn(P3_LONG, self.note(provider))
        self.assertGreaterEqual(provider.parts, 1)
        self.assertEqual(report["against"], "whole chapter")
        self.assertIn("against the whole chapter (its changed passages are too long to quote)", printed)
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))
        self.assertIsNone(self.due())

    def test_the_quoted_note_for_that_change_is_what_the_wire_refuses(self):
        note = self.bf._facts_check_note([{"before": [P3], "after": [3], "now": [P3_LONG + " " + P3_LONG]}])
        self.assertFalse(self.bf._facts_note_fits(note))
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf._wire_attachments({"task": {"notes": [{"note": note}]}}, Path(directory))
        self.assertIn("cannot be split", str(caught.exception))

    def test_a_note_that_fits_goes_through_the_wire_however_much_it_escapes(self):
        # A newline and a quote every few characters: each costs two characters on the wire.
        unit = 'x\n"'
        count = 1
        while self.bf._facts_note_fits(unit * (count * 2)):
            count *= 2
        low, high = count, count * 2
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (middle, high) if self.bf._facts_note_fits(unit * middle) else (low, middle)
        rows = [{"id": "N-1", "note": unit * low, "paragraphs": [], "allowed": []}]
        with tempfile.TemporaryDirectory() as directory:
            self.bf._wire_attachments({"task": {"notes": rows}}, Path(directory))
        self.assertFalse(self.bf._facts_note_fits(unit * high))


if __name__ == "__main__":
    unittest.main()
