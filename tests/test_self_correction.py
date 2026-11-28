"""M106: a draft whose narration carries the model's own self-correction ("sixteen
floors below—Wait, no, fourteen") goes back to the writer, told which sentence.
A character may still correct themself in a line of dialogue."""
import json
import unittest

from test_draft import MODEL, FakeProvider, load_module
from test_sequence_check import CASE, DOOR, SequenceFixture, answer, chapter, finding

FILLER = " ".join(["memory"] * 90)


def draft(text):
    return json.dumps({
        "prose_markdown": f"# The Signal\n\n{text} {FILLER}",
        "beat_map": [{"beat": "Find the signal", "evidence": "The signal is found."}],
        "consequences": [],
    })


CONTRACT = {"beats": ["Find the signal"], "target_words": 100}


class RefusalTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def refused(self, text):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.validate_writer_output(CONTRACT, draft(text))
        return str(caught.exception)

    def passes(self, text):
        self.bf.validate_writer_output(CONTRACT, draft(text))

    def test_each_marker_in_narration_is_refused_with_its_sentence(self):
        for sentence in (
            "The street lay sixteen floors below—Wait, no, fourteen.",
            "The ferry left at nine. Wait, no, it left at ten.",
            "It was the morning of the fourth—no, that was later, in spring.",
            "She counted the floors on the panel, and Wait: the lift had skipped one.",
            "The street lay sixteen floors below -- Wait, fourteen.",
        ):
            with self.subTest(sentence=sentence):
                message = self.refused(f"Mara climbed the stairs. {sentence} She kept going.")
                self.assertIn("corrects itself", message)
                quoted = sentence.split(". ")[-1] if sentence.startswith("The ferry") else sentence
                self.assertIn(f'"{quoted}"', message)
                self.assertNotIn("Mara climbed the stairs", message)

    def test_every_such_sentence_is_quoted(self):
        message = self.refused("The lift was sixteen floors up—Wait, no, fourteen. It was the fourth—no, that was later.")
        self.assertIn('"The lift was sixteen floors up—Wait, no, fourteen."', message)
        self.assertIn('"It was the fourth—no, that was later."', message)

    def test_the_same_words_in_dialogue_pass(self):
        for text in (
            "“Sixteen floors—Wait, no, fourteen,” Mara said.",
            '"Wait, no. It was the fourth—no, that was later," he said.',
            "He frowned. “The fourth. Wait: the fifth.” She shrugged.",
            "“It was the fourth—no, that was later,” she said, “in spring.”",
        ):
            with self.subTest(text=text):
                self.passes(text)

    def test_wait_opening_a_sentence_of_narration_passes(self):
        self.passes("Mara read the date twice. Wait: the stamp was from the year before.")

    def test_a_line_of_dialogue_left_open_at_the_paragraph_end_is_still_dialogue(self):
        self.passes("“The lift was sixteen floors up—Wait, no, fourteen.\n\n“Then we walk,” he said.")


class RepairTests(unittest.TestCase):
    """The repair call is told which sentence corrects itself."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        chapter_dir = self.project / f"books/{self.book}/chapters"
        chapter_dir.mkdir()
        contract = {
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1,
            "pov": "CHR-0001", "beats": ["Find the signal"], "plants": [], "reveals": [],
            "target_words": 100, "imports": ["UNI-0001#kernel"], "pivotal": None,
        }
        (chapter_dir / "CH-0001.json").write_text(json.dumps(contract))

    def test_the_repair_quotes_the_sentence(self):
        envelopes = []

        class Recording(FakeProvider):
            def __call__(inner, role, envelope, attempt_dir):
                envelopes.append(envelope["payload"]["task"])
                return super().__call__(role, envelope, attempt_dir)

        provider = Recording([draft("The street lay sixteen floors below—Wait, no, fourteen."), draft("The street lay fourteen floors below.")])
        result = self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["calls"], 2)
        self.assertNotIn("repair", envelopes[0])
        self.assertIn('"The street lay sixteen floors below—Wait, no, fourteen."', envelopes[1]["repair"]["validation_error"])
        self.assertEqual(result["receipt"]["model"], MODEL)


class SequenceGateTests(SequenceFixture):
    """A closed chapter written before the refusal may hold two; an edit that removes
    one only changes the refusal's wording, and is applied."""

    def test_an_edit_that_removes_one_of_two_self_corrections_is_applied(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        first = "The lift was sixteen floors up—Wait, no, fourteen."
        second = "It was the fourth—no, that was later."
        self.manuscript().write_text(chapter(first, second, CASE, DOOR))
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=self.provider(
            {"1-reader-a": [answer(finding("Q-01", first, "The lift was fourteen floors up.", kind="contradiction"))]}, []))
        text = self.manuscript().read_text()
        self.assertIn("The lift was fourteen floors up.", text)
        self.assertIn(second, text)
        self.assertEqual(result["applied"], ["1:reader-a-Q-01"])

    def test_an_edit_that_writes_a_self_correction_is_reverted(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        before = self.manuscript().read_bytes()
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=self.provider(
            {"1-reader-a": [answer(finding("Q-01", CASE, "Mara took the bass case—Wait, no, the drum case.", kind="staging"))]}, []))
        self.assertEqual(self.manuscript().read_bytes(), before)
        self.assertEqual(result["applied"], [])


if __name__ == "__main__":
    unittest.main()
