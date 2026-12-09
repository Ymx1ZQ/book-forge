"""M135: `design universe --findings FILE` repairs the canon against a review made outside the engine."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_review_findings", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REVIEW = [
    {"id": "C-01", "rows": ["CHR-0001#summary"], "field": "summary", "canon": "charming and quietly certain",
     "brief": "shy, good at beginnings", "fix": "make him shy"},
    {"id": "C-02", "repair_scope": "CHR-0004", "issue": "the brief has her look the profile up herself in a later year"},
]


class ReviewFindingsTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.project = self.dir / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        (self.root / "universe").mkdir(exist_ok=True)
        (self.root / "universe" / "design.json").write_text(json.dumps({"characters": [{"id": "CHR-0001"}]}))
        self.bf.schedule_universe_design = lambda root: [{"id": "DESIGN-UNI-0001", "state": "succeeded"}]
        self.bf._load_plan = lambda root: {"tasks": [{"id": "DESIGN-UNI-0001", "state": "succeeded"}]}
        self.repaired = []

        def repair(root, proposal, audit, runner):
            self.repaired.append(audit)
            return proposal, {"state": "design_clean", "findings": []}
        self.bf._repair_blocked_universe = repair

    def write(self, value):
        path = self.dir / "review.json"
        path.write_text(json.dumps(value))
        return path

    def run_design(self, value):
        return self.bf.execute_universe_design(self.project, provider=lambda *a, **k: None, findings=self.write(value))

    def test_the_review_reaches_the_repair_with_its_rows_and_text(self):
        result = self.run_design(REVIEW)
        self.assertEqual(result["review_findings"], 2)
        first, second = self.repaired[0]["findings"]
        self.assertEqual(first["repair_scope"], ["CHR-0001"])
        self.assertEqual(first["severity"], "blocking")
        self.assertEqual(first["review_id"], "C-01")
        for text in ("charming and quietly certain", "shy, good at beginnings", "make him shy"):
            self.assertIn(text, first["issue"])
        self.assertEqual(second["repair_scope"], ["CHR-0004"])
        self.assertEqual(second["issue"], REVIEW[1]["issue"])

    def test_a_blocked_verdict_is_repaired_together_with_the_review(self):
        held = {"id": "F-001", "severity": "blocking", "issue": "x", "evidence": [], "repair_scope": ["CHR-0009"]}
        (self.root / "universe" / "design-audit.json").write_text(json.dumps({"state": "blocked", "findings": [held]}))
        self.run_design({"findings": REVIEW})
        self.assertEqual([row["id"] for row in self.repaired[0]["findings"]], ["F-001", "R-001", "R-002"])

    def test_a_finding_with_no_universe_row_refuses_the_file(self):
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.run_design([*REVIEW, {"id": "C-03", "rows": ["CH-0002"], "issue": "a chapter"}])
        self.assertIn("C-03", str(raised.exception))
        self.assertEqual(self.repaired, [])

    def test_refresh_and_findings_do_not_combine(self):
        with self.assertRaises(self.bf.BookForgeError):
            self.bf.execute_universe_design(self.project, provider=lambda *a, **k: None, refresh=True, findings=self.write(REVIEW))


if __name__ == "__main__":
    unittest.main()
