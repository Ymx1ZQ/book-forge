"""M133: resetting the last chapter puts the book back where it stood before that chapter closed."""
import json
import unittest

from test_advance import AdvanceFixture, ScriptedProvider


class RecordingProvider(ScriptedProvider):
    """Keeps the reader state and consequences as they stand when each writer is called."""

    def __init__(self, bf, project, book, **kwargs):
        super().__init__(bf, **kwargs)
        self.project, self.book = project, book
        self.seen = []

    def __call__(self, role, envelope, attempt_dir, *args, **kwargs):
        if role == "writer":
            book = self.project / f"books/{self.book}"
            state = json.loads((book / "state.yaml").read_text())
            self.seen.append(((book / "reader-state.md").read_bytes(), state.get("consequences")))
        result = super().__call__(role, envelope, attempt_dir, *args, **kwargs)
        if role == "reviser":
            # Each close leaves its own reader state and consequence, so a restore
            # that picked the wrong one shows.
            value = json.loads(result["text"])
            value["reader_state"] = f"Mara asked, after writer call {len(self.seen)}."
            value["consequences"] = [{"fact": f"Mara keeps log {len(self.seen)}.", "entities": [], "scope": "book"}]
            result["text"] = json.dumps(value)
        return result


class ResetLastChapterTests(AdvanceFixture):
    def setUp(self):
        super().setUp()
        self.provider = RecordingProvider(self.bf, self.project, self.book)
        self.bf.advance_book(self.project, self.book, until="chapters", provider=self.provider)
        self.dir = self.project / f"books/{self.book}"
        self.after_first = self.provider.seen[-1]  # as the second chapter's writer found it
        ledger = self.dir / "work" / "continuity"
        (ledger / "facts").mkdir(parents=True, exist_ok=True)
        for chapter in ("CH-0001", "CH-0002"):
            (ledger / "facts" / f"{chapter}.json").write_text(json.dumps({"facts": []}))
        flags = [
            {"id": "CF-1", "state": "open", "chapter": "CH-0002", "earlier_chapter": "CH-0001", "quotes": []},
            {"id": "CF-2", "state": "open", "chapter": "CH-0001", "earlier_chapter": "CH-0001",
             "quotes": [{"chapter": "CH-0002", "quote": "x"}]},
            {"id": "CF-3", "state": "open", "chapter": "CH-0001", "earlier_chapter": "CH-0001", "quotes": []},
        ]
        (ledger / "flags.json").write_text(json.dumps(
            {"schema": 1, "book": self.book, "flags": flags, "checked": {"CH-0001": "a", "CH-0002": "b"}}
        ))

    def state(self):
        return json.loads((self.dir / "state.yaml").read_text())

    def reset(self, chapter):
        return self.bf.reset_book(self.project, self.book, confirm=True, chapter=chapter)

    def test_the_reader_state_and_consequences_go_back_to_the_chapter_before(self):
        self.assertNotEqual(
            ((self.dir / "reader-state.md").read_bytes(), self.state().get("consequences")), self.after_first,
            "the second chapter's close changed what this test checks",
        )
        result = self.reset("CH-0002")
        self.assertEqual(result["restored"], ["reader-state.md", "state.yaml"])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), self.after_first[0])
        self.assertEqual(self.state().get("consequences"), self.after_first[1])
        self.assertEqual(self.state()["closed_chapters"], ["CH-0001"])
        tail = (self.dir / "manuscript/chapters/CH-0001.md").read_text()[-2000:]
        self.assertEqual(self.state()["previous_chapter_tail"], tail)

    def test_the_chapter_leaves_the_continuity_ledger(self):
        result = self.reset("CH-0002")
        ledger = self.dir / "work" / "continuity"
        self.assertFalse((ledger / "facts" / "CH-0002.json").exists())
        self.assertTrue((ledger / "facts" / "CH-0001.json").exists())
        self.assertEqual(result["dropped_flags"], ["CF-1", "CF-2"])
        flags = json.loads((ledger / "flags.json").read_text())
        self.assertEqual([row["id"] for row in flags["flags"]], ["CF-3"])
        self.assertEqual(flags["checked"], {"CH-0001": "a"})

    def test_a_chapter_that_is_not_the_last_leaves_the_reader_state_alone(self):
        reader, consequences = (self.dir / "reader-state.md").read_bytes(), self.state().get("consequences")
        result = self.reset("CH-0001")
        self.assertEqual(result["restored"], [])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), reader)
        self.assertEqual(self.state().get("consequences"), consequences)

    def test_a_copy_that_fails_its_hash_is_not_restored(self):
        path = f"books/{self.book}/reader-state.md"
        for journal in (self.project / ".book-forge" / "transactions").glob("TXN-*/journal.json"):
            for row in json.loads(journal.read_text()).get("files", []):
                if row.get("path") == path:
                    staged = self.project / row["staged"]
                    if staged.is_file():
                        staged.write_text("tampered\n")
        reader = (self.dir / "reader-state.md").read_bytes()
        result = self.reset("CH-0002")
        self.assertIn("reader-state.md", result["not_restored"])
        self.assertEqual((self.dir / "reader-state.md").read_bytes(), reader)


if __name__ == "__main__":
    unittest.main()
