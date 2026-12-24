"""M114: sentences an editor asked to keep are recorded once under the book, and
every later revision of the chapter keeps them word for word: a note revision asks
once to put a dropped one back and reverts the paragraph if it is still gone; a
sequence edit, a continuity edit or a humanize note that touches one is skipped and
reported; a style re-revision that drops one is refused."""
import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

import test_dash_allowance as dash
from test_dash_allowance import P3_DASHED, P4_DASHED, P4_FIXED, NoteFixture, revision
from test_sequence_check import CASE, DOOR, SeqProvider, SequenceFixture, answer, chapter, finding, load_module

PROMPTS = Path(__file__).parents[1] / "assets" / "prompts"

HEAD = "# The Dawn Barge"
KEPT = "The ninth was out."
P2 = f"Mara climbed the tower at dawn and counted the lamps. {KEPT}"
P2_DROPPED = "Mara climbed the tower at dawn and counted the lamps, all but the ninth burning."
P2_RESTORED = f"Mara climbed the tower at first light and counted the lamps. {KEPT}"
P3 = "She read the letter twice."
P3_FIXED = "She read the letter from the harbor twice."
P4 = "Below, the barge waited with its ropes slack."


class Provider(dash.Provider):
    """The passage reviser and the technical editor as in M108, and the humanize reader."""

    def __init__(self, revisions, humanize=()):
        super().__init__(revisions)
        self.humanize = list(humanize)

    def __call__(self, role, envelope, attempt_dir):
        payload = envelope["payload"]
        if "Read a finished chapter for the sentence shapes" not in payload["role_prompt"]:
            return super().__call__(role, envelope, attempt_dir)
        self.asked.append(("humanize", payload["task"]))
        return {
            "text": json.dumps({"notes": self.humanize}), "provider": "openrouter", "model": payload["model"],
            "variant": payload["variant"], "session_id": f"ses-{len(self.asked)}",
            "tokens": {"input": 10, "output": 10}, "cost": 0.0, "latency_ms": 1, "finish": "stop",
        }


def forbidden(*args, **kwargs):
    raise AssertionError("no model may be called")


class KeptFixture(NoteFixture):
    def setUp(self):
        super().setUp()
        self.write(P2, P3, P4)

    def keep(self, *sentences):
        return self.bf.keep_sentences(self.project, self.book, "CH-0001", list(sentences))

    def feedback(self):
        return self.project / f"books/{self.book}/feedback/CH-0001.json"

    def note(self, provider, paragraphs=(2,)):
        return self.bf.revise_passages(
            self.project, self.book, "CH-0001", [{"note": "Say how long the climb took.", "paragraphs": list(paragraphs)}], provider,
        )

    def main(self, *arguments):
        self.bf.run_opencode_role = forbidden
        stderr = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            code = self.bf.main(["--project", str(self.project), "revise", "--book", self.book, "--chapter", "CH-0001", *arguments])
        return code, stderr.getvalue()

    def file(self, name, value):
        path = Path(self.temp.name) / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)


class RecordTests(KeptFixture):
    def test_kept_sentences_are_recorded_once_under_the_book(self):
        self.assertEqual(self.keep(KEPT)["keep"], [KEPT])
        self.assertEqual(self.keep(KEPT, P3)["keep"], [KEPT, P3])
        self.assertEqual(json.loads(self.feedback().read_text())["keep"], [KEPT, P3])

    def test_a_sentence_the_chapter_does_not_contain_is_refused_with_the_sentence_quoted(self):
        with self.assertRaisesRegex(self.bf.BookForgeError, re.escape('"The tenth was out."')):
            self.keep(KEPT, "The tenth was out.")
        self.assertFalse(self.feedback().exists())

    def test_the_notes_file_may_be_an_object_that_carries_the_kept_sentences(self):
        path = self.file("notes.json", {"notes": [{"note": "a", "anchor": "x"}], "keep": [KEPT]})
        args = self.bf.build_parser().parse_args(["revise", "--book", "B", "--chapter", "CH-0001", "--notes", path])
        self.assertEqual(self.bf._cli_notes(args), [{"note": "a", "anchor": "x"}])
        self.assertEqual(self.bf._cli_keep(args), [KEPT])

    def test_revise_keep_records_the_sentences_and_calls_nobody(self):
        code, _ = self.main("--keep", self.file("keep.json", [KEPT]))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.feedback().read_text())["keep"], [KEPT])

    def test_a_kept_sentence_the_chapter_lacks_stops_the_revision_before_any_call(self):
        before = self.path().read_text()
        path = self.file("notes.json", {"notes": [{"note": "Say how long the climb took.", "anchor": "climbed"}], "keep": ["The tenth was out."]})
        code, stderr = self.main("--notes", path)
        self.assertEqual(code, 2)
        self.assertIn('"The tenth was out."', stderr)
        self.assertEqual(self.path().read_text(), before)
        self.assertFalse(self.feedback().exists())


class NoteRevisionTests(KeptFixture):
    def test_the_reviser_is_told_the_kept_sentences_and_a_rewrite_that_keeps_them_costs_no_extra_call(self):
        self.keep(KEPT)
        provider = Provider([revision(p2=P2_RESTORED)])
        report = self.note(provider)
        self.assertEqual(provider.kinds(), ["revise", "check", "sequence"])
        self.assertEqual(provider.tasks("revise")[0]["keep"], [KEPT])
        self.assertEqual(report["changed"], [2])
        self.assertIn(P2_RESTORED, self.path().read_text())

    def test_a_later_revision_reads_what_an_earlier_one_recorded(self):
        self.keep(KEPT)
        self.note(Provider([revision(p2=P2_RESTORED)]))
        provider = Provider([revision(p3=P3_FIXED)])
        self.note(provider, paragraphs=(3,))
        self.assertEqual(provider.tasks("revise")[0]["keep"], [KEPT])
        self.assertEqual(json.loads(self.feedback().read_text())["keep"], [KEPT])

    def test_a_paragraph_that_drops_a_kept_sentence_is_asked_once_to_put_it_back(self):
        self.keep(KEPT)
        provider = Provider([revision(p2=P2_DROPPED), revision(p2=P2_RESTORED)])
        report = self.note(provider)
        self.assertEqual(provider.kinds(), ["revise", "revise", "check", "sequence"])
        repair = provider.tasks("revise")[1]
        self.assertEqual(repair["allowed"], [2])
        (note,) = repair["notes"]
        self.assertIn(f'"{KEPT}"', note["note"])
        self.assertEqual({row["n"]: row["text"] for row in repair["paragraphs"]}[2], P2_DROPPED)
        self.assertEqual([c["after"] for c in provider.tasks("check")[0]["changes"]], [P2_RESTORED])
        self.assertEqual((report["changed"], report["reverted"]), ([2], []))
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2_RESTORED, P3, P4)) + "\n")
        record = json.loads((self.project / f"books/{self.book}/reviews/CH-0001/passages.json").read_text())
        self.assertEqual(record["revisions"][0]["keep"], {"sentences": [KEPT], "rewritten": [2]})

    def test_a_paragraph_still_without_it_reverts_and_says_which_sentence(self):
        self.keep(KEPT)
        report = self.note(Provider([revision(p2=P2_DROPPED), revision(p2=P2_DROPPED)]))
        self.assertEqual(report["state"], "unchanged")
        ((reverted),) = report["reverted"]
        self.assertEqual(reverted["n"], 2)
        self.assertIn("kept sentence", reverted["why"])
        self.assertIn(f'"{KEPT}"', reverted["why"])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2, P3, P4)) + "\n")

    def test_dashes_past_the_allowance_and_a_dropped_sentence_are_asked_in_one_call(self):
        self.keep(KEPT)
        provider = Provider([
            revision(p2=P2_DROPPED, p3=P3_DASHED, p4=P4_DASHED),
            revision(p2=P2_RESTORED, p4=P4_FIXED),
        ])
        report = self.note(provider, paragraphs=(2, 3, 4))
        self.assertEqual(provider.kinds(), ["revise", "revise", "check", "sequence"])
        repair = provider.tasks("revise")[1]
        self.assertEqual(repair["allowed"], [2, 4])
        self.assertEqual([row["id"] for row in repair["notes"]], ["DASHES", "KEEP"])
        self.assertEqual(report["changed"], [2, 3, 4])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2_RESTORED, P3_DASHED, P4_FIXED)) + "\n")

    def test_the_passage_reviser_prompt_keeps_the_sentences_word_for_word(self):
        self.assertIn("`keep`", (PROMPTS / "passage-reviser.md").read_text())
        self.assertIn("`keep`", (PROMPTS / "reviser.md").read_text())


class HumanizeTests(KeptFixture):
    def test_a_note_that_would_rewrite_a_kept_sentence_is_skipped_and_reported(self):
        self.keep(KEPT)
        provider = Provider([revision(p3=P3_FIXED)], humanize=[
            {"n": 2, "shape": 3, "quote": KEPT, "note": "A fragment kept for rhythm."},
            {"n": 3, "shape": 7, "quote": "read the letter twice", "note": "Say where it came from."},
        ])
        report = self.bf.humanize_book(self.project, self.book, "CH-0001", provider)["chapters"][0]
        self.assertEqual(report["skipped"], [{"n": 2, "quote": KEPT, "kept": KEPT}])
        self.assertEqual([note["paragraphs"] for note in provider.tasks("revise")[0]["notes"]], [[3]])
        self.assertEqual(self.path().read_text(), "\n\n".join((HEAD, P2, P3_FIXED, P4)) + "\n")

    def test_a_chapter_whose_only_note_is_on_a_kept_sentence_is_left_as_it_is(self):
        self.keep(KEPT)
        before = self.path().read_text()
        provider = Provider([], humanize=[{"n": 2, "shape": 3, "quote": f"lamps. {KEPT}", "note": "Cut the fragment."}])
        report = self.bf.humanize_book(self.project, self.book, "CH-0001", provider)["chapters"][0]
        self.assertEqual(provider.kinds(), ["humanize"])
        self.assertEqual(report["state"], "unchanged")
        self.assertEqual([row["kept"] for row in report["skipped"]], [KEPT])
        self.assertEqual(self.path().read_text(), before)


class SequenceTests(SequenceFixture):
    def test_a_sequence_edit_on_a_kept_sentence_is_skipped_and_reported(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        self.bf.keep_sentences(self.project, self.book, "CH-0001", [CASE])
        provider = self.provider({"1-reader-a": [answer(
            finding("Q-01", CASE, "Mara had the bass case already."),
            finding("Q-02", "car. She stood", "car. She waited"),
            finding("Q-03", DOOR, "She stood at the gate."),
        )]}, [])
        result = self.bf.sequence_check_chapter(self.project, self.book, "CH-0001", provider=provider)
        self.assertEqual(result["applied"], ["1:reader-a-Q-03"])
        self.assertEqual(result["skipped"], ["1:reader-a-Q-01", "1:reader-a-Q-02"])
        self.assertEqual(result["open"], [])
        text = self.manuscript().read_text()
        self.assertIn(CASE, text)
        self.assertIn("She stood at the gate.", text)


class StyleRevisionTests(SequenceFixture):
    def test_a_style_revision_that_drops_a_kept_sentence_is_refused_and_the_chapter_keeps_its_prose(self):
        self.close(self.provider({}, [self.revision(chapter(CASE, DOOR))]))
        self.bf.keep_sentences(self.project, self.book, "CH-0001", [CASE])
        before = self.manuscript().read_text()
        provider = SeqProvider({"reviser": [self.revision(chapter("Mara left the bass case in the car.", DOOR))]})
        with self.assertRaisesRegex(self.bf.BookForgeError, "kept sentence"):
            self.bf.recheck_style_closed_chapter(self.project, self.book, "CH-0001", self.contract, provider)
        reviser = next(row["capsule"] for row in provider.envelopes if row["role"] == "reviser")
        self.assertEqual(reviser["keep"], [CASE])
        self.assertEqual(self.manuscript().read_text(), before)
        self.assertEqual(self.task_state(f"REVISE-STYLE-{self.book}-CH-0001"), "blocked")
        self.assertEqual(self.held(), [])


class ContinuityTests(unittest.TestCase):
    TEXTS = {"CH-0001": "You've been here two weeks. Two weeks is nothing.", "CH-0002": "I have watched you for a month."}
    FLAG = {"id": "CF-B-0001", "chapter": "CH-0002", "earlier_chapter": "CH-0001", "reason": "two weeks against a month",
            "quotes": [{"chapter": "CH-0001", "quote": "two weeks"}, {"chapter": "CH-0002", "quote": "a month"}]}

    def setUp(self):
        self.bf = load_module()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.manuscript = self.root / "books" / "B" / "manuscript" / "chapters"
        self.manuscript.mkdir(parents=True)
        for name, text in self.TEXTS.items():
            (self.manuscript / f"{name}.md").write_text(text, encoding="utf-8")
        self.bf._open_flags = lambda root, book=None: [dict(self.FLAG, book="B", state="open")]
        self.bf._ledger_pass = lambda root, book, runner: {}
        self.bf.adopt_artifact = lambda root, artifact, reason="": {"stale": []}
        answer = {"edits": [{"chapter": "CH-0002", "old": "for a month", "new": "for weeks", "why": "two weeks in CH-0001"}]}
        self.bf._ledger_call = lambda root, task_id, role, capsule, runner: answer

    def test_a_continuity_edit_on_a_kept_sentence_leaves_the_flag_open(self):
        feedback = self.root / "books" / "B" / "feedback" / "CH-0002.json"
        feedback.parent.mkdir(parents=True)
        feedback.write_text(json.dumps({"schema": 1, "chapter": "CH-0002", "notes": [], "keep": ["I have watched you for a month."]}))
        outcome = self.bf._repair_continuity(self.root, "B", None)
        self.assertEqual(outcome["repaired"], [])
        self.assertEqual((self.manuscript / "CH-0002.md").read_text(), self.TEXTS["CH-0002"])


if __name__ == "__main__":
    unittest.main()
