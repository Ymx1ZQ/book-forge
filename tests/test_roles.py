import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


def _project_catalogue(bf):
    """What a generated project carries: the models its own config names, no more.

    A default project names the default chorus, the default style reviewers, the
    default synthesizer and the default role pins, and every one of them is in the
    default fleet. grok is not: it used to be appended to every project (M52).
    """
    models = list(bf.CHORUS_DEFAULT_MODELS)
    for extra in list(bf.STYLE_REVIEW_MODELS) + [bf.CHORUS_SYNTHESIZER]:
        if extra not in models:
            models.append(extra)
    return models


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_roles", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RoleTopologyTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")

    def test_generates_exact_pins_and_fail_closed_roles(self):
        config = json.loads((self.project / "opencode.json").read_text())
        self.assertEqual(config["model"], MODEL)
        self.assertEqual(config["small_model"], MODEL)
        # Neither the opening agent nor the catalogue is narrowed: the roles carry their own pins.
        self.assertNotIn("default_agent", config)
        self.assertNotIn("whitelist", config["provider"]["openrouter"])
        model = config["provider"]["openrouter"]["models"]["deepseek/deepseek-v4.1-flash-1017"]
        self.assertEqual(model["options"]["reasoning"]["effort"], "high")
        self.assertTrue(model["options"]["provider"]["allow_fallbacks"])
        route = {"order": ["fireworks", "deepseek", "together"], "only": ["fireworks", "deepseek", "together"], "allow_fallbacks": True}
        self.assertEqual(model["variants"], {
            "low": {"reasoning": {"effort": "low"}},
            "medium": {"reasoning": {"effort": "medium"}},
            "high": {"reasoning": {"effort": "high"}},
            "max": {"reasoning": {"effort": "max"}},
            "low-rerouted": {"reasoning": {"effort": "low"}, "provider": route},
            "medium-rerouted": {"reasoning": {"effort": "medium"}, "provider": route},
            "high-rerouted": {"reasoning": {"effort": "high"}, "provider": route},
            "max-rerouted": {"reasoning": {"effort": "max"}, "provider": route},
        })

        expected = {
            "book-forge-orchestrator": ("primary", "max"),
            "designer": ("all", "medium"),
            "writer": ("all", "low"),
            "cold-reader": ("all", "low"),
            "technical-editor": ("all", "high"),
            "reviser": ("all", "medium"),
            "canon-auditor": ("all", "high"),
            "translator": ("all", "low"),
            "judge": ("all", "max"),
            "book-forge-smoke": ("primary", "low"),
        }
        files = {path.stem: path.read_text() for path in (self.project / ".opencode/agents").glob("*.md")}
        # Primary roles must be present with exact pins; chorus advisors are additive.
        self.assertTrue(set(expected) <= set(files), f"missing primary roles: {set(expected) - set(files)}")
        expected_chorus = {self.bf._chorus_advisor_name(m) for m in _project_catalogue(self.bf)} | {self.bf.CHORUS_SYNTHESIZER_AGENT}
        self.assertTrue(expected_chorus <= set(files), f"missing chorus agents: {expected_chorus - set(files)}")
        # A writer agent per catalogue model: the bake-off needs several pins live
        # at once, and the set stays exact so a stray agent is still a failure.
        expected_writers = {self.bf._writer_candidate_name(m) for m in _project_catalogue(self.bf)}
        # A translator pin per catalogue model, for the same reason: the bake-off
        # that picks the translator needs every candidate live at once.
        expected_translators = {self.bf._translator_candidate_name(m) for m in _project_catalogue(self.bf)}
        # And a reviser pin per model: the monolingual rewrite is the call that decides
        # whether the book reads and the only one whose envelope carries no source, so
        # it is compared like the other two.
        expected_revisers = {self.bf._reviser_candidate_name(m) for m in _project_catalogue(self.bf)}
        # The critic is the one role whose pin is deliberately not the project's:
        # a translation reread by the model that wrote it is approved, not audited.
        self.assertEqual(
            set(files),
            set(expected) | expected_chorus | expected_writers | expected_translators | expected_revisers | {"translation-critic", "locale-reader", "locale-reviser", "continuity-extractor", "continuity-checker", "continuity-reviser", "sequence-checker", "story-planner", "plan-judge"},
        )
        critic = files["translation-critic"]
        self.assertIn(f"model: {self.bf.CHORUS_SYNTHESIZER}", critic)
        self.assertNotIn(f"model: {MODEL}\n", critic)
        self.assertIn('"*": deny', critic)
        for name, (mode, variant) in expected.items():
            body = files[name]
            self.assertIn(f"mode: {mode}", body)
            self.assertIn(f"model: {MODEL}", body)
            self.assertIn(f"variant: {variant}", body)
            self.assertIn('"*": deny', body)
            if name != "book-forge-orchestrator":
                self.assertNotIn("bash:", body)
                self.assertNotIn("write:", body)
                self.assertNotIn("task:", body)
        self.assertIn("book-forge: allow", files["book-forge-smoke"])
        # Chorus advisors carry their own model pin and variant from CHORUS_MODEL_CONFIGS.
        for advisor in expected_chorus:
            body = files[advisor]
            self.assertIn("mode: all", body)
            self.assertIn('"*": deny', body)
            self.assertNotIn("bash:", body)
        # Opencode config must expose the full chorus catalog (default 7 models), plus
        # the sequence-checker's pin (M101), which no chorus names: `init` writes no
        # advisor or candidate agent for it, but its role agent must resolve.
        catalogue = _project_catalogue(self.bf) + [self.bf.SEQUENCE_CHECKER_MODEL]
        self.assertEqual(set(config["provider"]["openrouter"]["models"]), {m.split("/", 1)[1] for m in catalogue})
        self.assertIn(f"model: {self.bf.SEQUENCE_CHECKER_MODEL}\n", files["sequence-checker"])
        self.assertIn(f"model: {self.bf.PLAN_JUDGE_MODEL}\n", files["plan-judge"])

    def test_local_runtime_has_required_model_and_json_sessions(self):
        report = self.bf.verify_runtime(self.project)
        self.assertEqual(report["model"], MODEL)
        self.assertTrue(report["json_events"])
        self.assertTrue(report["session_resume"])
        self.assertEqual(set(report["variants"]), {"low", "medium", "high", "max"})
        self.assertEqual(report["roles_without_an_agent"], [])

    def test_a_project_behind_the_engine_s_roles_is_named_not_left_to_be_found(self):
        """`.opencode/agents/` is written when a project is created and never again.
        The locale-reader shipped with a prompt, a budget and seven tests, and
        a pilot project's first translation after it dispatched a role the project could
        not resolve — which for an advisory role is indistinguishable from clean."""
        agent = self.project / ".opencode" / "agents" / "locale-reader.md"
        self.assertTrue(agent.is_file())
        agent.unlink()
        self.assertEqual(self.bf._agents_behind_the_engine(self.project), ["locale-reader"])
        self.assertEqual(self.bf.verify_runtime(self.project)["roles_without_an_agent"], ["locale-reader"])
        self.bf.sync_runtime(self.project)
        self.assertEqual(self.bf._agents_behind_the_engine(self.project), [], "runtime sync writes what the engine is missing")


class ChorusPinResolutionTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World")

    def test_project_root_from_resolves_run_and_chorus_depths(self):
        run_attempt = self.project / ".book-forge" / "runs" / "RUN-0001" / "attempts" / "ATT-0001"
        run_attempt.mkdir(parents=True)
        self.assertEqual(self.bf._project_root_from(run_attempt), self.project)
        chorus_tmp = self.project / ".book-forge" / "chorus" / ".tmp" / ".chorus-grok-4-6-ab12"
        chorus_tmp.mkdir(parents=True)
        self.assertEqual(self.bf._project_root_from(chorus_tmp), self.project)

    def test_project_root_from_raises_on_orphan(self):
        orphan = Path(self.temp.name) / "orphan" / "deep"
        orphan.mkdir(parents=True)
        with self.assertRaises(self.bf.BookForgeError):
            self.bf._project_root_from(orphan)

    def test_expected_pin_matches_written_agents(self):
        self.assertEqual(self.bf._expected_pin("designer"), ("deepseek/deepseek-v4.1-flash-1017", "medium"))
        self.assertEqual(self.bf._expected_pin("writer"), ("deepseek/deepseek-v4.1-flash-1017", "low"))
        self.assertEqual(self.bf._expected_pin("advisor-qwen-qwen3-8-flash"), ("qwen/qwen3.8-flash", "high"))
        self.assertEqual(self.bf._expected_pin("advisor-grok-4-6"), ("x-ai/grok-4.6", "high"))
        pro_id = self.bf.CHORUS_SYNTHESIZER.split("/", 1)[1]
        cfg = self.bf.CHORUS_MODEL_CONFIGS.get(self.bf.CHORUS_SYNTHESIZER, {})
        variant = str(cfg.get("default_effort", "max"))
        self.assertEqual(self.bf._expected_pin(self.bf.CHORUS_SYNTHESIZER_AGENT), (pro_id, variant))
        with self.assertRaises(self.bf.BookForgeError):
            self.bf._expected_pin("no-such-role")


if __name__ == "__main__":
    unittest.main()
