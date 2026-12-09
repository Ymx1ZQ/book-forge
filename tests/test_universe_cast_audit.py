"""M136: the universe audit reads the cast against the briefs four characters at a time."""
import json
import unittest

import test_universe_briefs as m129
from test_universe_briefs import Provider, proposal


def cast_of(count):
    return [
        {"id": f"CHR-{n:04d}", "name": f"Person {n}", "summary": f"Person {n} keeps the night ferry log."}
        for n in range(1, count + 1)
    ]


class CastProvider(Provider):
    """The M129 provider, with a cast of a chosen size and auditor answers that may be unreadable."""

    def __init__(self, audits=None, characters=1):
        super().__init__(audits)
        self.characters = characters

    def __call__(self, role, envelope, attempt_dir):
        body = json.loads(envelope["bytes"])
        if role == "designer" and "rows_to_rewrite" not in body["task"]:
            self.calls.append((role, body))
            value = {**proposal(), "characters": cast_of(self.characters)}
            return self.answer(role, json.dumps(value))
        if role == "canon-auditor" and self.audits and isinstance(self.audits[0], str):
            self.calls.append((role, body))
            return self.answer(role, self.audits.pop(0))
        return super().__call__(role, envelope, attempt_dir)

    def answer(self, role, text):
        return {
            "text": text, "provider": "openrouter", "model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
            "variant": self.variant(role), "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 10, "output": 10},
            "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    @staticmethod
    def variant(role):
        from test_universe_briefs import ROLE_VARIANTS
        return ROLE_VARIANTS[role]

    def audits_asked(self):
        return [body["task"]["design_scope"] for name, body in self.calls if name == "canon-auditor"]


class CastAuditTests(unittest.TestCase):
    setUp = m129.UniverseBriefTests.setUp
    verdict = m129.UniverseBriefTests.verdict

    def design(self, audits=None, characters=1):
        provider = CastProvider(audits, characters)
        self.bf.execute_universe_design(self.project, provider=provider, skip_brief=True)
        return provider

    def test_nine_characters_are_read_in_three_cast_passes(self):
        provider = self.design(characters=9)
        world, *passes = provider.audits_asked()
        self.assertIn("proposal", world)
        self.assertEqual([[row["id"] for row in scope["rows"]] for scope in passes],
                         [[f"CHR-{n:04d}" for n in range(1, 5)], [f"CHR-{n:04d}" for n in range(5, 9)], ["CHR-0009"]])
        for scope in passes:
            self.assertNotIn("proposal", scope)
            self.assertEqual(len(scope["cast"]), 9)
            self.assertEqual(sorted(scope["briefs"]), ["books/BOOK-0001/book-brief.json", "universe/design-brief.json"])
            self.assertEqual(scope["brief_check"], self.bf.CAST_BRIEF_CHECK)
            self.assertEqual(scope["kernel"][0]["id"], "LAW-0001")

    def test_a_cast_pass_finding_blocks_and_is_repaired(self):
        finding = {
            "id": "F-001", "severity": "blocking", "issue": "CHR-0001 makes Ines a neighbour; the book brief says she never is.",
            "evidence": [{"location": "CHR-0001#summary", "hash": "x"}, {"location": "books/BOOK-0001/book-brief.json", "hash": "x"}],
            "repair_scope": ["CHR-0001"],
        }
        provider = self.design(audits=[{"findings": []}, {"findings": [finding]}])
        repair = [body["task"] for name, body in provider.calls if name == "designer" and "rows_to_rewrite" in body["task"]]
        self.assertEqual([row["id"] for row in repair[0]["repair"]["findings"]], ["A-cast-1-F-001"])
        self.assertEqual(self.verdict()["state"], "design_clean")

    def test_an_unreadable_cast_pass_is_asked_again_then_set_aside(self):
        provider = self.design(audits=[{"findings": []}, "not an answer", "still not an answer"])
        self.assertEqual(len(provider.audits_asked()), 3)
        verdict = self.verdict()
        self.assertEqual(verdict["state"], "design_clean")
        self.assertEqual([row["id"] for row in verdict["unverifiable"]], ["A-cast-1-unread"])

    def test_no_cast_pass_without_briefs_or_without_characters(self):
        def runner(*args, **kwargs):
            raise AssertionError("no call is made")
        claim = {"capsule": str(self.root / "capsule.json"), "attempt": "ATT-0001"}
        with_cast = {"scope": "universe", "proposal": {"characters": cast_of(3)}}
        self.assertEqual(self.bf._audit_cast_against_briefs(self.root, "AUDIT-UNI-0001", claim, with_cast, runner), ([], [], [], []))
        no_cast = {"scope": "universe", "proposal": {"characters": []}, "briefs": {"universe/design-brief.json": {}}}
        self.assertEqual(self.bf._audit_cast_against_briefs(self.root, "AUDIT-UNI-0001", claim, no_cast, runner), ([], [], [], []))

    def test_a_verdict_written_before_the_cast_check_is_stale(self):
        self.design()
        verdict = self.verdict()
        verdict["briefs"] = self.bf._sha256_bytes(self.bf._json_bytes({
            "check": self.bf.UNIVERSE_BRIEF_CHECK, "briefs": self.bf._universe_briefs(self.root),
        }))
        (self.root / "universe" / "design-audit.json").write_text(json.dumps(verdict))
        self.assertTrue(self.bf._universe_audit_blocks(self.root))


if __name__ == "__main__":
    unittest.main()
