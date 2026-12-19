"""M156: an answer cut at its ceiling after the reasoning took it is re-asked like an empty one,
and a chapter review that cannot be read is asked again inside the run."""
import collections
import json
import unittest

import test_review
from test_review import RoleProvider, cold_answer, load_module, prose

FRAGMENT = '{\n  "findings": [\n    {\n      "id": "C-0001",\n      "severity": "warning",\n      "issue": "The stair'


def answer(text, finish="stop", reasoning=0, output=200):
    return {"text": text, "finish": finish, "tokens": {"input": 100, "output": output, "reasoning": reasoning}}


class CutAtTheCeilingTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()

    def test_a_fragment_cut_after_the_reasoning_took_the_ceiling_is_a_spent_ceiling(self):
        with self.assertRaises(self.bf.ReasoningCeilingSpent) as caught:
            self.bf._refuse_empty_answer("cold-reader", "CH-0008", answer(FRAGMENT, "length", reasoning=34621, output=0))
        self.assertIn("cut at its ceiling", str(caught.exception))

    def test_a_cut_answer_that_still_parses_is_taken(self):
        self.bf._refuse_empty_answer("cold-reader", "CH-0008", answer('{"findings": []}', "length", reasoning=34621, output=10))

    def test_an_answer_that_wrote_most_of_its_budget_before_the_cut_keeps_its_own_remedy(self):
        self.bf._refuse_empty_answer("designer", "chunk", answer(FRAGMENT, "length", reasoning=2000, output=12000))

    def test_an_unreadable_answer_that_was_not_cut_is_left_to_the_parse(self):
        self.bf._refuse_empty_answer("cold-reader", "CH-0008", answer(FRAGMENT, "stop", reasoning=34621, output=0))


class ScriptedReviews:
    """Answers each review half from a script of 'cut', 'garbled' or 'ok' per ask; then 'ok'."""

    def __init__(self, script):
        self.script = {key: list(values) for key, values in script.items()}
        self.calls = []

    def __call__(self, role, envelope, attempt_dir, **kwargs):
        key = RoleProvider._key(self, role, envelope)
        self.calls.append(key)
        payload = envelope["payload"]
        base = {
            "provider": "openrouter", "model": payload["model"], "variant": kwargs.get("variant") or payload["variant"],
            "session_id": f"ses-{len(self.calls)}", "cost": 0.01, "latency_ms": 1,
        }
        planned = self.script.get(key) or []
        step = planned.pop(0) if planned else "ok"
        if step == "cut":
            return {**base, "text": FRAGMENT, "finish": "length", "tokens": {"input": 15000, "output": 0, "reasoning": 34621}}
        if step == "garbled":
            return {**base, "text": "I read the chapter and", "finish": "stop", "tokens": {"input": 15000, "output": 40}}
        value = {"findings": []}
        if role == "cold-reader":
            value = cold_answer()
        elif role == "technical-editor":
            value = {"verified": True, "findings": [], "consequences": []}
        elif role == "reviser":
            value = {"prose_markdown": prose(), "beat_map": [{"beat": "Find signal", "evidence": "found"}],
                     "consequences": [], "dispositions": [], "reader_state": "The signal exists and Mara knows it."}
        return {**base, "text": json.dumps(value), "finish": "stop", "tokens": {"input": 15000, "output": 400}}


class ReviewAskedAgainTests(unittest.TestCase):
    setUp = test_review.ReviewTests.setUp

    def close(self, provider):
        try:
            self.bf.review_and_close_chapter(self.project, self.book, "CH-0001", provider=provider)
        except self.bf.BookForgeError as stopped:
            return stopped
        return None

    def test_a_cold_reader_cut_at_its_ceiling_is_asked_again_and_the_chapter_closes(self):
        provider = ScriptedReviews({"cold-reader": ["cut"]})
        self.assertIsNone(self.close(provider))
        self.assertEqual(collections.Counter(provider.calls)["cold-reader"], 2)

    def test_an_unreadable_contract_review_is_asked_again_on_a_fresh_claim_and_the_chapter_closes(self):
        provider = ScriptedReviews({"technical-contract": ["garbled"]})
        self.assertIsNone(self.close(provider))
        self.assertEqual(collections.Counter(provider.calls)["technical-contract"], 2)
        plan = json.loads((self.project / ".book-forge" / "plan.json").read_text())
        task = f"REVIEW-TECHC-{self.book}-CH-0001"
        attempts = [row for row in plan["attempts"] if row.get("task") == task]
        self.assertGreaterEqual(len(attempts), 2, "the unreadable answer keeps its own attempt")

    def test_a_review_unreadable_on_every_ask_still_stops_with_its_task_settled(self):
        provider = ScriptedReviews({"cold-reader": ["garbled"] * self_asks()})
        stopped = self.close(provider)
        self.assertIsInstance(stopped, self.bf.MalformedAnswer)
        plan = json.loads((self.project / ".book-forge" / "plan.json").read_text())
        state = next(row["state"] for row in plan["tasks"] if row["id"] == f"REVIEW-COLD-{self.book}-CH-0001")
        self.assertIn(state, {"pending", "failed"})


def self_asks():
    return load_module().MALFORMED_ANSWER_ASKS


if __name__ == "__main__":
    unittest.main()
