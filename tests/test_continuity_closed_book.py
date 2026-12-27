"""Once every chapter of a book is closed, a continuity repair is held for a person (M185)."""
import json
import tempfile
import unittest
from pathlib import Path

from test_continuity_hold import FLAG, PROMPT, TEXTS, load_module

# An edit that keeps every number, so the M182 hold has nothing to say about it.
SAFE = {"chapter": "CH-0003", "old": "stopped one short of the hour", "new": "stopped on the hour", "why": "x"}


class ClosedBookFixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.book = self.root / "books" / "B"
        self.manuscript = self.book / "manuscript" / "chapters"
        self.manuscript.mkdir(parents=True)
        (self.book / "chapters").mkdir()
        for name, text in TEXTS.items():
            (self.manuscript / f"{name}.md").write_text(text, encoding="utf-8")
            self.bf._write_json(self.book / "chapters" / f"{name}.json", {"schema": 1, "id": name})
        self.bf._write_json(self.book / "outline.yaml", {"schema": 1, "chapters": [{"id": name} for name in [*TEXTS, "CH-0005"]]})
        self.close(*TEXTS)
        self.bf._write_json(self.bf._flags_path(self.root, "B"), {"schema": 1, "book": "B", "flags": [dict(FLAG)], "checked": {}})
        self.reads = 0

        def read(root, book, runner):
            self.reads += 1
            return {}

        self.bf._ledger_pass = read
        self.adopted = []
        self.bf.adopt_artifact = lambda root, artifact, reason="": self.adopted.append(artifact) or {"stale": []}
        self.asked = []

        def call(root, task_id, role, capsule, runner):
            self.asked.append(capsule)
            return {"edits": [dict(SAFE)]}

        self.bf._ledger_call = call

    def close(self, *chapters):
        self.bf._write_json(self.book / "state.yaml", {"schema": 1, "closed_chapters": list(chapters)})

    def close_the_book(self):
        self.bf._write_json(self.book / "chapters" / "CH-0005.json", {"schema": 1, "id": "CH-0005"})
        (self.manuscript / "CH-0005.md").write_text("The ferry came back at nine.", encoding="utf-8")
        self.close(*TEXTS, "CH-0005")

    def stored_flag(self):
        return json.loads(self.bf._flags_path(self.root, "B").read_text())["flags"][0]


class BookClosedTests(ClosedBookFixture):
    def test_a_planned_chapter_still_open_leaves_the_book_open(self):
        self.assertFalse(self.bf._book_closed(self.root, "B"))

    def test_a_chapter_in_the_outline_without_a_contract_still_counts(self):
        self.close(*TEXTS, "CH-0005")
        self.assertTrue(self.bf._book_closed(self.root, "B"))
        self.close(*list(TEXTS)[:3])
        self.assertFalse(self.bf._book_closed(self.root, "B"))

    def test_every_planned_chapter_closed_closes_the_book(self):
        self.close_the_book()
        self.assertTrue(self.bf._book_closed(self.root, "B"))

    def test_a_book_with_no_plan_is_not_closed(self):
        empty = self.root / "books" / "E"
        empty.mkdir(parents=True)
        self.bf._write_json(empty / "state.yaml", {"schema": 1, "closed_chapters": []})
        self.assertFalse(self.bf._book_closed(self.root, "E"))


class ClosedBookHoldTests(ClosedBookFixture):
    def test_in_a_closed_book_a_safe_answer_is_held_and_nothing_is_written(self):
        self.close_the_book()
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["held"], ["CF-B-0001"])
        self.assertEqual(outcome["repaired"], [])
        self.assertEqual((self.manuscript / "CH-0003.md").read_text(), TEXTS["CH-0003"])
        self.assertEqual(self.adopted, [])
        self.assertEqual(self.reads, 0)
        self.assertFalse((self.root / ".book-forge" / "continuity-repairs.jsonl").exists())
        held = self.stored_flag()["held"]
        self.assertEqual(held["why"], self.bf.CLOSED_BOOK_HOLD)
        self.assertEqual(held["edits"][0]["new"], "stopped on the hour")

    def test_in_a_book_still_being_drafted_the_same_answer_is_applied(self):
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["repaired"], ["CF-B-0001"])
        self.assertEqual(outcome["held"], [])
        self.assertIn("stopped on the hour", (self.manuscript / "CH-0003.md").read_text())
        self.assertEqual(self.adopted, ["SOURCE-B-CH-0003"])

    def test_a_held_flag_is_not_asked_again(self):
        self.close_the_book()
        self.bf._repair_continuity(self.root, "B", None)
        self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(len(self.asked), 1)

    def test_the_translate_gate_says_why_the_repair_was_held(self):
        self.close_the_book()
        self.bf._repair_continuity(self.root, "B", None)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf._refuse_flagged_chapter(self.root, "B", "CH-0004", accept_flags=False)
        self.assertIn(f"its repair was held because {self.bf.CLOSED_BOOK_HOLD}", str(caught.exception))


class PromptTests(unittest.TestCase):
    def test_the_reviser_is_told_to_keep_the_lines_after_the_edit_true(self):
        text = PROMPT.read_text(encoding="utf-8")
        self.assertIn("Read the lines after the passage you change", text)
        self.assertIn("must still answer the new ones", text)
        self.assertIn("must not say aloud what the chapter keeps unsaid", text)


if __name__ == "__main__":
    unittest.main()
