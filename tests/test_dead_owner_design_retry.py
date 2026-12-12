"""M143: a design or audit claim whose process died after the provider accepted a call is retried."""
import os
import tempfile
import unittest
from pathlib import Path

from test_advance_lock import load_module

DEAD = 2 ** 22 - 1


class DeadOwnerRetryTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)

    def accepted_claim(self, task_id, role, owner=DEAD):
        self.bf.add_task(self.project, task_id, role, deps=[], priority=50, outputs=[])
        claim = self.bf.claim_task(self.project, task_id, request_hash="c" * 64)
        self.bf.mark_provider_accepted(self.project, claim["attempt"], "ses-hung")
        plan = self.bf._load_plan(self.root)
        self.bf._attempt(plan, claim["attempt"])["owner_pid"] = owner
        self.bf._save_plan(self.root, plan)
        return claim

    def states(self, claim, task_id):
        plan = self.bf._load_plan(self.root)
        task = next(row for row in plan["tasks"] if row["id"] == task_id)
        return self.bf._attempt(plan, claim["attempt"]), task

    def test_an_accepted_book_audit_with_a_dead_owner_is_asked_again(self):
        claim = self.accepted_claim("AUDIT-BOOK-0001", "canon-auditor")
        recovered = self.bf.recover_run(self.root)
        attempt, task = self.states(claim, "AUDIT-BOOK-0001")
        self.assertEqual((attempt["state"], attempt.get("resolution"), task["state"]), ("orphaned", "retry", "pending"))
        self.assertEqual(recovered["outcome_unknown"], [])
        self.assertIn(claim["attempt"], recovered["orphaned"])

    def test_an_accepted_universe_design_with_a_dead_owner_is_asked_again(self):
        claim = self.accepted_claim("DESIGN-UNI-0001", "designer")
        self.bf.recover_run(self.root)
        attempt, task = self.states(claim, "DESIGN-UNI-0001")
        self.assertEqual((attempt["state"], task["state"]), ("orphaned", "pending"))

    def test_an_accepted_draft_with_a_dead_owner_still_needs_a_person(self):
        claim = self.accepted_claim("DRAFT-BOOK-0001-CH-0001", "writer")
        recovered = self.bf.recover_run(self.root)
        attempt, task = self.states(claim, "DRAFT-BOOK-0001-CH-0001")
        self.assertEqual((attempt["state"], task["state"]), ("outcome_unknown", "outcome_unknown"))
        self.assertEqual(recovered["outcome_unknown"], [claim["attempt"]])

    def test_an_accepted_audit_whose_lease_lapsed_under_a_live_owner_is_left_as_before(self):
        claim = self.accepted_claim("AUDIT-BOOK-0001", "canon-auditor", owner=os.getpid())
        attempt, _ = self.states(claim, "AUDIT-BOOK-0001")
        self.bf.recover_run(self.root, now=float(attempt["lease_expires_at"]) + 60)
        attempt, task = self.states(claim, "AUDIT-BOOK-0001")
        self.assertEqual(attempt["state"], "outcome_unknown")

    def test_a_single_call_audit_that_hangs_after_a_session_is_a_refusal_the_next_dispatch_retries(self):
        self.bf.add_task(self.project, "AUDIT-BOOK-0001", "canon-auditor", deps=[], priority=50, outputs=[])

        def hangs(role, envelope, attempt_dir, **kwargs):
            raise self.bf.ProviderOutcomeUnknown("ses-hung", "OpenCode call for canon-auditor produced no result in 900s")

        envelope = {"hash": "d" * 64, "bytes": b"{}"}
        with self.assertRaises(self.bf.ProviderProducedNothing) as caught:
            self.bf._run_design_role(self.root, "AUDIT-BOOK-0001", "canon-auditor", envelope, hangs)
        self.assertIn("ses-hung", str(caught.exception))
        plan = self.bf._load_plan(self.root)
        self.assertEqual(next(row for row in plan["tasks"] if row["id"] == "AUDIT-BOOK-0001")["state"], "blocked")
        self.assertEqual(plan["attempts"][-1]["state"], "validation_failed")
        self.bf.recover_before_dispatch(self.root, task_id="AUDIT-BOOK-0001")
        plan = self.bf._load_plan(self.root)
        self.assertEqual(next(row for row in plan["tasks"] if row["id"] == "AUDIT-BOOK-0001")["state"], "pending")

    def test_only_a_universe_or_book_design_or_its_audit_is_retried_this_way(self):
        self.assertTrue(self.bf._is_design_pass_task("DESIGN-BOOK-0001"))
        self.assertFalse(self.bf._is_design_pass_task("DRAFT-BOOK-0001-CH-0001"))
        self.assertFalse(self.bf._is_design_pass_task("AUDIT-BOOK-0001-CH-0003"))


if __name__ == "__main__":
    unittest.main()
