"""M131: a design call that spends its ceiling reasoning is asked again lower, then on the fallback model."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_design_role_ceiling", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def proposal():
    return {
        "kernel": [{"id": "LAW-0001", "summary": "A harbour city keeps its own records."}],
        "eras": [{"id": "ERA-0001", "name": "Now", "order": 1, "when": "2021", "material": ["ferries", "night shifts", "rain"]}],
        "events": [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "summary": "The crash on the bridge."}],
        "places": [{"id": "PLC-0001", "name": "Dock Quarter", "summary": "A harbour quarter."}],
        "factions": [{"id": "FAC-0001", "name": "Night shift", "summary": "The ward that never sleeps."}],
        "characters": [{"id": "CHR-0001", "name": "Ines", "summary": "A nurse on the night shift.", "voice": "Short sentences."}],
        "themes": ["leaving"],
        "style": {"tense": "past", "person": "third-limited"},
        "continuity_material": {"CNT-0001": ["EVT-0001"]},
        "book_local": {},
        "unresolved_questions": [],
    }


ROLE_VARIANTS = {name: spec[1] for name, spec in load_module().ROLE_SPECS.items()}


class Provider:
    """Designer and auditor; the auditor's first `empty` answers spend the ceiling and write nothing."""

    def __init__(self, empty=0):
        self.empty = empty
        self.calls = []

    def __call__(self, role, envelope, attempt_dir, variant=None, model=None):
        self.calls.append((role, variant, model))
        answered_by = model or MODEL
        if role == "canon-auditor" and self.empty:
            self.empty -= 1
            return {
                "text": "", "provider": "openrouter", "model": answered_by, "variant": variant or ROLE_VARIANTS[role],
                "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 10, "output": 0, "reasoning": 99000},
                "cost": 0.02, "latency_ms": 5, "finish": "length",
            }
        value = {"findings": []} if role == "canon-auditor" else proposal()
        return {
            "text": json.dumps(value), "provider": "openrouter", "model": answered_by, "variant": variant or ROLE_VARIANTS[role],
            "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 10, "output": 10, "reasoning": 50},
            "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    def audits(self):
        return [(variant, model) for role, variant, model in self.calls if role == "canon-auditor"]


class DesignRoleCeilingTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        config = json.loads((self.root / "book-forge.yaml").read_text())
        config["chorus"] = {"enabled": False, "models": [], "synthesizer": self.bf.CHORUS_SYNTHESIZER}
        (self.root / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        self.fallback = self.bf._role_fallback(self.root, "canon-auditor")
        self.assertIsNotNone(self.fallback, "the project's runtime carries the fallback model")

    def design(self, provider):
        return self.bf.execute_universe_design(self.project, provider=provider, skip_brief=True)

    def audit_receipt(self):
        plan = self.bf._load_plan(self.root)
        attempt = [row for row in plan["attempts"] if row["task"] == "AUDIT-UNI-0001"][-1]
        return json.loads((self.bf._attempt_dir(self.root, attempt) / "execution-receipt.json").read_text())

    def test_an_audit_that_wrote_nothing_is_answered_one_rung_lower(self):
        provider = Provider(empty=1)
        self.assertEqual(self.design(provider)["state"], "design_clean")
        # The last call is the cast pass, which reads the characters against the briefs (M136).
        self.assertEqual(provider.audits(), [(None, None), ("medium", None), (None, None)])
        receipt = self.audit_receipt()
        self.assertEqual((receipt["variant"], receipt["stepped_from"]), ("medium", "high"))

    def test_an_audit_empty_on_both_rungs_is_answered_on_the_fallback_model(self):
        provider = Provider(empty=2)
        self.assertEqual(self.design(provider)["state"], "design_clean")
        self.assertEqual(provider.audits(), [(None, None), ("medium", None), (self.fallback["variant"], self.fallback["model"]), (None, None)])
        self.assertEqual(self.audit_receipt()["fell_back_from"], MODEL)

    def test_an_audit_empty_on_every_ask_is_blocked_for_the_ceiling(self):
        provider = Provider(empty=3)
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.design(provider)
        self.assertIn("ceiling", str(raised.exception))
        self.assertEqual(len(provider.audits()), 3)
        plan = self.bf._load_plan(self.root)
        task = next(row for row in plan["tasks"] if row["id"] == "AUDIT-UNI-0001")
        self.assertEqual(task["state"], "blocked")
        attempt = [row for row in plan["attempts"] if row["task"] == "AUDIT-UNI-0001"][-1]
        self.assertIn("ceiling", attempt["failure"])
        self.assertNotIn("no JSON object", attempt["failure"])

    def test_a_runner_that_takes_no_effort_is_asked_once(self):
        calls = []
        empty = Provider(empty=5)

        def runner(role, envelope, attempt_dir):
            calls.append(role)
            return empty(role, envelope, attempt_dir)

        with self.assertRaises(self.bf.BookForgeError):
            self.design(runner)
        self.assertEqual(calls.count("canon-auditor"), 1)


if __name__ == "__main__":
    unittest.main()
