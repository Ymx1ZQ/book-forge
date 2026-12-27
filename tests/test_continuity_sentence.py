import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
PROMPT = Path(__file__).parents[1] / "assets" / "prompts" / "continuity-reviser.md"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_continuity_sentence", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EARLIER = (
    "*She sat at the window with the box on her knees. The letters came from her mother "
    "and, after the funeral, from her aunt. She read the last one twice.*\n\n"
    "Dr. Vance had kept the rest."
)
LATER = (
    "“Who wrote them?” he asked.\n\n"
    "“My mother.”\n\n"
    "She believed every letter had come from her mother."
)


class QuoteSentenceTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_quote_cut_mid_sentence_gets_its_whole_sentence(self):
        self.assertEqual(
            self.bf._quote_sentence(EARLIER, "The letters came from her mother"),
            "The letters came from her mother and, after the funeral, from her aunt.",
        )

    def test_the_first_sentence_of_an_emphasised_paragraph_loses_the_mark(self):
        self.assertEqual(
            self.bf._quote_sentence(EARLIER, "with the box on her knees"),
            "She sat at the window with the box on her knees.",
        )

    def test_a_quote_matched_across_case_and_line_breaks(self):
        self.assertEqual(
            self.bf._quote_sentence(EARLIER, "the letters came\nfrom her MOTHER and"),
            "The letters came from her mother and, after the funeral, from her aunt.",
        )

    def test_a_whole_dialogue_quote_across_paragraphs_gets_nothing(self):
        self.assertIsNone(self.bf._quote_sentence(LATER, "“Who wrote them?” he asked.\n\n“My mother.”"))

    def test_a_dialogue_quote_cut_before_its_closing_mark_gets_the_mark(self):
        self.assertEqual(self.bf._quote_sentence(LATER, "“My mother."), "“My mother.”")

    def test_a_whole_sentence_gets_nothing(self):
        self.assertIsNone(self.bf._quote_sentence(LATER, "She believed every letter had come from her mother."))
        self.assertIsNone(self.bf._quote_sentence(EARLIER, "She read the last one twice."))

    def test_a_quote_the_chapter_does_not_contain_gets_nothing(self):
        self.assertIsNone(self.bf._quote_sentence(EARLIER, "The letters came from her father"))
        self.assertIsNone(self.bf._quote_sentence(EARLIER, "   "))

    def test_a_sentence_stays_inside_its_paragraph(self):
        text = "He walked to the gate and waited\n\nNobody came."
        self.assertEqual(self.bf._quote_sentence(text, "to the gate"), "He walked to the gate and waited")

    def test_a_sentence_longer_than_the_cap_is_not_added(self):
        text = "It began " + "and went on " * 100 + "until the end."
        self.assertIsNone(self.bf._quote_sentence(text, "It began and went on"))


class ReviserCapsuleTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        manuscript = self.root / "books" / "B" / "manuscript" / "chapters"
        manuscript.mkdir(parents=True)
        (manuscript / "CH-0001.md").write_text(EARLIER, encoding="utf-8")
        (manuscript / "CH-0002.md").write_text(LATER, encoding="utf-8")
        self.flag = {
            "id": "CF-B-0001", "state": "open", "chapter": "CH-0002", "earlier_chapter": "CH-0001",
            "reason": "The letters came from her mother, so she cannot believe otherwise.",
            "quotes": [{"chapter": "CH-0001", "quote": "The letters came from her mother"},
                       {"chapter": "CH-0002", "quote": "She believed every letter had come from her mother."}],
            "signature": "s1", "opened_at": 1.0,
        }
        self.bf._write_json(self.bf._flags_path(self.root, "B"), {"schema": 1, "book": "B", "flags": [dict(self.flag)], "checked": {}})
        self.bf._ledger_pass = lambda root, book, runner: {}
        self.asked = []

        def call(root, task_id, role, capsule, runner):
            self.asked.append(capsule)
            return {"edits": []}

        self.bf._ledger_call = call

    def test_the_reviser_gets_the_whole_sentence_and_the_flag_keeps_its_quote(self):
        self.bf._repair_continuity(self.root, "B", None)
        quotes = self.asked[0]["flag"]["quotes"]
        self.assertEqual(quotes[0]["sentence"], "The letters came from her mother and, after the funeral, from her aunt.")
        self.assertEqual(quotes[0]["quote"], "The letters came from her mother")
        self.assertNotIn("sentence", quotes[1])
        stored = json.loads(self.bf._flags_path(self.root, "B").read_text())["flags"][0]
        self.assertEqual(stored["quotes"], self.flag["quotes"])
        self.assertEqual(stored["signature"], "s1")


class PromptTests(unittest.TestCase):
    def test_the_reviser_is_told_to_read_the_sentence_not_the_reason(self):
        text = PROMPT.read_text(encoding="utf-8")
        self.assertIn("`sentence`", text)
        self.assertIn("go by the sentence", text)
        self.assertIn("Do not add a fact, a time, a place or a belief that neither chapter states", text)


if __name__ == "__main__":
    unittest.main()
