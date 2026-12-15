"""M149: resetting a chapter takes its consequences and its reader state with it.

A book's first and only closed chapter was reset, and `state.yaml` kept the
consequences its close had written: the journal holds no copy of the state
`add-book` wrote, so nothing was restored. Every new draft read the deleted
chapter's facts as book state. A design run then wrote placeholders over the
designed entry and exit in `reader-state.md`.
"""

import json
import unittest

from test_reset_last_chapter import RecordingProvider
from test_advance import AdvanceFixture

PLACEHOLDER = '# Reader State\n\nEntry: {"kept": "reader-state.md"}\n\nIntended exit: {"kept": "reader-state.md"}\n'


class ResetFirstChapterTests(AdvanceFixture):
    def setUp(self):
        super().setUp()
        self.provider = RecordingProvider(self.bf, self.project, self.book)
        self.bf.advance_book(self.project, self.book, until="chapters", provider=self.provider)
        self.dir = self.project / f"books/{self.book}"
        self.designed = self.provider.seen[0][0]  # the reader state the first writer found
        self.assertIn(b"Entry: {", self.designed, "the fixture's design writes an entry state")

    def state(self):
        return json.loads((self.dir / "state.yaml").read_text())

    def reset(self, chapter):
        return self.bf.reset_book(self.project, self.book, confirm=True, chapter=chapter)

    def test_each_close_names_its_chapter_on_its_consequences(self):
        rows = self.state()["consequences"]
        self.assertEqual([row.get("chapter") for row in rows], ["CH-0001", "CH-0002"])

    def test_resetting_the_only_closed_chapter_returns_the_opening_state(self):
        self.reset("CH-0002")
        result = self.reset("CH-0001")
        state = self.state()
        self.assertEqual(state["closed_chapters"], [])
        self.assertEqual(state["consequences"], [])
        self.assertEqual(state["previous_chapter_tail"], "")
        self.assertIn("state.yaml", result["restored"])
        self.assertNotIn("state.yaml", result["not_restored"])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), self.designed)

    def test_a_book_left_with_stale_rows_is_repaired_by_resetting_again(self):
        self.reset("CH-0002")
        self.reset("CH-0001")
        # The state an earlier engine left: no chapter closed, the deleted chapter's
        # facts still there, and the design's placeholders in the reader state.
        state = self.state()
        state["consequences"] = [{"fact": "Mara signed the report.", "entities": [], "scope": "book"}]
        (self.dir / "state.yaml").write_text(json.dumps(state))
        (self.dir / "reader-state.md").write_text(PLACEHOLDER)
        result = self.reset("CH-0001")
        self.assertEqual(self.state()["consequences"], [])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), self.designed)
        self.assertIn("reader-state.md", result["restored"])

    def test_a_last_chapter_without_a_journal_copy_drops_only_its_own_rows(self):
        path = f"books/{self.book}/state.yaml"
        for journal in (self.project / ".book-forge" / "transactions").glob("TXN-*/journal.json"):
            for row in json.loads(journal.read_text()).get("files", []):
                if row.get("path") == path and (self.project / row["staged"]).is_file():
                    (self.project / row["staged"]).write_text("tampered\n")
        state = self.state()
        state["consequences"].append({"fact": "An untagged row.", "entities": [], "scope": "book"})
        (self.dir / "state.yaml").write_text(json.dumps(state))
        result = self.reset("CH-0002")
        self.assertIn("state.yaml", result["not_restored"])
        facts = [row.get("chapter") for row in self.state()["consequences"]]
        self.assertEqual(facts, ["CH-0001", None])


class DesignPlaceholderTests(AdvanceFixture):
    def setUp(self):
        super().setUp()
        self.provider = RecordingProvider(self.bf, self.project, self.book)
        self.bf.advance_book(self.project, self.book, until="chapters", provider=self.provider)
        self.dir = self.project / f"books/{self.book}"
        self.designed = self.provider.seen[0][0]
        self.bf.reset_book(self.project, self.book, confirm=True, chapter="CH-0002")
        self.bf.reset_book(self.project, self.book, confirm=True, chapter="CH-0001")
        (self.dir / "reader-state.md").write_text(PLACEHOLDER)

    def test_a_proposal_loaded_from_a_placeholder_recovers_the_designed_entry(self):
        proposal = self.bf._book_proposal_from_artifacts(self.project, self.book)
        self.assertNotEqual(proposal["entry_state"], {"kept": "reader-state.md"})
        self.assertIn(json.dumps(proposal["entry_state"], ensure_ascii=False, sort_keys=True).encode(), self.designed)

    def test_the_design_never_writes_a_placeholder_into_a_reader_state_that_is_not_live(self):
        proposal = self.bf._book_proposal_from_artifacts(self.project, self.book)
        proposal = {**proposal, "entry_state": {"kept": "reader-state.md"}, "exit_boundary": {"kept": "reader-state.md"}}
        self.bf._write_book_design_outputs(self.project, self.book, proposal)
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), self.designed)


if __name__ == "__main__":
    unittest.main()
