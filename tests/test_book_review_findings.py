"""M138: `design book --findings`, and a withheld word written before its reveal blocks."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_design_repair import FINDING, RepairProvider, load_module


def chapter(order, **fields):
    return {"id": f"CH-{order:04d}", "order": order, **fields}


WITHHELD = {"id": "WH-0001", "fact": "They met as children.", "seen_as": "Strangers.", "revealed_in": "CH-0004",
            "never_write": ["nursery", "1988"]}


class LeakCheckTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def leaks(self, chapters):
        return self.bf._withheld_leaks({"chapters": chapters, "withheld": [WITHHELD]})

    def test_a_word_before_the_reveal_is_a_leak_and_at_the_reveal_is_not(self):
        leaks = self.leaks([
            chapter(1, plants=["The Nursery class is the count the end completes"]),
            chapter(4, beats=["She remembers the nursery"]),
        ])
        self.assertEqual([(row["chapter"], row["words"]) for row in leaks], [("CH-0001", {"nursery": ["plants"]})])
        self.assertEqual(leaks[0]["severity"], "blocking")

    def test_a_word_inside_another_word_is_not_a_leak(self):
        self.assertEqual(self.leaks([chapter(1, beats=["The nurseryman waters", "in 19880 units"])]), [])

    def test_every_field_the_writer_reads_is_checked(self):
        leaks = self.leaks([chapter(2, title="1988", turn={"kind": "reveal", "text": "the nursery"}, imports=["nursery"]), chapter(4)])
        self.assertEqual(leaks[0]["words"], {"1988": ["title"], "nursery": ["turn"]})

    def test_the_finding_names_the_chapter_for_the_repair(self):
        rows = self.bf._withheld_leak_findings({"chapters": [chapter(1, plants=["nursery"]), chapter(4)], "withheld": [WITHHELD]})
        self.assertEqual(rows[0]["repair_scope"], ["CH-0001"])
        self.assertEqual(rows[0]["severity"], "blocking")
        self.assertIn("nursery", rows[0]["issue"])


class DesignedBook(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )
        self.bf.execute_book_design(self.project, self.book, provider=RepairProvider(self.bf, audits=[[]]), no_chorus=True, no_post_chorus=True)
        self.design = self.project / f"books/{self.book}/design.md"

    def withhold(self, word):
        """Give the design a withheld row revealed in CH-0005 that forbids `word`."""
        row = {**WITHHELD, "revealed_in": "CH-0005", "never_write": [word]}
        text = re.sub(r"## Withheld\s*\n+\[.*\]\s*\n+", "", self.design.read_text())
        # The engine writes Withheld before Arc: the Arc reader is greedy.
        self.design.write_text(text.replace("## Arc", f"## Withheld\n\n{json.dumps([row])}\n\n## Arc", 1))

    def review(self, rows):
        path = Path(self.temp.name) / "review.json"
        path.write_text(json.dumps({"findings": rows}))
        return path


class LeakBlocksTests(DesignedBook):
    def test_a_clean_verdict_does_not_stand_over_a_leak(self):
        verdict = json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())
        self.assertTrue(self.bf._clean_verdict_stands(self.project, self.book, verdict))
        self.withhold("warden")
        self.assertFalse(self.bf._clean_verdict_stands(self.project, self.book, verdict))

    def test_the_audit_blocks_on_a_leak_and_the_repair_clears_it(self):
        self.withhold("warden")
        provider = RepairProvider(self.bf, audits=[[], []])
        original = provider._chapter
        provider._chapter = lambda index, grave="a man": {
            **original(index, grave), "obstacle": "The keeper will not open it.",
            "beats": [f"Mara visits the grave of {grave} and the keeper will not open the log"],
        }
        result = self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        asked = sorted(value for capsule in provider.repair_capsules for value in capsule["repair"]["rewrite_only"])
        self.assertEqual(asked, ["CH-0001", "CH-0002", "CH-0003", "CH-0004"])
        self.assertEqual(self.bf._design_leaks(self.project, self.book), [])

    def test_a_rewrite_that_still_leaks_is_asked_again_with_the_leak_quoted(self):
        self.withhold("drowned")
        provider = RepairProvider(self.bf)
        result = None
        with self.assertRaises(self.bf.BookForgeError) as caught:
            result = self.bf.execute_book_design(
                self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True,
                findings=self.review([{"id": "N-1", "rows": ["CH-0002"], "issue": "The grave is wrong."}]),
            )
        self.assertIsNone(result)
        self.assertIn("failed the contract checks in each of 3 answers", str(caught.exception))
        corrections = [capsule["repair"].get("correction") for capsule in provider.repair_capsules]
        self.assertTrue(any("drowned" in line for line in corrections[1]["problem"]))


class BookReviewTests(DesignedBook):
    def test_an_unknown_chapter_refuses_the_file(self):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.execute_book_design(self.project, self.book, provider=RepairProvider(self.bf),
                                        findings=self.review([{"rows": ["CH-0099"], "issue": "x"}]))
        self.assertIn("CH-0099", str(caught.exception))

    def test_a_finding_on_universe_rows_alone_is_sent_to_the_universe_repair(self):
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.execute_book_design(self.project, self.book, provider=RepairProvider(self.bf),
                                        findings=self.review([{"rows": ["PLC-0001"], "issue": "x"}]))
        self.assertIn("design universe --findings", str(caught.exception))

    def test_the_notes_are_repaired_in_the_first_round_with_the_leaks_then_audited(self):
        self.withhold("warden")
        provider = RepairProvider(self.bf, audits=[[]])
        original = provider._chapter
        provider._chapter = lambda index, grave="a man": {
            **original(index, grave), "obstacle": "The keeper will not open it.",
            "beats": [f"Mara visits the grave of {grave} and the keeper will not open the log"],
        }
        result = self.bf.execute_book_design(
            self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True,
            findings=self.review([{"id": "N-7", "rows": ["CH-0006", "PLC-0001#summary"], "note": "There is no wall by the step."}]),
        )
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(result["review_findings"], 1)
        first = sorted(value for capsule in provider.repair_capsules for value in capsule["repair"]["rewrite_only"])
        self.assertEqual(first, ["CH-0001", "CH-0002", "CH-0003", "CH-0004", "CH-0006"])
        sent = [row for capsule in provider.repair_capsules for row in capsule["repair"]["findings"]]
        note = next(row for row in sent if row.get("review_id") == "N-7")
        self.assertEqual(note["repair_scope"], ["CH-0006", "PLC-0001"])
        self.assertIn("no wall", note["issue"])

    def test_findings_need_a_designed_book(self):
        other = self.bf.add_book(self.project, "B")["id"]
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.execute_book_design(self.project, other, provider=RepairProvider(self.bf),
                                        findings=self.review([{"rows": ["CH-0001"], "issue": "x"}]))
        self.assertIn("needs a designed book", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
