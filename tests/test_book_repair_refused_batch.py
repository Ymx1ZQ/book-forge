"""M155: a book repair batch refused after its asks is halved, then kept and carried, instead of ending the run."""
import json
import tempfile
import unittest
from pathlib import Path

from test_design_repair import FINDING, RepairProvider, load_module


def finding(name, ids):
    return {**FINDING, "id": name, "repair_scope": list(ids)}


class RefusedBatchTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def designer(self, provider, slips):
        """Answers every repair, writing "want" twice into the beats of each chapter in `slips`;
        a slip whose value is a number stops after that many answers."""
        original = provider.__call__
        left = dict(slips)

        def call(role, envelope, attempt_dir):
            task = envelope["payload"]["task"]
            result = original(role, envelope, attempt_dir)
            if (task.get("chunk") or {}).get("category") != "repair":
                return result
            value = json.loads(result["text"])
            for row in value["chapters"]:
                if left.get(row["id"], 0) > 0:
                    left[row["id"]] -= 1
                    row["beats"].append("Mara says she wants the log and the warden wants her gone")
            return {**result, "text": json.dumps(value)}
        return call

    def design(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def chapter(self, chapter_id):
        return json.loads((self.project / f"books/{self.book}/chapters/{chapter_id}.json").read_text())

    def asked(self, provider):
        return [capsule["repair"]["rewrite_only"] for capsule in provider.repair_capsules]

    def test_a_refused_chapter_is_split_from_its_batch_and_the_others_are_written(self):
        provider = RepairProvider(self.bf)
        # CH-0002 slips in three answers to the pair, then in one more answer alone.
        self.design(self.designer(provider, {"CH-0002": 4}))
        self.assertEqual(
            self.asked(provider),
            [["CH-0002", "CH-0004"]] * 3 + [["CH-0002"], ["CH-0002"], ["CH-0004"]],
        )
        self.assertIn("the drowned girl", self.chapter("CH-0002")["beats"][0])
        self.assertIn("the drowned girl", self.chapter("CH-0004")["beats"][0])
        kept = sorted(p.name for p in (self.project / ".book-forge/repairs" / self.book / "round-1").glob("raw-repair-CH-0002-CH-0004*.txt"))
        self.assertEqual(kept, ["raw-repair-CH-0002-CH-0004-2.txt", "raw-repair-CH-0002-CH-0004-3.txt", "raw-repair-CH-0002-CH-0004.txt"])

    def test_a_chapter_refused_alone_keeps_its_contract_and_its_finding_goes_to_the_next_round(self):
        provider = RepairProvider(self.bf, audits=[[finding("F-A", ["CH-0002"]), finding("F-B", ["CH-0005"])], [], []])
        # Three answers to the pair, then three to CH-0002 alone, all with the slip.
        result = self.design(self.designer(provider, {"CH-0002": 6}))
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(
            self.asked(provider),
            [["CH-0002", "CH-0005"]] * 3 + [["CH-0002"]] * 3 + [["CH-0005"], ["CH-0002"]],
        )
        # Round two is asked for the finding round one carried, though the audit did not find it again.
        self.assertEqual([str(row["id"]).rsplit("-", 1)[-1] for row in provider.repair_capsules[-1]["repair"]["findings"]], ["A"])
        self.assertIn("the drowned girl", self.chapter("CH-0002")["beats"][0])
        self.assertIn("the drowned girl", self.chapter("CH-0005")["beats"][0])
        telemetry = json.loads((self.project / ".book-forge/repairs" / self.book / "round-1" / "repair-telemetry.json").read_text())
        self.assertTrue(any("in each of 3 answers" in str(row.get("refused")) for row in telemetry["advisors"]))

    def test_a_finding_refused_in_every_round_ends_the_run_with_that_finding(self):
        provider = RepairProvider(self.bf, audits=[[finding("F-A", ["CH-0002"]), finding("F-B", ["CH-0005"])], [finding("F-C", ["CH-0005"])], []])
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.design(self.designer(provider, {"CH-0002": 99}))
        self.assertIn("unrepaired", str(caught.exception))
        self.assertIn("F-A", str(caught.exception))
        self.assertIn("the drowned girl", self.chapter("CH-0005")["beats"][0])
        self.assertNotIn("the drowned girl", self.chapter("CH-0002")["beats"][0])


if __name__ == "__main__":
    unittest.main()
