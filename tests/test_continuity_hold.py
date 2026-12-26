import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
PROMPT = Path(__file__).parents[1] / "assets" / "prompts" / "continuity-reviser.md"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_continuity_hold", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The bell rings forty strokes in four chapters. The flag sets the third against the
# fourth, and a reviser that lowers the third to thirty-nine contradicts the first two.
TEXTS = {
    "CH-0001": "The bell in the tower rang forty strokes, and she counted every one.",
    "CH-0002": "Forty strokes, her grandmother said. The bell always rang forty.",
    "CH-0003": "The bell rang forty strokes and stopped one short of the hour.",
    "CH-0004": "“How many strokes?” he asked.\n\n“Forty.”\n\nThe ferry left at six.",
}
FACTS = {
    "CH-0001": [{"category": "knowledge", "subject": "the bell", "fact": "The bell rang forty strokes.",
                 "quote": "The bell in the tower rang forty strokes"}],
    "CH-0002": [{"category": "knowledge", "subject": "the bell", "fact": "The grandmother says the bell always rang forty.",
                 "quote": "The bell always rang forty."}],
}
FLAG = {
    "id": "CF-B-0001", "state": "open", "chapter": "CH-0004", "earlier_chapter": "CH-0003", "category": "knowledge",
    "reason": "If the bell stops one short of the hour at forty, he cannot say it rings forty.",
    "quotes": [{"chapter": "CH-0003", "quote": "The bell rang forty strokes and stopped one short of the hour."},
               {"chapter": "CH-0004", "quote": "“How many strokes?” he asked.\n\n“Forty.”"}],
    "signature": "s1", "opened_at": 1.0,
}
LOWERED = {"chapter": "CH-0003", "old": "The bell rang forty strokes", "new": "The bell rang thirty-nine strokes", "why": "x"}


class NumberValuesTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_digits_and_words_read_as_the_same_value(self):
        values = self.bf._number_values
        self.assertEqual(values("a hundred and forty"), {140})
        self.assertEqual(values("one hundred and forty, at 140"), {140})
        self.assertEqual(values("the hundred-and-fortieth stroke"), {140})
        self.assertEqual(values("twenty-four hours"), {24})
        self.assertEqual(values("in 2019, 1,200 people came"), {2019, 1200})
        self.assertEqual(values("three thousand and twelve"), {3012})

    def test_one_and_first_alone_are_words(self):
        self.assertEqual(self.bf._number_values("no one came the first time"), set())
        self.assertEqual(self.bf._number_values("one short of forty"), {40})
        self.assertEqual(self.bf._number_values("one hundred"), {100})

    def test_two_numbers_in_a_row_stay_two(self):
        self.assertEqual(self.bf._number_values("seven eight times"), {7, 8})
        self.assertEqual(self.bf._number_values("seven years and six months"), {7, 6})

    def test_context_words_meet_across_a_plural(self):
        self.assertIn("bell", self.bf._context_stems("the bells"))
        self.assertEqual(self.bf._context_stems("the bell"), self.bf._context_stems("bells"))
        self.assertEqual(self.bf._context_stems("forty and a hundred"), set())


class HoldTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manuscript = self.root / "books" / "B" / "manuscript" / "chapters"
        self.manuscript.mkdir(parents=True)
        for name, text in TEXTS.items():
            (self.manuscript / f"{name}.md").write_text(text, encoding="utf-8")
        facts_dir = self.bf._ledger_dir(self.root, "B") / "facts"
        facts_dir.mkdir(parents=True)
        for name, rows in FACTS.items():
            source_hash = self.bf._sha256_bytes((self.manuscript / f"{name}.md").read_bytes())
            self.bf._write_json(facts_dir / f"{name}.json", {"schema": 1, "chapter": name, "source_hash": source_hash, "facts": rows})
        self.bf._write_json(self.bf._flags_path(self.root, "B"), {"schema": 1, "book": "B", "flags": [dict(FLAG)], "checked": {}})
        self.reads = 0

        def read(root, book, runner):
            self.reads += 1
            return {}

        self.bf._ledger_pass = read
        self.adopted = []
        self.bf.adopt_artifact = lambda root, artifact, reason="": self.adopted.append(artifact) or {"stale": []}
        self.asked = []

    def answer(self, *edits):
        def call(root, task_id, role, capsule, runner):
            self.asked.append(capsule)
            return {"edits": [dict(edit) for edit in edits]}
        self.bf._ledger_call = call

    def stored_flag(self):
        return json.loads(self.bf._flags_path(self.root, "B").read_text())["flags"][0]

    def test_an_edit_that_takes_out_a_number_two_other_chapters_state_is_held(self):
        self.answer(LOWERED)
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual((self.manuscript / "CH-0003.md").read_text(), TEXTS["CH-0003"])
        self.assertEqual(self.adopted, [])
        self.assertFalse((self.root / ".book-forge/continuity-repairs.jsonl").exists())
        self.assertEqual((outcome["repaired"], outcome["held"], outcome["open_flags"]), ([], ["CF-B-0001"], 1))
        held = self.stored_flag()["held"]
        self.assertEqual((held["number"], held["chapters"]), ("40", ["CH-0001", "CH-0002"]))
        self.assertEqual(held["edits"][0]["new"], "The bell rang thirty-nine strokes")
        self.assertEqual(held["why"], "the edit to CH-0003 takes out 40, which CH-0001, CH-0002 also state")
        self.assertEqual(self.stored_flag()["state"], "open")
        self.assertEqual(self.reads, 0)

    def test_a_held_flag_is_not_asked_again(self):
        self.answer(LOWERED)
        self.bf._repair_continuity(self.root, "B", None)
        self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(len(self.asked), 1)

    def test_an_edit_of_the_number_alone_is_held_through_the_flags_quote(self):
        self.answer({"chapter": "CH-0004", "old": "“Forty.”", "new": "“Forty-one.”", "why": "x"})
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["held"], ["CF-B-0001"])
        self.assertEqual((self.manuscript / "CH-0004.md").read_text(), TEXTS["CH-0004"])

    def test_an_edit_whose_number_no_other_chapter_states_is_applied(self):
        self.answer({"chapter": "CH-0004", "old": "The ferry left at six.", "new": "The ferry left at seven.", "why": "x"})
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["repaired"], ["CF-B-0001"])
        self.assertEqual(outcome["held"], [])
        self.assertIn("The ferry left at seven.", (self.manuscript / "CH-0004.md").read_text())
        self.assertEqual(self.adopted, ["SOURCE-B-CH-0004"])

    def test_an_edit_that_keeps_every_number_is_applied(self):
        self.answer({"chapter": "CH-0003", "old": "stopped one short of the hour", "new": "stopped on the hour", "why": "x"})
        self.assertEqual(self.bf._repair_continuity(self.root, "B", None)["held"], [])
        self.assertIn("stopped on the hour", (self.manuscript / "CH-0003.md").read_text())

    def test_a_fact_whose_chapter_changed_since_it_was_read_is_no_witness(self):
        for name in ("CH-0001", "CH-0002"):
            (self.manuscript / f"{name}.md").write_text("The bell was silent that year.", encoding="utf-8")
        self.answer(LOWERED)
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["held"], [])
        self.assertIn("thirty-nine", (self.manuscript / "CH-0003.md").read_text())

    def test_the_reviser_is_shown_what_other_chapters_state(self):
        self.answer(LOWERED)
        self.bf._repair_continuity(self.root, "B", None)
        elsewhere = self.asked[0]["elsewhere"]
        self.assertEqual(sorted(row["chapter"] for row in elsewhere), ["CH-0001", "CH-0002"])
        self.assertEqual(set(elsewhere[0]), {"chapter", "subject", "fact", "quote"})
        self.assertNotIn("CH-0003", {row["chapter"] for row in elsewhere})

    def test_no_elsewhere_when_no_other_chapter_shares_a_number(self):
        facts_dir = self.bf._ledger_dir(self.root, "B") / "facts"
        for path in facts_dir.glob("*.json"):
            path.unlink()
        self.answer({"chapter": "CH-0003", "old": "stopped one short of the hour", "new": "stopped on the hour", "why": "x"})
        self.bf._repair_continuity(self.root, "B", None)
        self.assertNotIn("elsewhere", self.asked[0])

    def test_the_translate_gate_says_why_the_repair_was_held(self):
        self.answer(LOWERED)
        self.bf._repair_continuity(self.root, "B", None)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf._refuse_flagged_chapter(self.root, "B", "CH-0004", accept_flags=False)
        self.assertIn("its repair was held because the edit to CH-0003 takes out 40", str(caught.exception))


class PromptTests(unittest.TestCase):
    def test_the_reviser_is_told_to_agree_with_elsewhere(self):
        text = PROMPT.read_text(encoding="utf-8")
        self.assertIn("`elsewhere`", text)
        self.assertIn("never the side that agrees", text)


if __name__ == "__main__":
    unittest.main()
