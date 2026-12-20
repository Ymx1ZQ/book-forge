"""M158: a design repair never drafts a closed chapter again, and a finding on the premise repairs the premise.

The author moved a date in a book brief. The design audit named three closed
chapters: one for its contract's plant, one for the book's premise, one for its
contract summary. A finding that named closed chapters only reopened the latest
of them, and the repair reset its prose: three written chapters, two of them
carrying the author's corrections, were drafted again from scratch. The premise
kept the old date, because no repair could rewrite a book's own fields.
"""

import contextlib
import io
import json

from test_design_gate import Project, Provider, finding


class SpineProvider(Provider):
    """The design-gate provider, answering a spine repair with a new premise."""

    def __init__(self, bf, premise="A diver decides, in the autumn of 2004.", **kwargs):
        super().__init__(bf, **kwargs)
        self.premise = premise
        self.spine_capsules = []

    def __call__(self, role, envelope, attempt_dir):
        task = envelope["payload"]["task"]
        if role == "designer" and (task.get("chunk") or {}) == {"category": "repair", "part": "spine"}:
            self.calls.append(role)
            self.spine_capsules.append(task)
            return self._ok(envelope, {"spine": {"premise": self.premise}, "decisions": []})
        return super().__call__(role, envelope, attempt_dir)


def premise_finding(book, *also, ident="F-0009"):
    return {
        "id": ident, "severity": "blocking",
        "issue": "The premise dates the first dive in 2005; the brief says autumn 2004.",
        "repair_scope": [f"{book}#premise", *also],
        "evidence": [{"location": f"{book}#proposal/premise"}],
    }


class ClosedChaptersStandTests(Project):
    def setUp(self):
        super().setUp()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.close("CH-0001", "CH-0002")
        self.audit_again()
        self.book_dir = self.project / "books" / self.book

    def snapshot(self):
        return {
            path.relative_to(self.book_dir).as_posix(): path.read_bytes()
            for path in sorted(self.book_dir.rglob("*"))
            if path.is_file() and path.name not in {"design-audit.json", "needs-revise.json", "design-decisions.json"}
        }

    def test_a_finding_on_closed_chapters_alone_changes_nothing_and_is_recorded_with_its_command(self):
        before = self.snapshot()
        provider = Provider(self.bf, chapters=6, audits=[[finding("CH-0002")], []])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertNotIn("designer", provider.calls[provider.calls.index("canon-auditor"):])
        self.assertEqual(self.snapshot(), before)
        record = json.loads((self.book_dir / "design-audit.json").read_text())
        self.assertEqual(record["state"], "design_clean")
        row = next(row for row in record["findings"] if row["id"].endswith("F-0001"))
        self.assertEqual((row["severity"], row["auditor_severity"], row["needs_revise"]), ("warning", "blocking", ["CH-0002"]))
        revise = json.loads((self.book_dir / "needs-revise.json").read_text())
        self.assertEqual([row["chapters"] for row in revise["findings"]], [["CH-0002"]])
        self.assertEqual(
            revise["findings"][0]["commands"],
            [f'revise --book {self.book} --chapter CH-0002 --note "<the change>"'],
        )
        self.assertIn(f"revise --book {self.book} --chapter CH-0002", err.getvalue())
        self.assertEqual(self.bf._drafting_holds(self.project, self.book), {})

    def test_a_stored_verdict_on_closed_chapters_alone_neither_reopens_nor_holds(self):
        # A verdict written before M158 still says `blocking`.
        proposal = self.bf._book_proposal_from_artifacts(self.project, self.book)
        base_capsule, imports = self.bf._book_design_base_capsule(self.project, self.book)
        before = self.snapshot()
        provider = Provider(self.bf, chapters=6)
        with contextlib.redirect_stderr(io.StringIO()):
            _, audit = self.bf._repair_blocked_design(
                self.project, self.book, proposal, {"state": "blocked", "findings": [finding("CH-0001", "CH-0002")]},
                base_capsule, imports, provider,
            )
        self.assertEqual(self.bf._blocking(audit), [])
        self.assertEqual(provider.calls, [])
        self.assertEqual(self.snapshot(), before)
        revise = json.loads((self.book_dir / "needs-revise.json").read_text())
        self.assertEqual(revise["findings"][0]["chapters"], ["CH-0001", "CH-0002"])

    def test_the_hold_reads_past_a_blocking_finding_on_closed_chapters(self):
        provider = Provider(self.bf, chapters=6, audits=[[finding("CH-0004")]] * 3)
        with self.assertRaises(self.bf.BookForgeError):
            with contextlib.redirect_stderr(io.StringIO()):
                self.design(provider)
        path = self.book_dir / "design-audit.json"
        record = json.loads(path.read_text())
        record["findings"].append(finding("CH-0002", ident="F-0002"))
        path.write_text(json.dumps(record))
        holds = self.bf._drafting_holds(self.project, self.book)
        self.assertEqual(sorted(holds), ["CH-0004", "CH-0005", "CH-0006"])
        self.assertNotIn("F-0002", [value for values in holds.values() for value in values])

    def test_a_finding_on_the_premise_rewrites_the_premise_and_no_chapter(self):
        before = {key: value for key, value in self.snapshot().items() if key != "design.md" and key != "outline.yaml"}
        provider = SpineProvider(self.bf, chapters=6, audits=[[premise_finding(self.book)], []])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertEqual(len(provider.spine_capsules), 1)
        repair = provider.spine_capsules[0]["repair"]
        self.assertEqual(repair["rewrite_only"], ["premise"])
        self.assertEqual(provider.spine_capsules[0]["fields_to_rewrite"], {"premise": "A diver decides."})
        self.assertEqual(provider.repair_capsules, [], "no chapter was asked for")
        proposal = self.bf._book_proposal_from_artifacts(self.project, self.book)
        self.assertEqual(proposal["premise"], "A diver decides, in the autumn of 2004.")
        after = {key: value for key, value in self.snapshot().items() if key != "design.md" and key != "outline.yaml"}
        self.assertEqual(after, before, "chapters, prose and state are as they were")
        self.assertIn(f"rewrote {self.book} premise", err.getvalue())
        self.assertIn("the book's premise", err.getvalue())
        record = json.loads((self.book_dir / "design-audit.json").read_text())
        self.assertEqual(record["state"], "design_clean")

    def test_a_premise_finding_that_also_names_a_closed_chapter_repairs_the_premise_only(self):
        provider = SpineProvider(self.bf, chapters=6, audits=[[premise_finding(self.book, "CH-0002")], []])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertEqual(len(provider.spine_capsules), 1)
        self.assertEqual(provider.repair_capsules, [])
        self.assertNotIn("names only closed", err.getvalue())
        self.assertTrue((self.book_dir / "manuscript" / "chapters" / "CH-0002.md").is_file())
        self.assertEqual(json.loads((self.book_dir / "state.yaml").read_text())["closed_chapters"], ["CH-0001", "CH-0002"])

    def test_a_bare_book_id_asks_for_the_premise_and_the_arc(self):
        self.assertEqual(self.bf._spine_repair_scope(self.book, [{"repair_scope": [self.book]}]), ["premise", "arc"])
        self.assertEqual(self.bf._spine_repair_scope(self.book, [{"repair_scope": [f"{self.book}#arc"]}]), ["arc"])
        self.assertEqual(self.bf._spine_repair_scope(self.book, [{"repair_scope": ["BOOK-0999#premise", "CH-0001"]}]), [])

    def test_an_unusable_spine_answer_is_asked_again_then_ends_the_run(self):
        provider = SpineProvider(self.bf, premise="", chapters=6, audits=[[premise_finding(self.book)]])
        with self.assertRaises(self.bf.BookForgeError) as caught:
            with contextlib.redirect_stderr(io.StringIO()):
                self.design(provider)
        self.assertEqual(len(provider.spine_capsules), 2)
        self.assertIn("premise is not a non-empty string", str(caught.exception))
        self.assertTrue((self.book_dir / "manuscript" / "chapters" / "CH-0002.md").is_file())

    def test_a_findings_file_on_the_premise_repairs_the_premise_without_a_hand_edit(self):
        path = self.project / "premise-review.json"
        path.write_text(json.dumps([{"id": "N-1", "rows": [f"{self.book}#premise"], "issue": "The premise says 2005; the brief says autumn 2004."}]))
        provider = SpineProvider(self.bf, chapters=6, audits=[[]])
        with contextlib.redirect_stderr(io.StringIO()):
            self.bf.execute_book_design(
                self.project, self.book, provider=provider, no_chorus=True, no_post_chorus=True, findings=path,
            )
        self.assertEqual([capsule["repair"]["rewrite_only"] for capsule in provider.spine_capsules], [["premise"]])
        self.assertEqual(provider.spine_capsules[0]["repair"]["findings"][0]["repair_scope"], [f"{self.book}#premise"])
        self.assertEqual(provider.repair_capsules, [])
        self.assertEqual(self.bf._book_proposal_from_artifacts(self.project, self.book)["premise"], "A diver decides, in the autumn of 2004.")
        self.assertEqual(json.loads((self.book_dir / "state.yaml").read_text())["closed_chapters"], ["CH-0001", "CH-0002"])

    def test_the_auditor_is_told_how_to_name_the_books_own_fields(self):
        self.assertIn("#premise", self.bf.BOOK_BRIEF_CHECK)
        self.assertIn("`closed_chapters`", self.bf.BOOK_BRIEF_CHECK)


if __name__ == "__main__":
    import unittest

    unittest.main()
