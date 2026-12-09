"""M137: the universe repair asks for its rows in slices, and re-asks an answer that spent its ceiling."""
import copy
import json
import unittest

from test_universe_repair_creates_rows import Fixture
from test_universe_cast_budget import row


def pairs(ids):
    return [
        {"id": f"F-{n:03d}", "severity": "blocking", "issue": "x", "repair_scope": [ids[i], ids[i + 1]]}
        for n, i in enumerate(range(0, len(ids), 2), 1)
    ]


class SliceShapeTests(Fixture):
    def test_fourteen_paired_rows_are_three_slices_with_each_pair_together(self):
        ids = [f"CHR-{n:04d}" for n in range(3, 17)]
        slices = self.bf._universe_repair_slices(pairs(ids), ids, set())
        self.assertEqual([len(part) for part in slices], [6, 6, 2])
        for finding in pairs(ids):
            self.assertTrue(any(set(finding["repair_scope"]) <= set(part) for part in slices))

    def test_a_finding_wider_than_a_slice_gets_a_slice_of_its_own(self):
        wide = [f"CHR-{n:04d}" for n in range(3, 11)]
        findings = [{"id": "F-1", "repair_scope": wide}, {"id": "F-2", "repair_scope": ["CHR-0011"]}]
        self.assertEqual(self.bf._universe_repair_slices(findings, [*wide, "CHR-0011"], set()), [wide, ["CHR-0011"]])

    def test_rows_to_create_go_first_in_a_slice_of_their_own(self):
        findings = [{"id": "F-1", "repair_scope": ["CHR-0003"]}, {"id": "F-2", "repair_scope": ["CHR-0025"]}]
        slices = self.bf._universe_repair_slices(findings, ["CHR-0003", "CHR-0025"], {"CHR-0025"})
        self.assertEqual(slices, [["CHR-0025"], ["CHR-0003"]])


class SlicedRoundTests(Fixture):
    def setUp(self):
        super().setUp()
        self.audits = 0

        def audit(*args, **kwargs):
            self.audits += 1
            return {"state": "design_clean", "findings": []}
        self.bf._design_audit_record = audit
        self.bf._reopen_task = lambda *a, **k: None
        self.bf._forget_task_calls = lambda *a, **k: 0
        self.bf.rebuild_indexes = lambda root: {}
        self.bf._sweep_orphaned_canon = lambda root, proposal: []
        self.round_dir = self.root / ".book-forge" / "repairs" / "universe" / "round-1"

    def echo(self, empty_first=0):
        """Answers each slice with its own rows, unchanged but for a voice line."""
        rows = {value["id"]: value for value in self.proposal["characters"]}
        state = {"empty": empty_first}

        def call(role, envelope, attempt_dir, **kwargs):
            capsule = json.loads(envelope["bytes"])["task_capsule"]
            self.asked.append({**capsule, "kwargs": kwargs})
            if state["empty"]:
                state["empty"] -= 1
                return {"text": "", "tokens": {"input": 10, "output": 0, "reasoning": 9000}, "provider": "openrouter",
                        "model": "m", "variant": "high", "session_id": "s", "cost": 0, "latency_ms": 1, "finish": "length"}
            answer = {"characters": [{**rows[i], "voice": "low"} for i in capsule["repair"]["rewrite_only"]],
                      "decisions": [{"finding": "F-001", "choice": f"slice of {len(capsule['repair']['rewrite_only'])}", "rows": []}]}
            return {"text": json.dumps(answer), "tokens": {"input": 10, "output": 10}, "provider": "openrouter",
                    "model": "m", "variant": kwargs.get("variant", "high"), "session_id": "s", "cost": 0, "latency_ms": 1, "finish": "stop"}
        return call

    def repair(self, findings, runner):
        return self.bf._repair_blocked_universe(
            self.root, copy.deepcopy(self.proposal), {"state": "blocked", "findings": findings}, runner,
        )

    def test_a_wide_round_is_asked_in_slices_and_audited_once(self):
        ids = [f"CHR-{n:04d}" for n in range(3, 17)]
        (self.round_dir / "slice-9").mkdir(parents=True)
        (self.round_dir / "repair-telemetry.json").write_text("{}")
        proposal, audit = self.repair(pairs(ids), self.echo())
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual([len(capsule["repair"]["rewrite_only"]) for capsule in self.asked], [6, 6, 2])
        self.assertEqual(self.audits, 1)
        self.assertEqual(sorted(p.name for p in self.round_dir.glob("slice-*")), ["slice-1", "slice-2", "slice-3"])
        telemetry = json.loads((self.round_dir / "repair-telemetry.json").read_text())
        self.assertEqual([row["slice"] for row in telemetry["advisors"]], [1, 2, 3])
        self.assertTrue((self.round_dir / "slice-2" / "calls-repair.json").is_file())
        stored = json.loads((self.root / "universe" / "design-decisions.json").read_text())["decisions"]
        self.assertEqual(len(stored), 3)
        self.assertTrue(all(r["voice"] == "low" for r in proposal["characters"] if r["id"] in ids))
        # The second slice reads the first one's rows as rewritten canon.
        self.assertEqual(len(self.asked[1]["world"]["characters"]), len(self.proposal["characters"]) - 6)

    def test_a_narrow_round_is_one_call_in_the_round_folder(self):
        self.repair(pairs(["CHR-0003", "CHR-0004"]), self.echo())
        self.assertEqual(len(self.asked), 1)
        self.assertTrue((self.round_dir / "envelope-repair.json").is_file())
        self.assertEqual(list(self.round_dir.glob("slice-*")), [])

    def test_an_answer_that_spent_its_ceiling_is_asked_again_one_rung_lower(self):
        _, audit = self.repair(pairs(["CHR-0003", "CHR-0004"]), self.echo(empty_first=1))
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual(len(self.asked), 2)
        self.assertEqual(self.asked[0]["kwargs"], {})
        self.assertIn("variant", self.asked[1]["kwargs"])
        calls = json.loads((self.round_dir / "calls-repair.json").read_text())["calls"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["stepped_from"], self.bf._role_ladder(self.root, "designer")[0])


if __name__ == "__main__":
    unittest.main()
