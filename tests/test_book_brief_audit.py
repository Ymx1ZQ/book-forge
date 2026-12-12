"""M140: the book audit reads the brief and the author's corrections, and a repair keeps them.

An author's note said two characters meet for the first time in eight years, since
the walks of an earlier chapter; the brief said the same. The first repair round
wrote it. The re-audit read the chapter against a timeline event and a law that say
their contact went only through screens, never the brief, and called the note
unsupported; the second round put the old date back, and the verdict was clean."""

import contextlib
import io
import json
import unittest

from test_book_review_findings import DesignedBook
from test_design_repair import RepairProvider, load_module
from test_timeline_repair import Provider as TimelineProvider, TimelineProject, timeline_finding


NOTE = "CH-0002 says they meet for the first time since 2010; they walked together every week in CH-0001."


def chapter(order, **fields):
    return {"id": f"CH-{order:04d}", "order": order, "title": "t", "beats": [f"beat {order}"], **fields}


class RecordingProvider(RepairProvider):
    """A RepairProvider that also keeps what every audit pass was given."""

    def __init__(self, bf, **kwargs):
        super().__init__(bf, **kwargs)
        self.audit_scopes = []

    def __call__(self, role, envelope, attempt_dir):
        if role == "canon-auditor":
            self.audit_scopes.append(envelope["payload"]["task"]["design_scope"])
        return super().__call__(role, envelope, attempt_dir)


class AuditScopeTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        self.scope = {
            "scope": "book", "book": "BOOK-0001",
            "proposal": {"chapters": [chapter(order) for order in range(1, 7)]},
            "brief": {"plot": "They walk together every Saturday."}, "brief_path": "books/BOOK-0001/book-brief.json",
            "author_corrections": [{"id": "AC-001", "issue": NOTE, "rows": ["CH-0002"]}],
            "corrections_path": "books/BOOK-0001/author-corrections.json", "brief_check": self.bf.BOOK_BRIEF_CHECK,
        }

    def chunk(self, category, first, last):
        return {"category": category, "first_order": first, "last_order": last}

    def test_a_window_reads_the_brief_and_the_corrections_naming_its_chapters(self):
        window = self.bf._audit_chunk_scope(self.scope, self.chunk("window", 1, 2))
        self.assertEqual(window["brief"], self.scope["brief"])
        self.assertEqual([row["id"] for row in window["author_corrections"]], ["AC-001"])
        self.assertIn("outranks the canon rows", window["brief_check"])

    def test_a_window_whose_chapters_no_correction_names_reads_the_brief_alone(self):
        window = self.bf._audit_chunk_scope(self.scope, self.chunk("window", 3, 4))
        self.assertEqual(window["brief"], self.scope["brief"])
        self.assertNotIn("author_corrections", window)
        self.assertNotIn("corrections_path", window)

    def test_a_schedule_pass_reads_the_brief_and_the_corrections_naming_its_chapters(self):
        # M144: read against itself, the ledger held a withheld fact over the brief.
        schedule = self.bf._audit_chunk_scope(self.scope, self.chunk("schedule", 1, 4))
        self.assertEqual(schedule["brief"], self.scope["brief"])
        self.assertEqual([row["id"] for row in schedule["author_corrections"]], ["AC-001"])
        later = self.bf._audit_chunk_scope(self.scope, self.chunk("schedule", 5, 6))
        self.assertNotIn("author_corrections", later)


class NeighbourhoodTests(unittest.TestCase):
    def test_a_chapter_the_finding_text_cites_comes_with_its_beats(self):
        bf = load_module()
        proposal = {"chapters": [chapter(order) for order in range(1, 31)]}
        finding = {"issue": "They walked every Saturday (CH-0020).", "repair_scope": ["CH-0030"]}
        rows = {row["id"]: row for row in bf._repair_neighbourhood(proposal, ["CH-0030"], [finding])}
        self.assertIn("CH-0020", rows)
        self.assertEqual(rows["CH-0020"]["beats"], ["beat 20"])
        self.assertNotIn("CH-0010", rows)


class CorrectionsTests(DesignedBook):
    def finding(self):
        return {"id": "R-001", "issue": NOTE, "repair_scope": ["CH-0002"], "severity": "blocking"}

    def test_a_correction_is_recorded_once_and_moves_the_design_hash(self):
        before = self.bf._audited_design(self.project, self.book)
        self.assertEqual(self.bf._record_author_corrections(self.project, self.book, [self.finding()], "notes.json"), 1)
        self.assertEqual(self.bf._record_author_corrections(self.project, self.book, [self.finding()], "notes.json"), 0)
        rows = self.bf._author_corrections(self.project, self.book)
        self.assertEqual([(row["id"], row["rows"], row["source"]) for row in rows], [("AC-001", ["CH-0002"], "notes.json")])
        self.assertNotEqual(self.bf._audited_design(self.project, self.book), before)
        self.assertEqual(self.bf._author_corrections(self.project, self.book, ["CH-0003"]), [])

    def test_a_clean_verdict_reached_before_a_correction_does_not_stand(self):
        verdict = json.loads((self.project / f"books/{self.book}/design-audit.json").read_text())
        self.assertTrue(self.bf._clean_verdict_stands(self.project, self.book, verdict))
        self.bf._record_author_corrections(self.project, self.book, [self.finding()], "notes.json")
        self.assertFalse(self.bf._clean_verdict_stands(self.project, self.book, verdict))

    def test_the_second_round_keeps_the_note_the_re_audit_asks_to_undo(self):
        undo = {
            "id": "F-0009", "severity": "blocking", "repair_scope": ["CH-0002"],
            "issue": "CH-0002 has them meet in person, but the timeline says their contact went only through screens.",
            "evidence": [{"location": f"{self.book}#proposal/chapters/CH-0002"}],
        }
        provider = RecordingProvider(self.bf, audits=[[undo], []])
        with contextlib.redirect_stderr(io.StringIO()):
            result = self.bf.execute_book_design(
                self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True,
                findings=self.review([{"id": "N-1", "rows": ["CH-0002"], "issue": NOTE}]),
            )
        self.assertEqual(result["state"], "design_clean")
        second = provider.repair_capsules[-1]["repair"]
        self.assertEqual([row["id"].rsplit("-F-", 1)[-1] for row in second["findings"]], ["0009"])
        self.assertEqual([row["issue"] for row in second["author_corrections"]], [NOTE])
        self.assertIn("never by restoring", second["corrections_stand"])
        written = [row["id"] for row in provider.repair_capsules[-1]["written_so_far"]]
        self.assertIn("CH-0001", written, "the chapter the note cites is shown to the repair")
        windows = [scope for scope in provider.audit_scopes if "neighbourhood_digest" in scope]
        self.assertTrue(windows and all(scope["brief"]["premise"] == "A diver decides." for scope in windows))
        read = [scope for scope in windows if scope.get("author_corrections")]
        self.assertTrue(read, "the re-audit reads the note")
        self.assertTrue(all(any(row["id"] == "CH-0002" for row in scope["proposal"]["chapters"]) for scope in read))
        recorded = json.loads((self.project / f"books/{self.book}/author-corrections.json").read_text())
        self.assertEqual([row["rows"] for row in recorded["corrections"]], [["CH-0002"]])


class TimelineBriefTests(TimelineProject):
    def test_the_timeline_repair_reads_the_book_brief(self):
        self.blocked_on(timeline_finding("EVT-0002", "EVT-0003"))
        provider = TimelineProvider(self.bf, audits=[[]])
        self.quietly(provider)
        capsule = provider.timeline_capsules[0]
        self.assertEqual(capsule["book_brief"], {"premise": "A diver decides.", "plot": ["dive"]})
        self.assertIn("author's decision", capsule["briefs_stand"])

    def test_a_finding_on_a_character_is_written_for_the_universe_repair(self):
        self.blocked_on({**timeline_finding("CHR-0001"), "evidence": [{"location": "CHR-0001"}]})
        with self.assertRaises(self.bf.BookForgeError) as caught:
            self.quietly(TimelineProvider(self.bf, audits=[[]]))
        path = f"books/{self.book}/universe-findings.json"
        self.assertIn(f"design universe --findings {path}", str(caught.exception))
        handed = self.bf._review_findings(self.project / path)
        self.assertEqual([row["repair_scope"] for row in handed], [["CHR-0001"]])

    def test_a_chapter_or_timeline_finding_is_not_handed_to_the_universe(self):
        path = self.project / f"books/{self.book}/universe-findings.json"
        path.write_text("{}")
        rows = [{"id": "A", "issue": "x", "repair_scope": ["CH-0003", "EVT-0002"]}]
        self.assertEqual(self.bf._universe_handoff(self.root, self.book, rows), "")
        self.assertFalse(path.exists(), "a file from an earlier run is not left to be repaired again")


if __name__ == "__main__":
    unittest.main()
