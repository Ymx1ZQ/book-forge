"""M118: a book-audit finding about the timeline is repaired in the timeline.

A book audit that reads the timeline blocked on findings whose `repair_scope` named
only event rows: every event sat in the first era although their summaries ran
through the later ones. The book repair kept only chapter ids, so it rewrote
chapters, left the timeline as it was, and the design halted blocked after its last
round with nothing a rerun could change."""

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def load_module():
    spec = importlib.util.spec_from_file_location("book_forge_timeline_repair", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ERAS = [
    {"id": "ERA-0001", "name": "The Quiet Years", "order": 1, "when": "2009–2011", "summary": "The harbour is half empty.",
     "material": ["a bus twice a day", "letters take a week", "cash only at the market"]},
    {"id": "ERA-0002", "name": "The Rebuild", "order": 2, "when": "2012–2013", "summary": "The pier is rebuilt.",
     "material": ["a crane on the quay", "phones in every kitchen", "wages paid on Fridays"]},
    {"id": "ERA-0003", "name": "The Storm Seasons", "order": 3, "when": "2014–2015", "summary": "Two winters of storms.",
     "material": ["the ferry stops in January", "radio warnings at noon", "sandbags at every door"]},
]
# Every event in the first era, although two of them happen later: the shape the audit reported.
EVENTS = [
    {"id": "EVT-0001", "era": "ERA-0001", "order": 1, "name": "The office closes", "summary": "The harbour office closes in 2010."},
    {"id": "EVT-0002", "era": "ERA-0001", "order": 2, "name": "The pier is rebuilt", "summary": "The pier is rebuilt in 2012."},
    {"id": "EVT-0003", "era": "ERA-0001", "order": 3, "name": "The breakwater fails", "summary": "The breakwater fails in the first storm of 2014."},
]
MOVED = {"EVT-0002": ("ERA-0002", 1), "EVT-0003": ("ERA-0003", 1)}
CHOICE = "Each event sits in the era its summary dates it to."


def universe():
    return {
        "kernel": [{"id": "LAW-0001", "summary": "The sea keeps what it takes."}],
        "eras": copy.deepcopy(ERAS),
        "events": copy.deepcopy(EVENTS),
        "places": [{"id": "PLC-0001", "name": "The Harbour", "summary": "A small fishing harbour."}],
        "factions": [{"id": "FAC-0001", "name": "The Dive Crew", "summary": "Divers who mend the pier."}],
        "characters": [{"id": "CHR-0001", "name": "Mara", "summary": "A diver who keeps the harbour log.", "voice": "Short sentences, dry."}],
        "themes": ["what a place remembers"],
        "style": {"tense": "past", "person": "third-limited"},
        "continuity_material": {"CNT-0001": ["EVT-0001"]},
        "book_local": {},
        "unresolved_questions": [],
    }


def timeline_finding(*rows, ident="F-0001"):
    return {
        "id": ident, "severity": "blocking",
        "issue": "The events are all assigned to ERA-0001 although their summaries fall in later eras.",
        "repair_scope": list(rows),
        "evidence": [{"location": "universe/timeline/events.yaml"}],
    }


def chapter_finding(*chapters, ident="F-0002"):
    return {
        "id": ident, "severity": "blocking",
        "issue": f"The pier is rebuilt in {chapters[0]} and still in ruins later.",
        "repair_scope": list(chapters),
        "evidence": [{"location": f"BOOK-0001#proposal/chapters/{chapters[0]}"}],
    }


def corrected(task):
    """The designer's answer: the rows it was sent, each event in the era it belongs to."""
    rows = []
    for row in task["rows_to_rewrite"]:
        era, order = MOVED.get(row["id"], (row.get("era"), row.get("order")))
        rows.append({**row, "era": era, "order": order} if row["id"].startswith("EVT-") else dict(row))
    return {
        "eras": [row for row in rows if row["id"].startswith("ERA-")],
        "events": [row for row in rows if row["id"].startswith("EVT-")],
        "decisions": [{"finding": "F-0001", "choice": CHOICE, "rows": [row["id"] for row in rows]}],
    }


class Provider:
    """Answers the design, its audit, the timeline repair and the chapter repair.

    `audits` is one verdict per audit round: the opening pass carries it and the rest
    of the round is clean. `timeline_answers` replaces the timeline repair's answers
    in turn, each a payload or a function of the task."""

    def __init__(self, bf, chapters=4, audits=None, timeline_answers=None):
        self.bf = bf
        self.chapters = chapters
        self.audits = list(audits or [])
        self.timeline_answers = list(timeline_answers or [])
        self.calls = []
        self.audit_scopes = []
        self.timeline_capsules = []
        self.chapter_capsules = []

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
            "imports": ["UNI-0001#kernel", "CHR-0001#summary", "CHR-0001#voice", "PLC-0001#summary"],
            "obligations": [], "pivotal": None,
        }
        row.update(overrides)
        return row

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        if role == "canon-auditor":
            self.calls.append("audit")
            scope = task["design_scope"]
            self.audit_scopes.append(scope)
            rows = scope.get("proposal", {}).get("chapters", [])
            opening = "pass" not in scope or ("neighbourhood_digest" in scope and rows and int(rows[0].get("order") or 0) == 1)
            findings = (self.audits.pop(0) if self.audits else []) if opening else []
            return self._ok(envelope, {"findings": findings})
        chunk = task.get("chunk") or {}
        if chunk.get("category") == "repair" and chunk.get("part") == "timeline":
            self.calls.append("timeline")
            self.timeline_capsules.append(task)
            answer = self.timeline_answers.pop(0) if self.timeline_answers else corrected
            return self._ok(envelope, answer(task) if callable(answer) else answer)
        if chunk.get("category") == "repair":
            self.calls.append("chapters")
            self.chapter_capsules.append(task)
            ids = [int(str(value)[3:]) for value in task["repair"]["rewrite_only"]]
            return self._ok(envelope, {"chapters": [self.chapter(i, beats=["Mara finds the pier rebuilt"]) for i in ids], "decisions": []})
        self.calls.append("design")
        if chunk.get("category") == "spine":
            return self._ok(envelope, {
                "premise": "A diver decides.", "entry_state": {"CHR-0001": "isolated"},
                "arc": ["refusal", "cost", "choice"], "exit_boundary": {"CHR-0001": "committed"},
                "chapter_outline": [
                    {"id": f"CH-{i:04d}", "order": i, "title": "The Ninth Tide", "pov": "CHR-0001", "summary": "s"}
                    for i in range(1, self.chapters + 1)
                ],
            })
        first, last = int(chunk["first_order"]), int(chunk["last_order"])
        return self._ok(envelope, {"chapters": [self.chapter(i) for i in range(first, last + 1)]})


class TimelineProject(unittest.TestCase):
    """A designed universe whose events all sit in the first era, a designed book with
    two closed chapters, and an audit about to block on the timeline."""

    def setUp(self):
        self.bf = load_module()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.root = self.bf._project_root(self.project)
        self.bf.apply_universe_design(self.project, universe())
        self.book = self.bf.add_book(self.project, "A")["id"]
        (self.project / f"books/{self.book}/book-brief.json").write_text(
            json.dumps({"schema": 1, "premise": "A diver decides.", "characters": ["Mara"], "plot": ["dive"], "tone": "quiet"})
        )
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, audits=[[]]))
        self.close("CH-0001", "CH-0002")

    def design(self, provider):
        return self.bf.execute_book_design(self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True)

    def quietly(self, provider):
        with contextlib.redirect_stderr(io.StringIO()):
            return self.design(provider)

    def close(self, *chapters):
        book = self.project / "books" / self.book
        (book / "manuscript" / "chapters").mkdir(parents=True, exist_ok=True)
        for chapter in chapters:
            (book / "manuscript" / "chapters" / f"{chapter}.md").write_text("# The Ninth Tide\n\nWritten.\n")
        state = json.loads((book / "state.yaml").read_text())
        state["closed_chapters"] = list(chapters)
        (book / "state.yaml").write_text(json.dumps(state))

    def blocked_on(self, *findings):
        """The verdict the last round of an earlier run left on disk: blocked, current."""
        record = {
            "schema": 1, "state": "blocked", "findings": list(findings), "unverifiable": [],
            "question": self.bf._auditor_question_hash(),
            "design": self.bf._audited_design(self.root, self.book),
        }
        (self.project / f"books/{self.book}/design-audit.json").write_text(json.dumps(record))
        self.bf._reopen_task(self.project, f"AUDIT-{self.book}")

    def events_on_disk(self):
        rows = json.loads((self.project / "universe/timeline/events.yaml").read_text())["events"]
        return {row["id"]: row for row in rows}

    def task_state(self, task_id):
        return next(row["state"] for row in self.bf._load_plan(self.project)["tasks"] if row["id"] == task_id)


class TimelineFindingsAreRepairedTests(TimelineProject):
    def test_a_stored_verdict_naming_only_timeline_rows_is_repaired_and_audited_again(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        provider = Provider(self.bf, audits=[[]])
        result = self.quietly(provider)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(provider.calls[0], "timeline", "the stored verdict is repaired before anything is audited")
        self.assertIn("audit", provider.calls)
        self.assertNotIn("chapters", provider.calls)
        events = self.events_on_disk()
        self.assertEqual((events["EVT-0002"]["era"], events["EVT-0003"]["era"]), ("ERA-0002", "ERA-0003"))
        self.assertEqual(events["EVT-0001"], EVENTS[0])
        design = json.loads((self.project / "universe/design.json").read_text())
        self.assertEqual({row["id"]: row["era"] for row in design["events"]}, {"EVT-0001": "ERA-0001", "EVT-0002": "ERA-0002", "EVT-0003": "ERA-0003"})
        audited = {row["id"]: row["era"] for row in provider.audit_scopes[0]["timeline"]["events"]}
        self.assertEqual(audited["EVT-0002"], "ERA-0002", "the re-audit read the rewritten timeline")

    def test_a_fresh_audit_naming_only_timeline_rows_is_repaired_too(self):
        self.bf._reopen_task(self.project, f"AUDIT-{self.book}")
        self.bf._forget_task_calls(self.project, f"AUDIT-{self.book}")
        provider = Provider(self.bf, audits=[[timeline_finding("EVT-0002", "EVT-0003")], []])
        result = self.quietly(provider)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(provider.calls.count("timeline"), 1)
        self.assertEqual(self.events_on_disk()["EVT-0003"]["era"], "ERA-0003")

    def test_the_designer_is_asked_for_the_named_rows_alone(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        provider = Provider(self.bf, audits=[[]])
        self.quietly(provider)
        capsule = provider.timeline_capsules[0]
        self.assertEqual(capsule["chunk"], {"category": "repair", "part": "timeline"})
        self.assertEqual(capsule["repair"]["rewrite_only"], ["EVT-0002", "EVT-0003"])
        self.assertEqual([row["id"] for row in capsule["rows_to_rewrite"]], ["EVT-0002", "EVT-0003"])
        self.assertEqual([row["id"] for row in capsule["repair"]["findings"]], ["F-0001"])
        self.assertEqual([row["id"] for row in capsule["world"]["events"]], ["EVT-0001"])
        self.assertEqual([row["id"] for row in capsule["world"]["eras"]], ["ERA-0001", "ERA-0002", "ERA-0003"])
        self.assertEqual([row["id"] for row in capsule["closed_chapters"]], ["CH-0001", "CH-0002"])
        self.assertTrue(all(row["beats"] for row in capsule["closed_chapters"]), "a closed chapter is sent with what it stages")

    def test_an_answer_cannot_add_or_remove_a_timeline_row(self):
        def overreaching(task):
            answer = corrected(task)
            answer["events"].append({"id": "EVT-0099", "era": "ERA-0003", "order": 2, "summary": "A row nobody asked for."})
            answer["remove"] = ["EVT-0002"]
            return answer

        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]], timeline_answers=[overreaching]))
        events = self.events_on_disk()
        self.assertEqual(sorted(events), ["EVT-0001", "EVT-0002", "EVT-0003"])
        self.assertEqual(events["EVT-0002"]["era"], "ERA-0002")

    def test_a_refused_answer_is_sent_back_with_the_validator_s_words(self):
        def unknown_era(task):
            answer = corrected(task)
            answer["events"][0]["era"] = "ERA-0009"
            return answer

        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        provider = Provider(self.bf, audits=[[]], timeline_answers=[unknown_era, corrected])
        result = self.quietly(provider)
        self.assertEqual(result["state"], "design_clean")
        self.assertEqual(len(provider.timeline_capsules), 2)
        self.assertNotIn("validation_errors", provider.timeline_capsules[0]["repair"])
        codes = [row["code"] for row in provider.timeline_capsules[1]["repair"]["validation_errors"]]
        self.assertEqual(codes, ["event.unknown-era"])
        self.assertEqual(self.events_on_disk()["EVT-0002"]["era"], "ERA-0002")

    def test_a_refusal_the_repair_did_not_cause_does_not_stop_it(self):
        path = self.project / "universe/design.json"
        design = json.loads(path.read_text())
        design["themes"] = []
        path.write_text(json.dumps(design))
        self.assertIn("creative-contract.incomplete", [row["code"] for row in self.bf.validate_universe_design(self.project, design)])
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        provider = Provider(self.bf, audits=[[]])
        self.assertEqual(self.quietly(provider)["state"], "design_clean")
        self.assertEqual(len(provider.timeline_capsules), 1)
        self.assertEqual(json.loads(path.read_text())["themes"], [], "the rest of the universe proposal is kept as it was")

    def test_the_choices_are_recorded_with_the_universe_decisions(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        stored = json.loads((self.project / "universe/design-decisions.json").read_text())
        self.assertEqual(stored["decisions"][0]["choice"], CHOICE)
        self.assertEqual(stored["decisions"][0]["rows"], ["EVT-0002", "EVT-0003"])

    def test_only_the_timeline_is_written(self):
        character = self.project / "universe/canon/characters/CHR-0001.md"
        character.write_text(character.read_text() + "\nThe author added this line by hand.\n")
        era = self.project / "universe/canon/eras/ERA-0001.md"
        era_before = era.read_text()
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        self.assertIn("The author added this line by hand.", character.read_text())
        self.assertEqual(era.read_text(), era_before, "an era the repair did not name keeps its canon file")

    def test_a_named_era_is_rewritten_with_its_canon_file(self):
        def summarised(task):
            answer = corrected(task)
            answer["eras"] = [{**row, "summary": "The pier is rebuilt and the crane leaves the quay."} for row in answer["eras"]]
            return answer

        untouched = self.project / "universe/canon/eras/ERA-0001.md"
        untouched_before = untouched.read_text()
        self.blocked_on(timeline_finding("ERA-0002", "EVT-0002"))
        provider = Provider(self.bf, audits=[[]], timeline_answers=[summarised])
        self.assertEqual(self.quietly(provider)["state"], "design_clean")
        self.assertEqual([row["id"] for row in provider.timeline_capsules[0]["rows_to_rewrite"]], ["ERA-0002", "EVT-0002"])
        eras = {row["id"]: row for row in json.loads((self.project / "universe/timeline/eras.yaml").read_text())["eras"]}
        self.assertEqual(eras["ERA-0002"]["summary"], "The pier is rebuilt and the crane leaves the quay.")
        self.assertEqual(eras["ERA-0003"], ERAS[2])
        self.assertIn("the crane leaves the quay", (self.project / "universe/canon/eras/ERA-0002.md").read_text())
        self.assertEqual(untouched.read_text(), untouched_before)
        self.assertEqual(self.events_on_disk()["EVT-0002"]["era"], "ERA-0002")

    def test_a_round_that_rewrites_only_the_timeline_leaves_the_book_s_files_as_they_are(self):
        contract = self.project / f"books/{self.book}/chapters/CH-0003.json"
        row = json.loads(contract.read_text())
        row["want"] = "Mara wants the log before the warden burns it."
        contract.write_text(json.dumps(row, indent=2))
        before = contract.read_bytes()
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        self.assertEqual(contract.read_bytes(), before)

    def test_a_finding_naming_neither_a_chapter_nor_a_timeline_row_still_halts(self):
        self.blocked_on({**timeline_finding("CHR-0001"), "evidence": [{"location": "CHR-0001"}]})
        provider = Provider(self.bf, audits=[[]])
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.quietly(provider)
        self.assertIn("blocking issues", str(caught.exception))
        self.assertNotIn("timeline", provider.calls)
        self.assertNotIn("chapters", provider.calls)


class MixedRoundTests(TimelineProject):
    def test_timeline_and_chapter_findings_share_a_round_and_the_timeline_goes_first(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"), chapter_finding("CH-0003"))
        provider = Provider(self.bf, audits=[[]])
        self.assertEqual(self.quietly(provider)["state"], "design_clean")
        self.assertEqual(provider.calls.count("timeline"), 1)
        self.assertEqual(provider.calls.count("chapters"), 1)
        self.assertLess(provider.calls.index("timeline"), provider.calls.index("chapters"))
        self.assertEqual(provider.chapter_capsules[0]["repair"]["rewrite_only"], ["CH-0003"])
        seen = {row["id"]: row["era"] for row in provider.chapter_capsules[0]["timeline"]["events"]}
        self.assertEqual(seen["EVT-0002"], "ERA-0002", "the chapter repair reads the corrected timeline")

    def test_a_closed_chapter_named_beside_a_timeline_row_stands(self):
        self.blocked_on(timeline_finding("CH-0001", "EVT-0003"))
        provider = Provider(self.bf, audits=[[]])
        self.assertEqual(self.quietly(provider)["state"], "design_clean")
        self.assertNotIn("chapters", provider.calls)
        self.assertTrue((self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md").is_file(), "the closed chapter keeps its prose")
        self.assertEqual(self.events_on_disk()["EVT-0003"]["era"], "ERA-0003")

    def test_every_remembered_audit_pass_is_forgotten_once_the_timeline_changes(self):
        cache = self.project / ".book-forge" / "call-cache" / f"AUDIT-{self.book}"
        cache.mkdir(parents=True, exist_ok=True)
        far = cache / "far-from-every-rewritten-chapter.json"
        far.write_text(json.dumps({"chunk": {"category": "window", "first_order": 50, "last_order": 51}, "result": {"text": "{}"}}))
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"), chapter_finding("CH-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        self.assertFalse(far.exists(), "every pass reads the timeline, so none of them can answer again")


class UniverseVerdictAfterATimelineRewriteTests(TimelineProject):
    def test_the_universe_audit_is_due_again_and_the_book_can_still_be_drafted(self):
        self.assertEqual(self.task_state("AUDIT-UNI-0001"), "succeeded")
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        self.assertEqual(self.task_state("AUDIT-UNI-0001"), "pending")
        self.assertEqual(self.task_state(f"AUDIT-{self.book}"), "succeeded")
        self.assertFalse(self.bf._advance_needs_design(self.root, self.book))
        self.assertFalse(self.bf._design_blocks_drafting(self.root, self.book))

    def test_design_universe_audits_the_rewritten_timeline(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        self.quietly(Provider(self.bf, audits=[[]]))
        provider = Provider(self.bf, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.bf.execute_universe_design(self.project, provider=provider)
        self.assertEqual(result["state"], "design_clean")
        # The whole-world pass and the cast pass (M136).
        self.assertEqual(provider.calls, ["audit", "audit"])
        audited = {row["id"]: row["era"] for row in provider.audit_scopes[0]["proposal"]["events"]}
        self.assertEqual(audited["EVT-0003"], "ERA-0003")


class PromptTests(unittest.TestCase):
    def test_the_designer_prompt_names_the_timeline_repair(self):
        prompt = (MODULE_PATH.parents[1] / "assets" / "prompts" / "designer.md").read_text()
        self.assertIn('{"category":"repair","part":"timeline"}', prompt)
        self.assertIn("closed_chapters", prompt)


if __name__ == "__main__":
    unittest.main()
