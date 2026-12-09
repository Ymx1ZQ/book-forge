"""M129: the universe audit reads the briefs, so a canon that contradicts them is repaired."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_universe_briefs", MODULE_PATH)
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
        "characters": [{"id": "CHR-0001", "name": "Ines", "summary": "Tomas's neighbour, a nurse.", "voice": "Short sentences."}],
        "themes": ["leaving"],
        "style": {"tense": "past", "person": "third-limited"},
        "continuity_material": {"CNT-0001": ["EVT-0001"]},
        "book_local": {},
        "unresolved_questions": [],
    }


ROLE_VARIANTS = {name: spec[1] for name, spec in load_module().ROLE_SPECS.items()}


class Provider:
    """Designer and auditor, recording each envelope they were handed."""

    def __init__(self, audits=None):
        self.audits = list(audits or [])
        self.calls = []

    def __call__(self, role, envelope, attempt_dir):
        body = json.loads(envelope["bytes"])
        self.calls.append((role, body))
        if role == "canon-auditor":
            value = self.audits.pop(0) if self.audits else {"findings": []}
        elif "rows_to_rewrite" in body["task"]:
            value = {"characters": [{"id": "CHR-0001", "name": "Ines", "summary": "Tomas's former partner, whom he leaves twice.", "voice": "Short sentences."}]}
        else:
            value = proposal()
        return {
            "text": json.dumps(value), "provider": "openrouter", "model": MODEL, "variant": ROLE_VARIANTS[role],
            "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 10, "output": 10},
            "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    def bodies(self, role):
        return [json.dumps(body["task"]) for name, body in self.calls if name == role]


class UniverseBriefTests(unittest.TestCase):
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
        (self.root / "universe" / "design-brief.json").write_text(json.dumps({"characters": "Odile: a red-haired lawyer."}))
        self.bf.add_book(self.project, "First Novel")
        self.book_brief = self.root / "books" / "BOOK-0001" / "book-brief.json"
        self.bf._write_book_brief(self.project, "BOOK-0001", json.dumps({"characters": "Ines is the ex he leaves twice, never his neighbour."}))

    def design(self, audits=None):
        provider = Provider(audits)
        self.bf.execute_universe_design(self.project, provider=provider, skip_brief=True)
        return provider

    def verdict(self):
        return json.loads((self.root / "universe" / "design-audit.json").read_text())

    def test_the_audit_reads_the_universe_brief_and_every_book_brief(self):
        provider = self.design()
        audit = provider.bodies("canon-auditor")[-1]
        self.assertIn("brief_check", audit)
        self.assertIn("universe/design-brief.json", audit)
        self.assertIn("books/BOOK-0001/book-brief.json", audit)
        self.assertIn("never his neighbour", audit)
        self.assertEqual(self.verdict()["briefs"], self.bf._briefs_hash(self.root))

    def test_the_designer_is_given_the_book_briefs(self):
        provider = self.design()
        self.assertTrue(all("never his neighbour" in body for body in provider.bodies("designer")))

    def test_a_canon_row_that_contradicts_a_brief_is_repaired_against_it(self):
        finding = {
            "id": "F-001", "severity": "blocking", "issue": "CHR-0001 makes Ines a neighbour; the book brief says she never is.",
            "evidence": [{"location": "CHR-0001#summary", "hash": "x"}, {"location": "books/BOOK-0001/book-brief.json", "hash": "x"}],
            "repair_scope": ["CHR-0001"],
        }
        provider = self.design(audits=[{"findings": [finding]}, {"findings": []}])
        self.assertEqual(self.verdict()["state"], "design_clean")
        repair = [body["task"] for name, body in provider.calls if name == "designer" and "rows_to_rewrite" in body["task"]]
        self.assertEqual(len(repair), 1)
        text = json.dumps(repair[0])
        self.assertIn("never his neighbour", text)
        self.assertIn("briefs_stand", text)
        cited = [row["location"] for row in repair[0]["repair"]["findings"][0]["evidence"]]
        self.assertIn("books/BOOK-0001/book-brief.json", cited, "a citation of the book brief binds")
        self.assertIn("former partner", (self.root / "universe" / "canon" / "characters" / "CHR-0001.md").read_text())

    def test_a_changed_brief_holds_drafting_and_design_universe_audits_again(self):
        self.design()
        self.assertFalse(self.bf._universe_audit_blocks(self.root))
        self.bf._write_book_brief(self.project, "BOOK-0001", json.dumps({"characters": "Ines is the ex he leaves twice; red coat."}))
        self.assertTrue(self.bf._universe_audit_blocks(self.root))
        again = self.design()
        # The whole-world pass and one cast pass, both reading the changed brief (M136).
        self.assertEqual([name for name, _ in again.calls], ["canon-auditor", "canon-auditor"])
        self.assertFalse(self.bf._universe_audit_blocks(self.root))

    def test_a_verdict_from_before_the_briefs_holds_nothing_but_design_universe_audits_it(self):
        self.design()
        path = self.root / "universe" / "design-audit.json"
        old = self.verdict()
        del old["briefs"]
        path.write_text(json.dumps(old))
        self.assertFalse(self.bf._universe_audit_blocks(self.root), "a book being drafted is not re-audited mid-run")
        again = self.design()
        self.assertEqual([name for name, _ in again.calls], ["canon-auditor"])
        self.assertIn("briefs", self.verdict())

    def test_an_unchanged_clean_verdict_makes_no_call(self):
        self.design()
        again = self.design()
        self.assertEqual(again.calls, [])

    def test_the_book_audit_question_does_not_change(self):
        prompt = (MODULE_PATH.parents[1] / "assets" / "prompts" / "canon-auditor.md").read_bytes()
        self.assertEqual(self.bf._auditor_question_hash(), self.bf._sha256_bytes(prompt))
        self.assertNotIn("briefs", prompt.decode())


if __name__ == "__main__":
    unittest.main()
