"""M149: a repair round that reopens the book's only closed chapter carries on with the designed reader state.

The design run loaded its proposal while the chapter was closed, so the proposal
held placeholders for the entry and exit. The round reopened the chapter, the
reset put the designed reader state back, and the next round wrote the
placeholders over it.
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

    def test_the_round_after_the_reopen_writes_and_audits_the_designed_ends(self):
        provider = Provider(
            self.bf, chapters=6,
            audits=[[finding("CH-0001")], [finding("CH-0003", ident="F-0002")], []],
        )
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.design(provider)
        self.assertIn("reopened CH-0001", err.getvalue())
        self.assertGreaterEqual(len(provider.repair_capsules), 2, "a second round wrote the design back")
        self.assertEqual((self.book_dir / "reader-state.md").read_bytes(), self.designed)
        state = json.loads((self.book_dir / "state.yaml").read_text())
        self.assertEqual((state["closed_chapters"], state.get("consequences", [])), ([], []))
        # The first audit ran while the chapter was closed and read placeholders; every
        # pass after the reopen reads the designed ends.
        ends = [
            (scope["proposal"].get("entry_state"), scope["proposal"].get("exit_boundary"))
            for scope in provider.audit_scopes if "entry_state" in scope.get("proposal", {})
        ]
        placeholder_at = [index for index, pair in enumerate(ends) if PLACEHOLDER in pair]
        self.assertTrue(placeholder_at, "the first audit read the proposal loaded while the chapter was closed")
        self.assertEqual(placeholder_at, list(range(len(placeholder_at))), "only passes before the reopen")
        self.assertGreater(len(ends), len(placeholder_at), "passes after the reopen read the ends")
