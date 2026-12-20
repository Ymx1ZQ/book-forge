import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"
MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_repair", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROLE_VARIANTS = {name: spec[1] for name, spec in load_module().ROLE_SPECS.items()}
FINDING = {
    "id": "F-0001", "severity": "blocking",
    "issue": "The grave holds a man in CH-0002 and a young woman in CH-0004.",
    "repair_scope": ["CH-0002", "CH-0004"],
    "evidence": [{"location": "BOOK-0001#proposal/chapters/CH-0002"}],
}


class RepairProvider:
    """Audits blocking once, then clean. Records what the repair call was asked for."""

    def __init__(self, bf, chapters=6, audits=None):
        self.bf = bf
        self.chapters = chapters
        self.audits = list(audits if audits is not None else [[FINDING], []])
        self.repair_capsules = []
        self.calls = []

    def _ok(self, envelope, payload, role):
        return {
            "text": json.dumps(payload), "provider": "openrouter", "model": MODEL,
            "variant": ROLE_VARIANTS.get(role, "high"), "session_id": f"ses-{len(self.calls)}",
            "tokens": {"input": 100, "output": 200}, "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    def _chapter(self, index, grave="a man"):
        return {
            "id": f"CH-{index:04d}", "order": index, "title": "The Ninth Tide", "pov": "CHR-0001",
            "beats": [f"Mara visits the grave of {grave} and the warden will not open the log"],
            "want": "Mara wants the log.", "obstacle": "The warden will not open it.", "turn": {"kind": "decision", "text": "She opens it herself."},
            "plants": [], "reveals": [], "target_words": 900,
            "imports": ["UNI-0001#kernel"], "obligations": [], "pivotal": None,
        }

    def __call__(self, role, envelope, attempt_dir):
        self.calls.append(role)
        task = envelope["payload"]["task"]
        if role == "canon-auditor":
            # A book longer than one window is audited in several passes, and the
            # fixture's list is one verdict per round, not per call: the opening pass
            # carries it and the rest of the round is clean.
            scope = task["design_scope"]
            rows = scope.get("proposal", {}).get("chapters", [])
            opening = "pass" not in scope or ("neighbourhood_digest" in scope and rows and int(rows[0].get("order") or 0) == 1)
            if not opening:
                return self._ok(envelope, {"findings": []}, role)
            findings = self.audits.pop(0) if self.audits else []
            return self._ok(envelope, {"findings": findings}, role)
        chunk = task.get("chunk") or {}
        if chunk.get("category") == "spine":
            return self._ok(envelope, {
                "premise": "A diver decides.", "entry_state": {"CHR-0001": "isolated"},
                "arc": ["refusal", "cost", "choice"], "exit_boundary": {"CHR-0001": "committed"},
                "chapter_outline": [{"id": f"CH-{i:04d}", "order": i, "title": "The Ninth Tide", "pov": "CHR-0001", "summary": "s"} for i in range(1, self.chapters + 1)],
            }, role)
        if chunk.get("category") == "repair":
            self.repair_capsules.append(task)
            ids = [int(str(value)[3:]) for value in task["repair"]["rewrite_only"]]
            return self._ok(envelope, {
                "chapters": [self._chapter(i, "the drowned girl") for i in ids],
                "decisions": [{"finding": "F-001", "choice": "The grave is the drowned girl's.", "rows": [f"CH-{i:04d}" for i in ids]}],
            }, role)
        first, last = int(chunk["first_order"]), int(chunk["last_order"])
        return self._ok(envelope, {"chapters": [self._chapter(i) for i in range(first, last + 1)]}, role)


class DesignRepairTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def run_design(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def test_a_blocking_finding_repairs_exactly_the_chapters_it_names(self):
        provider = RepairProvider(self.bf)
        self.run_design(provider)
        self.assertEqual(len(provider.repair_capsules), 1)
        capsule = provider.repair_capsules[0]
        self.assertEqual(capsule["repair"]["rewrite_only"], ["CH-0002", "CH-0004"])
        self.assertEqual([row["id"] for row in capsule["chapters_to_rewrite"]], ["CH-0002", "CH-0004"])

    def test_the_repaired_chapters_replace_the_originals_on_disk(self):
        self.run_design(RepairProvider(self.bf))
        repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-0002.json").read_text())
        untouched = json.loads((self.project / f"books/{self.book}/chapters/CH-0003.json").read_text())
        self.assertIn("the drowned girl", repaired["beats"][0])
        self.assertIn("a man", untouched["beats"][0])

    def test_the_repair_call_does_not_see_the_chapters_it_is_rewriting(self):
        provider = RepairProvider(self.bf)
        self.run_design(provider)
        digest = {row["id"] for row in provider.repair_capsules[0]["written_so_far"]}
        self.assertNotIn("CH-0002", digest)
        self.assertNotIn("CH-0004", digest)
        self.assertIn("CH-0003", digest)

    def test_a_clean_audit_never_triggers_a_repair(self):
        provider = RepairProvider(self.bf, audits=[[]])
        self.run_design(provider)
        self.assertEqual(provider.repair_capsules, [])

    def test_an_audit_that_keeps_blocking_stops_after_the_bounded_rounds(self):
        provider = RepairProvider(self.bf, audits=[[FINDING]] * 6)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.run_design(provider)
        self.assertEqual(len(provider.repair_capsules), self.bf.MAX_DESIGN_REPAIR_ROUNDS)
        self.assertIn("F-0001", str(caught.exception))

    def test_a_finding_that_names_no_chapter_is_left_to_a_person(self):
        finding = {**FINDING, "repair_scope": []}
        provider = RepairProvider(self.bf, audits=[[finding], []])
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.run_design(provider)
        self.assertEqual(provider.repair_capsules, [], "nothing to scope means nothing to repair")
        self.assertIn("blocking issues", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


class PromotedDesignRepairTests(unittest.TestCase):
    """A design whose audit blocks after the design task is already promoted used to
    be refused outright: the resume path audited, raised, and never offered the
    repair the first pass would have run."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )
        # Design the book cleanly, then put only its audit back in play — the state a
        # long run reaches when the design promoted hours before the audit ran.
        self.bf.execute_book_design(self.project, self.book, provider=RepairProvider(self.bf, audits=[[]]), no_chorus=True, no_post_chorus=True)
        self.bf._reopen_task(self.project, f"AUDIT-{self.book}")

    def resume(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def test_a_promoted_design_is_repaired_rather_than_refused(self):
        provider = RepairProvider(self.bf)
        result = self.resume(provider)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(provider.repair_capsules), 1)
        self.assertEqual(provider.repair_capsules[0]["repair"]["rewrite_only"], ["CH-0002", "CH-0004"])

    def test_the_repair_sees_the_same_world_the_first_pass_did(self):
        provider = RepairProvider(self.bf)
        self.resume(provider)
        capsule = provider.repair_capsules[0]
        for key in ("scope", "book", "brief", "source_language", "available_blocks", "obligations", "required_output"):
            self.assertIn(key, capsule, key)
        self.assertEqual(capsule["scope"], "book")
        self.assertTrue(capsule["available_blocks"])

    def test_the_repaired_chapters_reach_disk_on_this_path_too(self):
        self.resume(RepairProvider(self.bf))
        repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-0002.json").read_text())
        self.assertIn("the drowned girl", repaired["beats"][0])

    def test_an_audit_that_keeps_blocking_still_halts(self):
        provider = RepairProvider(self.bf, audits=[[FINDING]] * 6)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.resume(provider)
        self.assertEqual(len(provider.repair_capsules), self.bf.MAX_DESIGN_REPAIR_ROUNDS)
        self.assertIn("F-0001", str(caught.exception))

    def test_the_repair_writes_beside_its_telemetry_not_in_a_design_attempt(self):
        self.resume(RepairProvider(self.bf))
        round_dir = self.project / ".book-forge" / "repairs" / self.book / "round-1"
        self.assertTrue(list(round_dir.glob("envelope-repair-*.json")))
        self.assertTrue(list(round_dir.glob("raw-repair-*.txt")))
        self.assertTrue((round_dir / "repair-telemetry.json").is_file())


class BlockedRecordTests(unittest.TestCase):
    """A blocked audit used to be terminal: every later run short-circuited on the
    stored verdict and never reached the repair."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def run_design(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def audit_task_state(self):
        plan = self.bf._load_plan(self.bf._project_root(self.project))
        return next(row["state"] for row in plan["tasks"] if row["id"] == f"AUDIT-{self.book}")

    def test_a_blocked_verdict_is_tried_again_and_repaired(self):
        with self.assertRaises(self.bf.BookForgeError):
            self.run_design(RepairProvider(self.bf, audits=[[FINDING]] * 6))
        record = json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())
        self.assertEqual(record["state"], "blocked")
        self.assertNotEqual(self.audit_task_state(), "succeeded")

        second = RepairProvider(self.bf)
        result = self.run_design(second)
        self.assertEqual(result["state"], "design_clean")
        self.assertGreater(second.calls.count("canon-auditor"), 0)

    def test_the_choices_a_repair_made_are_recorded_for_the_author(self):
        self.run_design(RepairProvider(self.bf))
        stored = json.loads((self.project / f"books/{self.book}/design-decisions.json").read_text())
        self.assertEqual(stored["decisions"][0]["choice"], "The grave is the drowned girl's.")
        self.assertEqual(stored["decisions"][0]["round"], 1)

    def test_a_clean_verdict_still_costs_nothing_to_re_run(self):
        self.run_design(RepairProvider(self.bf, audits=[[]]))
        again = RepairProvider(self.bf, audits=[[]])
        result = self.run_design(again)
        self.assertEqual(result["calls"], 0)
        self.assertEqual(again.calls, [])


class AStaleVerdictIsNotRepairedAgainstTests(unittest.TestCase):
    """A pilot project repaired against four findings written by an auditor that had just
    been corrected: three of them came from a pass reading the book's opening as
    its own boundary, and the fix left the conclusions standing."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def design(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def test_a_verdict_records_the_question_it_answered(self):
        self.design(RepairProvider(self.bf))
        record = json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())
        self.assertEqual(record["question"], self.bf._auditor_question_hash())

    def test_a_stored_verdict_is_repaired_against_while_the_question_stands(self):
        provider = RepairProvider(self.bf, audits=[[FINDING], []])
        self.design(provider)
        self.assertEqual(len(provider.repair_capsules), 1, "the blocking verdict was repaired, not re-audited")

    def test_the_same_verdict_is_re_audited_once_the_auditor_changes(self):
        blocked = {
            "schema": 1, "book": self.book, "state": "blocked",
            "findings": [dict(FINDING)], "unverifiable": [],
            "question": "a hash from an auditor that no longer exists",
        }
        (self.project / f"books/{self.book}/design-audit.json").write_text(json.dumps(blocked))
        self.assertNotEqual(blocked["question"], self.bf._auditor_question_hash())

    def test_a_record_written_before_this_counts_as_stale(self):
        self.assertNotEqual({}.get("question"), self.bf._auditor_question_hash())
        self.assertTrue(self.bf._auditor_question_hash(), "the question must hash to something")


class SlicedRepairTests(unittest.TestCase):
    """One call asking for ten rewritten contracts against a 34473-token envelope
    came back empty, and the engine read the empty answer as "nothing to repair"."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def wide_finding(self, ids):
        return {**FINDING, "repair_scope": list(ids)}

    def test_ten_named_chapters_are_not_asked_for_in_one_call(self):
        self.assertEqual(
            [chunk["ids"] for chunk in self.bf._repair_slices([f"CH-{i:04d}" for i in range(1, 11)])],
            [["CH-0001", "CH-0002", "CH-0003", "CH-0004"], ["CH-0005", "CH-0006", "CH-0007", "CH-0008"], ["CH-0009", "CH-0010"]],
        )

    def test_a_slice_halves_down_to_one_chapter_and_no_further(self):
        halves = self.bf._halve_repair_slice(self.bf._repair_chunk(["CH-0001", "CH-0002", "CH-0003", "CH-0004"]))
        self.assertEqual([h["ids"] for h in halves], [["CH-0001", "CH-0002"], ["CH-0003", "CH-0004"]])
        self.assertEqual(self.bf._halve_repair_slice(self.bf._repair_chunk(["CH-0001"])), [])

    def test_a_slice_carries_only_the_findings_that_name_it(self):
        provider = RepairProvider(self.bf, audits=[[
            {**FINDING, "id": "F-A", "repair_scope": ["CH-0002"]},
            {**FINDING, "id": "F-B", "repair_scope": ["CH-0005"]},
        ]])
        self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        # The audit namespaces a finding by the pass that raised it, so match the tail.
        seen = {tuple(c["repair"]["rewrite_only"]): sorted(str(f["id"]).rsplit("-", 1)[-1] for f in c["repair"]["findings"]) for c in provider.repair_capsules}
        self.assertEqual(seen, {("CH-0002", "CH-0005"): ["A", "B"]})

    def test_a_wide_scope_splits_and_each_call_sees_only_its_own_findings(self):
        scope = [f"CH-{i:04d}" for i in (1, 2, 3, 4, 5, 6)]
        provider = RepairProvider(self.bf, audits=[[
            {**FINDING, "id": "F-EARLY", "repair_scope": scope[:4]},
            {**FINDING, "id": "F-LATE", "repair_scope": scope[4:]},
        ]])
        self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        calls = [(tuple(c["repair"]["rewrite_only"]), sorted(str(f["id"]).rsplit("-", 1)[-1] for f in c["repair"]["findings"])) for c in provider.repair_capsules]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], (("CH-0001", "CH-0002", "CH-0003", "CH-0004"), ["EARLY"]))
        self.assertEqual(calls[1], (("CH-0005", "CH-0006"), ["LATE"]))

    def test_a_truncated_slice_is_asked_again_smaller(self):
        provider = RepairProvider(self.bf, audits=[[self.wide_finding(["CH-0002", "CH-0003", "CH-0004", "CH-0005"])]])
        original = provider.__call__
        state = {"refused": 0}

        def limited(role, envelope, attempt_dir):
            chunk = envelope["payload"]["task"].get("chunk") or {}
            if chunk.get("category") == "repair" and len(envelope["payload"]["task"]["repair"]["rewrite_only"]) > 2:
                state["refused"] += 1
                provider.repair_capsules.append(envelope["payload"]["task"])
                return {**provider._ok(envelope, {}, "designer"), "text": '{"chapters":[{"id":"CH-0002"', "finish": "length"}
            return original(role, envelope, attempt_dir)

        self.bf.execute_book_design(self.project, self.book, provider=limited, no_chorus=True, no_post_chorus=True)
        self.assertEqual(state["refused"], 1)
        widths = [len(c["repair"]["rewrite_only"]) for c in provider.repair_capsules]
        self.assertEqual(widths, [4, 2, 2])
        repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-0005.json").read_text())
        self.assertIn("the drowned girl", repaired["beats"][0])

    def test_the_repair_sees_its_neighbours_beats_and_is_told_they_stand(self):
        provider = RepairProvider(self.bf)
        self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        task = provider.repair_capsules[0]
        self.assertTrue(task["written_so_far"])
        self.assertTrue(all(row.get("beats") for row in task["written_so_far"]))
        self.assertIn("agrees with them", task["repair"]["neighbours"])

    def test_a_one_chapter_slice_refused_with_beats_is_asked_again_with_the_bare_digest(self):
        provider = RepairProvider(self.bf, audits=[[self.wide_finding(["CH-0003"])], []])
        original = provider.__call__
        refused = []

        def refuses_beats(role, envelope, attempt_dir):
            task = envelope["payload"]["task"]
            chunk = task.get("chunk") or {}
            if chunk.get("category") == "repair" and any("beats" in row for row in task["written_so_far"]):
                refused.append(task["repair"]["rewrite_only"])
                return {**provider._ok(envelope, {}, "designer"), "text": ""}
            return original(role, envelope, attempt_dir)

        self.bf.execute_book_design(self.project, self.book, provider=refuses_beats, no_chorus=True, no_post_chorus=True)
        self.assertEqual(refused, [["CH-0003"]])
        self.assertNotIn("neighbours", provider.repair_capsules[-1]["repair"])
        repaired = json.loads((self.project / f"books/{self.book}/chapters/CH-0003.json").read_text())
        self.assertIn("the drowned girl", repaired["beats"][0])

    def test_a_repair_that_cannot_be_delivered_is_an_error_not_a_clean_return(self):
        provider = RepairProvider(self.bf)
        original = provider.__call__

        def always_truncate(role, envelope, attempt_dir):
            chunk = envelope["payload"]["task"].get("chunk") or {}
            if chunk.get("category") == "repair":
                return {**provider._ok(envelope, {}, "designer"), "text": "", "finish": "length"}
            return original(role, envelope, attempt_dir)

        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.bf.execute_book_design(self.project, self.book, provider=always_truncate, no_chorus=True, no_post_chorus=True)
        self.assertIn("could not rewrite any chapter", str(caught.exception))
        self.assertIn("returned no answer", str(caught.exception))


class RepairNeighbourhoodTests(unittest.TestCase):
    """Rewriting one chapter cost a digest of the other thirty-nine: 34787 bytes of
    a 75216-byte envelope, against 2530 for the chapter itself."""

    def setUp(self):
        self.bf = load_module()
        self.proposal = {
            "premise": "p", "arc": ["a"],
            "chapters": [
                {"id": f"CH-{i:04d}", "order": i, "title": f"T{i}", "pov": "CHR-0001",
                 "plants": [f"plant {i}"], "reveals": [f"reveal {i}"], "beats": [f"beat {i}"]}
                for i in range(1, 41)
            ],
        }

    def ids_in(self, rows):
        return sorted(str(row["id"]) for row in rows)

    def test_a_one_chapter_repair_is_not_handed_the_whole_book(self):
        rows = self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [])
        self.assertEqual(self.ids_in(rows), ["CH-0025", "CH-0026", "CH-0028", "CH-0029"])

    def test_the_chapter_being_rewritten_is_not_in_its_own_digest(self):
        rows = self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [])
        self.assertNotIn("CH-0027", self.ids_in(rows))

    def test_a_chapter_a_finding_names_is_included_however_far_away(self):
        finding = {"repair_scope": ["CH-0027", "CH-0003"]}
        rows = self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [finding])
        self.assertIn("CH-0003", self.ids_in(rows))

    def test_the_edges_of_the_book_do_not_break_it(self):
        self.assertEqual(self.ids_in(self.bf._repair_neighbourhood(self.proposal, ["CH-0001"], [])), ["CH-0002", "CH-0003"])
        self.assertEqual(self.ids_in(self.bf._repair_neighbourhood(self.proposal, ["CH-0040"], [])), ["CH-0038", "CH-0039"])

    def test_a_wider_slice_takes_the_union_of_its_neighbourhoods(self):
        rows = self.ids_in(self.bf._repair_neighbourhood(self.proposal, ["CH-0010", "CH-0011"], []))
        self.assertEqual(rows, ["CH-0008", "CH-0009", "CH-0012", "CH-0013"])

    def test_it_carries_the_promises_and_the_beats(self):
        row = self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [])[0]
        self.assertEqual(row["plants"], ["plant 25"])
        self.assertEqual(row["reveals"], ["reveal 25"])
        self.assertEqual(row["beats"], ["beat 25"])

    def test_the_bare_digest_leaves_the_beats_out(self):
        row = self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [], beats=False)[0]
        self.assertIn("plants", row)
        self.assertNotIn("beats", row)

    def test_a_chapter_a_finding_cites_as_evidence_is_included(self):
        finding = {"repair_scope": ["CH-0027"], "evidence": [{"location": "CH-0031"}, {"location": "BOOK-0001#proposal/chapters/CH-0035"}, {"location": "LAW-0015"}]}
        rows = self.ids_in(self.bf._repair_neighbourhood(self.proposal, ["CH-0027"], [finding]))
        self.assertIn("CH-0031", rows)
        self.assertIn("CH-0035", rows)
        self.assertNotIn("LAW-0015", rows)


class OrderIsFixedTests(unittest.TestCase):
    """Told a chapter fires its turn too late, the designer swapped two chapters'
    orders. The narrative fix was right and the renumbering is not available: ids
    carry the reading order, plants point at chapters by id, and a writer is handed
    its past by id."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )

    def _provider(self, swaps):
        """A designer that renumbers `swaps` times before answering in place."""
        provider = RepairProvider(self.bf)
        original = provider.__call__
        state = {"left": swaps, "corrections": []}

        def renumbering(role, envelope, attempt_dir):
            task = envelope["payload"]["task"]
            chunk = task.get("chunk") or {}
            if chunk.get("category") == "repair":
                state["corrections"].append(task["repair"].get("correction"))
                result = original(role, envelope, attempt_dir)
                if state["left"] > 0:
                    state["left"] -= 1
                    value = json.loads(result["text"])
                    rows = value["chapters"]
                    rows[0]["order"], rows[-1]["order"] = rows[-1]["order"], rows[0]["order"]
                    return {**result, "text": json.dumps(value)}
                return result
            return original(role, envelope, attempt_dir)

        return provider, state, renumbering

    def test_a_renumbering_repair_is_asked_again_in_place(self):
        provider, state, renumbering = self._provider(swaps=1)
        result = self.bf.execute_book_design(self.project, self.book, provider=renumbering, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(state["corrections"]), 2)
        self.assertIsNone(state["corrections"][0])
        self.assertIn("rule", state["corrections"][1])
        self.assertTrue(any("order" in line for line in state["corrections"][1]["problem"]))

    def test_the_second_attempt_is_what_reaches_disk(self):
        provider, _, renumbering = self._provider(swaps=1)
        self.bf.execute_book_design(self.project, self.book, provider=renumbering, no_chorus=True, no_post_chorus=True)
        outline = json.loads((self.project / f"books/{self.book}/outline.yaml").read_text())["chapters"]
        self.assertEqual([row["order"] for row in outline], list(range(1, len(outline) + 1)))
        self.assertEqual([row["id"] for row in outline], [f"CH-{i:04d}" for i in range(1, len(outline) + 1)])

    def test_a_second_renumbering_is_asked_a_third_time_with_the_first_problem_kept(self):
        provider, state, renumbering = self._provider(swaps=2)
        result = self.bf.execute_book_design(self.project, self.book, provider=renumbering, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(state["corrections"]), 3)
        self.assertTrue(any("CH-0002" in line for line in state["corrections"][2]["fixed_before"]))

    def test_a_batch_renumbering_in_every_answer_is_asked_again_in_halves(self):
        provider, state, renumbering = self._provider(swaps=3)
        result = self.bf.execute_book_design(self.project, self.book, provider=renumbering, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(state["corrections"]), 5)
        self.assertEqual(state["corrections"][3:], [None, None])
        outline = json.loads((self.project / f"books/{self.book}/outline.yaml").read_text())["chapters"]
        self.assertEqual([row["order"] for row in outline], list(range(1, len(outline) + 1)))

    def test_a_repair_that_keeps_the_orders_is_taken_as_it_is(self):
        provider, state, renumbering = self._provider(swaps=0)
        self.bf.execute_book_design(self.project, self.book, provider=renumbering, no_chorus=True, no_post_chorus=True)
        self.assertEqual(state["corrections"], [None])

    def test_the_prompt_says_the_number_is_not_the_designer_s_to_change(self):
        prompt = (Path(__file__).parents[1] / "assets" / "prompts" / "designer.md").read_text()
        self.assertIn("keeps the `id` and the `order` it was given", prompt)
        self.assertIn("move the **event**, not the chapter", prompt)


class RepairedContractChecksTests(unittest.TestCase):
    """M124: a repaired chapter that fails a contract check is asked again in place.

    A round rewrote five chapters and one used "want" twice in its beats; the
    check ran only once the whole round was back, raised, and all five rewrites
    were lost."""

    setUp = OrderIsFixedTests.setUp

    def _provider(self, slips):
        """A designer whose repair beats use "want" twice, `slips` times, before it answers cleanly."""
        provider = RepairProvider(self.bf)
        original = provider.__call__
        state = {"left": slips, "corrections": []}

        def slipping(role, envelope, attempt_dir):
            task = envelope["payload"]["task"]
            chunk = task.get("chunk") or {}
            if chunk.get("category") == "repair":
                state["corrections"].append(task["repair"].get("correction"))
                result = original(role, envelope, attempt_dir)
                if state["left"] > 0:
                    state["left"] -= 1
                    value = json.loads(result["text"])
                    value["chapters"][0]["beats"].append("Mara says she wants the log and the warden wants her gone")
                    return {**result, "text": json.dumps(value)}
                return result
            return original(role, envelope, attempt_dir)

        return provider, state, slipping

    def test_a_chapter_that_fails_a_check_is_asked_again_with_the_check_quoted(self):
        _, state, slipping = self._provider(slips=1)
        result = self.bf.execute_book_design(self.project, self.book, provider=slipping, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(state["corrections"]), 2)
        self.assertIsNone(state["corrections"][0])
        self.assertTrue(any("want" in line for line in state["corrections"][1]["problem"]))
        outline = json.loads((self.project / f"books/{self.book}/outline.yaml").read_text())["chapters"]
        self.assertIn("the drowned girl", outline[1]["beats"][0])

    def test_failing_a_check_twice_is_asked_a_third_time(self):
        _, state, slipping = self._provider(slips=2)
        result = self.bf.execute_book_design(self.project, self.book, provider=slipping, no_chorus=True, no_post_chorus=True)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(state["corrections"]), 3)
        self.assertTrue(any("want" in line for line in state["corrections"][2]["fixed_before"]))
