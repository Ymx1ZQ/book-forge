"""M176: a closed chapter's recorded facts are checked again whenever its text changes."""
import contextlib
import io
import json
import unittest

from test_passages import P3, P3_NEW, Provider
from test_restore_chapter import RestoreFixture
from test_revise_facts_only import FACTS, OTHER, REWRITTEN, FactsFixture, FactsProvider
from test_sequence_check import CASE, DOOR, SequenceFixture, answer, chapter, finding

CASE_EDITED = "Mara had already brought the bass case in."
CASE_FACT = "Mara keeps the bass case in the car."


def quiet(call, *args, **kwargs):
    printed = io.StringIO()
    with contextlib.redirect_stderr(printed):
        value = call(*args, **kwargs)
    return value, printed.getvalue()


def no_style_review(project):
    path = project / "book-forge.yaml"
    config = json.loads(path.read_text())
    config["chorus"] = {**(config.get("chorus") or {}), "style_review": False}
    path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")


class FactsCheckFixture(FactsFixture):
    """A closed chapter with two recorded facts, recorded as true to its text."""

    def setUp(self):
        super().setUp()
        no_style_review(self.project)
        self.bf._record_facts_checked(self.project, self.book, "CH-0001", self.manuscript().read_bytes())

    def manuscript(self):
        return self.book_dir / "manuscript/chapters/CH-0001.md"

    def recorded(self):
        return self.bf._facts_checked(self.project, self.book, "CH-0001")

    def due(self):
        return self.bf._facts_due(self.project, self.book, "CH-0001", self.read_state())

    def hand_edit(self, old, new):
        self.manuscript().write_text(self.source().replace(old, new), encoding="utf-8")
        quiet(self.bf.adopt_artifact, self.project, f"SOURCE-{self.book}-CH-0001", reason="by hand", keep_dependents=True)

    def check(self, provider):
        return quiet(self.bf._check_facts, self.project, self.book, "CH-0001", provider)

    def note(self, provider):
        return provider.tasks[0]["notes"][0]["note"]


class DueTests(FactsCheckFixture):
    def test_a_hand_edit_adopted_leaves_the_check_due_with_the_changed_paragraphs(self):
        self.hand_edit(P3, P3_NEW)
        due = self.due()
        self.assertTrue(due["call"])
        self.assertEqual(due["changes"], [{"before": [P3], "after": [3], "now": [P3_NEW]}])
        status = self.bf.status_project(self.project, book_id=self.book)
        self.assertEqual(status["facts_due"], [{"book": self.book, "chapter": "CH-0001", "facts": 2, "against": "changed paragraphs"}])

    def test_an_adopt_at_the_same_text_leaves_nothing_due(self):
        quiet(self.bf.adopt_artifact, self.project, f"SOURCE-{self.book}-CH-0001", reason="again")
        self.assertIsNone(self.due())
        self.assertNotIn("facts_due", self.bf.status_project(self.project, book_id=self.book))

    def test_an_unchanged_chapter_makes_no_call(self):
        provider = FactsProvider()
        self.assertEqual(self.check(provider)[0], None)
        self.assertEqual(provider.roles, [])

    def test_a_change_between_paragraphs_only_records_the_text_with_no_call(self):
        self.manuscript().write_text(self.source().replace(f"{P3}\n\n", f"{P3}\n\n\n"), encoding="utf-8")
        provider = FactsProvider()
        self.assertIsNone(self.check(provider)[0])
        self.assertEqual(provider.roles, [])
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))

    def test_a_chapter_with_no_recorded_facts_records_its_text_with_no_call(self):
        self.write_state(consequences=[OTHER])
        self.hand_edit(P3, P3_NEW)
        provider = FactsProvider()
        self.assertIsNone(self.check(provider)[0])
        self.assertEqual(provider.roles, [])
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))
        self.assertNotIn("facts_due", self.bf.status_project(self.project, book_id=self.book))


class CheckTests(FactsCheckFixture):
    def test_the_check_sends_the_paragraphs_before_and_after_and_the_facts_and_takes_a_rewrite(self):
        self.hand_edit(P3, P3_NEW)
        provider = FactsProvider()
        report, printed = self.check(provider)
        self.assertEqual(provider.roles, ["reviser"])
        task = provider.tasks[0]
        self.assertIs(task["facts_only"], True)
        self.assertEqual(task["allowed"], [])
        self.assertEqual(task["facts"], [{"n": 1, "fact": FACTS[0]["fact"]}, {"n": 2, "fact": FACTS[1]["fact"]}])
        note = self.note(provider)
        self.assertIn(f"Before:\n{P3}\n\nNow, paragraph 3:\n{P3_NEW}", note)
        self.assertIn("one that only the paragraphs as they read before stated", note)
        self.assertIn("A fact about the rest of the chapter stands.", note)
        self.assertIn("does not connect, or what the chapter sets up for a later one, stands", note)
        self.assertEqual(report["state"], "facts checked")
        self.assertEqual(report["against"], "changed paragraphs")
        self.assertEqual(report["facts"], [1])
        self.assertEqual([row["fact"] for row in self.read_state()["consequences"]], [OTHER["fact"], REWRITTEN, FACTS[1]["fact"]])
        self.assertEqual(self.work_facts(), [REWRITTEN, FACTS[1]["fact"]])
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))
        self.assertIsNone(self.due())
        self.assertIn("[facts] CH-0001: fact 1 rewritten", printed)

    def test_an_answer_with_no_rewrite_records_the_text_and_changes_nothing(self):
        self.hand_edit(P3, P3_NEW)
        state, work = self.read_state(), self.work_facts()
        report, printed = self.check(FactsProvider(facts=[]))
        self.assertEqual(report["facts"], [])
        self.assertEqual(self.read_state(), state)
        self.assertEqual(self.work_facts(), work)
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))
        self.assertIn("every recorded fact stands", printed)
        self.assertNotIn("not applied", printed)

    def test_a_chapter_with_no_recorded_hash_gets_the_whole_chapter_note(self):
        (self.project / ".book-forge/facts-checked.json").unlink()
        self.assertEqual(self.due()["changes"], None)
        status = self.bf.status_project(self.project, book_id=self.book)
        self.assertEqual(status["facts_due"][0]["against"], "whole chapter")
        provider = FactsProvider(facts=[])
        report, _ = self.check(provider)
        self.assertEqual(report["against"], "whole chapter")
        note = self.note(provider)
        self.assertIn("read the whole chapter in `paragraphs`", note)
        self.assertIn("or that says something happens in it which it does not show", note)
        self.assertIn("does not connect, or what the chapter sets up for a later one, stands", note)
        self.assertNotIn("Before:", note)
        self.assertEqual(len(provider.tasks[0]["paragraphs"]), 4)
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))

    def test_a_failed_call_leaves_the_check_due(self):
        self.hand_edit(P3, P3_NEW)
        before = self.recorded()

        class Failing(FactsProvider):
            def __call__(inner, role, envelope, attempt_dir):
                raise self.bf.BookForgeError("the provider failed")

        with self.assertRaises(self.bf.BookForgeError):
            self.check(Failing())
        self.assertEqual(self.recorded(), before)
        self.assertTrue(self.due()["call"])
        plan = self.bf._load_plan(self.project)
        task = next(row for row in plan["tasks"] if row["id"] == f"REVISE-FACTS-{self.book}-CH-0001")
        self.assertEqual(task["state"], "pending")


class RevisionRecordTests(FactsCheckFixture):
    def test_a_passage_revision_from_checked_facts_records_the_text_it_leaves(self):
        quiet(self.bf.revise_passages, self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider())
        self.assertIn(P3_NEW, self.source())
        self.assertEqual(self.recorded(), self.bf._file_hash(self.manuscript()))
        self.assertIsNone(self.due())

    def test_a_passage_revision_leaves_a_check_already_due(self):
        (self.project / ".book-forge/facts-checked.json").unlink()
        quiet(self.bf.revise_passages, self.project, self.book, "CH-0001", [{"note": "Drop the negation.", "paragraphs": [3]}], Provider())
        self.assertIsNone(self.recorded())
        self.assertEqual(self.due()["changes"], None)


class RunTests(FactsCheckFixture):
    def add_open_chapter(self):
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        (self.book_dir / "chapters/CH-0002.json").write_text(json.dumps(contract))

    def test_the_check_runs_before_the_next_chapter_is_drafted(self):
        self.add_open_chapter()
        self.hand_edit(P3, P3_NEW)
        provider = FactsProvider()
        result, _ = quiet(self.bf.run_next, self.project, provider=provider)
        self.assertEqual(result["state"], "facts checked")
        self.assertEqual(result["chapter"], "CH-0001")
        self.assertEqual(provider.roles, ["reviser"])
        self.assertFalse((self.book_dir / "work/CH-0002/draft.md").exists())
        self.assertIsNone(self.due())

    def test_a_closed_chapter_later_in_the_book_is_checked_before_an_open_one_is_drafted(self):
        # CH-0001 is open again and CH-0002 closed, with facts no check has read.
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        (self.book_dir / "chapters/CH-0002.json").write_text(json.dumps(contract))
        (self.book_dir / "manuscript/chapters/CH-0002.md").write_text(self.source(), encoding="utf-8")
        self.manuscript().unlink()
        self.write_state(closed_chapters=["CH-0002"], consequences=[{**FACTS[0], "chapter": "CH-0002"}])
        provider = FactsProvider(facts=[])
        result, _ = quiet(self.bf.run_next, self.project, provider=provider)
        self.assertEqual((result["state"], result["chapter"]), ("facts checked", "CH-0002"))
        self.assertEqual(provider.roles, ["reviser"])


class SequenceEditTests(SequenceFixture):
    """The reviser writes a fact from a sentence that the sequence check then edits."""

    def close_with_an_edit(self):
        no_style_review(self.project)
        provider = self.provider(
            {"1-reader-a": [answer(finding("Q-01", CASE, CASE_EDITED))]},
            [self.revision(chapter(CASE, DOOR), consequences=[{"fact": CASE_FACT, "entities": [], "scope": "book"}])],
        )
        quiet(self.close, provider)
        self.assertIn(CASE_EDITED, self.manuscript().read_text())

    def test_a_sequence_edit_after_the_facts_were_written_is_due_at_the_next_run(self):
        self.close_with_an_edit()
        state = json.loads((self.project / f"books/{self.book}/state.yaml").read_text())
        due = self.bf._facts_due(self.project, self.book, "CH-0001", state)
        self.assertTrue(due["call"])
        self.assertEqual(due["changes"][0]["after"], [2])
        self.assertIn(CASE, due["changes"][0]["before"][0])
        self.assertIn(CASE_EDITED, due["changes"][0]["now"][0])
        fixed = "Mara has brought the bass case in."
        provider = self.provider({}, [{"paragraphs": [], "dispositions": [], "facts": [{"n": 1, "fact": fixed, "paragraphs": [2]}]}])
        result, _ = quiet(self.bf.run_next, self.project, book_id=self.book, provider=provider)
        self.assertEqual((result["state"], result["facts"]), ("facts checked", [1]))
        state = json.loads((self.project / f"books/{self.book}/state.yaml").read_text())
        self.assertEqual([row["fact"] for row in state["consequences"]], [fixed])
        self.assertIsNone(self.bf._facts_due(self.project, self.book, "CH-0001", state))

    def test_a_close_with_no_edit_leaves_nothing_due(self):
        no_style_review(self.project)
        quiet(self.close, self.provider({}, [self.revision(chapter(CASE, DOOR), consequences=[{"fact": CASE_FACT, "entities": [], "scope": "book"}])]))
        state = json.loads((self.project / f"books/{self.book}/state.yaml").read_text())
        self.assertIsNone(self.bf._facts_due(self.project, self.book, "CH-0001", state))


class RestoreTests(RestoreFixture):
    def recorded(self):
        return self.bf._facts_checked(self.project, self.book, "CH-0001")

    def test_a_restore_brings_back_the_text_the_facts_were_true_to_at_the_commit(self):
        then = self.recorded()
        self.assertIsNotNone(then)
        self.write_again("CH-0001")
        self.assertNotEqual(self.recorded(), then)
        quiet(self.restore, "CH-0001")
        self.assertEqual(self.recorded(), then)
        self.assertIsNone(self.bf._facts_due(self.project, self.book, "CH-0001", self.state()))

    def test_a_restore_from_a_commit_that_recorded_none_leaves_a_whole_chapter_check(self):
        path = self.project / ".book-forge/facts-checked.json"
        kept = path.read_bytes()
        path.unlink()
        self.git("add", "-A")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-q", "-m", "no record")
        commit = self.git("rev-parse", "HEAD").strip()
        path.write_bytes(kept)
        self.write_again("CH-0001")
        self.assertIsNotNone(self.recorded())
        quiet(self.restore, "CH-0001", commit=commit)
        self.assertIsNone(self.recorded())


if __name__ == "__main__":
    unittest.main()
