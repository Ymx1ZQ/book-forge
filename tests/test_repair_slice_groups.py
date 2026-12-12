"""M141: a book repair keeps the chapters one finding ties together in one slice."""
import json
import tempfile
import unittest
from pathlib import Path

from test_design_repair import FINDING, RepairProvider, load_module


def ch(*numbers):
    return [f"CH-{n:04d}" for n in numbers]


def finding(name, *numbers):
    return {**FINDING, "id": f"F-{name}", "repair_scope": ch(*numbers)}


class SliceShapeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def slices(self, scope, findings):
        return [chunk["ids"] for chunk in self.bf._repair_slices(scope, findings)]

    def test_a_pair_one_finding_ties_lands_in_one_slice(self):
        findings = [finding("A", 1), finding("B", 2), finding("C", 3, 5), finding("D", 4), *(finding(str(n), n) for n in (6, 7, 8))]
        slices = self.slices(ch(*range(1, 9)), findings)
        self.assertTrue(any(set(ch(3, 5)) <= set(part) for part in slices))
        self.assertTrue(all(len(part) <= self.bf.REPAIR_SLICE_SIZE for part in slices))
        self.assertEqual(sorted(value for part in slices for value in part), ch(*range(1, 9)))

    def test_a_chain_of_findings_is_one_group(self):
        slices = self.slices(ch(2, 3, 5, 6), [finding("A", 3, 5), finding("B", 5, 6), finding("C", 2)])
        self.assertTrue(any(set(ch(3, 5, 6)) <= set(part) for part in slices))

    def test_a_group_wider_than_a_slice_goes_whole(self):
        slices = self.slices(ch(*range(1, 8)), [finding("A", *range(1, 7)), finding("B", 7)])
        self.assertEqual(slices, [ch(*range(1, 7)), ch(7)])

    def test_without_findings_the_slices_are_as_before(self):
        self.assertEqual(self.slices(ch(*range(1, 7)), []), [ch(1, 2, 3, 4), ch(5, 6)])

    def test_halving_cuts_between_groups(self):
        chunk = self.bf._repair_chunk(ch(1, 2, 3, 4), [ch(1, 3), ch(2), ch(4)])
        self.assertEqual([half["ids"] for half in self.bf._halve_repair_slice(chunk)], [ch(1, 3), ch(2, 4)])

    def test_one_group_is_cut_in_the_middle(self):
        chunk = self.bf._repair_chunk(ch(3, 5), [ch(3, 5)])
        self.assertEqual([half["ids"] for half in self.bf._halve_repair_slice(chunk)], [ch(3), ch(5)])


class SlicedRoundTests(unittest.TestCase):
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

    def design(self, provider):
        self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def test_the_round_asks_for_a_tied_pair_in_one_call(self):
        tied = finding("TIED", 3, 5)
        provider = RepairProvider(self.bf, chapters=8, audits=[[
            finding("A", 1), finding("B", 2), tied, finding("D", 4), finding("E", 6),
        ]])
        self.design(provider)
        calls = [c["repair"]["rewrite_only"] for c in provider.repair_capsules]
        self.assertTrue(any(set(ch(3, 5)) <= set(ids) for ids in calls), calls)
        carrying = [c for c in provider.repair_capsules if any(str(f["id"]).endswith("TIED") for f in c["repair"]["findings"])]
        self.assertEqual(len(carrying), 1)

    def test_an_empty_answer_for_a_tied_pair_drops_the_beats_before_splitting_it(self):
        provider = RepairProvider(self.bf, audits=[[finding("TIED", 3, 5)], []])
        original = provider.__call__
        refused = []

        def refuses_beats(role, envelope, attempt_dir):
            task = envelope["payload"]["task"]
            chunk = task.get("chunk") or {}
            if chunk.get("category") == "repair" and any("beats" in row for row in task["written_so_far"]):
                refused.append(task["repair"]["rewrite_only"])
                return {**provider._ok(envelope, {}, "designer"), "text": ""}
            return original(role, envelope, attempt_dir)

        self.design(refuses_beats)
        self.assertEqual(refused, [ch(3, 5)])
        self.assertEqual([c["repair"]["rewrite_only"] for c in provider.repair_capsules], [ch(3, 5)])
        for number in (3, 5):
            repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-{number:04d}.json").read_text())
            self.assertIn("the drowned girl", repaired["beats"][0])


if __name__ == "__main__":
    unittest.main()
