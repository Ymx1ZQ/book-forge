"""M120: engine journals are committed, and an advisory call released by design has a receipt.

`.book-forge/adopted.jsonl` and `.book-forge/sequence-repairs.jsonl` were appended
with `open("a")` and never registered with the step, so a `revise --sequence` left
them untracked. And `status` reported `valid: false` with
`accepted_call_unattributed` for every passage check (`CHECK-PASSAGE-…`) and every
ledger call, because the engine hands their claims back after the provider answered
and wrote no receipt for them."""
import contextlib
import inspect
import io
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import test_dash_allowance as dash
from test_continuity_ledger import CH1, CH2, CH3, LedgerProvider, make_book
from test_dash_allowance import NoteFixture, revision
from test_sequence_check import CASE, DOOR, SequenceFixture, answer, chapter, finding, load_module

MODULE_PATH = Path(__file__).parents[1] / "scripts" / "book_forge.py"


def git(project, *args):
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True, text=True, check=True).stdout


class CleanTree:
    def author_commits_everything(self):
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "--allow-empty", "-m", "author")

    def assertClean(self, step):
        self.assertEqual(git(self.project, "status", "--porcelain", "--untracked-files=all"), "", f"after {step}")

    def tracked(self):
        return git(self.project, "ls-files").splitlines()

    def main(self, *arguments):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return self.bf.main(["--project", str(self.project), *arguments])


class SequenceJournalTests(CleanTree, SequenceFixture):
    def test_revise_sequence_commits_its_journal_and_the_adoption(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        self.author_commits_everything()
        self.bf.run_opencode_role = self.provider({"1-reader-a": [answer(finding("Q-01", DOOR, "She stood at the gate."))]}, [])
        self.assertEqual(self.main("revise", "--book", self.book, "--chapter", "CH-0001", "--sequence"), 0)
        self.assertIn("She stood at the gate.", self.manuscript().read_text())
        self.assertIn(".book-forge/sequence-repairs.jsonl", self.tracked())
        self.assertIn(".book-forge/adopted.jsonl", self.tracked())
        self.assertClean("revise --sequence")


class AdoptJournalTests(CleanTree, unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.source = self.project / "books" / "a.md"
        self.source.parent.mkdir(exist_ok=True)
        self.source.write_text("alpha\n")
        self.bf.register_artifact(self.project, "SRC", "source-chapter", path=self.source)
        self.author_commits_everything()

    def test_adopt_commits_its_journal(self):
        self.source.write_text("alpha, edited by hand\n")
        self.author_commits_everything()
        self.assertEqual(self.main("adopt", "SRC", "--reason", "a hand fix"), 0)
        self.assertIn(".book-forge/adopted.jsonl", self.tracked())
        self.assertClean("adopt")


class ContinuityJournalTests(CleanTree, unittest.TestCase):
    FLAG = {"id": "CF-B-0001", "chapter": "CH-0002", "earlier_chapter": "CH-0001", "reason": "two weeks against a month",
            "quotes": [{"chapter": "CH-0001", "quote": "two weeks"}, {"chapter": "CH-0002", "quote": "a month"}]}

    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        manuscript = self.project / "books" / "B" / "manuscript" / "chapters"
        manuscript.mkdir(parents=True)
        (manuscript / "CH-0001.md").write_text("You've been here two weeks.", encoding="utf-8")
        (manuscript / "CH-0002.md").write_text("I have watched you for a month.", encoding="utf-8")
        self.author_commits_everything()
        flags = [dict(self.FLAG, book="B", state="open")]
        self.bf._open_flags = lambda root, book=None: list(flags)
        self.bf._ledger_pass = lambda root, book, runner: flags.clear() or {}
        self.bf.adopt_artifact = lambda root, artifact, reason="": {"stale": []}
        edits = {"edits": [{"chapter": "CH-0002", "old": "for a month", "new": "for two weeks", "why": "CH-0001"}]}
        self.bf._ledger_call = lambda root, task_id, role, capsule, runner: edits

    def test_a_continuity_repair_commits_its_journal(self):
        with contextlib.redirect_stderr(io.StringIO()), self.bf._engine_step(self.project, "continuity repair B"):
            outcome = self.bf._repair_continuity(self.project, "B", None)
        self.assertEqual(outcome["repaired"], ["CF-B-0001"])
        self.assertIn(".book-forge/continuity-repairs.jsonl", self.tracked())
        self.assertClean("continuity repair")


class AppendTests(unittest.TestCase):
    def test_every_append_the_engine_makes_goes_through_the_journal_helper(self):
        bf = load_module()
        appends = re.compile(r"""open\([^)]*["']a[b+]?["']""")
        helper = inspect.getsource(bf._append_journal)
        self.assertEqual(len(appends.findall(helper)), 1)
        self.assertEqual(len(appends.findall(MODULE_PATH.read_text())), 1, "an append outside `_append_journal` is not committed")


class ReleasedCallTests(CleanTree, NoteFixture):
    """A note revision: the reviser's call is promoted; its dash repair and the
    technical editor's check are released by design once they have answered."""

    def revise_with_repair(self):
        self.write(dash.P2, dash.P3, dash.P4, dash.P5)
        provider = dash.Provider([
            revision(p3=dash.P3_DASHED, p4=dash.P4_DASHED), revision(p3=dash.P3_FIXED, p4=dash.P4_FIXED),
        ])
        self.revise(provider)
        # The sequence check reads the paragraphs the revision changed before promotion (M164).
        self.assertEqual(provider.kinds(), ["revise", "revise", "check", "sequence"])

    def attempts(self):
        return json.loads((self.project / ".book-forge/plan.json").read_text())["attempts"]

    def test_the_released_calls_carry_receipts_and_status_reports_the_project_valid(self):
        self.revise_with_repair()
        released = [row for row in self.attempts() if row["state"] == "released"]
        self.assertEqual(
            sorted(row["task"] for row in released),
            [f"CHECK-PASSAGE-{self.book}-CH-0001", f"REVISE-PASSAGE-REPAIR-{self.book}-CH-0001"],
        )
        for row in released:
            receipt = json.loads((self.project / ".book-forge/runs" / row["run"] / "attempts" / row["id"] / "execution-receipt.json").read_text())
            self.assertEqual((receipt["attempt"], receipt["task"], receipt["outcome"]), (row["id"], row["task"], "released"))
            self.assertEqual(receipt["session_id"], row["session_id"])
            self.assertEqual(receipt["provider"], "openrouter")
        report = self.bf.telemetry_report(self.project)
        self.assertEqual(report["calls"]["unattributed"], [])
        # The reviser, its repair, the technical editor and the sequence re-read.
        self.assertEqual((report["calls"]["accepted"], report["calls"]["with_receipts"]), (4, 4))
        self.assertEqual(report["violations"], [])
        self.assertTrue(report["valid"])

    def test_inside_a_step_the_receipts_are_committed(self):
        self.author_commits_everything()
        with self.bf._engine_step(self.project, f"revise {self.book} CH-0001"):
            self.revise_with_repair()
        self.assertEqual(sum(path.endswith("/execution-receipt.json") for path in self.tracked()), 4)
        self.assertClean("revise --note")


class LedgerReceiptTests(unittest.TestCase):
    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World", chorus_models=[])
        self.book = make_book(self.bf, self.project, {"CH-0001": CH1, "CH-0002": CH2, "CH-0003": CH3})

    def test_every_ledger_call_carries_a_receipt_and_status_reports_the_project_valid(self):
        provider = LedgerProvider()
        with contextlib.redirect_stderr(io.StringIO()):
            self.bf.continuity_ledger(self.project, self.book, provider=provider)
        report = self.bf.telemetry_report(self.project)
        self.assertEqual(report["calls"]["unattributed"], [])
        self.assertEqual(report["calls"]["accepted"], len(provider.calls))
        self.assertEqual(report["calls"]["with_receipts"], len(provider.calls))
        self.assertEqual(report["by_role"]["continuity-extractor"]["calls"], provider.count("continuity-extractor"))
        self.assertEqual(report["violations"], [])
        self.assertTrue(report["valid"])


if __name__ == "__main__":
    unittest.main()
