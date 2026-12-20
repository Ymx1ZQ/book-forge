"""M149, M158: a repair round beside the book's only closed chapter leaves its live reader state alone.

The design run loads its proposal while the chapter is closed, so the proposal
holds placeholders for the entry and exit. A round used to reopen the chapter,
and the next round wrote the placeholders over the designed reader state. No
repair reopens a closed chapter now (M158): the round repairs the open chapter
and the reader state the closed one left stays as it is.
"""

import contextlib
import hashlib
import io
import json

from test_design_gate import Project, Provider, finding

PLACEHOLDER = {"kept": "reader-state.md"}


class ReopenKeepsTheDesignedEndsTests(Project):
    def setUp(self):
        super().setUp()
        with contextlib.redirect_stderr(io.StringIO()):
            self.design(Provider(self.bf, chapters=6))
        self.book_dir = self.project / "books" / self.book
        self.designed = (self.book_dir / "reader-state.md").read_bytes()
        self.assertIn(b"Entry: {", self.designed)
        self.close_through_the_journal("CH-0001")
        self.audit_again()

    def close_through_the_journal(self, chapter):
        """Close `chapter` as a promotion does: the reader state goes live, and the journal keeps what it replaced."""
        self.close(chapter)
        live = b"# Reader State\n\nMara has read the warden's log.\n"
        (self.book_dir / "reader-state.md").write_bytes(live)
        transactions = self.project / ".book-forge" / "transactions"
        path = f"books/{self.book}/reader-state.md"
        design_txn = transactions / "TXN-0901"
        (design_txn / "staged").mkdir(parents=True)
        (design_txn / "staged" / "reader-state.md").write_bytes(self.designed)
        sha = lambda data: hashlib.sha256(data).hexdigest()
        (design_txn / "journal.json").write_text(json.dumps({"schema": 1, "id": "TXN-0901", "state": "completed", "files": [
            {"path": path, "base_hash": None, "target_hash": sha(self.designed),
             "staged": str((design_txn / "staged" / "reader-state.md").relative_to(self.project))},
        ]}))
        close_txn = transactions / "TXN-0902"
        close_txn.mkdir(parents=True)
        (close_txn / "journal.json").write_text(json.dumps({"schema": 1, "id": "TXN-0902", "state": "completed", "files": [
            {"path": f"books/{self.book}/manuscript/chapters/{chapter}.md", "base_hash": None, "target_hash": "m", "staged": "x"},
            {"path": path, "base_hash": sha(self.designed), "target_hash": sha(live), "staged": "y"},
        ]}))

    def test_a_round_beside_the_closed_chapter_keeps_its_live_reader_state(self):
        live = (self.book_dir / "reader-state.md").read_bytes()
        provider = Provider(
            self.bf, chapters=6,
            audits=[[finding("CH-0001"), finding("CH-0003", ident="F-0002")], []],
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertNotIn("reopened", err.getvalue())
        self.assertEqual([capsule["repair"]["rewrite_only"] for capsule in provider.repair_capsules], [["CH-0003"]])
        self.assertEqual((self.book_dir / "reader-state.md").read_bytes(), live)
        self.assertNotIn(b"kept", (self.book_dir / "reader-state.md").read_bytes())
        state = json.loads((self.book_dir / "state.yaml").read_text())
        self.assertEqual(state["closed_chapters"], ["CH-0001"])
