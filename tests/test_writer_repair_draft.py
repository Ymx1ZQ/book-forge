"""M168: a draft the writer checks refuse goes back to the writer with the repair.

The repair carried the error alone, so the second call wrote a new chapter from
nothing and missed its length the same way the first had. When the refused output
parsed, its prose now goes back as `previous_draft`, and a length miss says by how
much against the target.
"""

import json
import tempfile
import unittest
from pathlib import Path

from test_draft import FakeProvider, load_module
from test_pivotal_marked import ShortOnceProvider
import test_pivotal

FILLER = " ".join(["memory"] * 90)


def draft(text):
    return json.dumps({
        "prose_markdown": f"# The Signal\n\n{text}",
        "beat_map": [{"beat": "Find the signal", "evidence": "The signal is found."}],
        "consequences": [],
    })


class Recording(FakeProvider):
    def __init__(self, outputs, tasks):
        super().__init__(outputs)
        self.tasks = tasks

    def __call__(self, role, envelope, attempt_dir):
        self.tasks.append(envelope["payload"]["task"])
        return super().__call__(role, envelope, attempt_dir)


class RepairBuilderTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.contract = {"beats": ["Find the signal"], "target_words": 100}

    def test_a_short_draft_goes_back_with_the_words_it_still_needs(self):
        text = draft(" ".join(["glass"] * 40))
        repair = self.bf._writer_repair(self.contract, text, "Writer output word count 42 is outside 70..140", 2)
        self.assertEqual(repair["attempt"], 2)
        self.assertIn("word count", repair["validation_error"])
        self.assertTrue(repair["previous_draft"].startswith("# The Signal"))
        self.assertEqual(repair["length"], {"draft_words": 42, "target_words": 100, "window": [70, 140], "add_words": 58})

    def test_a_long_draft_is_told_what_to_cut(self):
        text = draft(" ".join(["glass"] * 160))
        repair = self.bf._writer_repair(self.contract, text, "too long", 2)
        self.assertEqual(repair["length"]["cut_words"], 62)
        self.assertNotIn("add_words", repair["length"])

    def test_a_draft_inside_its_window_carries_no_length(self):
        repair = self.bf._writer_repair(self.contract, draft("TODO " + FILLER), "Writer output contains a placeholder", 2)
        self.assertIn("previous_draft", repair)
        self.assertNotIn("length", repair)

    def test_output_that_did_not_parse_sends_no_draft(self):
        for text in (None, "", "Here is the chapter you asked for.", json.dumps({"beat_map": []})):
            with self.subTest(text=text):
                repair = self.bf._writer_repair(self.contract, text, "Model output contains no JSON object", 2)
                self.assertEqual(sorted(repair), ["attempt", "validation_error"])


class DraftLoopTests(unittest.TestCase):
    def setUp(self):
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

    def test_the_second_call_carries_the_refused_draft_and_its_count(self):
        tasks = []
        short = " ".join(["glass"] * 40)
        provider = Recording([draft(short), draft(FILLER)], tasks)
        result = self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["calls"], 2)
        self.assertNotIn("repair", tasks[0])
        repair = tasks[1]["repair"]
        self.assertEqual(repair["previous_draft"], f"# The Signal\n\n{short}")
        self.assertEqual(repair["length"]["add_words"], 58)

    def test_a_first_call_that_did_not_parse_sends_no_draft(self):
        tasks = []
        provider = Recording(["I could not write this chapter.", draft(FILLER)], tasks)
        self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertNotIn("previous_draft", tasks[1]["repair"])


class PivotLoopTests(unittest.TestCase):
    # PivotalTests' fixture without its tests, which test_pivotal already runs.
    setUp = test_pivotal.PivotalTests.setUp

    def test_the_variant_asked_again_carries_its_own_refused_draft(self):
        provider = ShortOnceProvider(short="A", times=1)
        self.bf.produce_pivotal_chapter(self.project, self.book, "CH-0001", provider=provider)
        label, task = provider.variant_tasks[-1]
        self.assertEqual(label, "A")
        self.assertEqual(task["repair"]["previous_draft"], "# Finale\n\n" + " ".join(["glass"] * 40))
        self.assertIn("add_words", task["repair"]["length"])


class PromptTests(unittest.TestCase):
    def test_the_writer_prompt_names_the_keys_the_engine_sends(self):
        text = (Path(__file__).parents[1] / "assets" / "prompts" / "writer.md").read_text(encoding="utf-8")
        for phrase in ("`validation_error`", "`previous_draft`", "`add_words`", "`cut_words`", "never as a new beat"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)
        self.assertNotIn("`reason` names what the previous attempt", text)


if __name__ == "__main__":
    unittest.main()
