"""M154: a universe repair keeps the fields an answer leaves out, and a refused slice no longer ends the run."""
import copy
import json
import unittest

from test_universe_repair_creates_rows import Fixture, load_module


def content_missing(proposal):
    return [
        {"code": "canon-row.content-missing", "severity": "blocking", "row": value["id"], "category": "characters",
         "needs": "a non-empty `summary` string"}
        for value in proposal["characters"] if not str(value.get("summary") or "").strip()
    ]


class RepairRoundFixture(Fixture):
    def setUp(self):
        super().setUp()
        self.audits = []
        self.audit_findings = []
        tiers = self.bf.validate_universe_design
        self.bf.validate_universe_design = lambda root, proposal: [*tiers(root, proposal), *content_missing(proposal)]

        def audit(*args, **kwargs):
            findings = self.audit_findings.pop(0) if self.audit_findings else []
            self.audits.append(findings)
            return {"state": "blocked" if findings else "design_clean", "findings": findings}
        self.bf._design_audit_record = audit
        self.bf._reopen_task = lambda *a, **k: None
        self.bf._forget_task_calls = lambda *a, **k: 0
        self.bf.rebuild_indexes = lambda root: {}
        self.bf._sweep_orphaned_canon = lambda root, proposal: []
        self.bf._commit_step_so_far = lambda *a, **k: None
        self.rows = {value["id"]: value for value in self.proposal["characters"]}

    def designer(self, refuse=(), how="none"):
        """Answers each slice with its rows and a new voice line, leaving out the summary.

        A slice holding an id in `refuse` is answered with no row it asked for
        (`how="none"`) or with that row's summary emptied (`how="empty"`)."""
        def call(role, envelope, attempt_dir, **kwargs):
            capsule = json.loads(envelope["bytes"])["task_capsule"]
            self.asked.append(capsule)
            scope = capsule["repair"]["rewrite_only"]
            if set(scope) & set(refuse) and how == "none":
                answer = {"characters": [{"id": "CHR-0999", "summary": "x"}]}
            else:
                rows = [{key: v for key, v in self.rows[i].items() if key != "summary"} | {"voice": "low"} for i in scope]
                if set(scope) & set(refuse):
                    rows = [value | {"summary": ""} if value["id"] in refuse else value for value in rows]
                answer = {"characters": rows, "decisions": []}
            return {"text": json.dumps(answer), "tokens": {}, "provider": "p", "model": "m", "variant": "v",
                    "session_id": "s", "cost": 0, "latency_ms": 1, "finish": "stop"}
        return call

    def repair(self, findings, runner):
        return self.bf._repair_blocked_universe(
            self.root, copy.deepcopy(self.proposal), {"state": "blocked", "findings": findings}, runner,
        )

    def round_dir(self, number=1):
        return self.root / ".book-forge" / "repairs" / "universe" / f"round-{number}"


def finding(name, ids):
    return {"id": name, "severity": "blocking", "issue": "x", "repair_scope": list(ids)}


WIDE = [f"CHR-{n:04d}" for n in range(10, 16)]


class LeftOutFieldTests(RepairRoundFixture):
    def test_a_rewritten_row_keeps_the_summary_its_answer_left_out(self):
        proposal, audit = self.repair([finding("F-1", ["CHR-0003"])], self.designer())
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual(len(self.asked), 1)
        written = next(value for value in proposal["characters"] if value["id"] == "CHR-0003")
        self.assertEqual(written["summary"], self.rows["CHR-0003"]["summary"])
        self.assertEqual(written["voice"], "low")
        self.assertIn("keeps its present text", self.asked[0]["repair"]["answer"])

    def test_a_field_the_answer_empties_is_refused_with_the_field_it_needs_and_each_answer_is_kept(self):
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.repair([finding("F-1", ["CHR-0003"])], self.designer(refuse={"CHR-0003"}, how="empty"))
        self.assertEqual(len(self.asked), self.bf.UNIVERSE_REPAIR_VALIDATION_ATTEMPTS)
        errors = self.asked[1]["repair"]["validation_errors"]
        missing = [row for row in errors if row["code"] == "canon-row.content-missing"]
        self.assertEqual([(row["row"], row["needs"]) for row in missing], [("CHR-0003", "a non-empty `summary` string")])
        self.assertIn("could not rewrite any row", str(raised.exception))
        self.assertEqual(
            sorted(p.name for p in self.round_dir().glob("raw-repair*.txt")),
            ["raw-repair-2.txt", "raw-repair-3.txt", "raw-repair.txt"],
        )
        self.assertEqual(self.audits, [], "a round that changed nothing is not audited")


class RefusedSliceTests(RepairRoundFixture):
    def test_the_slices_after_a_refused_one_are_asked_and_its_findings_go_to_the_next_round(self):
        findings = [finding("F-1", WIDE), finding("F-2", ["CHR-0003"])]
        refused_once = {"left": 1}
        designer = self.designer(refuse={"CHR-0003"})
        accept = self.designer()

        def call(role, envelope, attempt_dir, **kwargs):
            scope = json.loads(envelope["bytes"])["task_capsule"]["repair"]["rewrite_only"]
            if "CHR-0003" in scope and refused_once["left"]:
                refused_once["left"] -= 1
                return designer(role, envelope, attempt_dir, **kwargs)
            return accept(role, envelope, attempt_dir, **kwargs)

        proposal, audit = self.repair(findings, call)
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual([capsule["repair"]["rewrite_only"] for capsule in self.asked], [["CHR-0003"], WIDE, ["CHR-0003"]])
        self.assertEqual(len(self.audits), 2)
        self.assertEqual([row["id"] for row in self.asked[2]["repair"]["findings"]], ["F-2"])
        telemetry = json.loads((self.round_dir(1) / "repair-telemetry.json").read_text())
        self.assertIn("named none of the rows", telemetry["advisors"][0]["refused"])
        self.assertTrue(all(value["voice"] == "low" for value in proposal["characters"] if value["id"] in [*WIDE, "CHR-0003"]))

    def test_a_finding_refused_in_every_round_ends_the_run_with_that_finding(self):
        # Each round the auditor finds something else on the wide rows, so every round changes a row.
        self.audit_findings = [[finding("A-1", WIDE)], [finding("A-2", WIDE)], [finding("A-3", WIDE)]]
        with self.assertRaises(self.bf.BookForgeError) as raised:
            self.repair([finding("F-1", WIDE), finding("F-2", ["CHR-0003"])], self.designer(refuse={"CHR-0003"}))
        self.assertEqual(len(self.audits), self.bf.UNIVERSE_REPAIR_ROUNDS)
        self.assertIn("unrepaired", str(raised.exception))
        self.assertIn('"F-2"', str(raised.exception))
        self.assertEqual(sum("CHR-0003" in capsule["repair"]["rewrite_only"] for capsule in self.asked), 3)

    def test_a_call_with_no_answer_goes_to_the_next_round(self):
        state = {"calls": 0}
        accept = self.designer()

        def call(role, envelope, attempt_dir, **kwargs):
            state["calls"] += 1
            if state["calls"] == 1:
                raise self.bf.ProviderOutcomeUnknown("ses_1", "the clock passed")
            return accept(role, envelope, attempt_dir, **kwargs)
        findings = [finding("F-1", WIDE), finding("F-2", ["CHR-0003"])]
        _, audit = self.repair(findings, call)
        self.assertEqual(audit["state"], "design_clean")
        self.assertEqual([capsule["repair"]["rewrite_only"] for capsule in self.asked], [WIDE, ["CHR-0003"]])

    def test_a_paused_run_still_stops(self):
        def call(role, envelope, attempt_dir, **kwargs):
            raise self.bf.RunPaused("paused")
        with self.assertRaises(self.bf.RunPaused):
            self.repair([finding("F-1", ["CHR-0003"])], call)


class ValidatorNamesTheFieldTests(unittest.TestCase):
    def test_content_missing_says_what_the_row_needs(self):
        import tempfile
        from pathlib import Path

        bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        project = Path(temp.name) / "world"
        bf.init_project(project, "World", chorus_models=[])
        root = bf._project_root(project)
        proposal = {
            "kernel": [{"id": "LAW-0001"}], "eras": [], "events": [], "places": [], "factions": [],
            "characters": [{"id": "CHR-0001", "name": "A", "past": "x"}], "themes": ["t"], "style": {},
        }
        missing = {row["row"]: row["needs"] for row in bf.validate_universe_design(root, proposal)
                   if row["code"] == "canon-row.content-missing"}
        self.assertEqual(missing["CHR-0001"], "a non-empty `summary` string")
        self.assertIn("statement", missing["LAW-0001"])


if __name__ == "__main__":
    unittest.main()
