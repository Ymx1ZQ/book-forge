"""M134: a universe repair can create the rows the briefs require and keeps every cast tier in its range."""
import copy
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from test_universe_cast_budget import cast, row


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_repair_creates", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Fixture(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        # Ten walk-ons, the fewest L4 holds; CHR-0027 and CHR-0028 copy CHR-0017 and CHR-0018.
        self.proposal = {
            "kernel": [{"id": "LAW-0001", "summary": "Memory cannot be manufactured."}],
            "eras": [{"id": "ERA-0001", "name": "Before", "when": "1900"}],
            "events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "x"}],
            "places": [], "factions": [],
            "characters": [value for value in cast() if value["id"] not in {"CHR-0025", "CHR-0026"}],
            "themes": ["t"], "style": {"tense": "past", "person": "third-limited"},
            "continuity_material": {}, "book_local": {}, "unresolved_questions": [],
        }
        self.assertEqual(self.bf._validate_tiered_cast(self.proposal, target_words=80000), [], "the fixture cast is valid")
        self.bf.validate_universe_design = lambda root, proposal: self.bf._validate_tiered_cast(proposal, target_words=80000)
        self.bf.build_envelope = lambda root, role, task_capsule, imports, state, tools, max_output_tokens: {
            "bytes": json.dumps({"task_capsule": task_capsule}).encode(), "hash": "h", "estimated_input_tokens": 10,
        }
        self.asked = []

    def runner(self, *answers):
        replies = list(answers)

        def call(role, envelope, attempt_dir):
            self.asked.append(json.loads(envelope["bytes"])["task_capsule"])
            text = json.dumps(replies.pop(0) if len(replies) > 1 else replies[0])
            return {"text": text, "tokens": {}, "provider": "p", "model": "m", "variant": "v", "session_id": "s",
                    "cost": 0, "latency_ms": 1, "finish": "stop"}
        return call


class AskForRowsTests(Fixture):
    def ask(self, scope, creatable, *answers):
        round_dir = self.root / ".book-forge" / "repairs" / "universe" / "round-1"
        round_dir.mkdir(parents=True, exist_ok=True)
        return self.bf._ask_designer_for_rows(
            self.root, copy.deepcopy(self.proposal), {"repair": {"reason": "duplicates"}}, scope, round_dir,
            self.runner(*answers), label="Universe repair", slug="repair", creatable=creatable,
        )

    def ids(self, proposal):
        return [value["id"] for value in proposal["characters"]]

    def test_removing_duplicates_passes_when_a_character_is_created_under_a_new_id(self):
        new = self.bf._new_character_ids(self.proposal)
        self.assertEqual(new, ["CHR-0029", "CHR-0030", "CHR-0031"])
        answer = {"remove": ["CHR-0027", "CHR-0028"], "characters": [row("CHR-0029", "L4", 9), row("CHR-0030", "L4", 9)]}
        proposal, *_ = self.ask(["CHR-0027", "CHR-0028"], new, answer)
        self.assertEqual(len(self.asked), 1)
        self.assertNotIn("CHR-0027", self.ids(proposal))
        self.assertEqual(self.ids(proposal)[-2:], ["CHR-0029", "CHR-0030"])

    def test_a_refused_tier_count_is_sent_back_with_the_gap(self):
        short = {"remove": ["CHR-0027", "CHR-0028"]}
        refilled = {"remove": ["CHR-0027", "CHR-0028"], "characters": [row("CHR-0029", "L4", 9), row("CHR-0030", "L4", 9)]}
        self.ask(["CHR-0027", "CHR-0028"], self.bf._new_character_ids(self.proposal), short, refilled)
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.asked[1]["repair"]["tier_counts"], [{"tier": "L4", "count": 8, "allowed": "10-20", "add_at_least": 2}])
        self.assertIn("new_character_ids", self.asked[0]["repair"]["cast_budget"]["rule"])

    def test_a_row_under_an_id_that_was_not_given_is_ignored(self):
        answer = {"characters": [row("CHR-0017", "L4", 9), row("CHR-0040", "L4", 9)]}
        proposal, *_ = self.ask(["CHR-0017"], self.bf._new_character_ids(self.proposal), answer)
        self.assertNotIn("CHR-0040", self.ids(proposal))
        self.assertEqual(len(proposal["characters"]), len(self.proposal["characters"]))

    def test_an_id_that_already_has_a_row_is_not_created_twice(self):
        answer = {"characters": [row("CHR-0017", "L4", 9), row("CHR-0018", "L4", 9)]}
        proposal, *_ = self.ask(["CHR-0018"], ["CHR-0017"], answer)
        self.assertEqual(self.ids(proposal).count("CHR-0017"), 1)
        self.assertEqual(next(r for r in proposal["characters"] if r["id"] == "CHR-0017"), self.proposal["characters"][16])


class RepairLoopTests(Fixture):
    def setUp(self):
        super().setUp()
        self.bf._design_audit_record = lambda *a, **k: {"state": "design_clean", "findings": []}
        self.bf._reopen_task = lambda *a, **k: None
        self.bf._forget_task_calls = lambda *a, **k: 0
        self.bf.rebuild_indexes = lambda root: {}
        self.bf._sweep_orphaned_canon = lambda root, proposal: []

    def test_a_finding_that_names_a_missing_character_creates_its_row(self):
        audit = {"state": "blocked", "findings": [
            {"id": "F-4", "severity": "blocking", "issue": "No character row exists for a character both briefs name",
             "repair_scope": ["CHR-0025"]}]}
        answer = {"characters": [row("CHR-0025", "L3", 75, name="Ines")]}
        proposal, result = self.bf._repair_blocked_universe(self.root, copy.deepcopy(self.proposal), audit, self.runner(answer))
        self.assertEqual(result["state"], "design_clean")
        repair = self.asked[0]["repair"]
        self.assertEqual(repair["rows_to_create"], ["CHR-0025"])
        self.assertEqual(repair["rewrite_only"], [])
        self.assertEqual(repair["new_character_ids"], ["CHR-0029", "CHR-0030", "CHR-0031"])
        self.assertEqual([r["name"] for r in proposal["characters"] if r["id"] == "CHR-0025"], ["Ines"])

    def test_no_new_character_ids_when_no_character_is_touched(self):
        audit = {"state": "blocked", "findings": [
            {"id": "F-1", "severity": "blocking", "issue": "x", "repair_scope": ["EVT-0001"]}]}
        answer = {"events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "y"}]}
        self.bf._repair_blocked_universe(self.root, copy.deepcopy(self.proposal), audit, self.runner(answer))
        self.assertEqual(self.asked[0]["repair"]["new_character_ids"], [])
        self.assertEqual(self.asked[0]["repair"]["rows_to_create"], [])


if __name__ == "__main__":
    unittest.main()
