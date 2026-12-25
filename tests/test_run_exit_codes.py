"""M175: `run` exits 3 when the next `run` takes up what failed, and 2 when it must stop.

A loop on `run --next` stopped on exit 2 for a sequence check left open, which
fails the revision without blocking it and is revised again by the next `run`."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from engagement_support import with_engagement_fields
from test_review import MODEL, RoleProvider, cold_answer, load_module
from test_sequence_check import (
    CASE, DOOR, STUCK_READS, SeqProvider, SequenceFixture, chapter,
)

REPAIRED = {"finding": "Q-0001", "action": "repaired", "evidence": "the year", "loss": "none", "supersedes": []}


class RefusingReviser(SeqProvider):
    """Refuses the reviser's first `refusals` asks, then answers as scripted."""

    def __init__(self, refusals, refused, responses, reads=None):
        super().__init__(responses, reads)
        self.refusals = refusals
        self.refused = refused

    def __call__(self, role, envelope, attempt_dir):
        if role == "reviser" and self.refusals:
            self.refusals -= 1
            raise self.refused
        return super().__call__(role, envelope, attempt_dir)


class CommandLine:
    def cli(self, *arguments):
        """`run --book BOOK --next` through `main`, with its exit code and stderr."""
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = self.bf.main(["--project", str(self.project), "run", *(arguments or ("--book", self.book, "--next"))])
        return code, err.getvalue()

    def frontier(self):
        return [str(task["id"]) for task in self.bf.ready_frontier(self.project)]


class RevisionExitTests(CommandLine, SequenceFixture):
    """The chapter is drafted; each `run` reviews it and revises it."""

    def reviser(self):
        return f"REVISE-{self.book}-CH-0001"

    def test_a_sequence_check_left_open_is_exit_3_and_the_next_run_takes_the_revision(self):
        self.bf.run_opencode_role = self.provider(STUCK_READS, [self.revision(chapter(CASE, DOOR))])
        code, err = self.cli()
        self.assertEqual(code, 3, err)
        self.assertIn("Sequence check left 1 findings open; chapter remains unpromoted", err)
        self.assertIn(f"{self.reviser()} failed and is ready again (1 of 3 failed runs in a row)", err)
        self.assertIn("the next `run --next` takes it again", err)
        self.assertEqual(self.task_state(self.reviser()), "pending")
        self.assertIn(self.reviser(), self.frontier())
        self.assertEqual(self.held(), [])

        self.bf.run_opencode_role = SeqProvider({"reviser": [self.revision(chapter(CASE, DOOR), [REPAIRED])]})
        code, err = self.cli()
        self.assertEqual(code, 0, err)
        self.assertTrue(self.manuscript().is_file())

    def test_the_third_failure_in_a_row_is_exit_2(self):
        self.bf.run_opencode_role = self.provider(STUCK_READS, [self.revision(chapter(CASE, DOOR))])
        self.assertEqual(self.cli()[0], 3)
        self.bf.run_opencode_role = SeqProvider({"reviser": [self.revision(chapter(CASE, DOOR), [REPAIRED])]}, STUCK_READS)
        code, err = self.cli()
        self.assertEqual(code, 3, err)
        self.assertIn("(2 of 3 failed runs in a row)", err)
        self.bf.run_opencode_role = SeqProvider({"reviser": [self.revision(chapter(CASE, DOOR), [REPAIRED])]}, STUCK_READS)
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn(f"{self.reviser()} failed in 3 runs in a row: Sequence check left 1 findings open", err)
        self.assertIn("Read the attempt's raw output before spending another call", err)

    def test_refused_asks_inside_one_run_count_as_one_failed_run(self):
        # Refused twice, answered on the third ask, then left open by its sequence
        # check: three failed attempts of the revision, and one `run`.
        self.bf.SILENCE_RETRY_DELAYS = {}
        refused = self.bf.ProviderProducedNothing("nothing on the wire")
        self.bf.run_opencode_role = RefusingReviser(
            2, refused, {"cold-reader": [cold_answer()], "technical-editor": [{"findings": [], "consequences": []}],
                         "reviser": [self.revision(chapter(CASE, DOOR))]}, STUCK_READS,
        )
        code, err = self.cli()
        self.assertEqual(code, 3, err)
        self.assertIn(f"{self.reviser()} failed and is ready again (1 of 3 failed runs in a row)", err)
        states = [row["state"] for row in self.plan()["attempts"] if row["task"] == self.reviser()]
        self.assertEqual(states, ["validation_failed"] * 3)

    def test_a_read_refused_on_every_ask_ends_the_third_run_on_exit_2(self):
        # `run` asks a refused call four times inside the command; three such runs
        # in a row are exit 2, so a loop on exit 3 ends.
        self.bf.SILENCE_RETRY_DELAYS = {}
        refused = self.bf.ProviderProducedNothing("nothing on the wire")
        both = f"{self.reviser()}, {self.seq('1-reader-a')}"
        for number in (1, 2, 3):
            self.bf.run_opencode_role = self.provider(
                {"1-reader-a": [refused] * 4}, [self.revision(chapter(CASE, DOOR))] * 4,
            )
            code, err = self.cli()
            if number < 3:
                self.assertEqual(code, 3, err)
                self.assertIn(f"{both} failed and are ready again ({number} of 3 failed runs in a row)", err)
                self.assertIn("takes them again", err)
        self.assertEqual(code, 2, err)
        self.assertIn(f"{both} failed in 3 runs in a row: nothing on the wire", err)

    def test_a_run_that_closes_the_chapter_ends_the_count(self):
        self.bf.run_opencode_role = self.provider(STUCK_READS, [self.revision(chapter(CASE, DOOR))])
        self.assertEqual(self.cli()[0], 3)
        marked = [row.get("run_again") for row in self.plan()["attempts"] if row["task"] == self.reviser()]
        self.assertEqual(marked, [1])
        self.assertEqual(self.bf._runs_failed_in_a_row(self.plan(), self.reviser()), 2)
        self.bf.run_opencode_role = SeqProvider({"reviser": [self.revision(chapter(CASE, DOOR), [REPAIRED])]})
        self.assertEqual(self.cli()[0], 0)
        self.assertEqual(self.bf._runs_failed_in_a_row(self.plan(), self.reviser()), 1)

    def test_a_provider_limit_in_a_sequence_read_is_exit_2_though_the_revision_is_pending(self):
        limit = self.bf.ProviderLimitReached("Key limit exceeded (daily limit)")
        self.bf.run_opencode_role = self.provider({"1-reader-a": [limit]}, [self.revision(chapter(CASE, DOOR))])
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn("Key limit exceeded", err)
        self.assertEqual(self.task_state(self.reviser()), "pending")

    def test_a_pause_during_the_sequence_check_keeps_exit_2(self):
        bf, project = self.bf, self.project

        class Pausing(SeqProvider):
            paused = False

            def __call__(inner, role, envelope, attempt_dir):
                if role == "sequence-checker" and not inner.paused:
                    inner.paused = True
                    bf.pause_run(project)
                return super().__call__(role, envelope, attempt_dir)

        self.bf.run_opencode_role = Pausing({
            "cold-reader": [cold_answer()], "technical-editor": [{"findings": [], "consequences": []}],
            "reviser": [self.revision(chapter(CASE, DOOR))],
        }, STUCK_READS)
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn("Run does not accept dispatch while", err)
        self.assertEqual(self.task_state(self.reviser()), "pending")

    def test_a_pause_before_the_step_keeps_exit_2(self):
        self.bf.start_run(self.project)
        self.bf.pause_run(self.project)
        self.bf.run_opencode_role = self.provider({}, [self.revision(chapter(CASE, DOOR))])
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn("Run does not accept dispatch while paused", err)

    def test_a_book_another_driver_holds_is_exit_2(self):
        path = self.bf._advance_lock_path(self.bf._project_root(self.project), self.book)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("1\n", encoding="utf-8")  # pid 1 is always alive
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn("pid 1", err)

    def test_an_unknown_book_is_exit_2(self):
        code, err = self.cli("--book", "BOOK-0099", "--next")
        self.assertEqual(code, 2, err)
        self.assertIn("Unknown book: BOOK-0099", err)


class Writer(RoleProvider):
    """Answers the writer with what each test scripts: text, or an exception to raise."""

    def __init__(self, answers):
        super().__init__({})
        self.answers = list(answers)

    def __call__(self, role, envelope, attempt_dir):
        value = self.answers.pop(0)
        if isinstance(value, BaseException):
            raise value
        return {"text": value, "provider": "openrouter", "model": MODEL, "variant": "low", "session_id": "ses-writer",
                "tokens": {"input": 1000, "output": 800}, "cost": .001, "latency_ms": 10, "finish": "stop"}


class DraftExitTests(CommandLine, unittest.TestCase):
    """The chapter has a contract and no draft; `run` asks the writer."""

    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "world"
        self.bf.init_project(self.project, "World")
        self.book = self.bf.add_book(self.project, "Book")["id"]
        chapters = self.project / f"books/{self.book}/chapters"
        chapters.mkdir()
        (chapters / "CH-0001.json").write_text(json.dumps(with_engagement_fields({
            "schema": 1, "book": self.book, "id": "CH-0001", "order": 1, "title": "Chapter",
            "pov": "CHR-0001", "beats": ["Find signal"], "plants": [], "reveals": [],
            "target_words": 700, "imports": ["UNI-0001#kernel"], "pivotal": None,
        })))
        self.task = f"DRAFT-{self.book}-CH-0001"

    def plan(self):
        return json.loads((self.project / ".book-forge/plan.json").read_text())

    def test_an_unknown_outcome_is_exit_2_with_the_halt_message(self):
        self.bf.run_opencode_role = Writer([self.bf.ProviderOutcomeUnknown("ses-1", "Accepted call produced no observable text")])
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn(f"outcome unknown for {self.task}", err)
        self.assertIn("resume --resolve-unknown TASK:retry|abandon", err)
        self.assertIn("run failed: Accepted call produced no observable text", err)

    def test_a_task_that_spent_its_retries_is_exit_2_with_the_halt_message(self):
        self.bf._ensure_draft_task(self.bf._project_root(self.project), self.book, "CH-0001")
        plan = self.plan()
        next(task for task in plan["tasks"] if task["id"] == self.task)["auto_retries"] = self.bf.MAX_AUTO_RETRIES
        self.bf._save_plan(self.project, plan)
        self.bf.run_opencode_role = Writer(["not json", "still not json"])
        code, err = self.cli()
        self.assertEqual(code, 2, err)
        self.assertIn(f"{self.task} failed {self.bf.MAX_AUTO_RETRIES} times in a row and will not be retried again", err)

    def test_a_failure_that_blocks_and_recovery_returns_to_pending_is_exit_3(self):
        # Recovery returns it to pending, as the next claim would and as `advance`
        # retries it, so a driver that stopped on it called a person for nothing.
        self.bf.run_opencode_role = Writer(["not json", "still not json"])
        code, err = self.cli()
        self.assertEqual(code, 3, err)
        self.assertIn("Chapter draft blocked after one repair", err)
        self.assertIn(f"{self.task} failed and is ready again (1 of 3 failed runs in a row)", err)
        self.assertIn(self.task, {str(task["id"]) for task in self.bf.ready_frontier(self.project)})


if __name__ == "__main__":
    unittest.main()
