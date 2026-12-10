"""M109: a chapter is drafted only from a clean design, and the audit reads the timeline.

A book's design audit stood blocked after a repair round whose re-audit never
landed, and `run --book` drafted, reviewed and promoted three chapters anyway: the
per-chapter path never asked whether the design was clean. One contradiction reached
the page because no audit window carried the timeline and no chapter set in either
year imported the era that held the date."""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_design_gate", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def finding(*chapters, ident="F-0001"):
    return {
        "id": ident, "severity": "blocking",
        "issue": f"The pier is rebuilt in {chapters[0]} and still in ruins later.",
        "repair_scope": list(chapters),
        "evidence": [{"location": f"BOOK-0001#proposal/chapters/{chapters[0]}"}],
    }


ERAS = [
    {"id": "ERA-0001", "name": "The Quiet Years", "order": 1, "when": "2009–2011", "summary": "The harbour is half empty.", "material": ["a", "b", "c"]},
    {"id": "ERA-0002", "name": "The Rebuild", "order": 2, "when": "2012–2013", "summary": "The pier is rebuilt.", "material": ["a", "b", "c"]},
    {"id": "ERA-0003", "name": "The Storm Seasons", "order": 3, "when": "2014–2015", "summary": "Two winters of storms.", "material": ["a", "b", "c"]},
]
# Out of order on purpose: the audit is handed them in the order they happen.
EVENTS = [
    {"id": "EVT-0002", "era": "ERA-0003", "order": 1, "name": "The breakwater fails", "summary": "The breakwater fails in the first storm."},
    {"id": "EVT-0001", "era": "ERA-0002", "order": 1, "name": "Ines joins", "summary": "Ines joins the dive crew in autumn 2013."},
]


class Provider:
    """Answers every role a design, its audit, its repair and a draft ask for.

    `audits` is one verdict per audit round: the opening window carries it and the
    rest of the round is clean. `rows` overrides fields of a chapter the designer
    writes, keyed by order; `repaired` does the same for a repair's answer."""

    def __init__(self, bf, chapters=4, audits=None, rows=None, repaired=None, extra_repair_rows=()):
        self.bf = bf
        self.chapters = chapters
        self.audits = list(audits or [])
        self.rows = dict(rows or {})
        self.repaired = dict(repaired or {})
        self.extra_repair_rows = list(extra_repair_rows)
        self.calls = []
        self.audit_scopes = []
        self.repair_capsules = []

    def _ok(self, envelope, payload):
        return {
            "text": json.dumps(payload), "provider": "openrouter",
            "model": envelope["payload"]["model"], "variant": envelope["payload"]["variant"],
            "session_id": f"ses-{len(self.calls)}", "tokens": {"input": 100, "output": 200},
            "cost": 0.001, "latency_ms": 5, "finish": "stop",
        }

    def chapter(self, index, **overrides):
        row = {
            "id": f"CH-{index:04d}", "order": index, "title": "The Ninth Tide", "pov": "CHR-0001",
            "beats": ["Mara walks the pier and the warden will not open the log"],
            "want": "Mara wants the log.", "obstacle": "The warden will not open it.",
            "turn": {"kind": "decision", "text": "She opens it herself."},
            "plants": [], "reveals": [], "target_words": 900,
            "imports": ["UNI-0001#kernel"], "obligations": [], "pivotal": None,
        }
        row.update(self.rows.get(index, {}))
        row.update(overrides)
        return row

    def __call__(self, role, envelope, attempt_dir):
        self.calls.append(role)
        task = envelope["payload"]["task"]
        if role == "canon-auditor":
            scope = task["design_scope"]
            self.audit_scopes.append(scope)
            rows = scope.get("proposal", {}).get("chapters", [])
            opening = "pass" not in scope or ("neighbourhood_digest" in scope and rows and int(rows[0].get("order") or 0) == 1)
            findings = (self.audits.pop(0) if self.audits else []) if opening else []
            return self._ok(envelope, {"findings": findings})
        if role == "writer":
            prose = " ".join(["memory"] * 900)
            return self._ok(envelope, {
                "prose_markdown": f"# The Ninth Tide\n\n{prose}",
                "beat_map": [{"beat": "Mara walks the pier", "evidence": "She walks it."}],
                "consequences": [{"scope": "book", "fact": "The log is open.", "entities": ["CHR-0001"]}],
            })
        chunk = task.get("chunk") or {}
        if chunk.get("category") == "spine":
            return self._ok(envelope, {
                "premise": "A diver decides.", "entry_state": {"CHR-0001": "isolated"},
                "arc": ["refusal", "cost", "choice"], "exit_boundary": {"CHR-0001": "committed"},
                "chapter_outline": [
                    {"id": f"CH-{i:04d}", "order": i, "title": "The Ninth Tide", "pov": "CHR-0001", "summary": "s"}
                    for i in range(1, self.chapters + 1)
                ],
            })
        if chunk.get("category") == "repair":
            self.repair_capsules.append(task)
            ids = [int(str(value)[3:]) for value in task["repair"]["rewrite_only"]]
            rows = [self.chapter(i, **{"beats": ["Mara finds the pier rebuilt"], **self.repaired.get(i, {})}) for i in ids]
            rows += [self.chapter(i, beats=["A chapter nobody asked for"]) for i in self.extra_repair_rows]
            return self._ok(envelope, {"chapters": rows, "decisions": []})
        first, last = int(chunk["first_order"]), int(chunk["last_order"])
        return self._ok(envelope, {"chapters": [self.chapter(i) for i in range(first, last + 1)]})


class Project(unittest.TestCase):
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

    def blocked_book(self, chapter="CH-0002"):
        """A design whose audit still blocks on `chapter` when its repair rounds are spent."""
        with self.assertRaises(self.bf.BookForgeError):
            with contextlib.redirect_stderr(io.StringIO()):
                self.design(Provider(self.bf, audits=[[finding(chapter)]] * 3))
        plan = self.bf._load_plan(self.project)
        self.assertEqual(next(t for t in plan["tasks"] if t["id"] == f"AUDIT-{self.book}")["state"], "pending")

    def with_timeline(self):
        timeline = self.project / "universe" / "timeline"
        (timeline / "eras.yaml").write_text(json.dumps({"schema": 1, "eras": ERAS}))
        (timeline / "events.yaml").write_text(json.dumps({"schema": 1, "events": EVENTS}))
        eras = self.project / "universe" / "canon" / "eras"
        eras.mkdir(parents=True, exist_ok=True)
        for row in ERAS:
            (eras / f"{row['id']}.md").write_text(self.bf._canon_markdown(row, continuity="CNT-0001"), encoding="utf-8")
        self.bf.rebuild_indexes(self.project)

    def close(self, *chapters):
        book = self.project / "books" / self.book
        (book / "manuscript" / "chapters").mkdir(parents=True, exist_ok=True)
        for chapter in chapters:
            (book / "manuscript" / "chapters" / f"{chapter}.md").write_text("# The Ninth Tide\n\nWritten.\n")
        state = json.loads((book / "state.yaml").read_text())
        state["closed_chapters"] = list(chapters)
        (book / "state.yaml").write_text(json.dumps(state))

    def audit_again(self):
        """Ask the design stage for a fresh audit of a design it already cleared."""
        self.bf._reopen_task(self.project, f"AUDIT-{self.book}")
        self.bf._forget_task_calls(self.project, f"AUDIT-{self.book}")


class DraftingWaitsForACleanDesignTests(Project):
    def test_run_does_not_draft_while_the_audit_blocks_and_names_what_stands(self):
        # The finding names the chapter `run` would draft; one naming only later
        # chapters does not hold it (M119, test_chapter_gate.py).
        self.blocked_book("CH-0001")
        provider = Provider(self.bf, audits=[[finding("CH-0001")]] * 3)
        with self.assertRaises(self.bf.BookForgeError) as caught:
            with contextlib.redirect_stderr(io.StringIO()):
                self.bf.run_next(self.project, book_id=self.book, provider=provider)
        self.assertNotIn("writer", provider.calls)
        self.assertIn("designer", provider.calls, "the design stage ran before giving up")
        self.assertIn("F-0001", str(caught.exception))
        self.assertIn("CH-0001", str(caught.exception))
        self.assertFalse((self.project / f"books/{self.book}/work/CH-0001/draft.md").exists())

    def test_run_drafts_once_the_design_stage_clears_the_audit(self):
        self.blocked_book("CH-0001")
        provider = Provider(self.bf, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.bf.run_next(self.project, book_id=self.book, provider=provider)
        self.assertEqual(result["state"], "drafted")
        self.assertLess(provider.calls.index("canon-auditor"), provider.calls.index("writer"))
        record = json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())
        self.assertEqual(record["state"], "design_clean")

    def test_draft_chapter_asks_the_same_question(self):
        self.blocked_book("CH-0001")
        provider = Provider(self.bf, audits=[[finding("CH-0001")]] * 3)
        with self.assertRaises(self.bf.BookForgeError):
            with contextlib.redirect_stderr(io.StringIO()):
                self.bf.draft_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertNotIn("writer", provider.calls)

    def test_a_stored_verdict_on_a_design_that_has_since_changed_is_audited_again_first(self):
        """The repair rewrote the contracts and its re-audit never landed: the stored
        findings judge contracts that are no longer on disk."""
        self.blocked_book()
        outline_path = self.project / f"books/{self.book}/outline.yaml"
        outline = json.loads(outline_path.read_text())
        outline["chapters"][1]["beats"] = ["Mara finds the pier rebuilt by strangers"]
        outline_path.write_text(json.dumps(outline))
        provider = Provider(self.bf, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            self.bf.run_next(self.project, book_id=self.book, provider=provider)
        self.assertEqual(provider.calls[0], "canon-auditor")
        self.assertNotIn("designer", provider.calls[: provider.calls.index("writer")])


class AuditReadsTheTimelineTests(Project):
    def test_every_audit_pass_carries_the_timeline_in_order_whatever_its_chapters_import(self):
        self.with_timeline()
        provider = Provider(self.bf, chapters=6)
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        self.assertGreater(len(provider.audit_scopes), 2)
        for scope in provider.audit_scopes:
            timeline = scope["timeline"]
            self.assertEqual(
                timeline["eras"],
                [{"id": row["id"], "when": row["when"], "summary": row["summary"]} for row in ERAS],
            )
            self.assertEqual(
                timeline["events"],
                [
                    {"id": "EVT-0001", "era": "ERA-0002", "summary": "Ines joins the dive crew in autumn 2013."},
                    {"id": "EVT-0002", "era": "ERA-0003", "summary": "The breakwater fails in the first storm."},
                ],
            )

    def test_a_window_carries_the_beats_that_name_a_year(self):
        self.with_timeline()
        dated = "In August 2014 Mara meets Ines on the pier for the first time"
        provider = Provider(self.bf, chapters=4, rows={2: {
            "beats": ["Mara walks the pier", dated],
            "imports": ["UNI-0001#kernel", "ERA-0003#summary", "ERA-0003#when"],
        }})
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        windows = [scope for scope in provider.audit_scopes if "neighbourhood_digest" in scope]
        row = next(row for scope in windows for row in scope["proposal"]["chapters"] if row["id"] == "CH-0002")
        self.assertEqual(row["dated_beats"], [dated])
        self.assertNotIn("beats", row)

    def test_the_auditor_is_asked_to_check_dates_and_first_times_against_it(self):
        prompt = (MODULE_PATH.parents[1] / "assets" / "prompts" / "canon-auditor.md").read_text()
        for phrase in ("design_scope.timeline", "dated_beats", "first meeting", "joining", "since"):
            self.assertIn(phrase, prompt)

    def test_a_long_timeline_keeps_the_window_inside_the_auditor_budget(self):
        """Measured on real projects: the largest timeline was 12.5 KB compact and the
        largest window envelope 48.8 KB. This one is larger than both."""
        timeline = self.project / "universe" / "timeline"
        eras = [{"id": f"ERA-{i:04d}", "name": f"Era {i}", "order": i, "when": str(1990 + 4 * i), "summary": "s" * 300} for i in range(1, 9)]
        events = [{"id": f"EVT-{i:04d}", "era": f"ERA-{(i % 8) + 1:04d}", "order": i, "summary": "e" * 220} for i in range(1, 41)]
        (timeline / "eras.yaml").write_text(json.dumps({"schema": 1, "eras": eras}))
        (timeline / "events.yaml").write_text(json.dumps({"schema": 1, "events": events}))
        characters = self.project / "universe" / "canon" / "characters"
        for i in range(1, 36):
            (characters / f"CHR-{i:04d}.md").write_text(
                f"---\nid: CHR-{i:04d}\ncontinuity: CNT-0001\n---\n\n# Person {i}\n\n<!-- bf:block summary -->\n{'w ' * 500}\n\n<!-- bf:block voice -->\nShe deflects.\n",
                encoding="utf-8",
            )
        self.bf.rebuild_indexes(self.project)
        sizes = []
        original = self.bf.build_envelope

        def spy(project, **kwargs):
            envelope = original(project, **kwargs)
            if kwargs.get("role") == "canon-auditor":
                self.assertIn("timeline", envelope["payload"]["task"]["design_scope"])
                sizes.append((envelope["estimated_input_tokens"], envelope["input_budget"]))
            return envelope

        self.bf.build_envelope = spy
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                self.design(Provider(self.bf, chapters=6, rows={i: {"imports": ["UNI-0001#kernel", "CHR-0001#summary", "CHR-0001#voice"]} for i in range(1, 7)}))
        finally:
            self.bf.build_envelope = original
        self.assertTrue(sizes)
        self.assertGreater(max(size for size, _ in sizes), 18000, "the fixture is the size of a real window")
        for size, budget in sizes:
            self.assertLessEqual(size, budget)


class EraImportTests(Project):
    def proposal(self, *chapters):
        return {
            "premise": "A diver decides.", "arc": ["refusal", "cost", "choice"],
            "entry_state": {"CHR-0001": "isolated"}, "exit_boundary": {"CHR-0001": "committed"},
            "chapters": list(chapters),
        }

    def era_findings(self, *chapters):
        findings = self.bf.validate_book_design(self.project, self.book, self.proposal(*chapters))
        return [row for row in findings if row["code"] == "chapter.import-era"]

    def row(self, beats, imports):
        return Provider(self.bf).chapter(1, beats=beats, imports=["UNI-0001#kernel", *imports])

    def test_a_year_in_the_beats_needs_the_era_that_covers_it(self):
        self.with_timeline()
        rows = self.era_findings(self.row(["In August 2014 Mara meets Ines on the pier"], ["ERA-0001#when"]))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["severity"], "blocking")
        self.assertEqual(rows[0]["era"], "ERA-0003")
        self.assertEqual(rows[0]["years"], [2014])
        self.assertIn("ERA-0003", rows[0]["message"])

    def test_a_chapter_set_now_that_remembers_an_earlier_year_imports_both_eras(self):
        self.with_timeline()
        beats = ["In March 2015 Mara sorts the gear", "She remembers the winter of 2010 on the empty quay"]
        self.assertEqual([row["era"] for row in self.era_findings(self.row(beats, ["ERA-0003#when"]))], ["ERA-0001"])
        self.assertEqual(self.era_findings(self.row(beats, ["ERA-0003#when", "ERA-0001#summary"])), [])

    def test_undated_beats_and_years_no_era_covers_ask_nothing(self):
        self.with_timeline()
        self.assertEqual(self.era_findings(self.row(["Mara walks the pier"], [])), [])
        self.assertEqual(self.era_findings(self.row(["Her mother left in 1987"], [])), [])

    def test_an_era_span_reads_the_ways_a_date_is_written(self):
        span = self.bf._era_span
        self.assertEqual(span("2009–2011"), (2009, 2011))
        self.assertEqual(span("winter 2014-15"), (2014, 2015))
        self.assertEqual(span("the 1990s"), (1990, 1999))
        self.assertEqual(span("2087"), (2087, 2087))
        self.assertIsNone(span("the present"))

    def test_the_repair_adds_the_missing_era_itself(self):
        self.with_timeline()
        provider = Provider(
            self.bf, audits=[[finding("CH-0002")], []],
            repaired={2: {"beats": ["In August 2014 Mara finds the pier rebuilt"], "imports": ["UNI-0001#kernel"]}},
        )
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        contract = json.loads((self.project / f"books/{self.book}/chapters/CH-0002.json").read_text())
        self.assertTrue(any(value.startswith("ERA-0003#") for value in contract["imports"]), contract["imports"])

    def test_a_remembered_era_is_added_beside_the_chapters_own_and_the_line_says_so(self):
        """M139: the line was read as the chapter being moved to the remembered year."""
        self.with_timeline()
        proposal = self.proposal(self.row(["In March 2015 Mara sorts the gear", "She remembers the winter of 2010"], ["ERA-0003#when"]))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.bf._add_missing_era_imports(self.project, proposal)
        imports = proposal["chapters"][0]["imports"]
        self.assertIn("ERA-0003#when", imports)
        self.assertIn("ERA-0001#when", imports)
        self.assertIn("CH-0001 + ERA-0001 (2010), beside ERA-0003", err.getvalue())
        self.assertIn("beside the chapter's own", err.getvalue())

    def test_a_repair_round_prints_the_era_line_once(self):
        self.with_timeline()
        provider = Provider(
            self.bf, audits=[[finding("CH-0002")], []],
            repaired={2: {"beats": ["In August 2014 Mara finds the pier rebuilt"], "imports": ["UNI-0001#kernel"]}},
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        lines = [line for line in err.getvalue().splitlines() if "added the era of a year" in line and "CH-0002" in line]
        self.assertEqual(len(lines), 1, err.getvalue())

    def test_the_design_stage_gives_a_promoted_chapter_the_era_its_beats_name(self):
        self.with_timeline()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf))
        outline_path = self.project / f"books/{self.book}/outline.yaml"
        outline = json.loads(outline_path.read_text())
        outline["chapters"][2]["beats"] = ["In August 2014 Mara walks the pier"]
        outline_path.write_text(json.dumps(outline))
        self.audit_again()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf))
        contract = json.loads((self.project / f"books/{self.book}/chapters/CH-0003.json").read_text())
        self.assertTrue(any(value.startswith("ERA-0003#") for value in contract["imports"]), contract["imports"])


class ClosedChaptersTests(Project):
    def closed_book(self, *closed):
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close(*closed)
        self.audit_again()

    def contract(self, chapter):
        return (self.project / f"books/{self.book}/chapters/{chapter}.json").read_bytes()

    def test_the_audit_is_told_which_chapters_are_closed(self):
        self.closed_book("CH-0001", "CH-0002")
        provider = Provider(self.bf, chapters=6)
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        self.assertTrue(provider.audit_scopes)
        for scope in provider.audit_scopes:
            self.assertEqual(scope["closed_chapters"], ["CH-0001", "CH-0002"])

    def test_a_contradiction_with_a_closed_chapter_is_resolved_in_the_open_one(self):
        self.closed_book("CH-0001", "CH-0002")
        before = self.contract("CH-0002")
        provider = Provider(self.bf, chapters=6, audits=[[finding("CH-0002", "CH-0004")], []], extra_repair_rows=[2])
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        capsule = provider.repair_capsules[0]
        self.assertEqual(capsule["repair"]["rewrite_only"], ["CH-0004"])
        self.assertEqual(capsule["repair"]["closed_chapters"], ["CH-0001", "CH-0002"])
        closed_rows = [row for row in capsule["written_so_far"] if row.get("closed")]
        self.assertIn("CH-0002", [row["id"] for row in closed_rows])
        self.assertEqual(self.contract("CH-0002"), before, "a closed contract is never rewritten, even when returned")
        self.assertTrue((self.project / f"books/{self.book}/manuscript/chapters/CH-0002.md").is_file())

    def test_a_finding_only_a_closed_chapter_can_answer_reopens_it_by_name(self):
        self.closed_book("CH-0001", "CH-0002")
        provider = Provider(self.bf, chapters=6, audits=[[finding("CH-0001", "CH-0002")], []])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertEqual(provider.repair_capsules[0]["repair"]["rewrite_only"], ["CH-0002"])
        self.assertIn("reopened CH-0002", err.getvalue())
        book = self.project / "books" / self.book
        self.assertFalse((book / "manuscript" / "chapters" / "CH-0002.md").exists())
        self.assertTrue((book / "manuscript" / "chapters" / "CH-0001.md").is_file())
        self.assertEqual(json.loads((book / "state.yaml").read_text())["closed_chapters"], ["CH-0001"])


class ClosedContractsSurviveTheWriteBackTests(Project):
    """M113: the design stage writes the design back, and a closed chapter's contract is not part of it."""

    def contract(self, chapter):
        return json.loads((self.project / f"books/{self.book}/chapters/{chapter}.json").read_text())

    def outline_row(self, chapter):
        outline = json.loads((self.project / f"books/{self.book}/outline.yaml").read_text())
        return next(row for row in outline["chapters"] if row["id"] == chapter)

    def edit_outline(self, chapter, **fields):
        path = self.project / f"books/{self.book}/outline.yaml"
        outline = json.loads(path.read_text())
        next(row for row in outline["chapters"] if row["id"] == chapter).update(fields)
        path.write_text(json.dumps(outline))

    def test_a_closed_chapter_keeps_its_beat_and_gains_the_era_and_the_outline_agrees(self):
        self.with_timeline()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close("CH-0003")
        before = self.contract("CH-0003")
        self.edit_outline("CH-0003", beats=["In August 2014 Mara walks the pier"])
        self.audit_again()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(Provider(self.bf, chapters=6))
        after = self.contract("CH-0003")
        self.assertEqual({k: v for k, v in after.items() if k != "imports"}, {k: v for k, v in before.items() if k != "imports"})
        self.assertEqual(after["imports"][: len(before["imports"])], before["imports"])
        self.assertTrue(any(value.startswith("ERA-0003#") for value in after["imports"]), after["imports"])
        row = self.outline_row("CH-0003")
        self.assertEqual(row["beats"], before["beats"])
        self.assertEqual(row["imports"], after["imports"])
        self.assertNotIn("disagreed", err.getvalue())

    def test_the_audit_after_the_write_back_reads_the_closed_contract(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close("CH-0003")
        before = self.contract("CH-0003")
        self.edit_outline("CH-0003", beats=["In August 2014 Mara walks the pier"])
        proposal = self.bf._book_proposal_from_artifacts(self.project, self.book)
        with contextlib.redirect_stderr(io.StringIO()):
            written = self.bf._write_book_design_outputs(self.project, self.book, proposal)
        row = next(row for row in written["chapters"] if row["id"] == "CH-0003")
        self.assertEqual(row["beats"], before["beats"])

    def test_a_chapter_a_repair_round_reopens_is_written_from_the_repair(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close("CH-0001", "CH-0002")
        self.audit_again()
        provider = Provider(
            self.bf, chapters=6, audits=[[finding("CH-0001", "CH-0002")], []],
            repaired={2: {"beats": ["Mara finds the pier rebuilt and says nothing"]}},
        )
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(provider)
        self.assertEqual(self.contract("CH-0002")["beats"], ["Mara finds the pier rebuilt and says nothing"])
        self.assertEqual(self.outline_row("CH-0002")["beats"], self.contract("CH-0002")["beats"])

    def test_an_open_chapters_disagreement_is_written_from_the_outline_and_printed(self):
        self.with_timeline()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close("CH-0001")
        self.edit_outline("CH-0001", beats=["A closed chapter's outline beat"])
        for chapter in ("CH-0004", "CH-0005"):
            self.edit_outline(chapter, beats=["In August 2014 Mara walks the pier again"])
        self.audit_again()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(Provider(self.bf, chapters=6))
        for chapter in ("CH-0004", "CH-0005"):
            self.assertEqual(self.contract(chapter)["beats"], ["In August 2014 Mara walks the pier again"])
        self.assertIn("[designer] outline and contract disagreed for CH-0004, CH-0005; wrote the outline's", err.getvalue())
        self.assertEqual(self.contract("CH-0001")["beats"], ["Mara walks the pier and the warden will not open the log"])


if __name__ == "__main__":
    unittest.main()
