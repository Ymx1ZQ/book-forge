"""M119: a blocking finding about a later chapter does not hold back the chapters before it.

After two repair rounds the design of a 36-chapter book still blocked: each re-read
of an audit window raised blocking findings the previous read had not, each set in
different chapters between 13 and 24, so the whole-book verdict did not converge. The
drafting gate held every chapter until the whole book audited clean, so chapters 2 and
3, which no finding named, could not be drafted. A closed chapter is never rewritten by
a later repair (M113), so a chapter that comes before every chapter a finding names is
drafted from a contract that stands."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_advance import AdvanceFixture, ScriptedProvider
from test_design_gate import Provider, finding, load_module


def quietly(action, *args, **kwargs):
    with contextlib.redirect_stderr(io.StringIO()):
        return action(*args, **kwargs)


def scoped(ident, *scope):
    """A blocking finding whose `repair_scope` is exactly `scope`."""
    return {
        "id": ident, "severity": "blocking", "issue": "The harbour has two masters at once.",
        "repair_scope": list(scope), "evidence": [{"location": "BOOK-0001#proposal/premise"}],
    }


class Verdicts:
    """What a book's design audit left on disk, written by hand."""

    def blocked_on(self, *findings, question=None, design=None):
        record = {
            "schema": 1, "state": "blocked", "findings": list(findings), "unverifiable": [],
            "question": self.bf._auditor_question_hash() if question is None else question,
            "design": self.bf._audited_design(self.root, self.book) if design is None else design,
        }
        (self.project / f"books/{self.book}/design-audit.json").write_text(json.dumps(record))
        # A blocking verdict leaves its audit task due, as `_design_audit_record` does.
        self.bf._reopen_task(self.project, f"AUDIT-{self.book}")

    def close(self, *chapters):
        """Closed as a run closes them: prose on the page and `reader-state.md` holding the reader's state."""
        book = self.project / "books" / self.book
        (book / "manuscript" / "chapters").mkdir(parents=True, exist_ok=True)
        for chapter in chapters:
            (book / "manuscript" / "chapters" / f"{chapter}.md").write_text("# The Ninth Tide\n\nWritten.\n")
        state = json.loads((book / "state.yaml").read_text())
        state["closed_chapters"] = list(chapters)
        (book / "state.yaml").write_text(json.dumps(state))
        (book / "reader-state.md").write_text("# Reader State\n\nMara has opened the log.\n")

    def verdict(self):
        return json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())

    def drafted(self, chapter):
        return (self.project / f"books/{self.book}/work/{chapter}/draft.md").is_file()


class GateProject(Verdicts, unittest.TestCase):
    """A book of six chapters designed and audited clean, nothing drafted yet."""

    CHAPTERS = [f"CH-{index:04d}" for index in range(1, 7)]

    def setUp(self):
        self.bf = load_module()
        # One audit call per round, so each verdict a test scripts is one answer.
        self.bf.BOOK_AUDIT_SLICE_SIZE = 100
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        config_path = self.project / "book-forge.yaml"
        config = json.loads(config_path.read_text())
        config["chorus"] = {"enabled": False, "models": [], "synthesizer": self.bf.CHORUS_SYNTHESIZER, "style_review": {"enabled": False}}
        config_path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        self.root = self.bf._project_root(self.project)
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )
        quietly(
            self.bf.execute_book_design, self.project, self.book,
            provider=Provider(self.bf, chapters=len(self.CHAPTERS), audits=[[]]), no_chorus=True, no_post_chorus=True,
        )

    def provider(self, *audits):
        return Provider(self.bf, chapters=len(self.CHAPTERS), audits=list(audits))

    def held(self):
        return [chapter for chapter in self.CHAPTERS if self.bf._design_blocks_drafting(self.root, self.book, chapter)]


class TheRuleTests(GateProject):
    def test_a_clean_verdict_from_todays_auditor_holds_nothing(self):
        self.assertEqual(self.held(), [])
        self.assertEqual(self.bf._drafting_holds(self.root, self.book), {})

    def test_a_finding_holds_the_chapter_it_names_and_every_one_after_it(self):
        self.blocked_on(finding("CH-0004"))
        self.assertEqual(self.held(), ["CH-0004", "CH-0005", "CH-0006"])
        self.assertEqual(
            self.bf._drafting_holds(self.root, self.book),
            {"CH-0004": ["F-0001"], "CH-0005": ["F-0001"], "CH-0006": ["F-0001"]},
        )

    def test_each_chapter_is_held_by_every_finding_at_or_before_it(self):
        self.blocked_on(finding("CH-0005", "CH-0003", ident="F-0001"), finding("CH-0006", ident="F-0002"))
        holds = self.bf._drafting_holds(self.root, self.book)
        self.assertEqual(sorted(holds), ["CH-0003", "CH-0004", "CH-0005", "CH-0006"])
        self.assertEqual(holds["CH-0005"], ["F-0001"])
        self.assertEqual(holds["CH-0006"], ["F-0001", "F-0002"])

    def test_the_book_order_decides_and_not_the_id(self):
        """A reshape or an inserted chapter leaves ids out of reading order."""
        book = self.project / f"books/{self.book}"
        outline = json.loads((book / "outline.yaml").read_text())
        swap = {"CH-0002": 5, "CH-0005": 2}
        for row in outline["chapters"]:
            row["order"] = swap.get(row["id"], row["order"])
        (book / "outline.yaml").write_text(json.dumps(outline))
        for chapter, order in swap.items():
            contract = json.loads((book / "chapters" / f"{chapter}.json").read_text())
            contract["order"] = order
            (book / "chapters" / f"{chapter}.json").write_text(json.dumps(contract))
        self.blocked_on(finding("CH-0005"))
        self.assertEqual(self.held(), ["CH-0002", "CH-0003", "CH-0004", "CH-0005", "CH-0006"])

    def test_a_finding_that_names_a_timeline_row_holds_every_chapter(self):
        for scope in (["CH-0006", "EVT-0001"], ["ERA-0002"]):
            with self.subTest(scope=scope):
                self.blocked_on(scoped("F-0001", *scope))
                self.assertEqual(self.held(), self.CHAPTERS)
                self.assertEqual(self.bf._drafting_holds(self.root, self.book)["CH-0001"], ["F-0001"])

    def test_a_finding_that_names_no_chapter_of_the_book_holds_every_chapter(self):
        for scope in ([], ["CHR-0001"], ["CH-0040"]):
            with self.subTest(scope=scope):
                self.blocked_on(scoped("F-0001", *scope))
                self.assertEqual(self.held(), self.CHAPTERS)

    def test_a_finding_that_names_a_character_beside_a_chapter_holds_from_that_chapter(self):
        self.blocked_on(scoped("F-0001", "CHR-0001", "CH-0005"))
        self.assertEqual(self.held(), ["CH-0005", "CH-0006"])

    def test_a_warning_holds_nothing(self):
        warning = {**finding("CH-0001", ident="F-0002"), "severity": "warning"}
        self.blocked_on(finding("CH-0005"), warning)
        self.assertEqual(self.held(), ["CH-0005", "CH-0006"])

    def test_a_finding_about_closed_chapters_alone_holds_nothing(self):
        # M158: the design repair leaves a closed chapter as written, so the finding is the author's.
        self.close("CH-0001", "CH-0002")
        self.blocked_on(finding("CH-0002"))
        self.assertEqual(self.held(), [])

    def test_a_finding_about_a_closed_and_an_open_chapter_holds_from_the_closed_one(self):
        self.close("CH-0001", "CH-0002")
        self.blocked_on(finding("CH-0002", "CH-0004"))
        self.assertEqual(self.held(), ["CH-0002", "CH-0003", "CH-0004", "CH-0005", "CH-0006"])

    def test_every_chapter_waits_while_there_is_no_verdict_it_can_be_read_against(self):
        path = self.project / f"books/{self.book}/design-audit.json"

        def clean_and_due_again():
            path.write_text(json.dumps({
                "schema": 1, "state": "design_clean", "findings": [], "unverifiable": [],
                "question": self.bf._auditor_question_hash(), "design": self.bf._audited_design(self.root, self.book),
            }))
            self.bf._reopen_task(self.project, f"AUDIT-{self.book}")

        cases = {
            "a clean verdict whose audit is due again": clean_and_due_again,
            "no verdict": lambda: path.unlink(),
            "an earlier auditor (M116)": lambda: self.blocked_on(finding("CH-0006"), question="an-earlier-auditor"),
            "a verdict that names no auditor": lambda: self.blocked_on(finding("CH-0006"), question=""),
            "a design that has changed since": lambda: self.blocked_on(finding("CH-0006"), design="another-design"),
        }
        for name, make in cases.items():
            with self.subTest(name):
                make()
                self.assertEqual(self.held(), self.CHAPTERS)
                self.assertTrue(self.bf._design_blocks_drafting(self.root, self.book))

    def test_the_whole_book_question_is_unchanged(self):
        self.blocked_on(finding("CH-0006"))
        self.assertTrue(self.bf._design_blocks_drafting(self.root, self.book))
        self.assertTrue(self.bf._advance_needs_design(self.root, self.book))


class RunTests(GateProject):
    def test_run_drafts_the_next_chapter_without_the_design_stage_when_findings_name_only_later_ones(self):
        self.close("CH-0001")
        self.blocked_on(finding("CH-0004"))
        provider = self.provider([finding("CH-0004")])
        result = quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0002"))
        self.assertEqual(provider.calls, ["writer"])
        self.assertEqual(self.verdict()["state"], "blocked", "the verdict stands for the chapters it names")

    def test_run_says_which_later_chapters_are_still_held(self):
        self.close("CH-0001")
        self.blocked_on(finding("CH-0004"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.bf.run_next(self.project, book_id=self.book, provider=self.provider())
        self.assertIn("CH-0002", err.getvalue())
        self.assertIn("F-0001", err.getvalue())

    def test_a_held_chapter_waits_for_the_design_stage_which_repairs_every_finding(self):
        self.close("CH-0001")
        self.blocked_on(finding("CH-0002"), finding("CH-0005", ident="F-0002"))
        provider = self.provider([])
        result = quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0002"))
        repaired = {value for capsule in provider.repair_capsules for value in capsule["repair"]["rewrite_only"]}
        self.assertEqual(repaired, {"CH-0002", "CH-0005"})
        self.assertLess(provider.calls.index("designer"), provider.calls.index("writer"))
        self.assertEqual(self.verdict()["state"], "design_clean")

    def test_a_design_stage_that_leaves_only_later_findings_lets_the_chapter_be_drafted(self):
        self.close("CH-0001")
        self.blocked_on(finding("CH-0002"))
        provider = self.provider([finding("CH-0005")], [finding("CH-0005")])
        result = quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0002"))
        self.assertEqual(self.verdict()["state"], "blocked")
        self.assertEqual([row["repair_scope"] for row in self.verdict()["findings"]], [["CH-0005"]])

    def test_a_chapter_the_design_stage_cannot_release_is_not_drafted_and_the_findings_are_named(self):
        self.close("CH-0001")
        self.blocked_on(finding("CH-0002"))
        provider = self.provider(*[[finding("CH-0002")]] * 3)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertNotIn("writer", provider.calls)
        self.assertIn("designer", provider.calls)
        self.assertIn("CH-0002", str(caught.exception))
        self.assertIn("F-0001", str(caught.exception))
        self.assertFalse(self.drafted("CH-0002"))

    def test_a_design_stage_that_stops_says_why_before_the_released_chapter_is_drafted(self):
        """M124: the stage failed after its audit released the chapter, and `run` drafted in silence."""
        self.close("CH-0001")
        self.blocked_on(finding("CH-0002"))

        def stops(project, book_id, provider=None, **kwargs):
            self.blocked_on(finding("CH-0005"))
            raise self.bf.BookForgeError("Repaired design has blocking findings: CH-0005 uses want 2 times in its beats")

        self.bf.execute_book_design = stops
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = self.bf.run_next(self.project, book_id=self.book, provider=self.provider())
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0002"))
        self.assertIn("the design stage stopped: Repaired design has blocking findings", err.getvalue())

    def test_a_pivotal_chapter_no_finding_holds_goes_to_its_own_workflow(self):
        pivotal = "climax"
        outline_path = self.project / f"books/{self.book}/outline.yaml"
        outline = json.loads(outline_path.read_text())
        next(row for row in outline["chapters"] if row["id"] == "CH-0002")["pivotal"] = pivotal
        outline_path.write_text(json.dumps(outline))
        contract_path = self.project / f"books/{self.book}/chapters/CH-0002.json"
        contract = json.loads(contract_path.read_text())
        contract["pivotal"] = pivotal
        contract_path.write_text(json.dumps(contract))
        produced = []
        self.bf.produce_pivotal_chapter = lambda root, book, chapter, provider=None: produced.append(chapter) or {"state": "pivotal"}
        self.close("CH-0001")
        self.blocked_on(finding("CH-0004"))
        provider = self.provider()
        self.assertEqual(quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider), {"state": "pivotal"})
        self.assertEqual((produced, provider.calls), (["CH-0002"], []))

        self.blocked_on(finding("CH-0002"))
        with self.assertRaises(self.bf.BookForgeError):
            quietly(self.bf.run_next, self.project, book_id=self.book, provider=self.provider(*[[finding("CH-0002")]] * 3))
        self.assertEqual(produced, ["CH-0002"], "a held pivotal chapter waits like any other")

    def test_a_closed_chapters_style_recheck_runs_whatever_the_design_holds(self):
        rechecked = []
        self.bf._closed_style_pending = lambda root, book, chapter: chapter == "CH-0001"
        self.bf.recheck_style_closed_chapter = lambda root, book, chapter, contract, runner: rechecked.append(chapter) or {"state": "style_clean"}
        self.close("CH-0001")
        self.blocked_on(finding("CH-0006"), question="an-earlier-auditor")
        provider = self.provider()
        self.assertEqual(quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider), {"state": "style_clean"})
        self.assertEqual((rechecked, provider.calls), (["CH-0001"], []))


class DraftChapterTests(GateProject):
    def test_a_chapter_before_every_named_one_is_drafted(self):
        self.blocked_on(finding("CH-0004"))
        provider = self.provider()
        self.assertEqual(quietly(self.bf.draft_chapter, self.project, self.book, "CH-0003", provider=provider)["state"], "drafted")
        self.assertEqual(provider.calls, ["writer"])

    def test_a_chapter_after_a_named_one_waits_for_the_design_stage(self):
        self.blocked_on(finding("CH-0002"))
        provider = self.provider(*[[finding("CH-0002")]] * 3)
        with self.assertRaises(self.bf.BookForgeError):
            quietly(self.bf.draft_chapter, self.project, self.book, "CH-0003", provider=provider)
        self.assertNotIn("writer", provider.calls)
        self.assertIn("designer", provider.calls)

    def test_run_task_follows_the_same_rule(self):
        self.blocked_on(finding("CH-0004"))
        provider = self.provider()
        result = quietly(self.bf.run_next, self.project, task_id=f"DRAFT-{self.book}-CH-0003", provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0003"))
        self.assertEqual(provider.calls, ["writer"])

    def test_design_book_still_asks_for_a_whole_book_clean_verdict(self):
        self.blocked_on(finding("CH-0006"))
        provider = self.provider(*[[finding("CH-0006")]] * 3)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            quietly(self.bf.execute_book_design, self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        self.assertIn("blocking", str(caught.exception))
        self.assertIn("designer", provider.calls)


class UniverseGateTests(GateProject):
    """M126: a universe audit blocked on two cards for one person stood for a month while the book was drafted on it."""

    DUPLICATE = {
        "id": "F-001", "severity": "blocking", "repair_scope": ["CHR-0009", "CHR-0101"],
        "issue": "CHR-0009 and CHR-0101 both describe the diver's mother.", "evidence": [{"location": "CHR-0101#summary"}],
    }

    def setUp(self):
        super().setUp()
        self.bf.schedule_universe_design(self.project)
        plan = self.bf._load_plan(self.root)
        for task in plan["tasks"]:
            if task["id"] in {"DESIGN-UNI-0001", "AUDIT-UNI-0001"}:
                task["state"] = "succeeded"
        self.bf._save_plan(self.root, plan)
        self.stage_calls = []

    def universe(self, state, findings=(), question=None):
        record = {
            "schema": 1, "state": state, "findings": list(findings), "unverifiable": [],
            "question": self.bf._auditor_question_hash() if question is None else question,
        }
        (self.project / "universe" / "design-audit.json").write_text(json.dumps(record))

    def stage_that_leaves(self, state, findings=(), failure=None):
        def stage(project, provider=None, **kwargs):
            self.stage_calls.append("design universe")
            self.universe(state, findings)
            if failure:
                raise self.bf.BookForgeError(failure)
            return {"state": state}
        self.bf.execute_universe_design = stage

    def test_a_blocked_universe_is_repaired_before_the_chapter_is_drafted(self):
        self.universe("blocked", [self.DUPLICATE])
        self.stage_that_leaves("design_clean")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = self.bf.run_next(self.project, book_id=self.book, provider=self.provider())
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0001"))
        self.assertEqual(self.stage_calls, ["design universe"])
        self.assertIn("the universe audit has not cleared the canon", err.getvalue())

    def test_a_universe_the_stage_cannot_clear_drafts_nothing_and_names_the_findings(self):
        self.universe("blocked", [self.DUPLICATE])
        self.stage_that_leaves("blocked", [self.DUPLICATE], failure="Independent design audit found blocking issues: [...]")
        provider = self.provider()
        with self.assertRaises(self.bf.DesignHoldsChapter) as caught:
            quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertIn("universe audit", str(caught.exception))
        self.assertIn("F-001 (CHR-0009, CHR-0101)", str(caught.exception))
        self.assertNotIn("writer", provider.calls)
        self.assertFalse(self.drafted("CH-0001"))

    def test_draft_chapter_asks_the_same_question(self):
        self.universe("blocked", [self.DUPLICATE])
        self.stage_that_leaves("blocked", [self.DUPLICATE])
        with self.assertRaises(self.bf.DesignHoldsChapter):
            quietly(self.bf.draft_chapter, self.project, self.book, "CH-0001", provider=self.provider())
        self.assertFalse(self.drafted("CH-0001"))

    def test_a_clean_verdict_from_an_earlier_auditor_is_audited_again(self):
        self.universe("design_clean", question="an earlier auditor")
        self.stage_that_leaves("design_clean")
        quietly(self.bf.run_next, self.project, book_id=self.book, provider=self.provider())
        self.assertEqual(self.stage_calls, ["design universe"])

    def test_a_clean_universe_runs_nothing(self):
        self.universe("design_clean")
        self.stage_that_leaves("blocked", [self.DUPLICATE])
        provider = self.provider()
        result = quietly(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("drafted", "CH-0001"))
        self.assertEqual((self.stage_calls, provider.calls), ([], ["writer"]))

    def test_a_universe_the_engine_did_not_design_holds_nothing(self):
        plan = self.bf._load_plan(self.root)
        plan["tasks"] = [task for task in plan["tasks"] if task["id"] not in {"DESIGN-UNI-0001", "AUDIT-UNI-0001"}]
        self.bf._save_plan(self.root, plan)
        self.stage_that_leaves("blocked", [self.DUPLICATE])
        result = quietly(self.bf.run_next, self.project, book_id=self.book, provider=self.provider())
        self.assertEqual(result["chapter"], "CH-0001")
        self.assertEqual(self.stage_calls, [])


class TimelineVerdictTests(GateProject):
    """M127: a universe repair moved an era and three events under a clean book verdict, and the verdict stood."""

    def move_the_timeline(self):
        path = self.project / "universe" / "timeline" / "events.yaml"
        events = json.loads(path.read_text())
        events["events"] = [{"id": "EVT-0001", "era": "ERA-0001", "order": 1, "name": "The Wreck", "summary": "The ferry sinks in June."}]
        path.write_text(json.dumps(events))

    def test_a_clean_verdict_records_the_timeline_it_read(self):
        self.assertEqual(self.verdict()["timeline"], self.bf._timeline_hash(self.root))

    def test_a_changed_timeline_holds_every_chapter(self):
        self.move_the_timeline()
        self.assertEqual(self.held(), self.CHAPTERS)

    def test_design_book_audits_a_clean_verdict_again_once_the_timeline_has_changed(self):
        self.move_the_timeline()
        provider = self.provider([])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)
        self.assertNotEqual(result["calls"], 0)
        self.assertIn("read a timeline that has changed since", err.getvalue())
        self.assertEqual(self.verdict()["timeline"], self.bf._timeline_hash(self.root))
        self.assertEqual(self.held(), [])

    def test_closing_a_chapter_keeps_a_clean_verdict(self):
        self.close("CH-0001")
        self.assertEqual(self.held(), [])
        provider = self.provider()
        self.assertEqual(quietly(self.bf.execute_book_design, self.project, self.book, provider=provider)["calls"], 0)
        self.assertEqual(provider.calls, [])

    def test_a_verdict_from_before_the_timeline_was_stored_is_compared_on_the_whole_design(self):
        record = self.verdict()
        del record["timeline"]
        (self.project / f"books/{self.book}/design-audit.json").write_text(json.dumps(record))
        self.assertEqual(self.held(), [])
        self.move_the_timeline()
        self.assertEqual(self.held(), self.CHAPTERS)


class GateProvider(ScriptedProvider):
    """Every role a design, its audit, its repair and a whole chapter cycle ask for.

    `audits` is one verdict per audit call; the last one repeats. A repair answers the
    chapters it is asked for as they were, so a repaired chapter still drafts."""

    def __init__(self, bf, chapters=4, audits=None):
        super().__init__(bf, chapters=chapters)
        self.audits = list(audits or [[]])
        self.repaired = []

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        chunk = task.get("chunk") or {}
        if role == "canon-auditor" or (role == "designer" and chunk.get("category") == "repair"):
            self.calls.append(role)
            self.payload = envelope["payload"]
            if role == "canon-auditor":
                verdict = self.audits.pop(0) if len(self.audits) > 1 else self.audits[0]
                return self._envelope({"findings": verdict}, role)
            ids = [str(value) for value in task["repair"]["rewrite_only"]]
            self.repaired.extend(ids)
            rows = [
                self._designer({"chunk": {"category": "chapters", "first_order": int(value[3:]), "last_order": int(value[3:])}})["chapters"][0]
                for value in ids
            ]
            return self._envelope({"chapters": rows, "decisions": []}, role)
        return super().__call__(role, envelope, attempt_dir)


class AdvanceTests(Verdicts, AdvanceFixture):
    """A book of four chapters, designed clean, its first chapter closed."""

    def setUp(self):
        super().setUp()
        self.bf.BOOK_AUDIT_SLICE_SIZE = 100
        self.root = self.bf._project_root(self.project)
        quietly(self.bf.advance_book, self.project, self.book, until="design", provider=GateProvider(self.bf))
        self.close("CH-0001")

    def advance(self, provider, until="chapters"):
        return quietly(self.bf.advance_book, self.project, self.book, until=until, provider=provider)

    def closed(self):
        return sorted(path.stem for path in (self.project / f"books/{self.book}/manuscript/chapters").glob("CH-*.md"))

    def test_until_chapters_drafts_what_no_finding_holds_before_any_repair_round(self):
        self.blocked_on(finding("CH-0004"))
        provider = GateProvider(self.bf, audits=[[finding("CH-0004")]])
        result = self.advance(provider)
        self.assertEqual(result["stages"], ["chapters"])
        self.assertEqual(self.closed(), ["CH-0001", "CH-0002", "CH-0003"])
        first_repair = provider.calls.index("designer")
        self.assertEqual(provider.calls[:first_repair].count("writer"), 2, "both free chapters were drafted before any repair")
        self.assertEqual(set(provider.repaired), {"CH-0004"})
        self.assertFalse(self.drafted("CH-0004"))
        self.assertIn("CH-0004", result["halted"])
        self.assertIn("F-0001", result["halted"])
        self.assertEqual(result["ready"]["held"], {"CH-0004": ["F-0001"]})
        self.assertFalse(result["ready"]["ready_to_write"])

    def test_until_chapters_runs_the_design_stage_first_when_the_next_chapter_is_held(self):
        self.blocked_on(finding("CH-0002"))
        provider = GateProvider(self.bf, audits=[[]])
        result = self.advance(provider)
        self.assertEqual(result["stages"], ["design", "chapters"])
        self.assertLess(provider.calls.index("designer"), provider.calls.index("writer"))
        self.assertEqual(self.closed(), ["CH-0001", "CH-0002", "CH-0003", "CH-0004"])
        self.assertIsNone(result["halted"])
        self.assertNotIn("held", result["ready"])

    def test_until_design_still_waits_for_a_whole_book_clean_verdict(self):
        self.blocked_on(finding("CH-0004"))
        provider = GateProvider(self.bf, audits=[[]])
        result = self.advance(provider, until="design")
        self.assertEqual(result["stages"], ["design"])
        self.assertEqual(provider.repaired, ["CH-0004"])
        self.assertNotIn("writer", provider.calls)
        self.assertEqual(self.verdict()["state"], "design_clean")

    def test_until_design_halts_on_a_finding_about_the_last_chapter(self):
        self.blocked_on(finding("CH-0004"))
        with self.assertRaises(self.bf.AdvanceHalted):
            self.advance(GateProvider(self.bf, audits=[[finding("CH-0004")]]), until="design")
        self.assertEqual(self.closed(), ["CH-0001"])

    def test_the_receipt_names_each_open_chapter_still_held_and_the_findings_that_hold_it(self):
        self.blocked_on(finding("CH-0001", ident="F-0001"), finding("CH-0003", ident="F-0002"), finding("CH-0004", ident="F-0003"))
        receipt = self.bf._advance_receipt(self.root, self.book)
        # F-0001 names only the closed CH-0001, so it holds nothing (M158).
        self.assertEqual(receipt["held"], {"CH-0003": ["F-0002"], "CH-0004": ["F-0002", "F-0003"]})


if __name__ == "__main__":
    unittest.main()
