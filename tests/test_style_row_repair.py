"""M147: the style row follows the universe brief, and DeepSeek V4.1 Flash 1214 is in the catalogue.

An author changed the brief's style answer, and the style row every chapter imports
kept naming a model author and asking for digressions the author had dropped. No
repair could rewrite it: the style was not a repair category, a review naming it
was refused, and the audit's brief check did not read the style.
"""

import copy
import json

from test_universe_repair_creates_rows import Fixture

OLD = {"register": "Close third person in the manner of a named author, with digressions.", "devices": ["digressions"]}
NEW = {"register": "Close third person, scene by scene, feelings named in a phrase.", "devices": ["scenes"]}
FINDING = {"id": "R-001", "severity": "blocking", "issue": "The brief asks for no model author and no digressions.",
           "evidence": [], "repair_scope": ["STYLE-0001"]}


class StyleRepairTests(Fixture):
    def setUp(self):
        super().setUp()
        self.proposal["style"] = copy.deepcopy(OLD)
        self.audits = 0

        def audit(*args, **kwargs):
            self.audits += 1
            return {"state": "design_clean", "findings": []}
        self.bf._design_audit_record = audit
        self.bf._reopen_task = lambda *a, **k: None
        self.bf._forget_task_calls = lambda *a, **k: 0
        self.bf.rebuild_indexes = lambda root: {}
        self.bf._sweep_orphaned_canon = lambda root, proposal: []

    def style_runner(self, *answers):
        replies = list(answers)

        def call(role, envelope, attempt_dir, **kwargs):
            capsule = json.loads(envelope["bytes"])["task_capsule"]
            self.asked.append(capsule)
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
            if capsule["chunk"].get("part") != "style":
                rows = {value["id"]: value for value in self.proposal["characters"]}
                reply = {"characters": [rows[i] for i in capsule["repair"]["rewrite_only"]]}
            return {"text": json.dumps(reply), "tokens": {"input": 10, "output": 10}, "provider": "openrouter",
                    "model": "m", "variant": "high", "session_id": "s", "cost": 0, "latency_ms": 1, "finish": "stop"}
        return call

    def repair(self, findings, runner):
        return self.bf._repair_blocked_universe(
            self.root, copy.deepcopy(self.proposal), {"state": "blocked", "findings": findings}, runner,
        )

    def test_a_finding_on_the_style_rewrites_it_and_writes_the_row(self):
        decided = {"finding": "R-001", "choice": "No model author.", "rows": ["STYLE-0001"]}
        proposal, audit = self.repair([FINDING], self.style_runner({"style": NEW, "decisions": [decided]}))
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual(proposal["style"], NEW)
        capsule = self.asked[0]
        self.assertEqual(capsule["chunk"], {"category": "repair", "part": "style"})
        self.assertEqual(capsule["style"], OLD)
        self.assertIn("briefs", capsule)
        self.assertEqual([row["id"] for row in capsule["repair"]["findings"]], ["R-001"])
        written = (self.root / "universe" / "style.md").read_text()
        self.assertIn("feelings named in a phrase", written)
        self.assertNotIn("digressions", written)
        self.assertEqual(json.loads((self.root / "universe" / "design.json").read_text())["style"], NEW)
        self.assertIn("No model author.", (self.root / "universe" / "design-decisions.json").read_text())
        self.assertEqual(self.audits, 1)

    def test_the_style_goes_with_the_rows_of_the_same_round(self):
        findings = [FINDING, {**FINDING, "id": "R-002", "repair_scope": ["CHR-0003"]}]
        proposal, _ = self.repair(findings, self.style_runner({"style": NEW}))
        self.assertEqual([capsule["chunk"]["part"] for capsule in self.asked], ["style", "universe"])
        self.assertEqual(proposal["style"], NEW)

    def test_an_answer_without_a_style_is_asked_again_with_the_problem(self):
        proposal, _ = self.repair([FINDING], self.style_runner({"themes": ["x"]}, {"style": NEW}))
        self.assertEqual(len(self.asked), 2)
        self.assertIn("no `style` object", self.asked[1]["repair"]["correction"]["problem"][0])
        self.assertEqual(proposal["style"], NEW)

    def test_two_answers_without_a_style_stop_and_leave_the_row(self):
        path = self.root / "universe" / "style.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.bf._universe_design_outputs(self.proposal)["universe/style.md"])
        before = path.read_text()
        with self.assertRaises(self.bf.BookForgeError):
            self.repair([FINDING], self.style_runner({"themes": ["x"]}))
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(path.read_text(), before)


class CheckTests(Fixture):
    def test_a_review_may_name_the_style_row(self):
        self.assertIsNone(self.bf._universe_review_check(["STYLE-0001"]))
        self.assertIsNone(self.bf._universe_review_check(["STYLE-0001", "CHR-0003"]))
        self.assertIsNotNone(self.bf._universe_review_check(["STYLE-0002"]))

    def test_the_brief_check_reads_the_style(self):
        self.assertIn("STYLE-0001", self.bf.UNIVERSE_BRIEF_CHECK)
        self.assertIn("a model it names or forbids", self.bf.UNIVERSE_BRIEF_CHECK)

    def test_the_designer_is_told_what_the_style_repair_asks(self):
        prompt = (self.bf.Path(self.bf.__file__).resolve().parents[1] / "assets" / "prompts" / "designer.md").read_text()
        self.assertIn('`{"category":"repair","part":"style"}`', prompt)


class CatalogueTests(Fixture):
    MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1214"

    def test_1214_resolves_by_its_short_name(self):
        self.assertEqual(self.bf._resolve_catalogue_model("deepseek-v4.1-flash-1214"), self.MODEL)

    def test_1214_runs_on_full_precision_endpoints_with_the_vendor_last(self):
        provider = self.bf.CHORUS_MODEL_CONFIGS[self.MODEL]["provider"]
        self.assertEqual(provider["order"][0], "cloudflare")
        self.assertEqual(provider["order"][-1], "deepseek")
        self.assertNotIn("alibaba", provider["only"])

    def test_a_project_on_1214_gets_its_route(self):
        config = self.bf._opencode_config([self.MODEL])
        self.assertIn("deepseek/deepseek-v4.1-flash-1214", json.dumps(config))
        self.assertIn("cloudflare", json.dumps(config))

    def test_the_default_pin_stays(self):
        self.assertEqual(self.bf.MODEL, "openrouter/deepseek/deepseek-v4.1-flash-1017")
