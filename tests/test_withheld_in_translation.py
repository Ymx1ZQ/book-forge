"""M178: a translation never writes a withheld word before its reveal.

A withheld row's `never_write` words were checked only on the writer's answer. On
a pilot project the Italian of a chapter wrote a listed Italian word many chapters
before the row's reveal, and nothing stopped it. The translator, the locale
reviser, the translation repair and the carry of changed paragraphs are now held
to the row; a translated chapter that writes one is not promoted whatever step
produced it; and `export` lists every exported chapter that writes one.
"""
import json
import unittest
from unittest import mock

from test_translation_review import GOOD_BODY, SOURCE, ScriptedProvider, TranslationReviewFixture, translation

TITLE = "# La chiatta dell'alba"
# A target-language word the row's author listed, and a name, both fictional.
WORD = "vetromare"
NAME = "Lumenfall"
LATER = "brinafonda"
ROW = {
    "id": "WH-0001", "status": "withheld", "revealed_in": "CH-0005",
    "seen_as": "a pale light under the water", "never_write": [WORD, NAME],
}
LEAK_BODY = GOOD_BODY.replace("le lampade", f"le lampade del {WORD}", 1)
LATER_BODY = GOOD_BODY.replace("le lampade", f"le lampade della {LATER}", 1)
OTHER_BODY = GOOD_BODY.replace("le lampade", "le lucerne", 1)


class WithheldFixture(TranslationReviewFixture):
    def setUp(self):
        super().setUp()
        self.contract = {**self.contract, "withheld": [ROW]}
        self.write_contract()

    def write_contract(self):
        (self.project / f"books/{self.book}/chapters/CH-0001.json").write_text(json.dumps(self.contract))

    def text(self):
        return (self.locale_root / "chapters" / "CH-0001.md").read_text(encoding="utf-8")

    def failures(self, prefix):
        attempts = json.loads((self.project / ".book-forge" / "plan.json").read_text())["attempts"]
        return [
            str(row.get("failure") or "") for row in attempts
            if str(row.get("task") or "").startswith(prefix) and row.get("state") == "validation_failed"
        ]

    def design_rows(self, rows):
        """The book design's withheld list as `design book --findings` leaves it."""
        path = self.project / f"books/{self.book}/design.md"
        path.write_text(path.read_text(encoding="utf-8").rstrip() + "\n\n## Withheld\n\n" + json.dumps(rows) + "\n",
                        encoding="utf-8")

    def close(self):
        state_path = self.project / f"books/{self.book}/state.yaml"
        state = json.loads(state_path.read_text())
        state["closed_chapters"] = ["CH-0001"]
        state_path.write_text(json.dumps(state))

    def value(self, body):
        return {"translated_markdown": f"{TITLE}\n\n{body}", "glossary_updates": [], "boundary": "La sera finisce."}


class TheTranslatorTests(WithheldFixture):
    def test_a_translator_answer_with_a_withheld_word_is_refused_with_the_row_and_the_word(self):
        provider = ScriptedProvider([translation(LEAK_BODY), translation(GOOD_BODY)])
        self.translate(provider)
        self.assertEqual(provider.calls.count("translator"), 2, "the answer is sent back for repair")
        (failure,) = self.failures(f"TRANSLATE-{self.book}-CH-0001-it")
        self.assertIn(f"Translation uses what WH-0001 withholds until CH-0005: {WORD}.", failure)
        self.assertIn("the reader is not told this yet", failure)
        self.assertNotIn(WORD, self.text())

    def test_a_translator_that_keeps_writing_it_has_the_chapter_refused(self):
        provider = ScriptedProvider([translation(LEAK_BODY)] * self.bf.TRANSLATION_ATTEMPTS)
        with self.assertRaisesRegex(self.bf.TranslationRefused, f"WH-0001 withholds until CH-0005: {WORD}"):
            self.translate(provider)
        self.assertFalse((self.locale_root / "chapters" / "CH-0001.md").exists())

    def test_a_word_added_to_the_design_after_the_chapter_closed_is_caught(self):
        # The closed chapter's contract keeps the list it was written under.
        self.design_rows([{**ROW, "fact": "the light is a drowned city", "never_write": [WORD, NAME, LATER]}])
        provider = ScriptedProvider([translation(LATER_BODY), translation(GOOD_BODY)])
        self.translate(provider)
        (failure,) = self.failures(f"TRANSLATE-{self.book}-CH-0001-it")
        self.assertIn(f"WH-0001 withholds until CH-0005: {LATER}", failure)
        self.assertNotIn(LATER, self.text())


class WhatPassesTests(WithheldFixture):
    def test_a_word_whose_row_the_chapter_reveals_or_already_knows_passes(self):
        self.contract = {**self.contract, "withheld": [
            {"id": "WH-0002", "status": "revealed here", "revealed_in": "CH-0001", "fact": "x", "never_write": [WORD]},
            {"id": "WH-0003", "status": "known", "revealed_in": "CH-0000", "fact": "y", "never_write": [NAME]},
        ]}
        self.write_contract()
        rows = self.bf._withheld_rows_now(self.project, self.book, "CH-0001", self.contract)
        self.assertEqual(rows, [])
        both = self.value(LEAK_BODY.replace("la Fede", f"la Fede di {NAME}", 1))
        self.assertEqual(self.bf._translation_validation(SOURCE, {**both, "_locale": "it"}, withheld=rows), [])
        provider = ScriptedProvider([translation(LEAK_BODY)])
        self.translate(provider)
        self.assertEqual(provider.calls.count("translator"), 1)
        self.assertIn(WORD, self.text())

    def test_a_design_row_this_chapter_reveals_passes(self):
        self.contract = {**self.contract, "withheld": []}
        self.write_contract()
        self.design_rows([{**ROW, "revealed_in": "CH-0001", "fact": "the light is a drowned city"}])
        self.assertEqual(self.bf._withheld_rows_now(self.project, self.book, "CH-0001", self.contract), [])
        self.translate(ScriptedProvider([translation(LEAK_BODY)]))
        self.assertIn(WORD, self.text())

    def test_a_name_the_source_writes_too_is_left_to_the_source(self):
        source = SOURCE + f"\n\n{NAME} waited."
        value = self.value(GOOD_BODY + f"\n\n{NAME} aspettava.")
        rows = self.bf._withheld_rows_now(self.project, self.book, "CH-0001", self.contract)
        problems = self.bf._translation_validation(source, {**value, "_locale": "it"}, withheld=rows)
        self.assertFalse([problem for problem in problems if "withholds" in problem])
        self.assertTrue(self.bf._withheld_problems(rows, value["translated_markdown"], SOURCE))


class TheReviserAndTheRepairTests(WithheldFixture):
    def reviser(self, old, new):
        provider = ScriptedProvider([])
        base = provider.__call__

        def answer(role, envelope, attempt_dir):
            if role == "locale-reviser":
                task = envelope["payload"]["task"]
                provider.reviser = {
                    "revised_markdown": task["chapter_markdown"].replace(old, new, 1),
                    "changed": [{"before": old, "after": new}],
                }
            return base(role, envelope, attempt_dir)

        return answer

    def test_a_locale_reviser_rewrite_that_adds_one_is_not_kept(self):
        value = self.value(GOOD_BODY)
        kept = self.bf._rewrite_in_locale(
            self.project, self.book, "it", "CH-0001", self.contract, SOURCE, value,
            runner=self.reviser("le lampade", "le lucerne"),
        )
        self.assertIsNotNone(kept, "a rewrite without the word is kept")
        refused = self.bf._rewrite_in_locale(
            self.project, self.book, "it", "CH-0001", self.contract, SOURCE, value,
            runner=self.reviser("le lampade", f"le lampade del {WORD}"),
        )
        self.assertIsNone(refused)
        record = json.loads((self.locale_root / "revisions" / "CH-0001.json").read_text())
        self.assertFalse(record["applied"])
        self.assertTrue(any(f"WH-0001 withholds until CH-0005: {WORD}" in row for row in record["rejected"]))

    def test_a_repair_that_adds_one_is_not_kept(self):
        findings = [{"id": "F-01", "kind": "meaning", "source": "lamps", "translated": "lampade",
                     "issue": "the count is lost", "fix": "keep the count"}]
        provider = ScriptedProvider([translation(LEAK_BODY)] * self.bf.CRITIC_ATTEMPTS)
        repaired = self.bf._repair_translation(
            self.project, self.book, "it", "CH-0001", self.contract, SOURCE, self.value(GOOD_BODY), findings,
            runner=provider,
        )
        self.assertIsNone(repaired)
        failures = self.failures(f"TRANSFIX-{self.book}-CH-0001-it")
        self.assertEqual(len(failures), self.bf.CRITIC_ATTEMPTS)
        self.assertIn(f"WH-0001 withholds until CH-0005: {WORD}", failures[0])
        clean = self.bf._repair_translation(
            self.project, self.book, "it", "CH-0001", self.contract, SOURCE, self.value(GOOD_BODY), findings,
            runner=ScriptedProvider([translation(OTHER_BODY)]),
        )
        self.assertIsNotNone(clean)


class TheCarryTests(WithheldFixture):
    def setUp(self):
        super().setUp()
        config = json.loads((self.project / "book-forge.yaml").read_text())
        config["translation"] = {"review": False}
        (self.project / "book-forge.yaml").write_text(json.dumps(config, indent=2, sort_keys=True) + "\n")
        (self.locale_root / "chapters").mkdir(exist_ok=True)
        (self.locale_root / "chapters" / "CH-0001.md").write_text(f"{TITLE}\n\n{GOOD_BODY}\n", encoding="utf-8")

    def passages(self, *bodies):
        return [json.dumps({"paragraphs": [{"n": 2, "text": body.strip()}]}) for body in bodies]

    def test_a_carried_paragraph_that_writes_one_is_asked_again_and_otherwise_not_carried(self):
        source = SOURCE.replace("lamps", "lanterns", 1)
        outcome = self.bf._retranslate_passages(
            self.project, self.book, "it", "CH-0001", self.contract, source, [2],
            ScriptedProvider(self.passages(LEAK_BODY, LEAK_BODY)),
        )
        self.assertEqual((outcome["state"], outcome["not_retranslated"]), ("partial", [2]))
        self.assertNotIn(WORD, self.text())
        provider = ScriptedProvider(self.passages(LEAK_BODY, OTHER_BODY))
        outcome = self.bf._retranslate_passages(
            self.project, self.book, "it", "CH-0001", self.contract, source, [2], provider,
        )
        self.assertEqual(outcome["state"], "retranslated")
        self.assertEqual(outcome["checked_wrong_then_repaired"], [2])
        self.assertIn("lucerne", self.text())


class ThePromotionGateTests(WithheldFixture):
    def test_a_translated_chapter_with_a_withheld_word_is_not_promoted(self):
        task_id = f"PASSAGE-APPLY-{self.book}-CH-0001-it"
        self.bf._ensure_open_task(self.project, task_id, "translator", priority=85, chapter_order=1)
        target = f"books/{self.book}/translations/it/chapters/CH-0001.md"
        with self.assertRaisesRegex(self.bf.TranslationRefused, f"WH-0001 withholds until CH-0005 \\({WORD}\\)"):
            self.bf._execute_materialized_task(self.project, task_id, {target: f"{TITLE}\n\n{LEAK_BODY}\n"})
        self.assertFalse((self.project / target).exists())
        plan = json.loads((self.project / ".book-forge" / "plan.json").read_text())
        self.assertEqual(next(row for row in plan["tasks"] if row["id"] == task_id)["state"], "pending",
                         "nothing stays claimed")
        self.assertEqual(len(self.failures(task_id)), 1)
        self.bf._execute_materialized_task(self.project, task_id, {target: f"{TITLE}\n\n{GOOD_BODY}\n"})
        self.assertEqual(self.text(), f"{TITLE}\n\n{GOOD_BODY}\n")

    def test_the_gate_holds_when_a_step_skipped_its_check(self):
        provider = ScriptedProvider([translation(LEAK_BODY)])
        with mock.patch.object(self.bf, "_translation_validation", return_value=[]):
            with self.assertRaisesRegex(self.bf.TranslationRefused, f"it CH-0001 is not promoted.*{WORD}"):
                self.translate(provider)
        self.assertFalse((self.locale_root / "chapters" / "CH-0001.md").exists())


class TheExportListsTests(WithheldFixture):
    def test_the_export_lists_a_leak_in_a_translated_chapter_and_in_a_source_chapter(self):
        self.design_rows([{**ROW, "fact": "the light is a drowned city", "never_write": [WORD, NAME, LATER]}])
        self.translate(ScriptedProvider([translation(GOOD_BODY)]))
        self.close()
        # Hand edits, which no check reads before the export.
        path = self.locale_root / "chapters" / "CH-0001.md"
        path.write_text(path.read_text(encoding="utf-8").replace("le lampade", f"le lampade della {LATER}", 1),
                        encoding="utf-8")
        italian = self.bf.export_epub(self.project, self.book, "it", draft=True)
        self.assertEqual(italian["withheld_leaks"], [
            {"chapter": "CH-0001", "locale": "it", "withheld": "WH-0001", "revealed_in": "CH-0005", "words": [LATER]},
        ])
        manifest = json.loads((self.project / italian["manifest"]).read_text())
        self.assertEqual(manifest["withheld_leaks"], italian["withheld_leaks"])
        source_path = self.project / f"books/{self.book}/manuscript/chapters/CH-0001.md"
        source_path.write_text(source_path.read_text(encoding="utf-8") + f"\n\n{NAME} waited.\n", encoding="utf-8")
        english = self.bf.export_epub(self.project, self.book, "en", draft=True)
        self.assertEqual(english["withheld_leaks"], [
            {"chapter": "CH-0001", "locale": "en", "withheld": "WH-0001", "revealed_in": "CH-0005", "words": [NAME]},
        ])

    def test_a_clean_edition_lists_nothing(self):
        self.translate(ScriptedProvider([translation(GOOD_BODY)]))
        self.close()
        self.assertNotIn("withheld_leaks", self.bf.export_epub(self.project, self.book, "it", draft=True))


if __name__ == "__main__":
    unittest.main()
