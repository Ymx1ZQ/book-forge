"""An engine edit to a translated chapter names the translations it left behind and the paragraphs each needs (M184)."""
import contextlib
import io
import json

from test_passages import P3, P3_NEW, P4, SOURCE
from test_translation_pins import PinFixture

P4_NEW = "Below, the barge waited with its ropes slack."


class RepairCarryTests(PinFixture):
    def setUp(self):
        super().setUp()
        self.add_second_chapter()
        self.flags = [{
            "id": f"CF-{self.book}-0001", "book": self.book, "state": "open", "chapter": "CH-0002", "earlier_chapter": "CH-0001",
            "reason": "the letter is read differently", "quotes": [
                {"chapter": "CH-0001", "quote": "It was not a warning."}, {"chapter": "CH-0002", "quote": "It was an invitation."},
            ],
        }]
        self.bf._open_flags = lambda root, book=None: list(self.flags)

        def read(root, book, runner):
            self.flags = []
            return {}

        self.bf._ledger_pass = read

    def ids(self, chapter):
        return f"SOURCE-{self.book}-{chapter}", f"TRANSLATION-{self.book}-{chapter}-it"

    def repair(self, *pairs):
        edits = [{"chapter": "CH-0001", "old": old, "new": new, "why": "x"} for old, new in pairs]
        self.bf._ledger_call = lambda root, task_id, role, capsule, runner: {"edits": edits}
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            outcome = self.bf._repair_continuity(self.project, self.book, None)
        return outcome, err.getvalue()

    def test_the_repaired_chapters_translation_is_named_with_the_changed_paragraph(self):
        outcome, _ = self.repair((P3, P3_NEW))
        source, translation = self.ids("CH-0001")
        self.assertEqual(outcome["repaired"], [f"CF-{self.book}-0001"])
        self.assertEqual(outcome["carry"], {translation: {"source": source, "paragraphs": [3]}})

    def test_the_later_translations_are_stale_through_it_and_need_no_carry(self):
        outcome, _ = self.repair((P3, P3_NEW))
        later = self.ids("CH-0002")[1]
        self.assertIn(later, outcome["stale"])
        self.assertNotIn(later, outcome["carry"])
        self.assertEqual(outcome["through"], [later])

    def test_an_edit_of_two_paragraphs_names_both(self):
        outcome, _ = self.repair((P3, P3_NEW), (P4, P4_NEW))
        self.assertEqual(outcome["carry"][self.ids("CH-0001")[1]]["paragraphs"], [3, 4])

    def test_the_printed_lines_name_the_paragraphs_and_count_the_rest(self):
        _, printed = self.repair((P3, P3_NEW))
        source, translation = self.ids("CH-0001")
        self.assertIn(f"{translation} needs source paragraph 3 carried from {source}", printed)
        self.assertIn("1 more translation(s) read stale only because they follow these", printed)
        self.assertNotIn("translations now stale:", printed)

    def test_auto_ledger_passes_the_carry_on(self):
        source, translation = self.ids("CH-0001")
        self.bf._ledger_pass = lambda root, book, runner: {"open_flags": 1}
        self.bf._repair_continuity = lambda root, book, runner: {
            "repaired": ["CF-1"], "held": [], "open_flags": 0, "stale": [translation],
            "carry": {translation: {"source": source, "paragraphs": [3]}}, "through": [],
        }
        report = self.bf._auto_ledger(self.bf._project_root(self.project), self.book, None, "closing a chapter")
        self.assertEqual(report["carry"], {translation: {"source": source, "paragraphs": [3]}})


class CarryNeededTests(PinFixture):
    def edit_source(self, text):
        source = self.path("manuscript/chapters/CH-0001.md")
        source.write_text(text, encoding="utf-8")
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="engine edit")

    def test_a_source_with_no_text_on_record_at_the_pin_gives_no_numbers(self):
        pinned = self.pin("CH-0001", f"SOURCE-{self.book}-CH-0001")
        self.edit_source(SOURCE.replace(P3, P3_NEW))
        (self.project / ".book-forge/source-text" / f"{pinned}.md").unlink()
        needed = self.bf._carry_needed(self.bf._project_root(self.project), {f"SOURCE-{self.book}-CH-0001"})
        self.assertEqual(needed, {f"TRANSLATION-{self.book}-CH-0001-it": {"source": f"SOURCE-{self.book}-CH-0001", "paragraphs": None}})
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.bf._report_carry("continuity-reviser", needed, [])
        self.assertIn("the source as it was translated is not on record", err.getvalue())

    def test_an_untranslated_chapter_needs_no_carry(self):
        contract = {**self.contract, "id": "CH-0002", "order": 2}
        self.path("chapters/CH-0002.json").write_text(json.dumps(contract))
        self.path("manuscript/chapters/CH-0002.md").write_text(SOURCE.replace(P3, P3_NEW), encoding="utf-8")
        self.assertEqual(self.bf._carry_needed(self.bf._project_root(self.project), {f"SOURCE-{self.book}-CH-0002"}), {})

    def test_a_translation_already_carried_needs_nothing(self):
        self.edit_source(SOURCE.replace(P3, P3_NEW))
        self.bf.adopt_artifact(self.project, f"SOURCE-{self.book}-CH-0001", reason="wording", keep_dependents=True)
        self.assertEqual(self.bf._carry_needed(self.bf._project_root(self.project), {f"SOURCE-{self.book}-CH-0001"}), {})


class SequenceCheckCarryTests(PinFixture):
    def test_the_sequence_check_reports_the_same_way(self):
        def check(root, book_id, chapter_id, contract, prose, runner, *, on_round=None, **kwargs):
            finding = {"id": "S1", "kind": "order", "issue": "x", "edit": {"find": P3, "replace": P3_NEW}}
            on_round({"round": 1, "applied": ["S1"], "findings": [finding]}, prose.replace(P3, P3_NEW))
            return prose, {"open": [], "rounds": [{"kept": []}], "settled": []}

        self.bf._sequence_check = check
        self.bf._revise_sequence_notes = lambda *args, **kwargs: []
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            outcome = self.bf._sequence_check_closed(self.bf._project_root(self.project), self.book, "CH-0001", None)
        source, translation = f"SOURCE-{self.book}-CH-0001", f"TRANSLATION-{self.book}-CH-0001-it"
        self.assertEqual(outcome["carry"], {translation: {"source": source, "paragraphs": [3]}})
        self.assertEqual(outcome["through"], [])
        self.assertIn(f"[sequence-checker] {translation} needs source paragraph 3 carried from {source}", err.getvalue())
