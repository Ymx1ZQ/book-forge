"""M130: a universe repair is told each cast row's word budget."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_cast_budget", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def words(count, stem="word"):
    return " ".join(f"{stem}{i}" for i in range(count))


def row(row_id, tier, count, **extra):
    value = {"id": row_id, "name": row_id, "tier": tier, "summary": words(count)}
    if tier == "L1":
        value["summary"] = words(count - 7)
        value.update({field: "x" for field in ("want", "need", "flaw", "wound", "arc", "voice", "secret")})
    value.update(extra)
    return value


def cast():
    rows = [row(f"CHR-{n:04d}", "L1", 300) for n in (1, 2)]
    rows += [row(f"CHR-{n:04d}", "L2", 170) for n in range(3, 9)]
    rows += [row(f"CHR-{n:04d}", "L3", 75) for n in range(9, 17)]
    rows += [row(f"CHR-{n:04d}", "L4", 8) for n in range(17, 29)]
    return rows


class CastBudgetTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        self.round_dir = self.root / ".book-forge" / "repairs" / "universe" / "round-1"
        self.round_dir.mkdir(parents=True)
        self.proposal = {"characters": cast(), "events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "x"}]}
        self.assertEqual(self.bf._validate_tiered_cast(self.proposal, target_words=80000), [], "the fixture cast is valid")
        self.bf.validate_universe_design = lambda root, proposal: self.bf._validate_tiered_cast(proposal, target_words=80000)
        self.bf.build_envelope = lambda root, role, task_capsule, imports, state, tools, max_output_tokens: {
            "bytes": json.dumps({"task_capsule": task_capsule}).encode(), "hash": "h", "estimated_input_tokens": 10,
        }
        self.asked = []

    def ask(self, scope, *answers):
        replies = list(answers)

        def runner(role, envelope, attempt_dir):
            self.asked.append(json.loads(envelope["bytes"])["task_capsule"])
            return {"text": json.dumps(replies.pop(0) if len(replies) > 1 else replies[0])}

        capsule = {"repair": {"reason": "the brief gives this character an arc"}}
        return self.bf._ask_designer_for_rows(
            self.root, copy.deepcopy(self.proposal), capsule, scope, self.round_dir, runner, label="Universe repair", slug="repair",
        )

    def test_each_cast_row_in_scope_is_given_its_budget(self):
        self.ask(["CHR-0012", "EVT-0001"], {"characters": [row("CHR-0012", "L3", 80)]})
        budget = self.asked[0]["repair"]["cast_budget"]
        self.assertEqual(budget["rows"], {"CHR-0012": {"tier": "L3", "words_now": 75, "allowed": "60-90", "required_fields": []}})
        self.assertEqual(budget["tiers"]["L2"], {"count_now": 6, "count_allowed": "4-7", "words": "150-200"})
        self.assertIn("required_fields", budget["rule"])

    def test_no_budget_without_a_cast_row_in_scope_or_without_tiers(self):
        self.ask(["EVT-0001"], {"events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "y"}]})
        self.assertNotIn("cast_budget", self.asked[0]["repair"])
        self.assertIsNone(self.bf._cast_budget({"characters": [{"id": "CHR-0001", "summary": "x"}]}, ["CHR-0001"]))

    def test_a_row_over_its_range_is_sent_back_with_the_cut(self):
        long, fitted = row("CHR-0012", "L3", 157), row("CHR-0012", "L3", 85)
        proposal, *_ = self.ask(["CHR-0012"], {"characters": [long]}, {"characters": [fitted]})
        self.assertEqual(len(self.asked), 2)
        self.assertNotIn("word_counts", self.asked[0]["repair"])
        self.assertEqual(self.asked[1]["repair"]["word_counts"], [{"id": "CHR-0012", "words": 157, "allowed": "60-90", "cut_at_least": 67}])
        self.assertEqual(next(r for r in proposal["characters"] if r["id"] == "CHR-0012")["summary"], fitted["summary"])

    def test_a_row_moved_up_a_tier_within_the_count_passes(self):
        promoted = row("CHR-0012", "L2", 170)
        proposal, *_ = self.ask(["CHR-0012"], {"characters": [promoted]})
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(next(r for r in proposal["characters"] if r["id"] == "CHR-0012")["tier"], "L2")

    def test_a_row_moved_into_a_full_tier_is_refused(self):
        self.proposal["characters"][8]["tier"] = "L2"  # CHR-0009 joins L2: seven, the most it holds
        self.proposal["characters"][8]["summary"] = words(170)
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.ask(["CHR-0012"], {"characters": [row("CHR-0012", "L2", 170)]})
        self.assertIn("tier.L2.count", str(raised.exception))

    def test_the_repair_is_asked_three_times_before_the_round_fails(self):
        self.assertEqual(self.bf.UNIVERSE_REPAIR_VALIDATION_ATTEMPTS, 3)
        with self.assertRaises(self.bf.BookForgeError):
            self.ask(["CHR-0012"], {"characters": [row("CHR-0012", "L3", 157)]})
        self.assertEqual(len(self.asked), 3)


if __name__ == "__main__":
    unittest.main()
